package storymodel4s.interview

import cats.data.NonEmptyVector

import storymodel4s.core.*
import storymodel4s.features.{Estimate, MissingReason, ScoreEstimate}
import storymodel4s.interview.scoring.*
import storymodel4s.recall.*
import storymodel4s.story.ModelStatus

/** Emits synthetic, pinned-JVM evidence for the production traditional AI scorer.
  *
  * Copy this file to `interview/src/test/scala/storymodel4s/interview/` in a clean clone at the
  * recorded revision, then run it as documented beside the captured JSON. Inputs deliberately use
  * abstract tokens only; the scorer receives a fully validated [[InterviewModel]], not a port or
  * reimplementation.
  */
object InterviewTraditionalScoringJvmWitness:
  private final case class DetailInput(
      id: String,
      mass: ScoreEstimate,
      phase: InterviewPhase,
      address: Vector[(MemoryAddress, Double)],
      facets: Vector[(DetailFacet, Double)]
  )

  private final case class Case(id: String, policy: AiScoringPolicy, details: Vector[DetailInput])

  private val target = EpisodeModel.hypothesized(
    EpisodeId.unsafe("target"),
    EpisodeScope.TargetSpecific,
    Vector.empty,
    Set.empty,
    Set.empty,
    Vector.empty,
    Vector.empty,
    None
  )
  private val other = EpisodeModel.hypothesized(
    EpisodeId.unsafe("other"),
    EpisodeScope.OtherSpecific,
    Vector.empty,
    Set.empty,
    Set.empty,
    Vector.empty,
    Vector.empty,
    None
  )
  private val extended = EpisodeModel.hypothesized(
    EpisodeId.unsafe("extended"),
    EpisodeScope.Extended,
    Vector.empty,
    Set.empty,
    Set.empty,
    Vector.empty,
    Vector.empty,
    None
  )

  private val targetAddress = MemoryAddress.Episode(target.id, EpisodeScope.TargetSpecific)
  private val otherAddress = MemoryAddress.Episode(other.id, EpisodeScope.OtherSpecific)
  private val extendedAddress = MemoryAddress.Episode(extended.id, EpisodeScope.Extended)
  private val repetition = MemoryAddress.Discourse(InterviewDiscourseFunction.Repetition(DetailId.unsafe("prior")))

  private def input(
      id: String,
      mass: Double,
      phase: InterviewPhase,
      address: (MemoryAddress, Double)*
  )(facets: (DetailFacet, Double)*): DetailInput =
    DetailInput(id, Estimate.observed(mass), phase, address.toVector, facets.toVector)

  private def missingInput(
      id: String,
      phase: InterviewPhase,
      address: (MemoryAddress, Double)*
  )(facets: (DetailFacet, Double)*): DetailInput =
    DetailInput(
      id,
      Estimate.missing(MissingReason.ProviderAbstained),
      phase,
      address.toVector,
      facets.toVector
    )

  private val standard = AiScoringPolicy.Standard
  private val ignore = standard.copy(repetitionRule = RepetitionRule.Ignore)
  private val modal = standard.copy(hardCountRule = HardCountRule.ArgmaxAddress)

  private val cases = Vector(
    Case(
      "mixed-target-unresolved",
      standard,
      Vector(
        input("d0", 2.0, InterviewPhase.FreeRecall, targetAddress -> 0.5, MemoryAddress.Unresolved -> 0.5)(
          DetailFacet.Event -> 1.0
        ),
        input("d1", 1.0, InterviewPhase.GeneralProbe, targetAddress -> 1.0)(
          DetailFacet.Place -> 0.25,
          DetailFacet.Perceptual -> 0.75
        )
      )
    ),
    Case(
      "other-and-semantic",
      standard,
      Vector(
        input("d0", 1.0, InterviewPhase.FreeRecall, otherAddress -> 1.0)(DetailFacet.Event -> 1.0),
        input("d1", 3.0, InterviewPhase.SpecificProbe, MemoryAddress.GeneralKnowledge -> 1.0)(
          DetailFacet.Other -> 1.0
        ),
        input("d2", 2.0, InterviewPhase.SpecificProbe, extendedAddress -> 1.0)(
          DetailFacet.Time -> 1.0
        )
      )
    ),
    Case(
      "ignored-repetition",
      ignore,
      Vector(
        input("d0", 2.0, InterviewPhase.FreeRecall, repetition -> 1.0)(DetailFacet.Event -> 1.0),
        input("d1", 4.0, InterviewPhase.FreeRecall, repetition -> 0.25, MemoryAddress.GeneralKnowledge -> 0.75)(
          DetailFacet.Event -> 1.0
        )
      )
    ),
    Case(
      "pure-unresolved",
      standard,
      Vector(input("d0", 3.0, InterviewPhase.FreeRecall, MemoryAddress.Unresolved -> 1.0)(DetailFacet.Event -> 1.0))
    ),
    Case(
      "observed-zero-modal-hard",
      modal,
      Vector(input("d0", 0.0, InterviewPhase.GeneralProbe, targetAddress -> 1.0)(DetailFacet.Event -> 1.0))
    ),
    Case("empty", standard, Vector.empty),
    Case(
      "tiny-target-complementary-unresolved",
      standard,
      Vector(
        input("d0", 1e-18, InterviewPhase.FreeRecall, targetAddress -> 0.5, MemoryAddress.Unresolved -> 0.5)(
          DetailFacet.ThoughtEmotion -> 1.0
        )
      )
    ),
    Case(
      "tiny-target-address-ordinary-count",
      standard,
      Vector(
        input(
          "d0",
          1.0,
          InterviewPhase.FreeRecall,
          targetAddress -> 1e-18,
          MemoryAddress.Unresolved -> 1.0
        )(DetailFacet.Event -> 1.0)
      )
    ),
    Case(
      "missing-count-mass",
      standard,
      Vector(
        missingInput("d0", InterviewPhase.GeneralProbe, targetAddress -> 1.0)(
          DetailFacet.Event -> 1.0
        )
      )
    )
  )

  private def source: (InterviewSource, RecallGraph[RecallGraphStatus.Checked], Detail) =
    val text = "AA."
    val story = StorySource.fromText(text).fold(e => throw new IllegalArgumentException(e.message), identity)
    val participant = SpeakerId.unsafe("p")
    val turn = TranscriptTurn(
      TurnId.unsafe("t"),
      participant,
      SpanSet.one(TextSpan.unsafe(0, text.length)),
      None,
      Some(InterviewPhase.FreeRecall),
      None
    )
    val atlas = TranscriptAtlas.unsafe(
      SurfaceAnalyzer.analyze(story),
      Vector(turn),
      Map(participant -> SpeakerRole.Participant)
    )
    val interview = InterviewSource.unsafe(atlas, Cue("AA", None, None), Vector.empty, None)
    val recall = InterviewSegmenter.segment(interview).graph
    val seed = AtomProjection.fromUnit(recall.ordered.head, turn.id).head
    (interview, recall, seed)

  private def meta(d: Detail): ClaimMeta =
    ClaimMeta.unsafe(
      ClaimId.unsafe(s"claim:${d.id.value}"),
      EpistemicStatus.Hypothesized,
      Credence.unsafeRaw(0.5, ScorerId.unsafe("witness")),
      NonEmptyVector.one(
        Evidence(
          EvidenceId.unsafe(s"evidence:${d.id.value}"),
          Some(d.support),
          Set.empty,
          Fingerprint.unsafe("synthetic"),
          StageId.unsafe("witness")
        )
      ),
      Provenance.deterministic("witness", Checksum.ofText("traditional-scoring"))
    )

  private def model(c: Case): InterviewModel[ModelStatus.Validated] =
    val (interview, recall, seed) = source
    val assessments = c.details.map { in =>
      val detail = seed.copy(id = DetailId.unsafe(in.id), expectedCountMass = in.mass)
      DetailAssessment(
        detail,
        Distribution.unsafe(in.address*),
        Distribution.unsafe(in.facets*),
        Estimate.observed(0.5),
        ExperientialEvidence.none,
        EpistemicStatus.Hypothesized,
        PromptContext(in.phase, None),
        None,
        meta(detail)
      )
    }
    InterviewModel
      .validate(
        InterviewModel.draft(
          interview,
          recall,
          assessments.map(_.detail),
          assessments,
          Some(target),
          Vector.empty,
          Vector(other, extended),
          ClaimLedger.empty
        )
      )
      .fold(e => throw new IllegalStateException(e.toString), identity)

  private def quote(s: String): String =
    "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  private def number(d: Double): String =
    if d == 0.0 then "0.0" else java.lang.Double.toString(d)

  private def phase(p: InterviewPhase): String = quote(p.toString)

  private def address(a: MemoryAddress): String = a match
    case MemoryAddress.Episode(_, scope) => s"{\"kind\":\"Episode\",\"scope\":${quote(scope.toString)}}"
    case MemoryAddress.PersonalKnowledge(kind) => s"{\"kind\":\"PersonalKnowledge\",\"personalKind\":${quote(kind.toString)}}"
    case MemoryAddress.GeneralKnowledge => "{\"kind\":\"GeneralKnowledge\"}"
    case MemoryAddress.Discourse(InterviewDiscourseFunction.Repetition(_)) => "{\"kind\":\"Repetition\"}"
    case MemoryAddress.Discourse(function) => s"{\"kind\":\"Discourse\",\"function\":${quote(function.toString)}}"
    case MemoryAddress.Unresolved => "{\"kind\":\"Unresolved\"}"

  private def inputJson(d: DetailInput): String =
    val addresses = d.address.map { case (a, w) => s"{\"address\":${address(a)},\"weight\":${number(w)}}" }.mkString("[", ",", "]")
    val facets = d.facets.map { case (f, w) => s"{\"facet\":${quote(f.toString)},\"weight\":${number(w)}}" }.mkString("[", ",", "]")
    val mass = d.mass match
      case Estimate.Observed(value, _) => s"{\"state\":\"Observed\",\"value\":${number(value)}}"
      case Estimate.Missing(reason)   => s"{\"state\":\"Missing\",\"reason\":${quote(reason.toString)}}"
      case Estimate.Ineligible        => "{\"state\":\"Ineligible\"}"
    s"{\"id\":${quote(d.id)},\"mass\":$mass,\"phase\":${phase(d.phase)},\"address\":$addresses,\"facets\":$facets}"

  private def expectedJson(e: ExpectedCount): String =
    s"{\"point\":${number(e.point)},\"low\":${number(e.interval.low)},\"high\":${number(e.interval.high)}}"

  private def categoriesJson(expected: Map[AiCategory, ExpectedCount], hard: Map[AiCategory, Int]): String =
    AiCategory.values.map { category =>
      s"${quote(category.toString)}:{\"expected\":${expectedJson(expected(category))},\"hard\":${hard(category)}}"
    }.mkString("{", ",", "}")

  private def byPhaseJson(c: Case): String =
    c.details.map(_.phase).distinct.sortBy(_.toString).map { p =>
      // AiCompatibleScores exposes per-phase expectations, but its hard counts are pooled. Score
      // the same validated construction restricted to this phase so the evidence records both
      // production hard-count rules at the phase grain without reimplementing either rule.
      val phaseCase = c.copy(details = c.details.filter(_.phase == p))
      val phaseScores = TraditionalScoring.score(model(phaseCase), c.policy)
      s"${phase(p)}:${categoriesJson(phaseScores.expected, phaseScores.hard)}"
    }.mkString("{", ",", "}")

  private def outputJson(c: Case, scores: AiCompatibleScores): String =
    val ratio = scores.internalRatio.valueIgnoringResolution.fold("null")(number)
    val coverage = scores.coverage
    val resolution = scores.resolution
    val exclusions = resolution.excludedBy.toVector.sortBy(_._1.toString).map { case (cause, mass) =>
      s"${quote(cause.toString)}:${number(mass)}"
    }.mkString("{", ",", "}")
    s"{\"categories\":${categoriesJson(scores.expected, scores.hard)},\"byPhase\":${byPhaseJson(c)},\"ratio\":$ratio,\"coverage\":{\"eligible\":${coverage.eligible},\"observed\":${coverage.observed}},\"placement\":{\"resolved\":${number(resolution.resolved)},\"unresolved\":${number(resolution.unresolved)},\"excluded\":${number(resolution.excluded)},\"excludedBy\":$exclusions}}"

  private def policyJson(p: AiScoringPolicy): String =
    s"{\"version\":${quote(p.version)},\"repetitionRule\":${quote(p.repetitionRule.toString)},\"phaseHandling\":${quote(p.phaseHandling.toString)},\"hardCountRule\":${quote(p.hardCountRule.toString)}}"

  private def caseJson(c: Case): String =
    val scores = TraditionalScoring.score(model(c), c.policy)
    s"{\"id\":${quote(c.id)},\"policy\":${policyJson(c.policy)},\"input\":{\"details\":${c.details.map(inputJson).mkString("[", ",", "]")}},\"output\":${outputJson(c, scores)}}"

  def main(args: Array[String]): Unit =
    println(
      s"{\"schema\":\"storymodel4s/interview-traditional-scoring-witness/v1\",\"referenceSha\":\"b0fa09a1f02cbe2e712991669b3229650ada861c\",\"cases\":${cases.map(caseJson).mkString("[", ",", "]")}}"
    )
