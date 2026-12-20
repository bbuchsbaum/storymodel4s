package storymodel4s.document

import storymodel4s.core.*

/** Typed refusals of the source cast and row record (ADR 0030, "References and cast").
  *
  * Why typed: a refused row or member is a result that the pipeline writes down (rule 12), and each
  * refusal names the relation that failed, so a reader can tell a bad label from a bad cite.
  */
enum SourceCastError:
  case BlankLabel
  case InvalidCitation(reason: String)
  case UncitedMember(id: CastId)
  case ForeignAnnotation(expected: Checksum, found: Checksum)
  case ForeignFilm(id: CastId)
  case ForeignRow(row: Int, cited: Int)
  case DuplicateTag(row: Int, tag: String)
  case EmptyRowWithParticipants(row: Int)
  case DuplicateRow(row: Int)
  case DuplicateMember(id: CastId)
  case UnknownCastMember(row: Int, id: CastId)
  case CitationOutsideRows(id: CastId, row: Int)
  case MemberCitationsMismatch(id: CastId)
  case InvalidColumns(reason: String)
  case WrongColumn(row: Int, role: String, column: String)
  case ForeignColumns(row: Int)
  case LabelsInvalid(reason: String)
  case UnlabelledMember(id: CastId)
  case UnlabelledRole(row: Int, role: String)
  case UnlicensedAlias(row: Int, written: String)
  case AliasTargetMismatch(row: Int, id: CastId)

  def message: String = this match
    case BlankLabel              => "a cast or role label must not be blank"
    case InvalidCitation(r)      => s"invalid row-cell citation: $r"
    case UncitedMember(id)       => s"cast member ${id.value} has no citation"
    case ForeignAnnotation(e, f) =>
      s"a citation names annotation ${f.short()}, not ${e.short()}"
    case ForeignFilm(id)             => s"cast member ${id.value} belongs to another film"
    case ForeignRow(row, cited)      => s"a tag on row $row cites row $cited"
    case DuplicateTag(row, tag)      => s"row $row carries $tag more than once"
    case EmptyRowWithParticipants(r) => s"row $r is marked empty but has participants"
    case DuplicateRow(row)           => s"row $row appears more than once"
    case DuplicateMember(id)         => s"cast member ${id.value} appears more than once"
    case UnknownCastMember(row, id)  => s"row $row names ${id.value}, which is not in the cast"
    case CitationOutsideRows(id, r)  =>
      s"cast member ${id.value} cites row $r, which has no record"
    case MemberCitationsMismatch(id) =>
      s"cast member ${id.value}'s citations differ from the row tags that name it"
    case InvalidColumns(reason)       => s"invalid cast columns: $reason"
    case WrongColumn(row, role, col)  => s"a $role tag on row $row cites column '$col'"
    case ForeignColumns(row)          => s"row $row was recorded against other columns"
    case LabelsInvalid(reason)        => s"invalid cast labels: $reason"
    case UnlabelledMember(id)         => s"cast member ${id.value} is not in the labels"
    case UnlabelledRole(row, role)    => s"row $row uses role label '$role', not in the labels"
    case UnlicensedAlias(row, w)      => s"row $row uses alias '$w', not licensed by the labels"
    case AliasTargetMismatch(row, id) =>
      s"an alias on row $row targets another member than ${id.value}"

/** One cell of one annotation row: the annotation's byte hash, the 1-based row and the column.
  *
  * Why a type: every cast tag must point at the exact cell that supports it (ADR 0030), and a
  * citation that could name row 0 or a blank column would point at nothing.
  */
final class RowCellCitation private (
    val annotation: Checksum,
    val row: Int,
    val column: String
):
  /** A total order key: annotation, row, column. */
  private[document] def key: (String, Int, String) = (annotation.hex, row, column)

  override def equals(other: Any): Boolean = other match
    case that: RowCellCitation =>
      annotation == that.annotation && row == that.row && column == that.column
    case _ => false
  override def hashCode(): Int = (annotation.hex, row, column).##
  override def toString: String = s"RowCellCitation(${annotation.short()}, $row, $column)"

object RowCellCitation:
  /** Refuses a row below 1 and a blank column; the column is kept trimmed. */
  def of(annotation: Checksum, row: Int, column: String): Either[SourceCastError, RowCellCitation] =
    if row < 1 then Left(SourceCastError.InvalidCitation(s"row $row is below 1"))
    else if column.trim.isEmpty then Left(SourceCastError.InvalidCitation("blank column"))
    else Right(new RowCellCitation(annotation, row, column.trim))

  given Ordering[RowCellCitation] = Ordering.by(_.key)

