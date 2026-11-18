package storymodel4s.features

import java.nio.file.{Files, Path}
import scala.jdk.CollectionConverters.*

import storymodel4s.core.*

/** Executes production Aggregate.overTargets over synthetic discontinuous token supports. */
object AggregateEvidenceFeaturesJvmWitness:
  private val Revision = "caa2c5cd7c4cf83845e03f1014ca4bec63352d50"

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

  private def support(parts: (Int, Int)*): SpanSet =
    SpanSet.unsafe(parts.map { case (start, end) => SpanRef(TextSpan.unsafe(start, end)) }*)

  private def spans(value: SpanSet): String =
    value.spans.toVector.map(s => s"{\"start\":${s.start},\"endExclusive\":${s.endExclusive}}")
      .mkString("[", ",", "]")

  private def aggregateJson(
      label: String,
      track: FeatureTrack[FeatureTarget.Token, Double],
      sequence: SurfaceSequence,
      targets: Vector[(FeatureTarget.Situation, SpanSet)],
      reducer: ScalarReducer,
      lexicalOnly: Boolean
  ): String =
    val output = Aggregate
      .overTargets(track, sequence, TargetFamily.Situation, targets, reducer, MissingValuePolicy.IgnoreMissing, lexicalOnly)
      .fold(e => throw new IllegalStateException(e.message), identity)
    val rows = output.observations.map { observation =>
      val coverage = observation.coverage.getOrElse(Coverage.empty)
      val original = targets.find(_._1 == observation.target).get._2
      val produced = observation.support.fold("null")(spans)
      s"{\"target\":${quote(observation.target.id.value)},\"originalSupport\":${spans(original)},\"outputSupport\":$produced,\"coverage\":{\"eligible\":${coverage.eligible},\"observed\":${coverage.observed}},\"estimate\":${estimate(observation.estimate)}}"
    }.mkString("[", ",", "]")
    s"{\"id\":${quote(label)},\"reducer\":${quote(reducer.toString)},\"eligibility\":${quote(if lexicalOnly then "LexicalTokens" else "AllTokens")},\"outputs\":$rows}"

  def main(args: Array[String]): Unit =
    val fixturePath = sys.props.getOrElse("evidence.features.fixture", throw new IllegalArgumentException("evidence.features.fixture is required"))
    val sourceText = fixture(fixturePath)
    val source = StorySource.fromText(sourceText).fold(e => throw new IllegalArgumentException(e.message), identity)
    val atlas = SurfaceAnalyzer.analyze(source)
    val sequence = SurfaceSequence(atlas)
    val space: FeatureSpace[Double] = FeatureSpace(
      FeatureSpaceId.unsafe("aggregate-evidence-features-jvm-witness"),
      "synthetic externally measured values",
      FeatureValueSchema.Scalar(Some("u")),
      Some("u"),
      Fingerprint.unsafe("witness:aggregate-evidence-features"),
      normalized = false
    )
    val observations: Vector[FeatureObservation[FeatureTarget.Token, Double]] = Vector(
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(0)), Estimate.observed(1.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(1)), Estimate.observed(3.0), None, None),
      FeatureObservation(
        FeatureTarget.Token(TokenIndex.unsafe(2)),
        Estimate.missing(MissingReason.NotInLexicon),
        None,
        None
      ),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(3)), Estimate.observed(9.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(4)), Estimate.observed(10.0), None, None),
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(5)), Estimate.Ineligible, None, None)
    )
    val track: FeatureTrack[FeatureTarget.Token, Double] = FeatureTrack.raw(
      space,
      observations,
      TrackProvenance(Provenance.deterministic("witness", Checksum.ofText("aggregate-evidence-features")), Some(source.canonicalChecksum))
    )
    val targets: Vector[(FeatureTarget.Situation, SpanSet)] = Vector(
      FeatureTarget.Situation(SituationId.unsafe("split")) -> support(0 -> 1, 1 -> 2),
      FeatureTarget.Situation(SituationId.unsafe("numeric-split")) -> support(6 -> 7, 8 -> 9),
      FeatureTarget.Situation(SituationId.unsafe("gap")) -> support(0 -> 2, 10 -> 12),
      FeatureTarget.Situation(SituationId.unsafe("empty-space")) -> support(2 -> 3),
      FeatureTarget.Situation(SituationId.unsafe("nonlexical")) -> support(13 -> 14)
    )
    val tokens = sequence.tokens.zipWithIndex.map { case (token, ordinal) =>
      val reading = track.get(FeatureTarget.Token(TokenIndex.unsafe(ordinal))).getOrElse(Estimate.missing(MissingReason.Unknown))
      s"{\"ordinal\":$ordinal,\"text\":${quote(atlas.text(token.unit))},\"start\":${token.span.start},\"endExclusive\":${token.span.endExclusive},\"lexical\":${token.isLexical},\"reading\":${estimate(reading)}}"
    }.mkString("[", ",", "]")
    val targetJson = targets.map { case (target, sup) => s"{\"id\":${quote(target.id.value)},\"support\":${spans(sup)}}" }.mkString("[", ",", "]")
    val runs = Vector(
      aggregateJson("mean-lexical", track, sequence, targets, ScalarReducer.Mean, lexicalOnly = true),
      aggregateJson("mean-all", track, sequence, targets, ScalarReducer.Mean, lexicalOnly = false),
      aggregateJson("slope-lexical", track, sequence, targets, ScalarReducer.Slope, lexicalOnly = true)
    ).mkString("[", ",", "]")
    println(s"{\"schema\":\"storymodel4s/aggregate-evidence-features-jvm-witness/v1\",\"referenceSha\":${quote(Revision)},\"source\":${quote(sourceText)},\"tokens\":$tokens,\"targets\":$targetJson,\"aggregates\":$runs}")
