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

  /** Reads a labels v1 file into checked [[CastLabels]]; their factory owns every label rule. */
  def labels(text: String): Result[CastLabels] =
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
      targets <- traverse(aliasKeys)(k => str(c.downField("aliases").downField(k), "target"))
      checked <- CastLabels
        .of(film, characters, designations, roles, empty, aliasKeys.zip(targets))
        .left
        .map(_.message)
    yield checked

  /** One input of the manifest after its bytes matched the declared hash. */
  final case class Input(role: String, sha256: Checksum, bytes: Array[Byte])

  /** The checked manifest: the inputs and the first row of each declared annotation part. */
  final case class Manifest(inputs: Vector[Input], partStarts: Vector[Int]):
    def input(role: String): Result[Input] =
      inputs.find(_.role == role).toRight(s"input role $role is missing")

  /** Parts are declared as `[{"part": 1, "firstRow": 1}, ...]`: numbered from 1 in order, the first
    * starting at row 1 and each later one at a higher row.
    */
  private def parts(c: ACursor): Result[Vector[Int]] =
    for
      entries <- c.downField("parts").as[Vector[Json]].left.map(_ => "missing or invalid parts")
      declared <- traverse(entries) { j =>
        val p = j.hcursor
        for
          n <- p.get[Int]("part").left.map(_ => "a part needs an integer part")
          first <- p.get[Int]("firstRow").left.map(_ => "a part needs an integer firstRow")
        yield n -> first
      }
      _ <- Either.cond(
        declared.nonEmpty && declared.map(_._1) == (1 to declared.size).toVector,
        (),
        "parts must be numbered 1, 2, ... in order"
      )
      starts = declared.map(_._2)
      _ <- validateStarts(starts)
    yield starts

  private def validateStarts(starts: Vector[Int]): Result[Unit] =
    Either.cond(
      starts.headOption.contains(1) && starts.zip(starts.drop(1)).forall((a, b) => a < b),
      (),
      "part 1 must start at row 1 and each later part at a higher row"
    )

  /** Reads the manifest's inputs relative to `base`, checks each byte hash and the declared parts.
    */
  def inputs(text: String, base: Path): Result[Manifest] =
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
      starts <- parts(c)
    yield Manifest(read, starts)

  /** One data row of the annotation: cells by column name and the row's own field count. */
  final case class Cells(row: Int, values: Map[String, String], fields: Int):
    def apply(column: String): String = values.getOrElse(column, "")

  /** Splits the table by trimmed header name. Refuses a missing column or broken row numbering;
    * returns the header's field count so that a row of another width can be refused.
    */
  def table(bytes: Array[Byte]): Result[(Int, Vector[Cells])] =
    val lines = new String(bytes, UTF_8).split('\n').toVector.map(_.stripSuffix("\r"))
    val header = lines.headOption.toVector.flatMap(_.split("\t", -1).toVector.map(_.trim))
    val required =
      Vector(RowColumn, StartColumn, EndColumn, ActionColumn, ParticipantColumn, SpeakingColumn)
    for
      _ <- required
        .find(col => header.count(_ == col) != 1)
        .map(col => s"the annotation needs exactly one column '$col'")
        .toLeft(())
      rows <- traverse(lines.drop(1).filter(_.trim.nonEmpty).zipWithIndex) { (line, i) =>
        val cells = line.split("\t", -1).toVector
        val values = header.zip(cells).toMap
        Either.cond(
          values.get(RowColumn).map(_.trim).contains((i + 1).toString),
          Cells(i + 1, values, cells.size),
          s"row numbering breaks at data line ${i + 1}"
        )
      }
      _ <- Either.cond(rows.nonEmpty, (), "the annotation has no data rows")
    yield (header.size, rows)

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

  /** A stable reason token from an error's case name: `WrongColumn` becomes `wrong-column`. */
  private def token(e: SourceCastError): String =
    e.productPrefix.flatMap(ch => if ch.isUpper then s"-${ch.toLower}" else ch.toString).drop(1)

  /** A row admitted with its timing; the times are the annotation's own, on its part's clock. */
  final case class Timed(record: RowRecord, part: Int, start: BigDecimal, end: BigDecimal)

  private def classify(
      labels: CastLabels,
      columns: CastColumns,
      sum: Checksum,
      row: Cells
  ): Either[Vector[Refusal], RowRecord] =
    def fromCast(e: SourceCastError, column: String, entry: String): Refusal =
      Refusal(row.row, token(e), column, entry)
    def cite(column: String, entry: String): Either[Refusal, RowCellCitation] =
      RowCellCitation.of(sum, row.row, column).left.map(fromCast(_, column, entry))
    def member(kind: CastKind, column: String, entry: String, alias: Option[AliasLicense]) =
      cite(column, entry).map(c =>
        Some(RowTag.Member(CastId.derive(labels.film, kind.folded), c, alias))
      )
    def refuse(column: String, entry: String, reason: String) =
      Left(Refusal(row.row, reason, column, entry))
    def tag(column: String, entry: String): Either[Refusal, Option[RowTag]] =
      labels.kindOf(entry) match
        case Some(kind) => member(kind, column, entry, None)
        case None       =>
          labels.role(entry) match
            case Some(role) => cite(column, entry).map(c => Some(RowTag.Unnamed(role, c)))
            case None       =>
              if labels.isEmptyMarker(entry) then
                if column == ParticipantColumn then Right(None)
                else refuse(column, entry, "empty-marker-outside-participants")
              else
                labels.alias(entry) match
                  case Some(license) if column == SpeakingColumn =>
                    member(license.target, column, entry, Some(license))
                  case Some(_) => refuse(column, entry, "alias-outside-speaking-column")
                  case None    => refuse(column, entry, "unclassified-entry")
    val participantEntries = entries(row(ParticipantColumn))
    val tagged = participantEntries.map(tag(ParticipantColumn, _))
    val spoken = entries(row(SpeakingColumn)).map(tag(SpeakingColumn, _))
    val action = cite(ActionColumn, "")
    val marker =
      if participantEntries.exists(labels.isEmptyMarker) then
        cite(ParticipantColumn, "").map(Some(_))
      else Right(None)
    val refusals = (tagged ++ spoken).collect { case Left(r) => r } ++
      Vector(action, marker).collect { case Left(r) => r } ++
      Option
        .when(row(ActionColumn).trim.isEmpty)(
          Refusal(row.row, "blank-action-cell", ActionColumn, "")
        )
        .toVector
    (action, marker) match
      case (Right(a), Right(m)) if refusals.isEmpty =>
        RowRecord
          .of(
            sum,
            columns,
            row.row,
            tagged.collect { case Right(Some(t)) => t },
            spoken.collect { case Right(Some(t)) => t },
            a,
            m
          )
          .left
          .map { e =>
            val reason = e match
              case SourceCastError.EmptyRowWithParticipants(_) => "empty-marker-with-participants"
              case SourceCastError.DuplicateTag(_, _)          => "duplicate-entry"
              case other                                       => s"record-refused-${token(other)}"
            Vector(Refusal(row.row, reason, "", e.message))
          }
      case _ => Left(refusals)

  private def seconds(raw: String): Option[BigDecimal] =
    if raw.trim.matches("\\d+(\\.\\d+)?") then Some(BigDecimal(raw.trim)) else None

  /** Require a one-to-one match between declared boundaries and observed clock falls. Refusing just
    * the first row after a missed boundary would put later rows on the wrong part's clock. Compare
    * consecutive parseable starts so an invalid intervening row cannot hide a fall.
    */
  private def clock(rows: Vector[Cells], starts: Vector[Int]): Result[Unit] =
    val timed = rows.flatMap(r => seconds(r(StartColumn)).map(r.row -> _))
    val resets = timed.zip(timed.drop(1)).collect { case ((_, a), (row, b)) if b < a => row }
    val declared = starts.drop(1)
    val observed = resets.toSet
    val expected = declared.toSet
    declared.find(s => !observed(s)) match
      case Some(s) =>
        Left(
          s"a part is declared to start at row $s, but the annotation clock does not reset there"
        )
      case None =>
        resets.find(r => !expected(r)).map(r => s"undeclared clock reset at row $r").toLeft(())

  /** Builds the record document from the pinned inputs; pure, so the courts run without I/O. */
  def record(annotation: Input, labelsInput: Input, partStarts: Vector[Int]): Result[Json] =
    build(annotation, labelsInput, partStarts).map(_._1)

  /** The exact checked DL2 construction, also consumed by the offline detail binder. */
  private[pipeline] def build(
      annotation: Input,
      labelsInput: Input,
      partStarts: Vector[Int]
  ): Result[(Json, SourceCast, Vector[Timed], Vector[Cells])] =
    for
      _ <- validateStarts(partStarts)
      labels <- labels(new String(labelsInput.bytes, UTF_8))
      columns <- CastColumns
        .of(ParticipantColumn, SpeakingColumn, ActionColumn)
        .left
        .map(_.message)
      parsed <- table(annotation.bytes)
      (width, rows) = parsed
      _ <- Either.cond(
        partStarts.forall(_ <= rows.size),
        (),
        s"a declared part starts after the last row (${rows.size})"
      )
      _ <- clock(rows, partStarts)
      sum = annotation.sha256
      outcomes = rows.map { r =>
        val part = partStarts.count(_ <= r.row)
        if r.fields != width then
          Left(Vector(Refusal(r.row, "field-count-mismatch", "", s"${r.fields} of $width fields")))
        else
          (seconds(r(StartColumn)), seconds(r(EndColumn))) match
            case (Some(s), Some(e)) if s <= e =>
              classify(labels, columns, sum, r).map(Timed(_, part, s, e))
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
      kinds = labels.castKinds
      members <- traverse(kinds.filter(k => cited.contains(CastId.derive(labels.film, k.folded)))) {
        k =>
          CastMember
            .of(labels.film, k, cited(CastId.derive(labels.film, k.folded)))
            .left
            .map(_.message)
      }
      cast <- SourceCast.of(labels, sum, columns, members, timed.map(_.record)).left.map(_.message)
    yield (
      document(annotation, labelsInput, cast, timed, refusals, rows.size, partStarts),
      cast,
      timed,
      rows
    )

  private def tagJson(t: RowTag): Json = t match
    case RowTag.Member(id, _, alias) =>
      Json.obj(
        Vector("cast" -> Json.fromString(id.value)) ++
          alias.map(a => "alias" -> Json.fromString(a.written.value))*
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
      annotation: Input,
      labelsInput: Input,
      cast: SourceCast,
      timed: Vector[Timed],
      refusals: Vector[Refusal],
      totalRows: Int,
      partStarts: Vector[Int]
  ): Json =
    val labels = cast.labels
    val byRow = timed.map(t => t.record.row -> t).toMap
    val recs = cast.rows
    val aliasUses = recs.flatMap(_.speakers).collect { case RowTag.Member(_, _, Some(a)) => a }
    val present = cast.members.map(_.id).toSet
    val partSpans = partStarts.zipWithIndex.map { (first, i) =>
      Json.obj(
        "part" -> Json.fromInt(i + 1),
        "firstRow" -> Json.fromInt(first),
        "lastRow" -> Json.fromInt(partStarts.lift(i + 1).map(_ - 1).getOrElse(totalRows))
      )
    }
    def unnamedOnly(tags: Vector[RowTag]): Boolean =
      tags.nonEmpty && tags.forall(_.isInstanceOf[RowTag.Unnamed])
    Json.obj(
      "schemaVersion" -> Json.fromString(RecordSchema),
      "film" -> Json.fromString(labels.film.value),
      "annotationSha256" -> Json.fromString(annotation.sha256.hex),
      "labelsSha256" -> Json.fromString(labelsInput.sha256.hex),
      "columns" -> Json.obj(
        "participants" -> Json.fromString(cast.columns.participants),
        "speaking" -> Json.fromString(cast.columns.speaking),
        "action" -> Json.fromString(cast.columns.action)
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
        "castCitations" -> Json.fromInt(cast.members.map(_.citations.size).sum),
        "labelsWithoutRows" -> Json.fromValues(
          labels.castKinds
            .filterNot(k => present(CastId.derive(labels.film, k.folded)))
            .map(k => Json.fromString(k.written))
        ),
        "roleLabelsUsed" -> Json.fromInt(
          recs
            .flatMap(r => r.participants ++ r.speakers)
            .collect { case RowTag.Unnamed(role, _) => role.value }
            .distinct
            .size
        ),
        "emptyRows" -> Json.fromInt(recs.count(_.isEmpty)),
        "rowsWithCastParticipant" -> Json.fromInt(
          recs.count(_.participants.exists(_.isInstanceOf[RowTag.Member]))
        ),
        "rowsWithUnnamedParticipant" -> Json.fromInt(
          recs.count(_.participants.exists(_.isInstanceOf[RowTag.Unnamed]))
        ),
        "rowsWithAnyParticipant" -> Json.fromInt(recs.count(_.participants.nonEmpty)),
        "rowsWithSpeaker" -> Json.fromInt(recs.count(_.speakers.nonEmpty)),
        "rowsWithOnlyUnnamedSpeakers" -> Json.fromInt(recs.count(r => unnamedOnly(r.speakers))),
        "rowsWithSpeakerOutsideParticipants" -> Json.fromInt(
          recs.count(_.speakersNotParticipating.nonEmpty)
        ),
        "aliasUses" -> counts(aliasUses.map(_.written.value))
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
            annotation <- read.input("annotation")
            labelsInput <- read.input("labels")
            doc <- record(annotation, labelsInput, read.partStarts)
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
