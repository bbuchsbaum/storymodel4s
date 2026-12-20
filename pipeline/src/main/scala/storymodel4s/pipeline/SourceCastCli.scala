package storymodel4s.pipeline

import io.circe.{ACursor, Json}
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.{Files, LinkOption, Path, StandardCopyOption}
import scala.collection.immutable.SortedMap
import scala.util.control.NonFatal
import storymodel4s.core.*
import storymodel4s.document.*

/** ADR 0030 DL2: the recall-blind source cast and row record of one film's annotation table.
  *
  * Why a command and not a library type: the annotation table and its reviewed labels file live
  * outside the repository. This command pins both by hash, rebuilds every tag through the checked
  * factories of `document`, and writes each refused row down instead of dropping it. It reads no
  * recall. The record names cast members and role labels; it copies no description text.
  */
object SourceCastCli:
  val InputSchema: String = "source-cast-inputs/v1"
  val LabelsSchema: String = "source-cast-labels/v1"
  val RecordSchema: String = "source-cast-record/v1"
  val Usage: String = "sourceCast build INPUTS OUTPUT"

  /** The roles a run reads; a missing, repeated or extra role refuses the run. */
  val InputRoles: Vector[String] = Vector("annotation", "labels")

  /** Annotation columns read by name. Aliases apply only to the speaking column in labels v1. */
  val RowColumn: String = "Segment Number"
  val StartColumn: String = "Start Time (s)"
  val EndColumn: String = "End Time (s)"
  val ActionColumn: String = "Scene Details - A Level"
  val ParticipantColumn: String = "Name - All"
  val SpeakingColumn: String = "Name - Speaking"

  private type Result[A] = Either[String, A]

  private def str(c: ACursor, field: String): Result[String] =
    c.downField(field).as[String].left.map(_ => s"missing or invalid $field")
  private def strings(c: ACursor, field: String): Result[Vector[String]] =
    c.downField(field).as[Vector[String]].left.map(_ => s"missing or invalid $field")
  private def keys(c: ACursor, field: String): Result[Vector[String]] =
    c.downField(field).keys.map(_.toVector).toRight(s"missing or invalid $field")
  private def traverse[A, B](as: Vector[A])(f: A => Result[B]): Result[Vector[B]] =
    as.foldLeft[Result[Vector[B]]](Right(Vector.empty))((acc, a) =>
      acc.flatMap(bs => f(a).map(bs :+ _))
    )

  /** The reviewed labels: every entry string the annotation may use, each in one class. */
  final case class Labels(
      film: StoryId,
      characters: SortedMap[String, ProperName],
      designations: SortedMap[String, CastLabel],
      roles: SortedMap[String, CastLabel],
      emptyMarkers: Set[String],
      aliases: SortedMap[String, String]
  ):
    def kindOf(entry: String): Option[CastKind] =
      characters
        .get(entry)
        .map(CastKind.Character(_))
        .orElse(designations.get(entry).map(CastKind.Designation(_)))

  /** Refuses: another schema, a blank or repeated entry, an entry in two classes, a cast label
    * folding onto another, and an alias whose target is not a character or designation.
    */
  def labels(text: String): Result[Labels] =
    for
      doc <- io.circe.parser.parse(text).left.map(_.message)
      c = doc.hcursor
      _ <- str(c, "schemaVersion").filterOrElse(_ == LabelsSchema, s"labels must be $LabelsSchema")
      film <- str(c, "film").flatMap(f => StoryId.from(f).left.map(_.message))
      characters <- strings(c, "characters")
      designations <- keys(c, "designations")
      roles <- strings(c, "roleLabels")
      empty <- strings(c, "emptyMarkers")
      aliasKeys <- keys(c, "aliases")
      aliases <- traverse(aliasKeys)(k => str(c.downField("aliases").downField(k), "target"))
      all = characters ++ designations ++ roles ++ empty ++ aliasKeys
      _ <- all
        .find(e => e.trim.isEmpty || e != e.trim)
        .map(e => s"label '$e' is blank or padded")
        .toLeft(())
      _ <- all
        .groupBy(identity)
        .collectFirst { case (e, es) if es.size > 1 => e }
        .map(e => s"label '$e' appears more than once or in two classes")
        .toLeft(())
      names <- traverse(characters)(n => ProperName.of(n).left.map(_.toString).map(n -> _))
      designated <- traverse(designations)(d => CastLabel.of(d).left.map(_.message).map(d -> _))
      roleLabels <- traverse(roles)(r => CastLabel.of(r).left.map(_.message).map(r -> _))
      folds = names.map(_._2.folded) ++ designated.map(_._2.folded)
      _ <- folds
        .groupBy(identity)
        .collectFirst { case (f, fs) if fs.size > 1 => f }
        .map(f => s"two cast labels fold to '$f'")
        .toLeft(())
      _ <- aliasKeys
        .zip(aliases)
        .find((_, t) => !characters.contains(t) && !designations.contains(t))
        .map((k, t) => s"alias '$k' targets '$t', which is not a character or designation")
        .toLeft(())
    yield Labels(
      film,
      SortedMap.from(names),
      SortedMap.from(designated),
      SortedMap.from(roleLabels),
      empty.toSet,
      SortedMap.from(aliasKeys.zip(aliases))
    )

  /** One input of the manifest after its bytes matched the declared hash. */
  final case class Input(role: String, sha256: Checksum, bytes: Array[Byte])

  /** Reads the manifest's inputs relative to `base` and checks each byte hash. */
  def inputs(text: String, base: Path): Result[Vector[Input]] =
    for
      doc <- io.circe.parser.parse(text).left.map(_.message)
      c = doc.hcursor
      _ <- str(c, "schemaVersion").filterOrElse(
        _ == InputSchema,
        s"schemaVersion must be $InputSchema"
      )
      entries <- c.downField("inputs").as[Vector[Json]].left.map(_ => "missing or invalid inputs")
      read <- traverse(entries) { j =>
        val e = j.hcursor
        for
          role <- str(e, "role")
          _ <- Either.cond(InputRoles.contains(role), (), s"input role $role is not admitted")
          path <- str(e, "path")
          declared <- str(e, "sha256").flatMap(h => Checksum.from(h).left.map(_.message))
          bytes <- {
            val p = base.resolve(path)
            if Files.isRegularFile(p) then Right(Files.readAllBytes(p))
            else Left(s"input $role is not a readable file")
          }
          observed = Checksum.ofBytes(bytes)
          _ <- Either.cond(
            observed == declared,
            (),
            s"input $role hashes to ${observed.short()}, not the declared ${declared.short()}"
          )
        yield Input(role, declared, bytes)
      }
      _ <- InputRoles
        .find(r => read.count(_.role == r) != 1)
        .map(r => s"input role $r must appear exactly once")
        .toLeft(())
    yield read

  /** One data row of the annotation, cells by column name. */
  final case class Cells(row: Int, values: Map[String, String]):
    def apply(column: String): String = values.getOrElse(column, "")

  /** Splits the table by trimmed header name; refuses a missing column or broken row numbering. */
  def table(bytes: Array[Byte]): Result[Vector[Cells]] =
    val lines = new String(bytes, UTF_8).split('\n').toVector.map(_.stripSuffix("\r"))
    val header = lines.headOption.toVector.flatMap(_.split('\t').toVector.map(_.trim))
    val required =
      Vector(RowColumn, StartColumn, EndColumn, ActionColumn, ParticipantColumn, SpeakingColumn)
    for
      _ <- required
        .find(col => header.count(_ == col) != 1)
        .map(col => s"the annotation needs exactly one column '$col'")
        .toLeft(())
      rows <- traverse(lines.drop(1).filter(_.trim.nonEmpty).zipWithIndex) { (line, i) =>
        val cells = line.split("\t", -1).toVector
        val values = header.zipWithIndex.map((h, k) => h -> cells.lift(k).getOrElse("")).toMap
        Either.cond(
          values(RowColumn).trim == (i + 1).toString,
          Cells(i + 1, values),
          s"row numbering breaks at data line ${i + 1}"
        )
      }
      _ <- Either.cond(rows.nonEmpty, (), "the annotation has no data rows")
    yield rows

  /** A refused row entry: the row, a reason token, the column and the entry as written. */
  final case class Refusal(row: Int, reason: String, column: String, entry: String):
    def json: Json = Json.obj(
      "row" -> Json.fromInt(row),
      "reason" -> Json.fromString(reason),
      "column" -> Json.fromString(column),
      "entry" -> Json.fromString(entry)
    )

  private def entries(cell: String): Vector[String] =
    cell.split(",").toVector.map(_.trim).filter(_.nonEmpty)

  /** A row admitted with its timing; the times are the annotation's own, on its part's clock. */
  final case class Timed(record: RowRecord, part: Int, start: BigDecimal, end: BigDecimal)

  private def classify(
      labels: Labels,
      sum: Checksum,
      row: Cells
  ): Either[Vector[Refusal], RowRecord] =
    def cite(column: String): RowCellCitation =
      RowCellCitation.of(sum, row.row, column).fold(e => sys.error(e.message), identity)
    def member(kind: CastKind, column: String, alias: Option[CastLabel]): RowTag =
      RowTag.Member(CastId.derive(labels.film, kind.folded), cite(column), alias)
    def refuse(column: String, entry: String, reason: String) =
      Left(Refusal(row.row, reason, column, entry))
    def tag(column: String, entry: String): Either[Refusal, Option[RowTag]] =
      labels.kindOf(entry) match
        case Some(kind) => Right(Some(member(kind, column, None)))
        case None       =>
          labels.roles.get(entry) match
            case Some(role) => Right(Some(RowTag.Unnamed(role, cite(column))))
            case None       =>
              if labels.emptyMarkers(entry) then
                if column == ParticipantColumn then Right(None)
                else refuse(column, entry, "empty-marker-outside-participants")
              else
                labels.aliases.get(entry) match
                  case Some(target) if column == SpeakingColumn =>
                    val written = CastLabel.of(entry).toOption
                    Right(labels.kindOf(target).map(member(_, column, written)))
                  case Some(_) => refuse(column, entry, "alias-outside-speaking-column")
                  case None    => refuse(column, entry, "unclassified-entry")
    val participantEntries = entries(row(ParticipantColumn))
    val speakerEntries = entries(row(SpeakingColumn))
    val tagged = participantEntries.map(tag(ParticipantColumn, _))
    val spoken = speakerEntries.map(tag(SpeakingColumn, _))
    val refusals = (tagged ++ spoken).collect { case Left(r) => r } ++
      Option
        .when(row(ActionColumn).trim.isEmpty)(
          Refusal(row.row, "blank-action-cell", ActionColumn, "")
        )
        .toVector
    if refusals.nonEmpty then Left(refusals)
    else
      val marker =
        Option.when(participantEntries.exists(labels.emptyMarkers))(cite(ParticipantColumn))
      RowRecord
        .of(
          sum,
          row.row,
          tagged.collect { case Right(Some(t)) => t },
          spoken.collect { case Right(Some(t)) => t },
          cite(ActionColumn),
          marker
        )
        .left
        .map { e =>
          val reason = e match
            case SourceCastError.EmptyRowWithParticipants(_) => "empty-marker-with-participants"
            case SourceCastError.DuplicateTag(_, _)          => "duplicate-entry"
            case other                                       => s"record-refused-${other.ordinal}"
          Vector(Refusal(row.row, reason, "", e.message))
        }

  private def seconds(raw: String): Option[BigDecimal] =
    if raw.trim.matches("\\d+(\\.\\d+)?") then Some(BigDecimal(raw.trim)) else None

  /** Builds the record document from the pinned inputs; pure, so the courts run without I/O. */
  def record(annotation: Input, labelsInput: Input): Result[Json] =
    for
      labels <- labels(new String(labelsInput.bytes, UTF_8))
      rows <- table(annotation.bytes)
      sum = annotation.sha256
      // A part is a maximal run of rows whose start times do not decrease; the clock resets at
      // the first row of the next part. A row whose times do not parse keeps the current part.
      parts = rows
        .foldLeft((Vector.empty[Int], 1, Option.empty[BigDecimal])) { case ((acc, part, prev), r) =>
          val start = seconds(r(StartColumn))
          val next = (start, prev) match
            case (Some(s), Some(p)) if s < p => part + 1
            case _                           => part
          (acc :+ next, next, start.orElse(prev))
        }
        ._1
      outcomes = rows.zip(parts).map { (r, part) =>
        (seconds(r(StartColumn)), seconds(r(EndColumn))) match
          case (Some(s), Some(e)) if s <= e =>
            classify(labels, sum, r).map(Timed(_, part, s, e))
          case (Some(_), Some(_)) =>
            Left(Vector(Refusal(r.row, "reversed-time", StartColumn, "")))
          case _ => Left(Vector(Refusal(r.row, "invalid-time", StartColumn, "")))
      }
      timed = outcomes.collect { case Right(t) => t }
      refusals = outcomes.collect { case Left(rs) => rs }.flatten
      cited = timed
        .flatMap(t => t.record.participants ++ t.record.speakers)
        .collect { case RowTag.Member(id, c, _) => id -> c }
        .groupMap(_._1)(_._2)
      kinds = (labels.characters.keys ++ labels.designations.keys).toVector.flatMap(labels.kindOf)
      members <- traverse(kinds.filter(k => cited.contains(CastId.derive(labels.film, k.folded)))) {
        k =>
          CastMember
            .of(labels.film, k, cited(CastId.derive(labels.film, k.folded)))
            .left
            .map(_.message)
      }
      cast <- SourceCast.of(labels.film, sum, members, timed.map(_.record)).left.map(_.message)
    yield document(labels, annotation, labelsInput, cast, timed, refusals, rows.size, kinds)

  private def tagJson(t: RowTag): Json = t match
    case RowTag.Member(id, _, alias) =>
      Json.obj(
        Vector("cast" -> Json.fromString(id.value)) ++
          alias.map(a => "alias" -> Json.fromString(a.value))*
      )
    case RowTag.Unnamed(role, _) => Json.obj("role" -> Json.fromString(role.value))

  private def counts(tokens: Vector[String]): Json =
    Json.obj(
      SortedMap
        .from(tokens.groupMapReduce(identity)(_ => 1)(_ + _))
        .toVector
        .map((k, n) => k -> Json.fromInt(n))*
    )

  private def document(
      labels: Labels,
      annotation: Input,
      labelsInput: Input,
      cast: SourceCast,
      timed: Vector[Timed],
      refusals: Vector[Refusal],
      totalRows: Int,
      kinds: Vector[CastKind]
  ): Json =
    val byRow = timed.map(t => t.record.row -> t).toMap
    val recs = cast.rows
    val aliasUses = recs.flatMap(_.speakers).collect { case RowTag.Member(_, _, Some(a)) => a }
    val present = cast.members.map(_.id).toSet
    val partSpans = timed.groupBy(_.part).toVector.sortBy(_._1).map { (p, ts) =>
      Json.obj(
        "part" -> Json.fromInt(p),
        "firstRow" -> Json.fromInt(ts.map(_.record.row).min),
        "lastRow" -> Json.fromInt(ts.map(_.record.row).max)
      )
    }
    Json.obj(
      "schemaVersion" -> Json.fromString(RecordSchema),
      "film" -> Json.fromString(labels.film.value),
      "annotationSha256" -> Json.fromString(annotation.sha256.hex),
      "labelsSha256" -> Json.fromString(labelsInput.sha256.hex),
      "columns" -> Json.obj(
        "participants" -> Json.fromString(ParticipantColumn),
        "speaking" -> Json.fromString(SpeakingColumn),
        "action" -> Json.fromString(ActionColumn)
      ),
      "parts" -> Json.fromValues(partSpans),
      "cast" -> Json.fromValues(cast.members.map { m =>
        Json.obj(
          "id" -> Json.fromString(m.id.value),
          "kind" -> Json.fromString(m.kind.token),
          "label" -> Json.fromString(m.kind.written),
          "citations" -> Json.fromInt(m.citations.size),
          "firstRow" -> Json.fromInt(m.firstRow),
          "lastRow" -> Json.fromInt(m.lastRow)
        )
      }),
      "rows" -> Json.fromValues(recs.map { r =>
        val t = byRow(r.row)
        Json.obj(
          "id" -> Json.fromString(r.id.value),
          "row" -> Json.fromInt(r.row),
          "part" -> Json.fromInt(t.part),
          "startSeconds" -> Json.fromBigDecimal(t.start),
          "endSeconds" -> Json.fromBigDecimal(t.end),
          "participants" -> Json.fromValues(r.participants.map(tagJson)),
          "speakers" -> Json.fromValues(r.speakers.map(tagJson)),
          "speakersOutsideParticipants" -> Json.fromInt(r.speakersNotParticipating.size),
          "empty" -> Json.fromBoolean(r.isEmpty),
          "action" -> Json.obj(
            "column" -> Json.fromString(r.action.column),
            "row" -> Json.fromInt(r.action.row)
          )
        )
      }),
      "refusals" -> Json.fromValues(refusals.map(_.json)),
      "summary" -> Json.obj(
        "rows" -> Json.fromInt(totalRows),
        "recordedRows" -> Json.fromInt(recs.size),
        "refusedRows" -> Json.fromInt(refusals.map(_.row).distinct.size),
        "refusalsByReason" -> counts(refusals.map(_.reason)),
        "castByKind" -> counts(cast.members.map(_.kind.token)),
        "labelsWithoutRows" -> Json.fromValues(
          kinds
            .filterNot(k => present(CastId.derive(labels.film, k.folded)))
            .map(k => Json.fromString(k.written))
        ),
        "roleLabelsUsed" -> Json.fromInt(
          recs
            .flatMap(r => r.participants ++ r.speakers)
            .collect { case RowTag.Unnamed(role, _) =>
              role.value
            }
            .distinct
            .size
        ),
        "emptyRows" -> Json.fromInt(recs.count(_.isEmpty)),
        "rowsWithCastParticipant" -> Json.fromInt(
          recs.count(_.participants.exists(_.isInstanceOf[RowTag.Member]))
        ),
        "rowsWithAnyParticipant" -> Json.fromInt(recs.count(_.participants.nonEmpty)),
        "rowsWithSpeaker" -> Json.fromInt(recs.count(_.speakers.nonEmpty)),
        "rowsWithSpeakerOutsideParticipants" -> Json.fromInt(
          recs.count(_.speakersNotParticipating.nonEmpty)
        ),
        "aliasUses" -> counts(aliasUses.map(_.value))
      )
    )

  /** Writes `body` to `output` through a sibling temporary file; refuses an existing output. */
  private def publish(output: Path, body: String): Result[Unit] =
    if Files.exists(output, LinkOption.NOFOLLOW_LINKS) then Left("output already exists")
    else
      val parent = output.toAbsolutePath.getParent
      val temporary = Files.createTempFile(parent, ".source-cast-", ".json")
      try
        val _ = Files.write(temporary, body.getBytes(UTF_8))
        val _ = Files.move(temporary, output, StandardCopyOption.ATOMIC_MOVE)
        Right(())
      finally
        val _ = Files.deleteIfExists(temporary)

  /** Tests and embedders receive a typed failure; only main owns process exit status. */
  def run(args: Vector[String]): Result[Json] =
    try
      args match
        case Vector("build", manifest, destination) =>
          val path = Path.of(manifest).toAbsolutePath
          val text = new String(Files.readAllBytes(path), UTF_8)
          for
            read <- inputs(text, path.getParent)
            annotation = read.find(_.role == "annotation").get
            labelsInput = read.find(_.role == "labels").get
            doc <- record(annotation, labelsInput)
            body = doc.spaces2 + "\n"
            _ <- publish(Path.of(destination), body)
          yield Json.obj(
            "record" -> Json.fromString(destination),
            "recordSha256" -> Json.fromString(Checksum.ofText(body).hex),
            "inputsSha256" -> Json.fromString(Checksum.ofText(text).hex),
            "summary" -> doc.hcursor.downField("summary").focus.getOrElse(Json.Null)
          )
        case _ => Left(Usage)
    catch case NonFatal(e) => Left(s"sourceCast I/O refused: ${e.getClass.getSimpleName}")

  def main(args: Array[String]): Unit = run(args.toVector) match
    case Right(result) => println(result.spaces2)
    case Left(error)   => System.err.println(error); sys.exit(2)