/** A non-blank descriptive label: a designation, a role label or the written form of an alias.
  *
  * Why a type: a blank label would join every unlabelled entry, and a role label is kept apart from
  * a [[ProperName]] so that it can never be compared as a name (ADR 0027 §2).
  */
final class CastLabel private (val value: String):
  /** The comparison form: case-folded, whitespace-collapsed, as for [[ProperName]]. */
  def folded: String = TextNorm.lower(value.trim.split("\\s+").mkString(" "))

  override def equals(other: Any): Boolean = other match
    case that: CastLabel => value == that.value
    case _               => false
  override def hashCode(): Int = value.##
  override def toString: String = s"CastLabel($value)"

object CastLabel:
  def of(raw: String): Either[SourceCastError, CastLabel] =
    if raw.trim.isEmpty then Left(SourceCastError.BlankLabel) else Right(new CastLabel(raw.trim))

/** What a cast member is labelled by in its source.
  *
  * Why two kinds: a named character and an annotators' consistent designation for one unnamed
  * individual are both cast, but only the first is a proper name that identity may compare.
  */
enum CastKind:
  /** A character the source names. */
  case Character(name: ProperName)

  /** One unnamed individual the source labels consistently (for example "the man"). */
  case Designation(label: CastLabel)

  /** The label as written in the labels file. */
  def written: String = this match
    case Character(n)   => n.value
    case Designation(l) => l.value

  /** The comparison form the cast identifier is derived from. */
  def folded: String = this match
    case Character(n)   => n.folded
    case Designation(l) => l.folded

  /** A stable token for output. */
  def token: String = this match
    case Character(_)   => "character"
    case Designation(_) => "designation"

/** One source-local cast member with the cells that attest it.
  *
  * Why validated: ADR 0030 forbids asserting a cast member without a citation, and its identifier
  * is derived here from the film and folded label (rule 10), never supplied by the caller.
  */
final class CastMember private (
    val film: StoryId,
    val id: CastId,
    val kind: CastKind,
    val citations: Vector[RowCellCitation]
):
  /** The first and last cited row. */
  def firstRow: Int = citations.map(_.row).min
  def lastRow: Int = citations.map(_.row).max

  override def equals(other: Any): Boolean = other match
    case that: CastMember =>
      film == that.film && id == that.id && kind == that.kind && citations == that.citations
    case _ => false
  override def hashCode(): Int = (film.value, id.value, kind, citations).##
  override def toString: String = s"CastMember(${id.value}, ${kind.token}, ${citations.size} cites)"

object CastMember:
  /** Derives the identifier and keeps the citations as a sorted set; refuses an uncited member. */
  def of(
      film: StoryId,
      kind: CastKind,
      citations: Vector[RowCellCitation]
  ): Either[SourceCastError, CastMember] =
    val id = CastId.derive(film, kind.folded)
    if citations.isEmpty then Left(SourceCastError.UncitedMember(id))
    else Right(new CastMember(film, id, kind, citations.distinct.sorted))

/** The annotation columns that carry participants, speakers and the action (ADR 0030, DL2).
  *
  * Why a type: a tag's meaning depends on which column its cell is in. A participant tag that cites
  * the action cell, or an empty marker that cites a time cell, points at the wrong evidence, so the
  * factories check every citation's column against its declared role.
  */
final class CastColumns private (
    val participants: String,
    val speaking: String,
    val action: String
):
  override def equals(other: Any): Boolean = other match
    case that: CastColumns =>
      participants == that.participants && speaking == that.speaking && action == that.action
    case _ => false
  override def hashCode(): Int = (participants, speaking, action).##
  override def toString: String = s"CastColumns($participants, $speaking, $action)"

object CastColumns:
  /** Refuses a blank column name and two roles sharing one column; names are kept trimmed. */
  def of(
      participants: String,
      speaking: String,
      action: String
  ): Either[SourceCastError, CastColumns] =
    val names = Vector(participants, speaking, action).map(_.trim)
    if names.exists(_.isEmpty) then Left(SourceCastError.InvalidColumns("a column name is blank"))
    else if names.distinct.size != 3 then
      Left(SourceCastError.InvalidColumns("two roles share one column"))
    else Right(new CastColumns(names(0), names(1), names(2)))

/** A reviewed alias: a written form and the cast label it stands for.
  *
  * Why a type: an alias repairs a spelling, so it must carry what licenses the repair. Only
  * [[CastLabels]] makes one, from its reviewed alias entries, and [[SourceCast]] admits an alias
  * only if it belongs to the cast's own labels and names the tagged member.
  */
