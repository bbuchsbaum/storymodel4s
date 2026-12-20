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
  private val columns = CastColumns.of(All, Speaking, Action).toOption.get

  private def mkLabels(
      characters: Vector[String] = Vector("Orrin Vale", "Zelda Quill"),
      designations: Vector[String] = Vector("The Stranger"),
      roles: Vector[String] = Vector("Night Porter"),
      empty: Vector[String] = Vector("Nobody"),
      aliases: Vector[(String, String)] =
        Vector("Zelda Quil" -> "Zelda Quill", "Orin Vale" -> "Orrin Vale"),
      on: StoryId = film
  ): Either[SourceCastError, CastLabels] =
    CastLabels.of(on, characters, designations, roles, empty, aliases)
  private val labels = mkLabels().fold(e => fail(e.message), identity)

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
      .of(sum, columns, row, participants.toVector, Vector.empty, cite(row, Action), None)
      .fold(e => fail(e.message), identity)
  private def castOf(members: Vector[CastMember], rows: Vector[RowRecord]) =
    SourceCast.of(labels, sum, columns, members, rows)

  test("citations refuse a row below 1 and a blank column, and keep the column trimmed") {
    assert(RowCellCitation.of(sum, 0, All).isLeft)
    assert(RowCellCitation.of(sum, 1, "  ").isLeft)
    assertEquals(RowCellCitation.of(sum, 1, " Names ").map(_.column), Right("Names"))
  }

  test("columns refuse a blank name and two roles in one column") {
    assert(CastColumns.of(All, " ", Action).isLeft)
    assert(CastColumns.of(All, All, Action).isLeft)
    assertEquals(CastColumns.of(" Names ", Speaking, Action), Right(columns))
  }

  test("labels refuse an entry in two classes, a folding collision and a dangling alias") {
    assert(labels.alias("Zelda Quil").map(_.target).contains(character("Zelda Quill")))
    assert(mkLabels(roles = Vector("Orrin Vale")).isLeft)
    assert(mkLabels(characters = Vector("Orrin Vale", "orrin  VALE")).isLeft)
    assert(mkLabels(aliases = Vector("Nite Porter" -> "Night Porter")).isLeft)
    assert(mkLabels(empty = Vector(" Nobody")).isLeft)
    // The same entries in another order give equal labels.
    assertEquals(mkLabels(characters = Vector("Zelda Quill", "Orrin Vale")), Right(labels))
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
      RowRecord
        .of(sum, columns, 3, Vector(tag("Zelda Quill", 4)), Vector.empty, cite(3, Action), None),
      Left(SourceCastError.ForeignRow(3, 4))
    )
    val foreign = RowTag.Member(idOf("Zelda Quill"), cite(3, All, other), None)
    assertEquals(
      RowRecord.of(sum, columns, 3, Vector(foreign), Vector.empty, cite(3, Action), None),
      Left(SourceCastError.ForeignAnnotation(sum, other))
    )
  }

  test("each citation must sit in its role's column") {
    val onAction = RowTag.Member(idOf("Zelda Quill"), cite(3, Action), None)
    assertEquals(
      RowRecord.of(sum, columns, 3, Vector(onAction), Vector.empty, cite(3, Action), None),
      Left(SourceCastError.WrongColumn(3, "participant", Action))
    )
    val speakerOnNames = RowTag.Member(idOf("Zelda Quill"), cite(3, All), None)
    assertEquals(
      RowRecord.of(sum, columns, 3, Vector.empty, Vector(speakerOnNames), cite(3, Action), None),
      Left(SourceCastError.WrongColumn(3, "speaker", All))
    )
    assertEquals(
      RowRecord.of(sum, columns, 3, Vector.empty, Vector.empty, cite(3, All), None),
      Left(SourceCastError.WrongColumn(3, "action", All))
    )
    assertEquals(
      RowRecord
        .of(sum, columns, 3, Vector.empty, Vector.empty, cite(3, Action), Some(cite(3, "End"))),
      Left(SourceCastError.WrongColumn(3, "empty marker", "End"))
    )
    // Control: the same tags in their own columns are admitted.
    val speaker = RowTag.Member(idOf("Zelda Quill"), cite(3, Speaking), None)
    assert(
      RowRecord
        .of(sum, columns, 3, Vector(tag("Zelda Quill", 3)), Vector(speaker), cite(3, Action), None)
        .isRight
    )
  }

  test("the same referent twice in one list is refused; once as participant and speaker is fine") {
    val twice = Vector(tag("Zelda Quill", 3), tag("Zelda Quill", 3))
    assertEquals(
      RowRecord.of(sum, columns, 3, twice, Vector.empty, cite(3, Action), None),
      Left(SourceCastError.DuplicateTag(3, s"cast ${idOf("Zelda Quill").value}"))
    )
    val speaker = RowTag.Member(idOf("Zelda Quill"), cite(3, Speaking), None)
    val ok = RowRecord.of(
      sum,
      columns,
      3,
      Vector(tag("Zelda Quill", 3)),
      Vector(speaker),
      cite(3, Action),
      None
    )
    assertEquals(ok.map(_.speakersNotParticipating), Right(Vector.empty))
  }

  test("an empty row is flagged, and an empty marker beside participants is refused") {
    val empty =
      RowRecord.of(sum, columns, 5, Vector.empty, Vector.empty, cite(5, Action), Some(cite(5, All)))
    assertEquals(empty.map(_.isEmpty), Right(true))
    assertEquals(
      RowRecord.of(
        sum,
        columns,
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
      RowRecord
        .of(sum, columns, 5, Vector.empty, Vector.empty, cite(5, Action), None)
        .map(_.isEmpty),
      Right(false)
    )
  }

  test("an alias carries its license, and a speaker outside the participants is counted") {
    val license = labels.alias("Zelda Quil").get
    val alias = RowTag.Member(idOf("Zelda Quill"), cite(2, Speaking), Some(license))
    val r = RowRecord
      .of(sum, columns, 2, Vector(tag("Orrin Vale", 2)), Vector(alias), cite(2, Action), None)
      .fold(e => fail(e.message), identity)
    assertEquals(
      r.speakers.collect { case RowTag.Member(_, _, a) => a.map(_.written) },
      Vector(Some(label("Zelda Quil")))
    )
    assertEquals(r.speakersNotParticipating, Vector(alias))
    val zelda =
      CastMember.of(film, character("Zelda Quill"), Vector(cite(2, Speaking))).toOption.get
    val cast = castOf(Vector(member("Orrin Vale", 2), zelda), Vector(r))
    assert(cast.isRight, cast)
  }

  test("an alias naming another member, or licensed by other labels, is refused") {
    val zelda =
      CastMember.of(film, character("Zelda Quill"), Vector(cite(2, Speaking))).toOption.get
    def withAlias(license: AliasLicense) =
      val tag = RowTag.Member(idOf("Zelda Quill"), cite(2, Speaking), Some(license))
      val r = RowRecord.of(sum, columns, 2, Vector.empty, Vector(tag), cite(2, Action), None)
      castOf(Vector(zelda), Vector(r.toOption.get))
    assert(withAlias(labels.alias("Zelda Quil").get).isRight)
    assertEquals(
      withAlias(labels.alias("Orin Vale").get),
      Left(SourceCastError.AliasTargetMismatch(2, idOf("Zelda Quill")))
    )
    val foreignLabels = mkLabels(aliases = Vector("Zeldaa Quill" -> "Zelda Quill")).toOption.get
    assertEquals(
      withAlias(foreignLabels.alias("Zeldaa Quill").get),
      Left(SourceCastError.UnlicensedAlias(2, "Zeldaa Quill"))
    )
  }

  test("a member or role label not in the labels is refused") {
    val stray = CastMember.of(film, character("Ida Marsh"), Vector(cite(1, All))).toOption.get
    val strayTag = RowTag.Member(stray.id, cite(1, All), None)
    assertEquals(
      castOf(Vector(stray), Vector(record(1, strayTag))),
      Left(SourceCastError.UnlabelledMember(stray.id))
    )
    val role = RowTag.Unnamed(label("Day Porter"), cite(1, All))
    assertEquals(
      castOf(Vector.empty, Vector(record(1, role))),
      Left(SourceCastError.UnlabelledRole(1, "Day Porter"))
    )
    // Control: the labelled role is admitted.
    val porter = RowTag.Unnamed(label("Night Porter"), cite(1, All))
    assert(castOf(Vector.empty, Vector(record(1, porter))).isRight)
  }

  test("a row recorded against other columns is refused") {
    val otherColumns = CastColumns.of(All, "Voices", Action).toOption.get
    val r = RowRecord
      .of(sum, otherColumns, 1, Vector(tag("Zelda Quill", 1)), Vector.empty, cite(1, Action), None)
      .toOption
      .get
    assertEquals(
      castOf(Vector(member("Zelda Quill", 1)), Vector(r)),
      Left(SourceCastError.ForeignColumns(1))
    )
  }

  test("an admitted cast sorts members and rows and finds them") {
    val cast = castOf(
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
      castOf(
        Vector(member("Zelda Quill", 1)),
        Vector(record(1, tag("Zelda Quill", 1), tag("Orrin Vale", 1)))
      ),
      Left(SourceCastError.UnknownCastMember(1, idOf("Orrin Vale")))
    )
  }

  test("a member citation to another annotation is refused") {
    val m = CastMember.of(film, character("Zelda Quill"), Vector(cite(1, All, other))).toOption.get
    assertEquals(
      castOf(Vector(m), Vector(record(1, tag("Zelda Quill", 1)))),
      Left(SourceCastError.ForeignAnnotation(sum, other))
    )
  }

  test("a member of another film is refused") {
    val m = CastMember
      .of(StoryId.unsafe("film-other"), character("Zelda Quill"), Vector(cite(1, All)))
      .toOption
      .get
    assertEquals(
      castOf(Vector(m), Vector(record(1, tag("Zelda Quill", 1)))),
      Left(SourceCastError.ForeignFilm(m.id))
    )
  }

  test("duplicate members and duplicate rows are refused") {
    val z = member("Zelda Quill", 1)
    assertEquals(
      castOf(Vector(z, z), Vector(record(1, tag("Zelda Quill", 1)))),
      Left(SourceCastError.DuplicateMember(z.id))
    )
    assertEquals(
      castOf(Vector(z), Vector(record(1, tag("Zelda Quill", 1)), record(1, tag("Zelda Quill", 1)))),
      Left(SourceCastError.DuplicateRow(1))
    )
  }

  test("a member citation to a row with no record is refused") {
    assertEquals(
      castOf(Vector(member("Zelda Quill", 1, 9)), Vector(record(1, tag("Zelda Quill", 1)))),
      Left(SourceCastError.CitationOutsideRows(idOf("Zelda Quill"), 9))
    )
  }

  test("a member whose citations are not exactly its tagged cells is refused") {
    // Row 2 exists but does not tag the member, so the citation is inside the rows yet unbacked.
    assertEquals(
      castOf(
        Vector(member("Zelda Quill", 1, 2), member("Orrin Vale", 2)),
        Vector(record(1, tag("Zelda Quill", 1)), record(2, tag("Orrin Vale", 2)))
      ),
      Left(SourceCastError.MemberCitationsMismatch(idOf("Zelda Quill")))
    )
    // And a tagged cell the member does not cite is refused the same way.
    assertEquals(
      castOf(
        Vector(member("Zelda Quill", 1)),
        Vector(record(1, tag("Zelda Quill", 1)), record(2, tag("Zelda Quill", 2)))
      ),
      Left(SourceCastError.MemberCitationsMismatch(idOf("Zelda Quill")))
    )
  }

  test("the review's forge is refused: a member whose only tag cites the action cell") {
    val onAction = RowTag.Member(idOf("Zelda Quill"), cite(1, Action), None)
    assertEquals(
      RowRecord.of(sum, columns, 1, Vector(onAction), Vector.empty, cite(1, Action), None),
      Left(SourceCastError.WrongColumn(1, "participant", Action))
    )
  }

  test("unnamed role tags never become members and need no cast entry") {
    val role = RowTag.Unnamed(label("Night Porter"), cite(1, All))
    assertEquals(castOf(Vector.empty, Vector(record(1, role))).map(_.members), Right(Vector.empty))
  }
