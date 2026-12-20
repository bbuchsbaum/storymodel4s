package storymodel4s.document

import storymodel4s.core.*

/** Typed refusals of the source cast and row record (ADR 0030, "References and cast").
  *
  * Why typed: a refused row or member is a result that the pipeline writes down (rule 12), and
  * each refusal names the relation that failed, so a reader can tell a bad label from a bad cite.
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

  def message: String = this match
    case BlankLabel                  => "a cast or role label must not be blank"
    case InvalidCitation(r)          => s"invalid row-cell citation: $r"
    case UncitedMember(id)           => s"cast member ${id.value} has no citation"
    case ForeignAnnotation(e, f)     =>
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
  * Why a type: a blank label would join every unlabelled entry, and a role label is kept apart
  * from a [[ProperName]] so that it can never be compared as a name (ADR 0027 §2).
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

/** One participant or speaker tag on one row, with the cell that supports it.
  *
  * Why two cases: a role label ("policeman") never joins by name (ADR 0027 §2), so it stays an
  * unnamed tag and is never turned into a cast member. An alias records the written form it
  * resolved from, so no spelling repair is silent.
  */
enum RowTag:
  /** A cast member; `aliasUsed` is the written form when an alias resolved it. */
  case Member(id: CastId, citation: RowCellCitation, aliasUsed: Option[CastLabel])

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
  * Why validated: every tag must cite this row of this annotation, and the identifier is derived
  * from the annotation hash and row number. An empty marker ("nobody") is an explicit flag, never
  * a participant, so a row with no one on screen is not mistaken for an untagged row.
  */
final class RowRecord private (
    val id: SourceRowId,
    val annotation: Checksum,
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
      id == that.id && annotation == that.annotation && row == that.row &&
      participants == that.participants && speakers == that.speakers &&
      action == that.action && emptyMarker == that.emptyMarker
    case _ => false
  override def hashCode(): Int =
    (id.value, row, participants, speakers, action, emptyMarker).##
  override def toString: String =
    s"RowRecord($row, ${participants.size} participants, ${speakers.size} speakers)"

object RowRecord:
  /** Refuses: a citation to another annotation or another row, the same referent twice in one
    * list, and an empty marker beside participants.
    */
  def of(
      annotation: Checksum,
      row: Int,
      participants: Vector[RowTag],
      speakers: Vector[RowTag],
      action: RowCellCitation,
      emptyMarker: Option[RowCellCitation]
  ): Either[SourceCastError, RowRecord] =
    val cites = (participants ++ speakers).map(_.cites) ++ (action +: emptyMarker.toVector)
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
                        row,
                        participants,
                        speakers,
                        action,
                        emptyMarker
                      )
                    )

/** The recall-blind cast and row record of one film's annotation (ADR 0030, DL2).
  *
  * Why validated as a whole: a member is only meaningful against the rows that cite it. The
  * factory proves that every tag names a member of this cast, that every member's citations are
  * exactly the cells that tag it, and that everything cites this one annotation.
  */
final class SourceCast private (
    val film: StoryId,
    val annotation: Checksum,
    val members: Vector[CastMember],
    val rows: Vector[RowRecord]
):
  def member(id: CastId): Option[CastMember] = members.find(_.id == id)
  def row(n: Int): Option[RowRecord] = rows.find(_.row == n)

  override def equals(other: Any): Boolean = other match
    case that: SourceCast =>
      film == that.film && annotation == that.annotation && members == that.members &&
      rows == that.rows
    case _ => false
  override def hashCode(): Int = (film.value, annotation.hex, members, rows).##
  override def toString: String =
    s"SourceCast(${film.value}, ${members.size} members, ${rows.size} rows)"

object SourceCast:
  private def firstLeft(checks: Iterator[Option[SourceCastError]]): Option[SourceCastError] =
    checks.collectFirst { case Some(e) => e }

  /** Members are kept sorted by identifier and rows by number. Refuses: a member of another film,
    * any citation to another annotation, a duplicate member or row, a tag naming a member not in
    * the cast, a member citation to a row with no record, and a member whose citations are not
    * exactly the cells of the tags that name it.
    */
  def of(
      film: StoryId,
      annotation: Checksum,
      members: Vector[CastMember],
      rows: Vector[RowRecord]
  ): Either[SourceCastError, SourceCast] =
    val ids = members.map(_.id).toSet
    val rowNumbers = rows.map(_.row).toSet
    val taggedCells: Map[CastId, Set[RowCellCitation]] =
      rows
        .flatMap(r => r.participants ++ r.speakers)
        .collect { case RowTag.Member(id, c, _) => id -> c }
        .groupMap(_._1)(_._2)
        .view
        .mapValues(_.toSet)
        .toMap
    val refusal = firstLeft(
      Iterator(
        members.find(_.film != film).map(m => SourceCastError.ForeignFilm(m.id)),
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
        rows.iterator
          .flatMap(r =>
            (r.participants ++ r.speakers).collect {
              case RowTag.Member(id, _, _) if !ids(id) =>
                SourceCastError.UnknownCastMember(r.row, id)
            }
          )
          .nextOption(),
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
      new SourceCast(film, annotation, members.sortBy(_.id.value), rows.sortBy(_.row))
    )
