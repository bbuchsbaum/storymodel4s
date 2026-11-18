package storymodel4s.features

import java.nio.file.{Files, Path}
import scala.jdk.CollectionConverters.*

import storymodel4s.core.*

/** Executes production narrative windows over ordered, overlapping situation supports. */
object NarrativeWindowsJvmWitness:
  private val Revision = "4ec2f096b42624bdf66b82d0afb4678b0cccb7cd"

  private def fixture(path: String): String =
    Files.readAllLines(Path.of(path)).asScala.toVector.collectFirst {
      case row if row.startsWith("source\t") => row.drop("source\t".length)
    }.get

  private def quote(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""
  private def number(x: Double): String = java.lang.Double.toString(x)
  private def spans(s: SpanSet): String =
    s.spans.toVector.map(x => s"{\"start\":${x.start},\"endExclusive\":${x.endExclusive}}").mkString("[", ",", "]")
  private def estimate(e: Estimate[Double]): String = e match
    case Estimate.Observed(x, _) => s"{\"state\":\"Observed\",\"value\":${number(x)}}"
    case Estimate.Missing(r)     => s"{\"state\":\"Missing\",\"reason\":${quote(r.toString)}}"
    case Estimate.Ineligible     => "{\"state\":\"Ineligible\"}"
  private def support(a: Int, b: Int): SpanSet = SpanSet.one(TextSpan.unsafe(a, b))

  private def outputJson(
      id: String,
      basisName: String,
      track: FeatureTrack[FeatureTarget.Token, Double],
      sequence: SurfaceSequence,
      basis: NarrativeBasis[FeatureTarget.Situation],
      plan: NarrativeWindowPlan,
      reducer: ScalarReducer
  ): String =
    val out = Windowed
      .overBasis(track, sequence, basis, plan, reducer, MissingValuePolicy.IgnoreMissing)
      .fold(e => throw new IllegalStateException(e.message), identity)
    val ordinal = basis.targets.zipWithIndex.toMap
    val rows = out.observations.map { o =>
      val coverage = o.coverage.getOrElse(Coverage.empty)
      val rendered = o.support.fold("null")(spans)
      s"{\"target\":${quote(o.target.id.value)},\"basisOrdinal\":${ordinal(o.target)},\"outputSupport\":$rendered,\"coverage\":{\"eligible\":${coverage.eligible},\"observed\":${coverage.observed}},\"estimate\":${estimate(o.estimate)}}"
    }.mkString("[", ",", "]")
    s"{\"id\":${quote(id)},\"basis\":${quote(basisName)},\"recipe\":{\"halfWidth\":${plan.halfWidth},\"reducer\":${quote(reducer.toString)}},\"outputs\":$rows}"

  def main(args: Array[String]): Unit =
    val sourceText = fixture(sys.props("evidence.narrative.fixture"))
    val source = StorySource.fromText(sourceText).fold(e => throw new IllegalArgumentException(e.message), identity)
    val atlas = SurfaceAnalyzer.analyze(source)
    val sequence = SurfaceSequence(atlas)
    val space: FeatureSpace[Double] = FeatureSpace(
      FeatureSpaceId.unsafe("narrative-windows-jvm-witness"),
      "synthetic raw scalar readings",
      FeatureValueSchema.Scalar(Some("u")),
      Some("u"),
      Fingerprint.unsafe("witness:narrative-windows"),
      normalized = false
    )
    val readings: Vector[FeatureObservation[FeatureTarget.Token, Double]] = Vector(
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(0)), Estimate.observed(1.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(1)), Estimate.observed(3.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(2)), Estimate.missing(MissingReason.NotInLexicon), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(3)), Estimate.observed(9.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(4)), Estimate.observed(10.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(5)), Estimate.Ineligible, None, None)
    )
    val track: FeatureTrack[FeatureTarget.Token, Double] = FeatureTrack.raw(
      space,
      readings,
      TrackProvenance(Provenance.deterministic("witness", Checksum.ofText("narrative-windows")), Some(source.canonicalChecksum))
    )
    val ids = Vector("zeta-first", "omega-middle", "alpha-last").map(SituationId.unsafe)
    val sharedSupports = Map(
      ids(0) -> support(0, 5),
      ids(1) -> support(3, 9),
      ids(2) -> support(10, 12)
    )
    val gapSupports = Map(
      ids(0) -> support(0, 2),
      ids(1) -> support(6, 9),
      ids(2) -> support(10, 12)
    )
    def basis(supports: Map[SituationId, SpanSet]): NarrativeBasis[FeatureTarget.Situation] =
      NarrativeBasis.situations(ids, SupportResolver(sequence, situation = supports.get)).fold(
        e => throw new IllegalStateException(e.message),
        identity
      )
    val shared = basis(sharedSupports)
    val gap = basis(gapSupports)
    val tokenJson = sequence.tokens.zipWithIndex.map { case (t, i) =>
      val e = track.get(FeatureTarget.Token(TokenIndex.unsafe(i))).get
      s"{\"ordinal\":$i,\"text\":${quote(atlas.text(t.unit))},\"start\":${t.span.start},\"endExclusive\":${t.span.endExclusive},\"lexical\":${t.isLexical},\"reading\":${estimate(e)}}"
    }.mkString("[", ",", "]")
    def basisJson(name: String, b: NarrativeBasis[FeatureTarget.Situation]): String =
      b.units.zipWithIndex.map { case ((target, sup), i) =>
        s"{\"ordinal\":$i,\"target\":${quote(target.id.value)},\"support\":${spans(sup)}}"
      }.mkString(s"{\"name\":${quote(name)},\"units\":[", ",", "]}")
    val one = NarrativeWindowPlan.of(1).toOption.get
    val runs = Vector(
      outputJson("shared-mean", "shared", track, sequence, shared, one, ScalarReducer.Mean),
      outputJson("shared-slope", "shared", track, sequence, shared, one, ScalarReducer.Slope),
      outputJson("shared-rectangular", "shared", track, sequence, shared, one, ScalarReducer.Kernel(KernelShape.Rectangular(1.0))),
      outputJson("shared-triangular", "shared", track, sequence, shared, one, ScalarReducer.Kernel(KernelShape.Triangular(2.0))),
      outputJson("shared-gaussian", "shared", track, sequence, shared, one, ScalarReducer.Kernel(KernelShape.Gaussian(1.0))),
      outputJson("gap-point-tie", "gap", track, sequence, gap, one, ScalarReducer.Kernel(KernelShape.Gaussian(0.0))),
      outputJson("gap-narrow-gaussian", "gap", track, sequence, gap, one, ScalarReducer.Kernel(KernelShape.Gaussian(0.01))),
      outputJson("gap-compact", "gap", track, sequence, gap, one, ScalarReducer.Kernel(KernelShape.Rectangular(0.5)))
    ).mkString("[", ",", "]")
    println(s"{\"schema\":\"storymodel4s/narrative-windows-jvm-witness/v1\",\"referenceSha\":${quote(Revision)},\"source\":${quote(sourceText)},\"tokens\":$tokenJson,\"bases\":[${basisJson("shared", shared)},${basisJson("gap", gap)}],\"runs\":$runs}")
