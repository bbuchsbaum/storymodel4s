package storymodel4s.probes

import munit.FunSuite
import scala.compiletime.testing.typeCheckErrors
import storymodel4s.align.*
import storymodel4s.align.bridge.*
import storymodel4s.core.*
import storymodel4s.recall.*

/** A caller outside the aligner cannot promote an unchecked producer answer into a reference. */
class DetailReferenceSuite extends FunSuite:
  import DetailReference.*
  import DetailReference.Destination.*
  import DetailReference.Assessment.*

  private val video = SourceBundle
    .filmEdition(
      EditionId.unsafe("edition"),
      Checksum.ofText("picture"),
      0L,
      1000L,
      RationalTimebase.Millisecond
    )
    .toOption
    .get
  private val segments = (1 to 6).toVector.map { n =>
    val interval = PlaybackInterval.on(video.primaryAxis, n * 10L, n * 10L + 10L).toOption.get
    TimedSegment(n, s"x$n", Some(MediaLocus.Extent("p", interval)), target = n != 5)
  }
  private val view =
    TimedSourceView.of(segments, Map("p" -> video), Checksum.ofText("table")).toOption.get
  private val sum = Checksum.ofText("annotation")
  private val agentA = CastId.derive(StoryId.unsafe("film"), "a")
  private val agentB = CastId.derive(StoryId.unsafe("film"), "b")
  private val world = ContextTag.NarratedWorld
  private val entries = segments.map { s =>
    val context = if s.ordinal == 4 then ContextTag.Belief else world
    val cast = if s.ordinal == 1 then Set(agentA) else Set(agentB)
    s.ordinal -> Option.when(s.ordinal != 6)(Evidence(context, cast, Set(agentB)))
  }
  private val source = Source.of(view, sum, None, entries).toOption.get
  private val text = "x" * 24
  private val story = StorySource.fromText(text).toOption.get
  private val span = TextSpan.unsafe(0, 24)
  private val unit = RecallUnit(
    RecallUnitId.unsafe("u"),
    0,
    SpanSet.one(span),
    text,
    DiscourseFunction.NotAssessed,
    ExpressedUncertainty.Unmarked,
    PropositionSketch.empty,
    None
  )
  private val graph = RecallGraph
    .validated(story, SurfaceAnalyzer.analyze(story), Vector(unit), RecallRelations.empty)
    .toOption
    .get
  private val recall =
    RecallInventory.of(graph, Vector(span), WordIdPolicy.inputArtifact(sum)).toOption.get
  private def atom(kind: DetailContentKind) = RecallDetailAtom
    .content(
      recall,
      unit.id,
      kind,
      SpanSet.one(span),
      MemoryAddress.Unresolved,
      DetailDiscourse.Content
    )
    .toOption
    .get
  private val event = atom(DetailContentKind.Event)
  private val person = atom(DetailContentKind.Participant)
  private val inv = DetailInventory.of(recall, Set(unit.id), Vector(event, person)).toOption.get
  private val one =
    Proposal(Single(1), world, Actor.NotApplicable, Completed(Grade.Supported), "proof")
  private val two = one.copy(destination = Single(2))
  private def bind(ps: Proposal*) = DetailReference.of(source, inv, event.id, ps.toVector)
  private def get(ps: Proposal*) = bind(ps*).fold(e => fail(e), identity)
  private def meaning(ref: DetailReference) =
    ref.onAxis(TemporalSupport.Selection.Part(video.identity)).toOption.get.declaration

  test("constructors, copy and product mirrors are closed, with positive controls"):
    assert(typeCheckErrors("""import storymodel4s.align.DetailReference.*
      def good(p: Proposal) = p.copy(reason = "other")""").isEmpty)
    assert(
      typeCheckErrors(
        """import storymodel4s.align.DetailReference
      def good(d: DetailReference) = DetailReference.of(d.source, ???, d.atom.id, d.members)"""
      ).isEmpty
    )
    assert(typeCheckErrors("""import storymodel4s.align.DetailReference
      def bad(d: DetailReference) = new DetailReference(d.source,d.atom,d.members)""").nonEmpty)
    assert(typeCheckErrors("""import storymodel4s.align.DetailReference
      def bad(d: DetailReference) = d.copy(members=Vector.empty)""").nonEmpty)
    assert(typeCheckErrors("""import storymodel4s.align.DetailReference
      summon[scala.deriving.Mirror.ProductOf[DetailReference]]""").nonEmpty)
    assert(
      typeCheckErrors(
        """import storymodel4s.align.DetailReference
      def good(s: DetailReference.Source) = DetailReference.Source.of(s.view,s.annotation,s.collection,Vector.empty)"""
      ).isEmpty
    )
    assert(typeCheckErrors("""import storymodel4s.align.DetailReference
      def bad = new DetailReference.Source(???,???,???,???,???,???)""").nonEmpty)
    assert(typeCheckErrors("""import storymodel4s.align.DetailReference
      summon[scala.deriving.Mirror.ProductOf[DetailReference.Source]]""").nonEmpty)

  test("fix the complete source universe including excluded and unavailable rows"):
    assertEquals(source.ordinals, (1 to 6).toVector)
    assertEquals(source.eligible, Set(1, 2, 3, 4, 6))
    assertEquals(source.rowId(1), Some(SourceRowId.derive(sum, 1)))
    for bad <- Vector(entries.drop(1), entries.reverse, entries :+ entries(0)) do
      assert(Source.of(view, sum, None, bad).isLeft)
    assert(Source.of(view, sum, Some(2), entries).isLeft)
    val again = Source.of(view, sum, None, entries).toOption.get
    assertEquals(source, again)
    assertEquals(source.hashCode, again.hashCode)
    assertNotEquals(source, Source.of(view, Checksum.ofText("other"), None, entries).toOption.get)

  test("joint, broad and alternative references have distinct measures and no one-row shortcut"):
    import ProvisionalReference.{Declaration, Shape}
    val joint = get(one.copy(destination = Joint(Vector(1, 2))))
    val broad = get(one.copy(destination = Broad(Vector(1, 2))))
    val either = get(one, two)
    assertEquals(get(one).singleRow, source.rowId(1))
    assertEquals(Vector(joint, broad, either).flatMap(_.singleRow), Vector.empty)
    def shape(ref: DetailReference) = meaning(ref) match
      case Declaration.Definite(h, None) => h.shape -> h.constituents.length
      case _                             => fail("location expected")
    assertEquals(shape(joint), Shape.Joint -> 2)
    assertEquals(shape(broad), Shape.Broad -> 1)
    meaning(either) match
      case Declaration.Alternative(ms) => assertEquals(ms.map(_.weight), Vector(None, None))
      case _                           => fail("two unweighted alternatives expected")
    assertEquals(either, get(one, two))
    assertEquals(either.hashCode, get(one, two).hashCode)
    assertNotEquals(either, joint)
    assertNotEquals(joint, broad)

  test("each alternative keeps its own context, cast and assessment"):
    val other = one.copy(
      destination = Single(4),
      context = ContextTag.Belief,
      actor = Actor.Participant(4, agentB),
      assessment = Unavailable
    )
    val ref = get(one, other)
    assertEquals(ref.members, Vector(one, other))
    assertEquals(bind(other.copy(context = world)), Left("cross-context citation"))
    assertEquals(bind(one.copy(destination = Joint(Vector(1, 4)))), Left("cross-context citation"))

  test("only a cited row in the right role supports a cast decision"):
    def act(p: Proposal) = DetailReference.of(source, inv, person.id, Vector(p))
    assertEquals(act(one), Left("participant requires a cast decision"))
    assert(act(one.copy(actor = Actor.Unresolved)).isRight)
    assert(act(one.copy(actor = Actor.Participant(1, agentA))).isRight)
    assert(act(one.copy(actor = Actor.Speaker(1, agentB))).isRight)
    assertEquals(act(one.copy(actor = Actor.Speaker(1, agentA))), Left("uncited speaker"))
    assertEquals(act(one.copy(actor = Actor.Participant(1, agentB))), Left("uncited participant"))
    assertEquals(act(one.copy(actor = Actor.Participant(2, agentB))), Left("uncited participant"))

  test("refuse foreign, excluded and unrecorded evidence and malformed composites"):
    assertEquals(
      DetailReference.of(source, inv, DetailId.unsafe("other"), Vector(one)),
      Left("foreign detail")
    )
    for dest <- Vector(
        Single(99),
        Single(5),
        Single(6),
        Joint(Vector(1)),
        Joint(Vector(1, 1)),
        Joint(Vector(2, 1)),
        Broad(Vector(1, 3)),
        Broad(Vector.empty),
        Broad(Vector(1, 1))
      )
    do assert(bind(one.copy(destination = dest)).isLeft, dest.toString)
    assert(bind().isLeft)
    assert(bind(one, one).isLeft)
    assert(bind(one, one.copy(destination = Unresolved, assessment = Pending)).isLeft)
    assert(bind(one.copy(reason = " ")).isLeft)

  test("a missing or incomplete record cannot establish invention"):
    assertEquals(
      bind(one.copy(assessment = Completed(Grade.Invented))),
      Left("no independent evidence of absence")
    )
    assert(
      bind(one.copy(destination = Unresolved, assessment = Completed(Grade.Unverifiable))).isRight
    )
    assert(bind(one.copy(destination = Unresolved)).isLeft)
    assert(bind(one.copy(assessment = Completed(Grade.External))).isLeft)
    assert(
      bind(
        one.copy(
          destination = External(ExternalState.Intrusion),
          assessment = Completed(Grade.External)
        )
      ).isLeft
    )

  test("reference outcomes and unassessed reasons stay independent"):
    val external = one.copy(
      destination = External(ExternalState.Commentary),
      assessment = Completed(Grade.External)
    )
    val unresolved = one.copy(destination = Unresolved, assessment = Pending)
    val states = Vector(
      external,
      unresolved,
      one.copy(destination = Failed("parse"), assessment = Refused),
      one.copy(destination = SearchLimited("scope"), assessment = Unavailable),
      one.copy(destination = NotAttempted("scope"), assessment = Pending)
    )
    assertEquals(states.map(p => meaning(get(p))).distinct.size, 5)
    assert(get(one, external).alternative)
    assert(bind(one.copy(destination = Failed("parse"))).isLeft)
    assert(bind(one.copy(destination = NotAttempted(" "), assessment = Pending)).isLeft)
    assertEquals(get(one.copy(assessment = Refused)).singleRow, source.rowId(1))
    assertEquals(get(one.copy(assessment = Completed(Grade.Misread))).singleRow, source.rowId(1))
