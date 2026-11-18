package storymodel4s.interview

import cats.data.NonEmptyVector

import storymodel4s.core.*
import storymodel4s.features.{Estimate, MissingReason, ScoreEstimate}
import storymodel4s.interview.scoring.*
import storymodel4s.recall.*
import storymodel4s.story.NarrativeNodeId

/** Emits a compact production-ProfileScoring unit-grain witness on synthetic abstract tokens. */
object InterviewUnitProfileJvmWitness:
  private val target = MemoryAddress.Episode(EpisodeId.unsafe("target"), EpisodeScope.TargetSpecific)
  private val other = MemoryAddress.Episode(EpisodeId.unsafe("other"), EpisodeScope.OtherSpecific)
  private val repetition = MemoryAddress.Discourse(InterviewDiscourseFunction.Repetition(DetailId.unsafe("prior")))

  private def situation(id: String): SituationId = SituationId.unsafe(s"s:$id")

  private def proto: Detail =
    val source = StorySource.fromText("AA.").fold(e => throw IllegalArgumentException(e.message), identity)
    AtomProjection.fromUnit(RecallSegmenter.segment(source).ordered.head, TurnId.unsafe("t")).head

  private def meta(d: Detail): ClaimMeta =
    ClaimMeta.unsafe(
      ClaimId.unsafe(s"c:${d.id.value}"),
      EpistemicStatus.Hypothesized,
      Credence.unsafeRaw(0.5, ScorerId.unsafe("unit-profile-witness")),
      NonEmptyVector.one(
        Evidence(
          EvidenceId.unsafe(s"e:${d.id.value}"),
          Some(d.support),
          Set.empty,
          Fingerprint.unsafe("synthetic"),
          StageId.unsafe("witness")
        )
      ),
      Provenance.deterministic("witness", Checksum.ofText("unit-profile"))
    )

  private def assessment(
      unit: String,
      id: String,
      atom: DetailAtom,
      address: Distribution[MemoryAddress],
      phase: InterviewPhase,
      mass: ScoreEstimate = Estimate.observed(1.0)
  ): DetailAssessment =
    val d = proto.copy(
      id = DetailId.unsafe(id),
      atom = atom,
      sourceUnit = RecallUnitId.unsafe(unit),
      expectedCountMass = mass
    )
    DetailAssessment(
      d,
      address,
      DetailAssessment.defaultFacets(atom),
      Estimate.observed(0.5),
      ExperientialEvidence.none,
      EpistemicStatus.Hypothesized,
      PromptContext(phase, None),
      None,
      meta(d)
    )

  private val assessments = Vector(
    // A duplicated target assessment stays one target unit, but both observed masses enter targetMass.
    assessment("free", "free-event", DetailAtom.EventOccurrence(situation("free")), Distribution.point(target), InterviewPhase.FreeRecall, Estimate.observed(2.0)),
    assessment("free", "free-anchor-copy", DetailAtom.SpatialFact(SpatialClaim.AtLocation(situation("free"), PlaceName("AA"))), Distribution.point(target), InterviewPhase.FreeRecall, Estimate.observed(4.0)),
    assessment("post", "post-visual", DetailAtom.PerceptualFact(AtomProjection.Speaker, Modality.Visual, NarrativeNodeId.Situation(situation("post"))), Distribution.point(target), InterviewPhase.GeneralProbe, Estimate.observed(3.0)),
    // One unit is simultaneously target and other-specific through separate assessments.
    assessment("both", "both-target", DetailAtom.EventOccurrence(situation("both")), Distribution.point(target), InterviewPhase.FreeRecall),
    assessment("both", "both-other", DetailAtom.EventOccurrence(situation("other")), Distribution.point(other), InterviewPhase.FreeRecall),
    assessment("semantic-rc", "semantic-rc", DetailAtom.EventOccurrence(situation("semantic-rc")), Distribution.point(MemoryAddress.Episode(EpisodeId.unsafe("repeat"), EpisodeScope.RepeatedOrCategoric)), InterviewPhase.FreeRecall),
    assessment("semantic-gk", "semantic-gk", DetailAtom.MentalStateFact(AtomProjection.Speaker, MentalState(MentalStateKind.Thought, MentalStateLabel.Thought)), Distribution.point(MemoryAddress.GeneralKnowledge), InterviewPhase.FreeRecall),
    assessment("repetition", "repetition", DetailAtom.EventOccurrence(situation("repeat")), Distribution.point(repetition), InterviewPhase.FreeRecall),
    assessment("unresolved", "unresolved", DetailAtom.EventOccurrence(situation("unresolved")), Distribution.point(MemoryAddress.Unresolved), InterviewPhase.GeneralProbe),
    // Target membership is present, while missing count mass is excluded from targetMass.
    assessment("missing", "missing", DetailAtom.EventOccurrence(situation("missing")), Distribution.point(target), InterviewPhase.SpecificProbe, Estimate.missing(MissingReason.ProviderAbstained))
  )

  private def q(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""
  private def number(d: Double): String = java.lang.Double.toString(d)
  private def estimate(e: ScoreEstimate): String = e match
    case Estimate.Observed(v, _) => s"{\"state\":\"Observed\",\"value\":${number(v)}}"
    case Estimate.Missing(r)     => s"{\"state\":\"Missing\",\"reason\":${q(r.toString)}}"
    case Estimate.Ineligible     => "{\"state\":\"Ineligible\"}"
  private def covered(c: CoveredScore): String =
    s"{\"estimate\":${estimate(c.estimate)},\"coverage\":{\"eligible\":${c.coverage.eligible},\"observed\":${c.coverage.observed}}}"
  private def atomKind(a: DetailAtom): String = a match
    case DetailAtom.EventOccurrence(_) => "EventOccurrence"
    case DetailAtom.SpatialFact(_) => "SpatialFact"
    case DetailAtom.PerceptualFact(_, _, _) => "PerceptualFact"
    case DetailAtom.MentalStateFact(_, _) => "MentalStateFact"
    case _ => a.toString.takeWhile(_ != '(')
  private def addressName(a: MemoryAddress): String = a match
    case MemoryAddress.Episode(_, scope) => s"Episode:${scope.toString}"
    case MemoryAddress.GeneralKnowledge => "GeneralKnowledge"
    case MemoryAddress.Discourse(InterviewDiscourseFunction.Repetition(_)) => "Repetition"
    case MemoryAddress.Unresolved => "Unresolved"
    case other => other.toString
  private def input(a: DetailAssessment): String =
    s"{\"id\":${q(a.detail.id.value)},\"unit\":${q(a.detail.sourceUnit.value)},\"phase\":${q(a.promptContext.phase.toString)},\"atom\":${q(atomKind(a.detail.atom))},\"situations\":[${a.detail.atom.situations.toVector.map(s => q(s.value)).sorted.mkString(",")}],\"mass\":${estimate(a.detail.expectedCountMass)},\"address\":[${a.address.toVector.map { case (k, v) => s"{\"kind\":${q(addressName(k))},\"weight\":${number(v)}}" }.mkString(",")}] }"
  private def output(p: Profile): String =
    val metrics = Vector(
      "episodicDensityPerWord" -> p.episodicDensityPerWord,
      "episodicDensityPerSecond" -> p.episodicDensityPerSecond,
      "eventPurity" -> p.eventPurity,
      "spatiotemporalAnchoring" -> p.spatiotemporalAnchoring,
      "relationalIntegration" -> p.relationalIntegration,
      "fragmentation" -> p.fragmentation,
      "semanticization" -> p.semanticization,
      "otherEventDrift" -> p.otherEventDrift,
      "redundancy" -> p.redundancy,
      "probeGain" -> p.probeGain
    ).map { case (k, v) => q(k) + ":" + covered(v) }.mkString(",")
    val perceptual = p.perceptualProfile.toVector.sortBy(_._1.toString).map { case (k, v) => q(k.toString) + ":" + covered(v) }.mkString(",")
    val mental = p.mentalStateProfile.toVector.sortBy(_._1.toString).map { case (k, v) => q(k.toString) + ":" + covered(v) }.mkString(",")
    s"{\"targetMass\":${number(p.targetMass)},\"massCoverage\":{\"eligible\":${p.massCoverage.eligible},\"observed\":${p.massCoverage.observed}},\"metrics\":{$metrics},\"perceptualProfile\":{$perceptual},\"mentalStateProfile\":{$mental}}"

  def main(args: Array[String]): Unit =
    val mixed = ProfileScoring.profile(assessments, participantUnits = 11, words = 22.0, seconds = 11.0, None)
    val empty = ProfileScoring.profile(Vector.empty, participantUnits = 0, words = 0.0, seconds = 0.0, None)
    println(
      s"{\"schema\":\"storymodel4s/interview-unit-profile-jvm-witness/v1\",\"referenceSha\":\"b525b1e96a5d58d4586f60cb9730c7cbacb1a54f\",\"call\":{\"participantUnits\":11,\"words\":22.0,\"seconds\":11.0,\"ratings\":\"None\"},\"input\":[${assessments.map(input).mkString(",")}],\"output\":${output(mixed)},\"empty\":${output(empty)}}"
    )
