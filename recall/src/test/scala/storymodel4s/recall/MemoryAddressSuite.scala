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

  // A compile witness, not a behavioural test. It shows that a repetition address is built and
  // taken apart with `core` and `recall` alone, and that the detail it names is a `core.DetailId`.
  // The match gives back the value that was put in, and the first assertion checks exactly that;
  // the other run-time claim is the last line.
  test("compile witness: a repetition address names a core DetailId without interview"):
    val first = DetailId.unsafe("detail:1")
    val address: MemoryAddress =
      MemoryAddress.Discourse(InterviewDiscourseFunction.Repetition(first))
    val named: Option[DetailId] = address match
      case MemoryAddress.Discourse(InterviewDiscourseFunction.Repetition(of)) => Some(of)
      case _                                                                  => None
    assertEquals(named, Some(first))
    assert(!address.isTargetSpecific)

  test("discourseOf sends each of the nine discourse functions to its stated destination"):
    def discourse(function: InterviewDiscourseFunction): Option[MemoryAddress] =
      Some(MemoryAddress.Discourse(function))
    val table: Vector[(DiscourseFunction, Option[MemoryAddress])] = Vector(
      DiscourseFunction.EpisodicAssertion -> None,
      DiscourseFunction.Summary -> None,
      DiscourseFunction.Inference -> discourse(InterviewDiscourseFunction.Inference),
      DiscourseFunction.Association -> discourse(InterviewDiscourseFunction.Association),
      DiscourseFunction.Evaluation -> discourse(InterviewDiscourseFunction.Evaluation),
      DiscourseFunction.SourceMonitoring -> discourse(InterviewDiscourseFunction.Metacognitive),
      DiscourseFunction.TaskCommentary -> discourse(InterviewDiscourseFunction.TaskCommentary),
      DiscourseFunction.Uninterpretable -> Some(MemoryAddress.Unresolved),
      DiscourseFunction.NotAssessed -> Some(MemoryAddress.Unresolved)
    )
    // The table is the whole enum, in the order it declares: a tenth case fails here.
    assertEquals(table.map(_._1), DiscourseFunction.values.toVector)
    table.foreach { case (function, destination) =>
      assertEquals(MemoryAddress.discourseOf(function), destination, clue(function))
    }
