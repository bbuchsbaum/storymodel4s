package storymodel4s.recall

import munit.FunSuite
import storymodel4s.core.{DetailId, EpisodeId}

/** The address vocabulary is usable from `core` and `recall` alone (ADR 0030): this suite compiles
  * in a module that cannot see `interview`.
  */
class MemoryAddressSuite extends FunSuite:
  private val birthday = EpisodeId.unsafe("episode:birthday")

  test("a MemoryAddress.Episode is built from core and recall alone"):
    val address: MemoryAddress = MemoryAddress.Episode(birthday, EpisodeScope.TargetSpecific)
    address match
      case MemoryAddress.Episode(id, scope) =>
        assertEquals(id, birthday)
        assertEquals(scope, EpisodeScope.TargetSpecific)
      case other => fail(s"expected an episode address, got $other")
    assert(address.isTargetSpecific)
    assert(!MemoryAddress.Episode(birthday, EpisodeScope.OtherSpecific).isTargetSpecific)

  test("a repetition names the detail it repeats by a core identifier"):
    val first = DetailId.unsafe("detail:1")
    val address: MemoryAddress =
      MemoryAddress.Discourse(InterviewDiscourseFunction.Repetition(first))
    address match
      case MemoryAddress.Discourse(InterviewDiscourseFunction.Repetition(of)) =>
        assertEquals(of, first)
      case other => fail(s"expected a repetition address, got $other")
    assert(!address.isTargetSpecific)