final class AliasLicense private[document] (val written: CastLabel, val target: CastKind):
  override def equals(other: Any): Boolean = other match
    case that: AliasLicense => written == that.written && target == that.target
    case _                  => false
  override def hashCode(): Int = (written, target).##
  override def toString: String = s"AliasLicense(${written.value} -> ${target.written})"

/** The reviewed labels of one film: every entry the annotation may use, each in exactly one class.
  *
  * Why validated: the labels decide what is cast, what is a role label and what repairs a spelling.
  * A label in two classes, two cast labels folding together, or an alias with no cast target would
  * let one entry mean two things.
  */
final class CastLabels private (
    val film: StoryId,
    val characters: Vector[ProperName],
    val designations: Vector[CastLabel],
    val roles: Vector[CastLabel],
    val emptyMarkers: Vector[CastLabel],
    val aliases: Vector[AliasLicense]
):
  /** Every cast label, characters first, each in its kind. */
  def castKinds: Vector[CastKind] =
    characters.map(CastKind.Character(_)) ++ designations.map(CastKind.Designation(_))

  /** The cast kind an entry names exactly, if any. */
  def kindOf(entry: String): Option[CastKind] = castKinds.find(_.written == entry)
  def role(entry: String): Option[CastLabel] = roles.find(_.value == entry)
  def isEmptyMarker(entry: String): Boolean = emptyMarkers.exists(_.value == entry)
  def alias(entry: String): Option[AliasLicense] = aliases.find(_.written.value == entry)

  override def equals(other: Any): Boolean = other match
    case that: CastLabels =>
      film == that.film && characters.map(_.value) == that.characters.map(_.value) &&
      designations == that.designations && roles == that.roles &&
      emptyMarkers == that.emptyMarkers && aliases == that.aliases
    case _ => false
  override def hashCode(): Int =
    (film.value, characters.map(_.value), designations, roles, emptyMarkers, aliases).##
  override def toString: String =
    s"CastLabels(${film.value}, ${characters.size + designations.size} cast labels)"

object CastLabels:
  /** Refuses: a blank or padded entry, an entry repeated or in two classes, two cast labels folding
    * to one form, and an alias whose target is not a character or designation. Each list is kept
    * sorted, so the same entries in another order give equal labels.
    */
  def of(
      film: StoryId,
      characters: Vector[String],
      designations: Vector[String],
      roles: Vector[String],
      emptyMarkers: Vector[String],
      aliases: Vector[(String, String)]
  ): Either[SourceCastError, CastLabels] =
    def invalid(reason: String) = Left(SourceCastError.LabelsInvalid(reason))
    val all = characters ++ designations ++ roles ++ emptyMarkers ++ aliases.map(_._1)
    def labels(xs: Vector[String]) = xs.sorted.flatMap(CastLabel.of(_).toOption)
    all.find(e => e.trim.isEmpty || e != e.trim) match
      case Some(e) => invalid(s"label '$e' is blank or padded")
      case None    =>
        all.groupBy(identity).collectFirst { case (e, es) if es.size > 1 => e } match
          case Some(e) => invalid(s"label '$e' appears more than once or in two classes")
          case None    =>
            val names = characters.sorted.flatMap(ProperName.of(_).toOption)
            val kinds =
              names.map(CastKind.Character(_)) ++ labels(designations).map(CastKind.Designation(_))
            kinds.groupBy(_.folded).collectFirst { case (f, ks) if ks.size > 1 => f } match
              case Some(f) => invalid(s"two cast labels fold to '$f'")
              case None    =>
                val licensed = aliases.sortBy(_._1).map { (written, target) =>
                  kinds
                    .find(_.written == target)
                    .toRight(s"alias '$written' targets '$target', which is not cast")
                    .map(k => new AliasLicense(CastLabel.of(written).toOption.get, k))
                }
                licensed.collectFirst { case Left(reason) => reason } match
                  case Some(reason) => invalid(reason)
                  case None         =>
                    Right(
                      new CastLabels(
                        film,
                        names,
                        labels(designations),
                        labels(roles),
                        labels(emptyMarkers),
                        licensed.collect { case Right(a) => a }
                      )
                    )

/** One participant or speaker tag on one row, with the cell that supports it.
  *
  * Why two cases: a role label ("policeman") never joins by name (ADR 0027 §2), so it stays an
  * unnamed tag and is never turned into a cast member. An alias carries its reviewed license, so no
  * spelling repair is silent and none is invented.
  */
