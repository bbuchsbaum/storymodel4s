package storymodel4s.probes

import munit.FunSuite
import scala.compiletime.testing.typeCheckErrors

/** A tally can only be made by checking the target and deriving every contribution. */
class DetailCountProbeSuite extends FunSuite:
  test("a tally cannot be assembled or copied around the target check"):
    assertEquals(
      typeCheckErrors("""
      import storymodel4s.recall.*
      import storymodel4s.core.EpisodeId
      (i: DetailInventory,t: EpisodeId,p: DetailCountingPolicy) => DetailCounts.of(i,t,p)
    """),
      Nil
    )
    val hidden = typeCheckErrors("""
      import storymodel4s.recall.*
      import storymodel4s.core.EpisodeId
      (i: DetailInventory,t: EpisodeId,p: DetailCountingPolicy) => new DetailCounts(i,t,p)
    """)
    assert(hidden.exists(_.message.contains("private")), hidden.toString)
    assertEquals(
      typeCheckErrors("""
      import storymodel4s.core.SpanRef
      summon[scala.deriving.Mirror.ProductOf[SpanRef]]
      (s: SpanRef) => s.copy()
    """),
      Nil
    )
    assert(typeCheckErrors("""
      summon[scala.deriving.Mirror.ProductOf[storymodel4s.recall.DetailCounts]]
    """).nonEmpty)
    assert(typeCheckErrors("""(s: storymodel4s.recall.DetailCounts) => s.copy()""").nonEmpty)
