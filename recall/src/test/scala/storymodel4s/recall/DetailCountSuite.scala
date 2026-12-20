package storymodel4s.recall

import munit.FunSuite
import storymodel4s.core.*

/** Re-score the same admitted claims, including overlapping claims and missing placement. */
class DetailCountSuite extends FunSuite:
  import DetailBucket.*
  import DetailCountingPolicy.*
  import DetailContentKind.{Attribute, Event}
  import EpisodeScope.*

  // Same lengths and positions as the admitted worked example. No source or recall text.
  private val text = "x" * 65
  private val source = StorySource.fromText(text).toOption.get
  private def support(i: Int, end: Int): SpanSet =
    SpanSet.unsafe(SpanRef(TextSpan.unsafe(i, end)))
  private val u = RecallUnitId.unsafe("u0")
  private val unit = RecallUnit(
    u,
    0,
    support(0, 65),
    text,
    DiscourseFunction.NotAssessed,
    ExpressedUncertainty.Unmarked,
    PropositionSketch.empty,
    None
  )
  private val graph = RecallGraph
    .validated(source, SurfaceAnalyzer.analyze(source), Vector(unit), RecallRelations.empty)
    .toOption
    .get
  private val recall = RecallInventory
    .of(
      graph,
      Vector(TextSpan.unsafe(0, 65)),
      WordIdPolicy.inputArtifact(Checksum.ofText("count-test"))
    )
    .toOption
    .get
  private val target = EpisodeId.unsafe("episode:target")
  private val other = EpisodeId.unsafe("episode:other")
  private val address = MemoryAddress.Episode(target, TargetSpecific)

  private def atom(
      start: Int,
      end: Int,
      place: MemoryAddress = address,
      kind: DetailContentKind = Event,
      discourse: DetailDiscourse = DetailDiscourse.Content
  ): RecallDetailAtom =
    RecallDetailAtom.content(recall, u, kind, support(start, end), place, discourse).toOption.get

  private def inventory(atoms: RecallDetailAtom*): DetailInventory =
    DetailInventory.of(recall, Set(u), atoms.toVector).toOption.get

  private def count(inv: DetailInventory, policy: DetailCountingPolicy): DetailCounts =
    DetailCounts.of(inv, target, policy).toOption.get

  test("the two worked-example questions keep all three identities despite span overlap"):
    val inv = inventory(atom(4, 43), atom(19, 23, kind = Attribute), atom(49, 64))
    val novel = count(inv, NovelContent)
    val events = count(inv, EventOnly)
    assertEquals(novel.policy.version, "target-episode-novel-content/v1")
    assertEquals(events.policy.version, "target-event-only/v1")
    assertEquals(novel.contributions, inv.atoms.map(_ -> Internal))
    assertEquals(events.contributions, inv.atoms.zip(Vector(Internal, Excluded, Internal)))
    assertEquals(novel.denominator, 3)
    assertEquals(events.denominator, 2)
    assertEquals(events.fractionInternal, Some(1.0))
    assertEquals(events, count(inv, EventOnly))
    assertEquals(events.hashCode, count(inv, EventOnly).hashCode)
    assertNotEquals(novel, events)

  test("unresolved and excluded atoms stay visible outside the resolved denominator"):
    val inv = inventory(
      atom(0, 1, discourse = DetailDiscourse.Function(InterviewDiscourseFunction.Inference)),
      atom(1, 2, MemoryAddress.Episode(other, OtherSpecific)),
      atom(2, 3, MemoryAddress.Episode(other, Extended)),
      atom(3, 4, MemoryAddress.Episode(other, RepeatedOrCategoric)),
      atom(4, 5, MemoryAddress.Unresolved),
      atom(5, 6, MemoryAddress.PersonalKnowledge(PersonalKnowledgeKind.SelfKnowledge)),
      atom(6, 7, MemoryAddress.GeneralKnowledge),
      atom(7, 8, discourse = DetailDiscourse.Repetition(RepetitionTarget(u, support(0, 1)))),
      RecallDetailAtom
        .discourse(
          recall,
          u,
          support(8, 9),
          DetailDiscourse.Function(InterviewDiscourseFunction.Editorial)
        )
        .toOption
        .get
    )
    for policy <- DetailCountingPolicy.values do
      val result = count(inv, policy)
      assertEquals(
        result.contributions.map(_._2),
        Vector(
          Internal,
          External,
          Unresolved,
          Unresolved,
          Unresolved,
          External,
          External,
          Excluded,
          Excluded
        )
      )
      assertEquals(result.contributions.map(_._1), inv.atoms)
      assertEquals(DetailBucket.values.map(result.count).sum, inv.size)
      assertEquals(result.denominator, 4)
      assertEquals(result.fractionInternal, Some(0.25))

  test("unmeasurable proportions stay missing even with admitted atoms"):
    for inv <- Vector(
        inventory(),
        inventory(atom(0, 1, MemoryAddress.Unresolved)),
        inventory(atom(0, 1, kind = Attribute))
      )
    do assertEquals(count(inv, EventOnly).fractionInternal, None)

  test("a foreign target cannot disappear behind the event-only filter"):
    val foreign = atom(0, 1, MemoryAddress.Episode(other, TargetSpecific), Attribute)
    assertEquals(DetailCounts.of(inventory(foreign), target, EventOnly), Left(foreign.id))

  test("another episode cannot be the target under another label"):
    val wrong = atom(0, 1, MemoryAddress.Episode(target, OtherSpecific))
    assertEquals(DetailCounts.of(inventory(wrong), target, NovelContent), Left(wrong.id))
