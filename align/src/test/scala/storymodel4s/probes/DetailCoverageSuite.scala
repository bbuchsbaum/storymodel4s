package storymodel4s.probes

import munit.FunSuite
import scala.compiletime.testing.typeCheckErrors
import storymodel4s.align.*
import storymodel4s.align.bridge.*
import storymodel4s.core.*
import storymodel4s.recall.*

/** A caller cannot insert a row, claim a different source or halve the denominator. */
class DetailCoverageSuite extends FunSuite:
  import DetailReference.*
  import DetailReference.Destination.*
  import DetailReference.Assessment.*
  import DetailCoverage.State.*

  private val packet = Checksum.ofText("fixture")
  private val video = SourceBundle
    .filmEdition(EditionId.unsafe("ed"), packet, 0L, 100L, RationalTimebase.Millisecond)
    .toOption
    .get
  private val segments = (1 to 6).toVector.map { n =>
    val interval = PlaybackInterval.on(video.primaryAxis, n * 10L, n * 10L + 10L).toOption.get
    TimedSegment(n, s"r$n", Some(MediaLocus.Extent("p", interval)), target = n != 5)
  }
  private val film = TimedSourceView.of(segments, Map("p" -> video), packet).toOption.get
  private val world = ContextTag.NarratedWorld
  private def annotated(hash: Checksum) = Source
    .of(
      film,
      hash,
      None,
      segments.map { s =>
        s.ordinal -> Option.when(s.ordinal != 6)(Evidence(world, Set.empty, Set.empty))
      }
    )
    .toOption
    .get
  private val source = annotated(packet)
  private val text = "x y"
  private val story = StorySource.fromText(text).toOption.get
  private val full = TextSpan.unsafe(0, 3)
  private val u = RecallUnit(
    RecallUnitId.unsafe("u"),
    0,
    SpanSet.one(full),
    text,
    DiscourseFunction.NotAssessed,
    ExpressedUncertainty.Unmarked,
    PropositionSketch.empty,
    None
  )
  private val graph = RecallGraph
    .validated(story, SurfaceAnalyzer.analyze(story), Vector(u), RecallRelations.empty)
    .toOption
    .get
  private val words = Vector(TextSpan.unsafe(0, 1), TextSpan.unsafe(2, 3))
  private val recall =
    RecallInventory.of(graph, words, WordIdPolicy.inputArtifact(packet)).toOption.get
  private val atoms = words.map { w =>
    RecallDetailAtom
      .content(
        recall,
        u.id,
        DetailContentKind.Event,
        SpanSet.one(w),
        MemoryAddress.Unresolved,
        DetailDiscourse.Content
      )
      .toOption
      .get
  }
  private val inventory = DetailInventory.of(recall, Set(u.id), atoms).toOption.get
  private val one =
    Proposal(Single(1), world, Actor.NotApplicable, Completed(Grade.Supported), "citation")
  private val two = one.copy(destination = Single(2))
  private val broad = one.copy(destination = Broad(Vector(1, 2)))
  private val unresolved = one.copy(destination = Unresolved, assessment = Pending)
  private def checked(index: Int, ps: Proposal*) =
    DetailReference.of(source, inventory, atoms(index).id, ps.toVector).fold(e => fail(e), identity)
  private def report(a: DetailReference, b: DetailReference) =
    DetailCoverage.of(source, inventory, Vector(a, b)).fold(e => fail(e), identity)
  private def states(a: Proposal, b: Proposal = unresolved) =
    report(checked(0, a), checked(1, b)).rows.map(_._2).take(2)

  test("only a checked coverage account can supply row decisions"):
    assert(typeCheckErrors("""import storymodel4s.align.DetailCoverage
      def ok(d: DetailCoverage) = DetailCoverage.of(d.source,d.inventory,d.references)""").isEmpty)
    assert(
      typeCheckErrors(
        """import storymodel4s.align.DetailCoverage
      def bad(d: DetailCoverage) = new DetailCoverage(d.source,d.inventory,d.references)"""
      ).nonEmpty
    )
    assert(typeCheckErrors("""import storymodel4s.align.DetailCoverage
      def bad(d: DetailCoverage) = d.copy(references=Vector.empty)""").nonEmpty)
    assert(typeCheckErrors("""import storymodel4s.align.DetailCoverage
      summon[scala.deriving.Mirror.ProductOf[DetailCoverage]]""").nonEmpty)

  test("preserve the denominator, exclusions, unavailable evidence and unbound rows"):
    val a = checked(0, one.copy(destination = Joint(Vector(1, 2))))
    val b = checked(1, one)
    val d = report(b, a)
    assertEquals(
      d.rows,
      Vector(
        1 -> Present,
        2 -> Present,
        3 -> NotEvidenced,
        4 -> NotEvidenced,
        5 -> Excluded,
        6 -> NotAssessable
      )
    )
    assertEquals((d.eligible, d.assessable, d.attempted), (5, 4, 2))
    assertEquals(d.citations(1), Vector(a -> 0, b -> 0))
    assertEquals(d.citations(3), Vector.empty)
    assertEquals(d, report(a, b))
    assertEquals(d.hashCode, report(a, b).hashCode)

  test("refuse mismatched packets and missing, repeated or foreign atoms"):
    val a = checked(0, one)
    val b = checked(1, two)
    val other = annotated(Checksum.ofText("other"))
    assertEquals(DetailCoverage.of(other, inventory, Vector(a, b)), Left("different source packet"))
    for rs <- Vector(Vector(a), Vector(a, a), Vector(a, b, a)) do
      assertEquals(DetailCoverage.of(source, inventory, rs), Left("reference inventory mismatch"))
    val onlyA = DetailInventory.of(recall, Set(u.id), atoms.take(1)).toOption.get
    assert(DetailCoverage.of(source, onlyA, Vector(b)).isLeft)

  test("a broad citation alone cannot credit a constituent"):
    assertEquals(states(broad), Vector(Uncertain, Uncertain))

  test("alternatives preserve two conditional assessments without two credits"):
    val r = checked(0, one, two)
    val d = report(r, checked(1, unresolved))
    assertEquals(d.rows.take(2), Vector(1 -> Uncertain, 2 -> Uncertain))
    assertEquals(d.citations(2), Vector(r -> 1))

  test("severity, contradiction and inference never silently grant credit"):
    for grade <- Vector(
        Grade.GistDetailError(Severity.Minor),
        Grade.GistDetailError(Severity.Major),
        Grade.Contradicted,
        Grade.RecallerInference
      )
    do
      assertEquals(
        states(one.copy(assessment = Completed(grade))),
        Vector(NotEvidenced, NotEvidenced)
      )

  test("incomplete assessment outranks candidate evidence but not definite support"):
    for status <- Vector(
        Completed(Grade.Misread),
        Completed(Grade.Unverifiable),
        Pending,
        Unavailable,
        Refused
      )
    do
      val unknown = one.copy(assessment = status)
      assertEquals(states(unknown, broad), Vector(NotAssessable, Uncertain))
      assertEquals(states(unknown, one), Vector(Present, NotEvidenced))

  test("an entirely unattempted session has no assessed negative rows"):
    val d = report(
      checked(0, one.copy(destination = Failed("parse"), assessment = Refused)),
      checked(1, one.copy(destination = SearchLimited("scope"), assessment = Unavailable))
    )
    assertEquals((d.eligible, d.assessable, d.attempted), (5, 0, 0))
    assertEquals(d.rows.count(_._2 == NotAssessable), 5)
