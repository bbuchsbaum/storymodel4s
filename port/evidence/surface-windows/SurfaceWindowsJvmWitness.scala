package storymodel4s.features

import java.nio.file.{Files, Path}
import scala.jdk.CollectionConverters.*

import storymodel4s.core.*

/** Emits synthetic JVM evidence for production token-window reductions.
  *
  * Reads the admitted lexical-parity TSV fixture supplied through `surface.windows.fixture`, then
  * calls [[TokenTracks.measure]], [[SurfaceSequence.windows]], and [[Windowed]].
  */
object SurfaceWindowsJvmWitness:
  private val Revision = "6c9f157119e00bf4d7bd743232fb7002ee7eccaf"

  private final case class Run(
      id: String,
      plan: WindowPlan,
      reducer: ScalarReducer,
      missing: MissingValuePolicy,
      eligibility: Eligibility
  )

  private def fixture(path: String): (String, Vector[(String, Double)]) =
    val rows = Files.readAllLines(Path.of(path)).asScala.toVector.map(_.split("\\t", -1).toVector)
    val source = rows.collectFirst { case Vector("source", text) => text }.get
    val entries = rows.collect { case Vector("lexicon", form, value) => form -> value.toDouble }
    (source, entries)

  private def quote(value: String): String =
    "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  private def number(value: Double): String = java.lang.Double.toString(value)

  private def estimate(value: Estimate[Double]): String = value match
    case Estimate.Observed(v, _) => s"{\"state\":\"Observed\",\"value\":${number(v)}}"
    case Estimate.Missing(reason) => s"{\"state\":\"Missing\",\"reason\":${quote(reason.toString)}}"
    case Estimate.Ineligible => "{\"state\":\"Ineligible\"}"

  private def edge(policy: EdgePolicy): String = quote(policy.toString)

  private def basis(value: WindowBasis): String = quote(value.toString)

  private def eligibility(value: Eligibility): String = quote(value.toString)

  private def missing(value: MissingValuePolicy): String = value match
    case MissingValuePolicy.IgnoreMissing => quote("IgnoreMissing")
    case MissingValuePolicy.Fail => quote("Fail")
    case MissingValuePolicy.RequireMinCoverage(fraction) =>
      s"{\"RequireMinCoverage\":${number(fraction)}}"

  private def planJson(plan: WindowPlan): String =
    s"{\"basis\":${basis(plan.basis)},\"width\":${plan.width.value},\"step\":${plan.step.value},\"edgePolicy\":${edge(plan.edgePolicy)}}"

  private def rawObservationJson(
      index: Int,
      token: TokenView,
      text: String,
      lexical: Estimate[Double]
  ): String =
    s"{\"index\":$index,\"text\":${quote(text)},\"lexical\":${token.isLexical},\"lexicon\":${estimate(lexical)}}"

  private def runJson(
      run: Run,
      track: FeatureTrack[FeatureTarget.Token, Double],
      sequence: SurfaceSequence
  ): String =
    val reduced = Windowed(track, sequence, run.plan, run.reducer, run.missing, run.eligibility)
      .fold(e => throw new IllegalStateException(e.message), identity)
    val windows = sequence.windows(run.plan).toVector
    val outputs = reduced.observations.zip(windows).map { case (observation, window) =>
      val coverage = observation.coverage.getOrElse(Coverage.empty)
      s"{\"ordinal\":${window.ordinal},\"tokenRange\":{\"start\":${window.tokenRange.start.value},\"endExclusive\":${window.tokenRange.endExclusive.value}},\"lexicalTokenCount\":${window.lexicalTokenCount},\"complete\":${window.complete},\"padding\":${window.padding},\"coverage\":{\"eligible\":${coverage.eligible},\"observed\":${coverage.observed}},\"estimate\":${estimate(observation.estimate)}}"
    }.mkString("[", ",", "]")
    s"{\"id\":${quote(run.id)},\"plan\":${planJson(run.plan)},\"reducer\":${quote(run.reducer.toString)},\"missingPolicy\":${missing(run.missing)},\"eligibility\":${eligibility(run.eligibility)},\"windows\":$outputs}"

  def main(args: Array[String]): Unit =
    val fixturePath = sys.props.getOrElse("surface.windows.fixture", throw new IllegalArgumentException("surface.windows.fixture is required"))
    val (sourceText, rows) = fixture(fixturePath)
    val source = StorySource.fromText(sourceText).fold(e => throw new IllegalArgumentException(e.message), identity)
    val atlas = SurfaceAnalyzer.analyze(source)
    val sequence = SurfaceSequence(atlas)
    val lexicon = LexiconTable
      .of("surface-window-probe", "synthetic lexical parity fixture", Some("u"), rows)
      .fold(e => throw new IllegalArgumentException(e.message), identity)
    val raw = TokenTracks.measure(sequence, new LexiconMeasure(lexicon)).fold(e => throw new IllegalArgumentException(e.message), identity)
    val runs = Vector(
      Run("lexical-min-coverage", WindowPlan.words(2, 1, EdgePolicy.DropPartial), ScalarReducer.Mean, MissingValuePolicy.RequireMinCoverage(1.0), Eligibility.LexicalTokens),
      Run("lexical-sum-keep-partial", WindowPlan.words(3, 2, EdgePolicy.KeepPartial), ScalarReducer.Sum, MissingValuePolicy.IgnoreMissing, Eligibility.LexicalTokens),
      Run("lexical-mean-pad", WindowPlan.words(3, 2, EdgePolicy.Pad), ScalarReducer.Mean, MissingValuePolicy.IgnoreMissing, Eligibility.LexicalTokens),
      Run("lexical-mean-drop", WindowPlan.words(3, 2, EdgePolicy.DropPartial), ScalarReducer.Mean, MissingValuePolicy.IgnoreMissing, Eligibility.LexicalTokens),
      Run("all-tokens-mean-keep", WindowPlan.tokens(3, 2, EdgePolicy.KeepPartial), ScalarReducer.Mean, MissingValuePolicy.IgnoreMissing, Eligibility.AllTokens)
    )
    val rawJson = sequence.tokens.zipWithIndex.map { case (token, index) =>
      rawObservationJson(index, token, atlas.text(token.unit), raw.observations(index).estimate)
    }.mkString("[", ",", "]")
    val input = rows.map { case (form, value) => s"${quote(form)}:${number(value)}" }.mkString("{", ",", "}")
    println(
      s"{\"schema\":\"storymodel4s/surface-windows-jvm-witness/v1\",\"referenceSha\":${quote(Revision)},\"source\":${quote(sourceText)},\"lexiconInput\":$input,\"tokens\":$rawJson,\"runs\":${runs.map(runJson(_, raw, sequence)).mkString("[", ",", "]")}}"
    )