enum RowTag:
  /** A cast member; `alias` is the license used when the cell spelled the label differently. */
  case Member(id: CastId, citation: RowCellCitation, alias: Option[AliasLicense])

  /** An unnamed participant known only by its role label. */
  case Unnamed(role: CastLabel, citation: RowCellCitation)

  def cites: RowCellCitation = this match
    case Member(_, c, _) => c
    case Unnamed(_, c)   => c

  /** What the tag refers to, without its citation: equal for the same member or role. */
  def referent: String = this match
    case Member(id, _, _) => s"cast ${id.value}"
    case Unnamed(r, _)    => s"role ${r.folded}"

/** The tags of one annotation row: participants, speakers, the action cell and an empty marker.
  *
  * Why validated: every tag must cite this row of this annotation, in the column of its role, and
  * the identifier is derived from the annotation hash and row number. An empty marker ("nobody") is
  * an explicit flag, never a participant, so a row with no one on screen is not mistaken for an
  * untagged row.
  */
final class RowRecord private (
    val id: SourceRowId,
    val annotation: Checksum,
    val columns: CastColumns,
    val row: Int,
    val participants: Vector[RowTag],
    val speakers: Vector[RowTag],
    val action: RowCellCitation,
    val emptyMarker: Option[RowCellCitation]
):
  /** Whether the row's only participant entry was an empty marker. */
  def isEmpty: Boolean = emptyMarker.isDefined

  /** Speakers who are not among the row's participants. Allowed; counted by the reports. */
  def speakersNotParticipating: Vector[RowTag] =
    val present = participants.map(_.referent).toSet
    speakers.filterNot(s => present(s.referent))

  override def equals(other: Any): Boolean = other match
    case that: RowRecord =>
      id == that.id && annotation == that.annotation && columns == that.columns &&
      row == that.row && participants == that.participants && speakers == that.speakers &&
      action == that.action && emptyMarker == that.emptyMarker
    case _ => false
  override def hashCode(): Int =
    (id.value, columns, row, participants, speakers, action, emptyMarker).##
  override def toString: String =
    s"RowRecord($row, ${participants.size} participants, ${speakers.size} speakers)"

object RowRecord:
  /** Refuses: a citation to another annotation or another row, a citation outside its role's column
    * (participants and the empty marker in the participant column, speakers in the speaking column,
    * the action in the action column), the same referent twice in one list, and an empty marker
    * beside participants.
    */
  def of(
      annotation: Checksum,
      columns: CastColumns,
      row: Int,
      participants: Vector[RowTag],
      speakers: Vector[RowTag],
      action: RowCellCitation,
      emptyMarker: Option[RowCellCitation]
  ): Either[SourceCastError, RowRecord] =
    val roles: Vector[(String, String, RowCellCitation)] =
      participants.map(t => ("participant", columns.participants, t.cites)) ++
        speakers.map(t => ("speaker", columns.speaking, t.cites)) ++
        emptyMarker.toVector.map(c => ("empty marker", columns.participants, c)) :+
        ("action", columns.action, action)
    val cites = roles.map(_._3)
    def duplicate(tags: Vector[RowTag]): Option[String] =
      tags.groupBy(_.referent).collectFirst { case (r, ts) if ts.size > 1 => r }
    if row < 1 then Left(SourceCastError.InvalidCitation(s"row $row is below 1"))
    else
      cites.find(_.annotation != annotation) match
        case Some(c) => Left(SourceCastError.ForeignAnnotation(annotation, c.annotation))
        case None    =>
          cites.find(_.row != row) match
            case Some(c) => Left(SourceCastError.ForeignRow(row, c.row))
            case None    =>
              roles.find((_, column, c) => c.column != column) match
                case Some((role, _, c)) => Left(SourceCastError.WrongColumn(row, role, c.column))
                case None               =>
                  duplicate(participants).orElse(duplicate(speakers)) match
                    case Some(r) => Left(SourceCastError.DuplicateTag(row, r))
                    case None    =>
                      if emptyMarker.isDefined && participants.nonEmpty then
                        Left(SourceCastError.EmptyRowWithParticipants(row))
                      else
                        Right(
                          new RowRecord(
                            SourceRowId.derive(annotation, row),
                            annotation,
                            columns,
                            row,
                            participants,
                            speakers,
                            action,
                            emptyMarker
                          )
                        )

/** The recall-blind cast and row record of one film's annotation (ADR 0030, DL2).
  *
  * Why validated as a whole: a member is only meaningful against the labels that license it and the
  * rows that cite it. The factory proves that every member and role label is in the reviewed
  * labels, that every alias is one of their licenses and names its tagged member, that every tag
  * names a member of this cast, that every member's citations are exactly the cells that tag it,
  * and that everything cites this one annotation in these columns.
  */
