package storymodel4s.interview

import cats.data.NonEmptyVector

import storymodel4s.core.*
import storymodel4s.features.{Estimate, ScoreEstimate}
import storymodel4s.interview.scoring.*
import storymodel4s.recall.*
import storymodel4s.story.NarrativeNodeId

/** Emits the structural strands of production `ProfileScoring` on synthetic abstract tokens. */
object InterviewStructureJvmWitness:
  private val target =
    MemoryAddress.Episode(EpisodeId.unsafe("target"), EpisodeScope.TargetSpecific)
  private val other = MemoryAddress.Episode(EpisodeId.unsafe("other"), EpisodeScope.OtherSpecific)

  private def situation(id: String): SituationId = SituationId.unsafe(s"s:$id")

  private def proto: Detail =
    val source =
      StorySource.fromText("AA.").fold(e => throw IllegalArgumentException(e.message), identity)
    AtomProjection.fromUnit(RecallSegmenter.segment(source).ordered.head, TurnId.unsafe("t")).head

  private def meta(d: Detail): ClaimMeta =
    ClaimMeta.unsafe(
      ClaimId.unsafe(s"c:${d.id.value}"),
      EpistemicStatus.Hypothesized,
      Credence.unsafeRaw(0.5, ScorerId.unsafe("structure-witness")),
      NonEmptyVector.one(
        Evidence(
          EvidenceId.unsafe(s"e:${d.id.value}"),
          Some(d.support),
          Set.empty,
          Fingerprint.unsafe("synthetic"),
          StageId.unsafe("witness")
        )
      ),
      Provenance.deterministic("witness", Checksum.ofText("interview-structure"))
    )

  private def assessment(
      unit: String,
      id: String,
      atom: DetailAtom,
      address: Distribution[MemoryAddress] = Distribution.point(target)
  ): DetailAssessment =
    val d =
      proto.copy(id = DetailId.unsafe(id), atom = atom, sourceUnit = RecallUnitId.unsafe(unit))
    DetailAssessment(
      d,
      address,
      DetailAssessment.defaultFacets(atom),
      Estimate.observed(0.5),
      ExperientialEvidence.none,
      EpistemicStatus.Hypothesized,
      PromptContext(InterviewPhase.FreeRecall, None),
      None,
      meta(d)
    )

  private val belowHalfDistractor = Distribution
    .of(Vector(target -> 0.49, other -> 0.51))
    .fold(e => throw IllegalArgumentException(e.message), identity)

  private val assessments = Vector(
    // Three anchor rows name one situation: anchoring is set-valued, not detail-counted.
    assessment(
      "anchors",
      "time-anchor",
      DetailAtom.TemporalFact(TemporalClaim.Anchor(situation("a"), TimeExpression("noon")))
    ),
    assessment(
      "anchors",
      "place-anchor",
      DetailAtom.SpatialFact(SpatialClaim.AtLocation(situation("a"), PlaceName("park")))
    ),
    assessment(
      "anchors",
      "movement-anchor",
      DetailAtom.SpatialFact(
        SpatialClaim.Movement(situation("a"), Some(PlaceName("home")), Some(PlaceName("park")))
      )
    ),
    // A--B--C--D is one connected relation component; I is an isolated target situation.
    assessment(
      "temporal",
      "temporal-edge",
      DetailAtom.TemporalFact(
        TemporalClaim.Relation(situation("a"), RecallTemporalRelation.Before, situation("b"))
      )
    ),
    assessment(
      "causal",
      "causal-edge",
      DetailAtom.RelationalFact(NarrativeRelationRef.Causal(situation("b"), situation("c")))
    ),
    assessment(
      "elaboration",
      "elaboration-edge",
      DetailAtom.RelationalFact(NarrativeRelationRef.Elaborates(situation("c"), situation("d")))
    ),
    assessment("isolated", "isolated", DetailAtom.EventOccurrence(situation("i"))),
    // Visual has one situation grain and one source-unit fallback grain.
    assessment(
      "visual-situation",
      "visual-situation",
      DetailAtom.PerceptualFact(
        AtomProjection.Speaker,
        Modality.Visual,
        NarrativeNodeId.Situation(situation("a"))
      )
    ),
    assessment(
      "visual-unit",
      "visual-unit",
      DetailAtom.PerceptualFact(
        AtomProjection.Speaker,
        Modality.Visual,
        NarrativeNodeId.Segment(SegmentId.unsafe("seg"))
      )
    ),
    // Repeated rows in one unit collapse; the separate unit remains distinct.
    assessment(
      "mental-one",
      "thought-one",
      DetailAtom.MentalStateFact(
        AtomProjection.Speaker,
        MentalState(MentalStateKind.Thought, MentalStateLabel.Thought)
      )
    ),
    assessment(
      "mental-one",
      "thought-one-copy",
      DetailAtom.MentalStateFact(
        AtomProjection.Speaker,
        MentalState(MentalStateKind.Thought, MentalStateLabel.Thought)
      )
    ),
    assessment(
      "mental-two",
      "thought-two",
      DetailAtom.MentalStateFact(
        AtomProjection.Speaker,
        MentalState(MentalStateKind.Thought, MentalStateLabel.Thought)
      )
    ),
    // This row remains in target mass but is below the membership cutoff for structural strands.
    assessment(
      "distractor",
      "below-half",
      DetailAtom.EventOccurrence(situation("distractor")),
      belowHalfDistractor
    )
  )

  private def q(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""
  private def number(d: Double): String = java.lang.Double.toString(d)
  private def estimate(e: ScoreEstimate): String = e match
    case Estimate.Observed(v, _) => s"{\"state\":\"Observed\",\"value\":${number(v)}}"
    case Estimate.Missing(r)     => s"{\"state\":\"Missing\",\"reason\":${q(r.toString)}}"
    case Estimate.Ineligible     => "{\"state\":\"Ineligible\"}"
  private def covered(c: CoveredScore): String =
    s"{\"estimate\":${estimate(c.estimate)},\"coverage\":{\"eligible\":${c.coverage.eligible},\"observed\":${c.coverage.observed}}}"
  private def kind(a: DetailAtom): String = a match
    case DetailAtom.EventOccurrence(_)                                    => "situation"
    case DetailAtom.TemporalFact(TemporalClaim.Anchor(_, _))              => "time-anchor"
    case DetailAtom.SpatialFact(SpatialClaim.AtLocation(_, _))            => "place-anchor"
    case DetailAtom.SpatialFact(SpatialClaim.Movement(_, _, _))           => "movement"
    case DetailAtom.RelationalFact(NarrativeRelationRef.Causal(_, _))     => "causal"
    case DetailAtom.TemporalFact(TemporalClaim.Relation(_, _, _))         => "temporal"
    case DetailAtom.RelationalFact(NarrativeRelationRef.Elaborates(_, _)) => "elaboration"
    case DetailAtom.PerceptualFact(_, _, NarrativeNodeId.Situation(_))    => "perceptual"
    case DetailAtom.PerceptualFact(_, _, _) => "perceptual-no-situation"
    case DetailAtom.MentalStateFact(_, _)   => "mental"
    case _                                  => "no-situation"
  private def input(a: DetailAssessment): String =
    val modality = a.detail.atom match
      case DetailAtom.PerceptualFact(_, m, _) => s",\"modality\":${q(m.toString)}"
      case _                                  => ""
    val mentalKind = a.detail.atom match
      case DetailAtom.MentalStateFact(_, s) => s",\"mentalKind\":${q(s.kind.toString)}"
      case _                                => ""
    s"{\"unit\":${q(a.detail.sourceUnit.value)},\"id\":${q(a.detail.id.value)},\"targetAddressWeight\":${number(a.targetMass)},\"kind\":${q(kind(a.detail.atom))},\"situations\":[${a.detail.atom.situations.toVector.map(s => q(s.value)).sorted.mkString(",")}]$modality$mentalKind}"
  private def output(p: Profile): String =
    val modalities = p.perceptualProfile.toVector
      .sortBy(_._1.toString)
      .map { case (k, v) => q(k.toString) + ":" + covered(v) }
      .mkString(",")
    val mental = p.mentalStateProfile.toVector
      .sortBy(_._1.toString)
      .map { case (k, v) => q(k.toString) + ":" + covered(v) }
      .mkString(",")
    s"{\"targetMass\":${number(p.targetMass)},\"anchoring\":${covered(p.spatiotemporalAnchoring)},\"integration\":${covered(p.relationalIntegration)},\"fragmentation\":${covered(p.fragmentation)},\"byModality\":{$modalities},\"byMentalKind\":{$mental}}"

  def main(args: Array[String]): Unit =
    val mixed =
      ProfileScoring.profile(assessments, participantUnits = 10, words = 20.0, seconds = 10.0, None)
    val empty =
      ProfileScoring.profile(Vector.empty, participantUnits = 0, words = 0.0, seconds = 0.0, None)
    println(
      s"{\"schema\":\"storymodel4s/interview-structure-jvm-witness/v1\",\"referenceSha\":\"f276e8d68c9610abee593f0f283f4130f1329eda\",\"input\":[${assessments.map(input).mkString(",")}],\"output\":${output(mixed)},\"empty\":${output(empty)}}"
    )
