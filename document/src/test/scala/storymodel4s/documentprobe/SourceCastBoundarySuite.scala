package storymodel4s.documentprobe

import scala.compiletime.testing.typeCheckErrors

import munit.FunSuite

/** External-package proof that the DL2 source cast types (ADR 0030) have no construction bypass: no
  * `new`, `apply`, `copy`, `fromProduct` or `Mirror.ProductOf`. The public `RowTag.Member` enum
  * case is the positive control: it opens every door, and its validity is checked by the record.
  */
class SourceCastBoundarySuite extends FunSuite:

  // Macro snippets are strings, so these real references make Zinc invalidate the court.
  private val dependsOn: List[Class[?]] = List(
    classOf[storymodel4s.document.RowCellCitation],
    classOf[storymodel4s.document.CastLabel],
    classOf[storymodel4s.document.CastMember],
    classOf[storymodel4s.document.RowRecord],
    classOf[storymodel4s.document.SourceCast],
    classOf[storymodel4s.document.RowTag],
    classOf[storymodel4s.document.CastColumns],
    classOf[storymodel4s.document.CastLabels],
    classOf[storymodel4s.document.AliasLicense]
  )

  test("control: the public row-tag case exposes every door the guarded types must close") {
    assert(dependsOn.forall(_ != null))
    assertEquals(
      typeCheckErrors(
        "summon[scala.deriving.Mirror.ProductOf[storymodel4s.document.RowTag.Member]]"
      ),
      Nil
    )
    assertEquals(
      typeCheckErrors(
        """new storymodel4s.document.RowTag.Member(
             storymodel4s.core.CastId.unsafe("cast:x"),
             null: storymodel4s.document.RowCellCitation,
             None)"""
      ),
      Nil
    )
    assertEquals(
      typeCheckErrors(
        """storymodel4s.document.RowTag.Member(
             storymodel4s.core.CastId.unsafe("cast:x"),
             null: storymodel4s.document.RowCellCitation,
             None).copy(alias = None)"""
      ),
      Nil
    )
  }

  test("no Mirror.ProductOf for the guarded cast types") {
    val open = List(
      "RowCellCitation" -> typeCheckErrors(
        "summon[scala.deriving.Mirror.ProductOf[storymodel4s.document.RowCellCitation]]"
      ),
      "CastLabel" -> typeCheckErrors(
        "summon[scala.deriving.Mirror.ProductOf[storymodel4s.document.CastLabel]]"
      ),
      "CastMember" -> typeCheckErrors(
        "summon[scala.deriving.Mirror.ProductOf[storymodel4s.document.CastMember]]"
      ),
      "RowRecord" -> typeCheckErrors(
        "summon[scala.deriving.Mirror.ProductOf[storymodel4s.document.RowRecord]]"
      ),
      "SourceCast" -> typeCheckErrors(
        "summon[scala.deriving.Mirror.ProductOf[storymodel4s.document.SourceCast]]"
      ),
      "CastColumns" -> typeCheckErrors(
        "summon[scala.deriving.Mirror.ProductOf[storymodel4s.document.CastColumns]]"
      ),
      "CastLabels" -> typeCheckErrors(
        "summon[scala.deriving.Mirror.ProductOf[storymodel4s.document.CastLabels]]"
      ),
      "AliasLicense" -> typeCheckErrors(
        "summon[scala.deriving.Mirror.ProductOf[storymodel4s.document.AliasLicense]]"
      )
    ).collect { case (n, errs) if errs.isEmpty => n }
    assertEquals(open, Nil)
  }

  test("no fromProduct or apply from outside the package") {
    assert(
      typeCheckErrors("storymodel4s.document.SourceCast.fromProduct(EmptyTuple)").nonEmpty
    )
    assert(typeCheckErrors("storymodel4s.document.RowRecord.fromProduct(EmptyTuple)").nonEmpty)
    assert(typeCheckErrors("storymodel4s.document.CastMember.fromProduct(EmptyTuple)").nonEmpty)
    assert(
      typeCheckErrors("storymodel4s.document.RowCellCitation.fromProduct(EmptyTuple)").nonEmpty
    )
    assert(typeCheckErrors("""storymodel4s.document.CastLabel("x")""").nonEmpty)
  }

  test("each guarded constructor has its exact shape and fails on access alone") {
    def inaccessible(errors: List[scala.compiletime.testing.Error]): Boolean =
      errors.nonEmpty && errors.forall(_.message.contains("cannot be accessed"))
    val doors = List(
      "RowCellCitation" -> typeCheckErrors(
        """new storymodel4s.document.RowCellCitation(
             storymodel4s.core.Checksum.ofText("a"), 0, "")"""
      ),
      "CastLabel" -> typeCheckErrors("""new storymodel4s.document.CastLabel("")"""),
      "CastMember" -> typeCheckErrors(
        """new storymodel4s.document.CastMember(
             storymodel4s.core.StoryId.unsafe("f"),
             storymodel4s.core.CastId.unsafe("cast:x"),
             null: storymodel4s.document.CastKind,
             Vector.empty[storymodel4s.document.RowCellCitation])"""
      ),
      "RowRecord" -> typeCheckErrors(
        """new storymodel4s.document.RowRecord(
             storymodel4s.core.SourceRowId.unsafe("source-row:x"),
             storymodel4s.core.Checksum.ofText("a"),
             null: storymodel4s.document.CastColumns,
             1,
             Vector.empty[storymodel4s.document.RowTag],
             Vector.empty[storymodel4s.document.RowTag],
             null: storymodel4s.document.RowCellCitation,
             None)"""
      ),
      "SourceCast" -> typeCheckErrors(
        """new storymodel4s.document.SourceCast(
             null: storymodel4s.document.CastLabels,
             storymodel4s.core.Checksum.ofText("a"),
             null: storymodel4s.document.CastColumns,
             Vector.empty[storymodel4s.document.CastMember],
             Vector.empty[storymodel4s.document.RowRecord])"""
      ),
      "CastColumns" -> typeCheckErrors(
        """new storymodel4s.document.CastColumns("a", "a", "")"""
      ),
      "CastLabels" -> typeCheckErrors(
        """new storymodel4s.document.CastLabels(
             storymodel4s.core.StoryId.unsafe("f"),
             Vector.empty[storymodel4s.document.ProperName],
             Vector.empty[storymodel4s.document.CastLabel],
             Vector.empty[storymodel4s.document.CastLabel],
             Vector.empty[storymodel4s.document.CastLabel],
             Vector.empty[storymodel4s.document.AliasLicense])"""
      ),
      // The alias license is the reviewer's forge: an alias label chosen by the caller.
      "AliasLicense" -> typeCheckErrors(
        """new storymodel4s.document.AliasLicense(
             null: storymodel4s.document.CastLabel,
             null: storymodel4s.document.CastKind)"""
      )
    )
    assertEquals(
      doors.collect { case (n, errs) if !inaccessible(errs) => n -> errs.map(_.message) },
      Nil
    )
  }

  test("no copy on a checked record or cast") {
    assert(typeCheckErrors("(null: storymodel4s.document.SourceCast).copy()").nonEmpty)
    assert(typeCheckErrors("(null: storymodel4s.document.RowRecord).copy()").nonEmpty)
    assert(typeCheckErrors("(null: storymodel4s.document.CastMember).copy()").nonEmpty)
    assert(typeCheckErrors("(null: storymodel4s.document.CastLabels).copy()").nonEmpty)
    assert(typeCheckErrors("(null: storymodel4s.document.AliasLicense).copy()").nonEmpty)
  }
