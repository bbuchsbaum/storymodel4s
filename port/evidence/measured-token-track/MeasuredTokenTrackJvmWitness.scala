package storymodel4s.features

import java.nio.file.{Files, Path}
import scala.jdk.CollectionConverters.*

import storymodel4s.core.*

/** Executes production sparse raw-track windowing and weighted reduction on admitted synthetic text. */
object MeasuredTokenTrackJvmWitness:
  private val Revision = "323f67fac945d96ea8d91a368cf2eec19d978feb"

  private def fixture(path: String): String =
    Files.readAllLines(Path.of(path)).asScala.toVector.collectFirst {
      case row if row.startsWith("source\t") => row.drop("source\t".length)
    }.get

  private def quote(value: String): String =
    "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  private def number(value: Double): String = java.lang.Double.toString(value)

  private def estimate(value: Estimate[Double]): String = value match
    case Estimate.Observed(v, _) => s"{\"state\":\"Observed\",\"value\":${number(v)}}"
    case Estimate.Missing(reason) => s"{\"state\":\"Missing\",\"reason\":${quote(reason.toString)}}"
    case Estimate.Ineligible => "{\"state\":\"Ineligible\"}"

  private def rawInputJson(
      track: FeatureTrack[FeatureTarget.Token, Double],
      sequence: SurfaceSequence
  ): String =
    sequence.tokens.indices.map { ordinal =>
      track.get(FeatureTarget.Token(TokenIndex.unsafe(ordinal))) match
        case Some(value) => s"{\"ordinal\":$ordinal,\"estimate\":${estimate(value)}}"
        case None        => s"{\"ordinal\":$ordinal,\"status\":\"Omitted\"}"
    }.mkString("[", ",", "]")

  private def windowsJson(
      track: FeatureTrack[FeatureTarget.Token, Double],
      sequence: SurfaceSequence,
      eligibility: Eligibility
  ): String =
    val plan = WindowPlan.tokens(6, 6, EdgePolicy.DropPartial)
    val output = Windowed(track, sequence, plan, ScalarReducer.Mean, MissingValuePolicy.IgnoreMissing, eligibility)
      .fold(e => throw new IllegalStateException(e.message), identity)
      .observations
      .head
    val coverage = output.coverage.getOrElse(Coverage.empty)
    val range = output.target.range
    s"{\"eligibility\":${quote(eligibility.toString)},\"plan\":{\"basis\":\"AllTokens\",\"width\":6,\"step\":6,\"edgePolicy\":\"DropPartial\"},\"tokenRange\":{\"start\":${range.start.value},\"endExclusive\":${range.endExclusive.value}},\"coverage\":{\"eligible\":${coverage.eligible},\"observed\":${coverage.observed}},\"estimate\":${estimate(output.estimate)}}"

  private def lexicalAxisJson(
      track: FeatureTrack[FeatureTarget.Token, Double],
      sequence: SurfaceSequence
  ): String =
    val plan = WindowPlan.words(4, 4, EdgePolicy.DropPartial)
    val output = Windowed(track, sequence, plan, ScalarReducer.Mean, MissingValuePolicy.IgnoreMissing)
      .fold(e => throw new IllegalStateException(e.message), identity)
      .observations
      .head
    val coverage = output.coverage.getOrElse(Coverage.empty)
    val range = output.target.range
    s"{\"plan\":{\"basis\":\"LexicalTokens\",\"width\":4,\"step\":4,\"edgePolicy\":\"DropPartial\"},\"tokenRange\":{\"start\":${range.start.value},\"endExclusive\":${range.endExclusive.value}},\"coverage\":{\"eligible\":${coverage.eligible},\"observed\":${coverage.observed}},\"estimate\":${estimate(output.estimate)}}"

  private def weightedJson(samples: Vector[Sample[Double]]): String =
    val (result, coverage) = Reduction
      .reduce(samples, WindowReducer.scalar(ScalarReducer.WeightedMean), MissingValuePolicy.IgnoreMissing)
      .fold(e => throw new IllegalStateException(e.message), identity)
    val inputs = samples.map(s => s"{\"position\":${s.position},\"value\":${estimate(s.estimate)},\"weight\":${number(s.weight)}}").mkString("[", ",", "]")
    s"{\"samples\":$inputs,\"coverage\":{\"eligible\":${coverage.eligible},\"observed\":${coverage.observed}},\"result\":${estimate(result)}}"

  def main(args: Array[String]): Unit =
    val fixturePath = sys.props.getOrElse("measured.token.track.fixture", throw new IllegalArgumentException("measured.token.track.fixture is required"))
    val sourceText = fixture(fixturePath)
    val source = StorySource.fromText(sourceText).fold(e => throw new IllegalArgumentException(e.message), identity)
    val atlas = SurfaceAnalyzer.analyze(source)
    val sequence = SurfaceSequence(atlas)
    val space: FeatureSpace[Double] = FeatureSpace(
      FeatureSpaceId.unsafe("measured-token-track-jvm-witness"),
      "synthetic externally measured token values",
      FeatureValueSchema.Scalar(Some("u")),
      Some("u"),
      Fingerprint.unsafe("witness:measured-token-track"),
      normalized = false
    )
    val observations: Vector[FeatureObservation[FeatureTarget.Token, Double]] = Vector(
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(0)), Estimate.observed(1.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(1)), Estimate.observed(3.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(2)), Estimate.missing(MissingReason.NotInLexicon), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(4)), Estimate.observed(10.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(5)), Estimate.Ineligible, None, None)
    )
    val track = FeatureTrack.raw(
      space,
      observations,
      TrackProvenance(Provenance.deterministic("witness", Checksum.ofText("measured-token-track")), Some(source.canonicalChecksum))
    )
    val tokens = sequence.tokens.zipWithIndex.map { case (token, ordinal) =>
      s"{\"ordinal\":$ordinal,\"text\":${quote(atlas.text(token.unit))},\"start\":${token.span.start},\"endExclusive\":${token.span.endExclusive},\"lexical\":${token.isLexical}}"
    }.mkString("[", ",", "]")
    val nonuniform = weightedJson(Vector(Sample(0, Estimate.observed(1.0), 1.0), Sample(1, Estimate.observed(3.0), 3.0)))
    val zero = weightedJson(Vector(Sample(0, Estimate.observed(1.0), 0.0), Sample(1, Estimate.observed(3.0), 0.0)))
    println(
      s"{\"schema\":\"storymodel4s/measured-token-track-jvm-witness/v1\",\"referenceSha\":${quote(Revision)},\"source\":${quote(sourceText)},\"tokens\":$tokens,\"sparseInput\":${rawInputJson(track, sequence)},\"windows\":[${windowsJson(track, sequence, Eligibility.LexicalTokens)},${windowsJson(track, sequence, Eligibility.AllTokens)},${lexicalAxisJson(track, sequence)}],\"weightedMean\":{\"nonuniform\":$nonuniform,\"zeroWeights\":$zero}}"
    )
