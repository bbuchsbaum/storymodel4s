package storymodel4s.recall.attack

import munit.FunSuite
import scala.compiletime.testing.{typeCheckErrors, Error}
import storymodel4s.recall.*

/** The same doors tried from inside the `storymodel4s.recall` package tree, where a package-private
  * raw constructor or helper would be in reach if one existed.
  */
class RecallDetailPackageAttackSuite extends FunSuite:
  // Class dependencies force recompilation when a construction door changes shape.
  private val dependencies = Vector(classOf[RecallDetailAtom], classOf[DetailInventory])

  private def refused(errors: List[Error], because: String): Unit =
    assert(errors.nonEmpty, "the forge compiles")
    assert(errors.exists(_.message.contains(because)), errors.map(_.message).mkString("\n"))

  test("positive control: package-private doors of recall are in reach from here") {
    assertEquals(dependencies.size, 2)
    assertEquals(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; RecallGraph.unchecked(??? : StorySource, ??? : SurfaceAtlas, Vector.empty[RecallUnit], RecallRelations.empty)"""
      ),
      Nil
    )
  }

  test("a detail atom has no package-private construction door") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; new RecallDetailAtom(??? : DetailId, ??? : SegmentationId, ??? : RecallUnitId, DetailContentKind.Event, ??? : SpanSet, MemoryAddress.Unresolved, DetailDiscourse.Content)"""
      ),
      "cannot be accessed"
    )
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (a: RecallDetailAtom) => a.copy(kind = DetailContentKind.Discourse)"""
      ),
      "copy is not a member"
    )
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; RecallDetailAtom.mint(???, ???, ???, ???, ???, ???)"""
      ),
      "cannot be accessed"
    )
  }

  test("a detail inventory has no package-private construction door") {
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; new DetailInventory(??? : SegmentationId, Vector.empty[RecallUnitId], Map.empty[RecallUnitId, Vector[RecallDetailAtom]])"""
      ),
      "cannot be accessed"
    )
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (d: DetailInventory) => d.copy(units = Vector.empty)"""
      ),
      "copy is not a member"
    )
    refused(
      typeCheckErrors(
        """import storymodel4s.recall.*; import storymodel4s.core.*; (d: DetailInventory) => d.held"""
      ),
      "cannot be accessed"
    )
  }