final class SourceCast private (
    val labels: CastLabels,
    val annotation: Checksum,
    val columns: CastColumns,
    val members: Vector[CastMember],
    val rows: Vector[RowRecord]
):
  def film: StoryId = labels.film
  def member(id: CastId): Option[CastMember] = members.find(_.id == id)
  def row(n: Int): Option[RowRecord] = rows.find(_.row == n)

  override def equals(other: Any): Boolean = other match
    case that: SourceCast =>
      labels == that.labels && annotation == that.annotation && columns == that.columns &&
      members == that.members && rows == that.rows
    case _ => false
  override def hashCode(): Int = (labels, annotation.hex, columns, members, rows).##
  override def toString: String =
    s"SourceCast(${film.value}, ${members.size} members, ${rows.size} rows)"

object SourceCast:
  private def firstLeft(checks: Iterator[Option[SourceCastError]]): Option[SourceCastError] =
    checks.collectFirst { case Some(e) => e }

  /** Members are kept sorted by identifier and rows by number. Refuses: a member of another film or
    * not in the labels, a row in other columns, any citation to another annotation, a duplicate
    * member or row, a role label not in the labels, an alias that is not one of the labels'
    * licenses or that names another member, a tag naming a member not in the cast, a member
    * citation to a row with no record, and a member whose citations are not exactly the cells of
    * the tags that name it.
    */
  def of(
      labels: CastLabels,
      annotation: Checksum,
      columns: CastColumns,
      members: Vector[CastMember],
      rows: Vector[RowRecord]
  ): Either[SourceCastError, SourceCast] =
    val film = labels.film
    val ids = members.map(_.id).toSet
    val rowNumbers = rows.map(_.row).toSet
    val tags = rows.flatMap(r => (r.participants ++ r.speakers).map(r.row -> _))
    val taggedCells: Map[CastId, Set[RowCellCitation]] =
      tags
        .collect { case (_, RowTag.Member(id, c, _)) => id -> c }
        .groupMap(_._1)(_._2)
        .view
        .mapValues(_.toSet)
        .toMap
    val refusal = firstLeft(
      Iterator(
        members.find(_.film != film).map(m => SourceCastError.ForeignFilm(m.id)),
        members
          .find(m => !labels.castKinds.contains(m.kind))
          .map(m => SourceCastError.UnlabelledMember(m.id)),
        rows.find(_.columns != columns).map(r => SourceCastError.ForeignColumns(r.row)),
        members
          .flatMap(_.citations)
          .find(_.annotation != annotation)
          .map(c => SourceCastError.ForeignAnnotation(annotation, c.annotation)),
        rows
          .find(_.annotation != annotation)
          .map(r => SourceCastError.ForeignAnnotation(annotation, r.annotation)),
        members
          .groupBy(_.id)
          .collectFirst { case (id, ms) if ms.size > 1 => SourceCastError.DuplicateMember(id) },
        rows
          .groupBy(_.row)
          .collectFirst { case (n, rs) if rs.size > 1 => SourceCastError.DuplicateRow(n) },
        tags.collectFirst {
          case (row, RowTag.Unnamed(role, _)) if !labels.roles.contains(role) =>
            SourceCastError.UnlabelledRole(row, role.value)
        },
        tags.collectFirst {
          case (row, RowTag.Member(_, _, Some(a))) if !labels.aliases.contains(a) =>
            SourceCastError.UnlicensedAlias(row, a.written.value)
        },
        tags.collectFirst {
          case (row, RowTag.Member(id, _, Some(a))) if CastId.derive(film, a.target.folded) != id =>
            SourceCastError.AliasTargetMismatch(row, id)
        },
        tags.collectFirst {
          case (row, RowTag.Member(id, _, _)) if !ids(id) =>
            SourceCastError.UnknownCastMember(row, id)
        },
        members.iterator
          .flatMap(m =>
            m.citations
              .find(c => !rowNumbers(c.row))
              .map(c => SourceCastError.CitationOutsideRows(m.id, c.row))
          )
          .nextOption(),
        members
          .find(m => m.citations.toSet != taggedCells.getOrElse(m.id, Set.empty))
          .map(m => SourceCastError.MemberCitationsMismatch(m.id))
      )
    )
    refusal.toLeft(
      new SourceCast(labels, annotation, columns, members.sortBy(_.id.value), rows.sortBy(_.row))
    )
