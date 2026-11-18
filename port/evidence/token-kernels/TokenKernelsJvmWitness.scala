package storymodel4s.features

import java.nio.file.{Files, Path}
import scala.jdk.CollectionConverters.*
import storymodel4s.core.*

/** Receipts for production token-axis kernel reductions. */
object TokenKernelsJvmWitness:
  private val Revision = "bf6f571592f208064d65dc1f4c53bcaa5cf04d01"
  private def q(s: String) = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\""
  private def est(x: Estimate[Double]): String = x match
    case Estimate.Observed(v, _) => s"{\"state\":\"Observed\",\"value\":$v}"
    case Estimate.Missing(r) => s"{\"state\":\"Missing\",\"reason\":${q(r.toString)}}"
    case Estimate.Ineligible => "{\"state\":\"Ineligible\"}"
  private def spans(s: SpanSet) = s.spans.toVector.map(x => s"{\"start\":${x.start},\"endExclusive\":${x.endExclusive}}").mkString("[",",","]")
  private def plan(width: Int, step: Int, basis: WindowBasis, edge: EdgePolicy) = WindowPlan(PositiveInt.unsafe(width), PositiveInt.unsafe(step), basis, edge)
  private def render(id: String, p: WindowPlan, eligibility: Eligibility, reducer: ScalarReducer, track: FeatureTrack[FeatureTarget.Token, Double], seq: SurfaceSequence): String =
    val out = Windowed(track, seq, p, reducer, MissingValuePolicy.IgnoreMissing, eligibility).toOption.get
    val shape = reducer match
      case ScalarReducer.Kernel(k) => k.name
      case _ => "scalar"
    val bandwidth = reducer match
      case ScalarReducer.Kernel(k) => k.bw.toString
      case _ => "null"
    val rows = out.observations.map { o =>
      val r = o.target.asInstanceOf[FeatureTarget.Window].range
      val c = o.coverage.get
      s"{\"tokenRange\":{\"start\":${r.start.value},\"endExclusive\":${r.endExclusive.value}},\"support\":${spans(o.support.get)},\"coverage\":{\"eligible\":${c.eligible},\"observed\":${c.observed}},\"estimate\":${est(o.estimate)}}"
    }.mkString("[",",","]")
    s"{\"id\":${q(id)},\"recipe\":{\"shape\":${q(shape)},\"bandwidth\":$bandwidth,\"basis\":${q(p.basis.toString)},\"eligibility\":${q(eligibility.toString)},\"edge\":${q(p.edgePolicy.toString)},\"width\":${p.width.value},\"step\":${p.step.value}},\"rows\":$rows}"
  def main(args: Array[String]): Unit =
    val base = Files.readAllLines(Path.of(sys.props("evidence.kernel.fixture"))).asScala.collectFirst { case r if r.startsWith("source\t") => r.drop(7) }.get
    val source = StorySource.fromText(base).toOption.get
    val atlas = SurfaceAnalyzer.analyze(source); val seq = SurfaceSequence(atlas)
    val space = FeatureSpace[Double](FeatureSpaceId.unsafe("token-kernels-jvm-witness"), "raw", FeatureValueSchema.Scalar(None), None, Fingerprint.unsafe("witness:token-kernels"), false)
    val values = Vector(1.0, 7.0, Double.NaN, 13.0, 19.0, 23.0)
    val obs: Vector[FeatureObservation[FeatureTarget.Token, Double]] = seq.tokens.indices.toVector.map { i =>
      val x = values(i); FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(i)), if x.isNaN then Estimate.missing(MissingReason.NotInLexicon) else Estimate.observed(x), None, None)
    }
    val track = FeatureTrack.raw(space, obs, TrackProvenance(Provenance.deterministic("witness", Checksum.ofText(base)), Some(source.canonicalChecksum)))
    val tokens = seq.tokens.zipWithIndex.map { case (t,i) => s"{\"ordinal\":$i,\"text\":${q(atlas.text(t.unit))},\"start\":${t.span.start},\"endExclusive\":${t.span.endExclusive},\"lexical\":${t.isLexical},\"reading\":${est(track.get(FeatureTarget.Token(TokenIndex.unsafe(i))).get)}}" }.mkString("[",",","]")
    val cases = Vector(
      render("odd-lexical", plan(3,1,WindowBasis.LexicalTokens,EdgePolicy.KeepPartial), Eligibility.LexicalTokens, ScalarReducer.Kernel(KernelShape.Triangular(1.0)), track, seq),
      render("even-all", plan(2,1,WindowBasis.AllTokens,EdgePolicy.KeepPartial), Eligibility.AllTokens, ScalarReducer.Kernel(KernelShape.Rectangular(0.5)), track, seq),
      render("zero-tie", plan(3,1,WindowBasis.AllTokens,EdgePolicy.KeepPartial), Eligibility.AllTokens, ScalarReducer.Kernel(KernelShape.Gaussian(0.0)), track, seq),
      render("tiny-gaussian", plan(3,1,WindowBasis.AllTokens,EdgePolicy.KeepPartial), Eligibility.AllTokens, ScalarReducer.Kernel(KernelShape.Gaussian(0.01)), track, seq),
      render("normal-gaussian", plan(4,1,WindowBasis.AllTokens,EdgePolicy.KeepPartial), Eligibility.AllTokens, ScalarReducer.Kernel(KernelShape.Gaussian(1.25)), track, seq),
      render("pad", plan(3,2,WindowBasis.AllTokens,EdgePolicy.Pad), Eligibility.LexicalTokens, ScalarReducer.Kernel(KernelShape.Rectangular(1.0)), track, seq)
    ).mkString("[",",","]")
    println(s"{\"schema\":\"storymodel4s/token-kernels-jvm-witness/v1\",\"referenceSha\":${q(Revision)},\"source\":${q(base)},\"tokens\":$tokens,\"cases\":$cases}")
