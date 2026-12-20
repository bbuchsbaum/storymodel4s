package storymodel4s.document

import munit.FunSuite
import storymodel4s.core.*

/** The source cast factories (ADR 0030, DL2) on invented names. Each refusal fixture differs from
  * an admitted control in exactly the relation the refusal names.
  */
class SourceCastSuite extends FunSuite:
  private val film = StoryId.unsafe("film-test")
  private val sum = Checksum.ofText("invented annotation")
  private val other = Checksum.ofText("another annotation")
  private val All = "Names"
  private val Speaking = "Speakers"
  private val Action = "Action"

  private def cite(row: Int, column: String, on: Checksum = sum): RowCellCitation =
    RowCellCitation.of(on, row, column).fold(e => fail(e.message), identity)
  private def name(s: String): ProperName = ProperName.of(s).fold(e => fail(e.message), identity)
  private def label(s: String): CastLabel = CastLabel.of(s).fold(e => fail(e.message), identity)
  private def character(s: String): CastKind = CastKind.Character(name(s))
  private def idOf(s: String): CastId = CastId.derive(film, name(s).folded)
  private def member(s: String, rows: Int*): CastMember =
    CastMember
      .of(film, character(s), rows.toVector.map(cite(_, All)))
      .fold(e => fail(e.message), identity)
  private def tag(s: String, row: Int): RowTag = RowTag.Member(idOf(s), cite(row, All), None)
  private def record(row: Int, participants: RowTag*): RowRecord =
    RowRecord
      .of(sum, row, participants.toVector, Vector.empty, cite(row, Action), None)
      .fold(e => fail(e.message), identity)

  test("citations refuse a row below 1 and a blank column, and keep the column trimmed") {
    assert(RowCellCitation.of(sum, 0, All).isLeft)
    assert(RowCellCitation.of(sum, 1, "  ").isLeft)
    assertEquals(RowCellCitation.of(sum, 1, " Names ").map(_.column), Right("Names"))
  }

  test("a cast member's id is derived from film and folded label, not supplied") {
    val a = member("Zelda Quill", 1)
    val b = CastMember.of(film, character("zelda  QUILL"), Vector(cite(2, All)))
    assertEquals(b.map(_.id), Right(a.id))
    assertEquals(a.id, CastId.derive(film, "zelda quill"))
    val elsewhere =
      CastMember.of(StoryId.unsafe("film-other"), character("Zelda Quill"), Vector(cite(1, All)))
    assertNotEquals(elsewhere.map(_.id), Right(a.id))
  }

  test("a cast member with no citation is refused") {
    assertEquals(
      CastMember.of(film, character("Orrin Vale"), Vector.empty),
      Left(SourceCastError.UncitedMember(idOf("Orrin Vale")))
    )
  }

  test("a row record derives its id from annotation hash and row number") {
    val r = record(3, tag("Zelda Quill", 3))
    assertEquals(r.id, SourceRowId.derive(sum, 3))
    assertNotEquals(r.id, SourceRowId.derive(other, 3))
  }

  test("a row tag citing another row or another annotation is refused") {
    assertEquals(
      RowRecord.of(sum, 3, Vector(tag("Zelda Quill", 4)), Vector.empty, cite(3, Action), None),
      Left(SourceCastError.ForeignRow(3, 4))
    )
    val foreign = RowTag.Member(idOf("Zelda Quill"), cite(3, All, other), None)
    assertEquals(
      RowRecord.of(sum, 3, Vector(foreign), Vector.empty, cite(3, Action), None),
      Left(SourceCastError.ForeignAnnotation(sum, other))
    )
  }

  test("the same referent twice in one list is refused; once as participant and speaker is fine") {
    val twice =
      Vector(tag("Zelda Quill", 3), RowTag.Member(idOf("Zelda Quill"), cite(3, "Other"), None))
    assert(RowRecord.of(sum, 3, twice, Vector.empty, cite(3, Action), None).isLeft)
    val speaker = RowTag.Member(idOf("Zelda Quill"), cite(3, Speaking), None)
    val ok =
      RowRecord.of(sum, 3, Vector(tag("Zelda Quill", 3)), Vector(speaker), cite(3, Action), None)
    assertEquals(ok.map(_.speakersNotParticipating), Right(Vector.empty))
  }

  test("an empty row is flagged, and an empty marker beside participants is refused") {
    val empty =
      RowRecord.of(sum, 5, Vector.empty, Vector.empty, cite(5, Action), Some(cite(5, All)))
    assertEquals(empty.map(_.isEmpty), Right(true))
    assertEquals(
      RowRecord.of(
        sum,
        5,
        Vector(tag("Zelda Quill", 5)),
        Vector.empty,
        cite(5, Action),
        Some(cite(5, All))
      ),
      Left(SourceCastError.EmptyRowWithParticipants(5))
    )
    // Control: no participants and no marker is an untagged row, not an empty one.
    assertEquals(
      RowRecord.of(sum, 5, Vector.empty, Vector.empty, cite(5, Action), None).map(_.isEmpty),
      Right(false)
    )
  }

  test(
    "an alias use is recorded on the tag, and a speaker outside the row's participants is counted"
  ) {
    val alias = RowTag.Member(idOf("Zelda Quill"), cite(2, Speaking), Some(label("Zelda Quil")))
    val r = RowRecord
      .of(sum, 2, Vector(tag("Orrin Vale", 2)), Vector(alias), cite(2, Action), None)
      .fold(e => fail(e.message), identity)
    assertEquals(
      r.speakers.collect { case RowTag.Member(_, _, a) => a },
      Vector(Some(label("Zelda Quil")))
    )
    assertEquals(r.speakersNotParticipating, Vector(alias))
  }

  test("an admitted cast sorts members and rows and finds them") {
    val cast = SourceCast.of(
      film,
      sum,
      Vector(member("Orrin Vale", 2), member("Zelda Quill", 1, 2)),
      Vector(
        record(2, tag("Zelda Quill", 2), tag("Orrin Vale", 2)),
        record(1, tag("Zelda Quill", 1))
      )
    )
    assertEquals(cast.map(_.rows.map(_.row)), Right(Vector(1, 2)))
    assertEquals(
      cast.map(_.members.map(_.id)),
      Right(Vector(idOf("Orrin Vale"), idOf("Zelda Quill")).sortBy(_.value))
    )
    assertEquals(
      cast.map(_.member(idOf("Zelda Quill")).map(m => (m.firstRow, m.lastRow))),
      Right(Some((1, 2)))
    )
  }

  test("a tag naming a member not in the cast is refused") {
    assertEquals(
      SourceCast.of(
        film,
        sum,
        Vector(member("Zelda Quill", 1)),
        Vector(record(1, tag("Zelda Quill", 1), tag("Orrin Vale", 1)))
      ),
      Left(SourceCastError.UnknownCastMember(1, idOf("Orrin Vale")))
    )
  }

  test("a member citation to another annotation is refused") {
    val m = CastMember.of(film, character("Zelda Quill"), Vector(cite(1, All, other))).toOption.get
    assertEquals(
      SourceCast.of(film, sum, Vector(m), Vector(record(1, tag("Zelda Quill", 1)))),
      Left(SourceCastError.ForeignAnnotation(sum, other))
    )
  }

  test("a member of another film is refused") {
    val m = CastMember
      .of(StoryId.unsafe("film-other"), character("Zelda Quill"), Vector(cite(1, All)))
      .toOption
      .get
    assertEquals(
      SourceCast.of(film, sum, Vector(m), Vector(record(1, tag("Zelda Quill", 1)))),
      Left(SourceCastError.ForeignFilm(m.id))
    )
  }

  test("duplicate members and duplicate rows are refused") {
    val z = member("Zelda Quill", 1)
    assertEquals(
      SourceCast.of(film, sum, Vector(z, z), Vector(record(1, tag("Zelda Quill", 1)))),
      Left(SourceCastError.DuplicateMember(z.id))
    )
    // A designation folding to a character's label is the same member, not a second one.
    val d = CastMember
      .of(film, CastKind.Designation(label("ZELDA QUILL")), Vector(cite(1, All)))
      .toOption
      .get
    assertEquals(
      SourceCast.of(film, sum, Vector(z, d), Vector(record(1, tag("Zelda Quill", 1)))),
      Left(SourceCastError.DuplicateMember(z.id))
    )
    assertEquals(
      SourceCast.of(
        film,
        sum,
        Vector(z),
        Vector(record(1, tag("Zelda Quill", 1)), record(1, tag("Zelda Quill", 1)))
      ),
      Left(SourceCastError.DuplicateRow(1))
    )
  }

  test("a member citation to a row with no record is refused") {
    assertEquals(
      SourceCast.of(
        film,
        sum,
        Vector(member("Zelda Quill", 1, 9)),
        Vector(record(1, tag("Zelda Quill", 1)))
      ),
      Left(SourceCastError.CitationOutsideRows(idOf("Zelda Quill"), 9))
    )
  }

  test("a member whose citations are not exactly its tagged cells is refused") {
    // Row 2 exists but does not tag the member, so the citation is outside no row yet unbacked.
    assertEquals(
      SourceCast.of(
        film,
        sum,
        Vector(member("Zelda Quill", 1, 2), member("Orrin Vale", 2)),
        Vector(record(1, tag("Zelda Quill", 1)), record(2, tag("Orrin Vale", 2)))
      ),
      Left(SourceCastError.MemberCitationsMismatch(idOf("Zelda Quill")))
    )
    // And a tagged cell the member does not cite is refused the same way.
    assertEquals(
      SourceCast.of(
        film,
        sum,
        Vector(member("Zelda Quill", 1)),
        Vector(record(1, tag("Zelda Quill", 1)), record(2, tag("Zelda Quill", 2)))
      ),
      Left(SourceCastError.MemberCitationsMismatch(idOf("Zelda Quill")))
    )
  }

  test("unnamed role tags never become members and need no cast entry") {
    val role = RowTag.Unnamed(label("Night Porter"), cite(1, All))
    val cast = SourceCast.of(film, sum, Vector.empty, Vector(record(1, role)))
    assertEquals(cast.map(_.members), Right(Vector.empty))
  }
