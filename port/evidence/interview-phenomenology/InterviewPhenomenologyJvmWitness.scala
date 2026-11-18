package storymodel4s.interview

import cats.data.NonEmptyVector

import storymodel4s.core.*
import storymodel4s.features.{Estimate, ScoreEstimate}
import storymodel4s.interview.scoring.*
import storymodel4s.recall.*

/** Emits compact production `ProfileScoring.phenomenology` evidence on synthetic abstract tokens. */
object InterviewPhenomenologyJvmWitness:
  private val proto: Detail =
    val source = StorySource.fromText("AA.").fold(e => throw IllegalArgumentException(e.message), identity)
    AtomProjection.fromUnit(RecallSegmenter.segment(source).ordered.head, TurnId.unsafe("t")).head

  private def meta(d: Detail): ClaimMeta =
    ClaimMeta.unsafe(
      ClaimId.unsafe(s"c:${d.id.value}"),
      EpistemicStatus.Hypothesized,
      Credence.unsafeRaw(0.5, ScorerId.unsafe("phenomenology-witness")),
      NonEmptyVector.one(
        Evidence(
          EvidenceId.unsafe(s"e:${d.id.value}"),
          Some(d.support),
          Set.empty,
          Fingerprint.unsafe("synthetic"),
          StageId.unsafe("witness")
        )
      ),
      Provenance.deterministic("witness", Checksum.ofText("interview-phenomenology"))
    )

  private def assessment(
      unit: String,
      id: String,
      firstPerson: Boolean,
      source: Option[SourceMonitoring],
      statements: Vector[SourceMonitoring],
      detailRating: Option[ScoreEstimate] = None
  ): DetailAssessment =
    val d = proto.copy(id = DetailId.unsafe(id), sourceUnit = RecallUnitId.unsafe(unit))
    DetailAssessment(
      d,
      Distribution.point(MemoryAddress.Unresolved),
      Distribution.point(DetailFacet.Event),
      Estimate.observed(0.5),
      ExperientialEvidence(detailRating, firstPerson, statements),
      EpistemicStatus.Hypothesized,
      PromptContext(InterviewPhase.FreeRecall, None),
      source,
      meta(d)
    )

  // Two repeated DirectMemory cues collapse within one source unit. The second unit supplies
  // Unknown only through experiential evidence, so its positive count proves the union.
  private val mixed = Vector(
    assessment(
      "direct",
      "direct-a",
      firstPerson = true,
      Some(SourceMonitoring.DirectMemory),
      Vector(SourceMonitoring.DirectMemory, SourceMonitoring.Photo),
      Some(Estimate.observed(5.0))
    ),
    assessment(
      "direct",
      "direct-b",
      firstPerson = false,
      Some(SourceMonitoring.DirectMemory),
      Vector(SourceMonitoring.DirectMemory)
    ),
    assessment(
      "inferred",
      "inferred-a",
      firstPerson = false,
      Some(SourceMonitoring.Inference),
      Vector(SourceMonitoring.Inference, SourceMonitoring.Unknown)
    ),
    assessment("uncued", "uncued-a", firstPerson = false, None, Vector.empty)
  )

  private val zeroReliving = SubjectiveRatings(None, Some(Estimate.observed(0.0)), None)
  private val nonmissingReliving = SubjectiveRatings(None, Some(Estimate.observed(4.0)), None)

  /** Exercises the production lexicon's ordered source-monitoring admission on one joined unit. */
  private def lexicalInduction: Vector[DetailAssessment] =
    val text = "I remember photo my mom said."
    val story = StorySource.fromText(text).fold(e => throw IllegalArgumentException(e.message), identity)
    val participant = SpeakerId.unsafe("p")
    val turn = TranscriptTurn(
      TurnId.unsafe("lexical"),
      participant,
      SpanSet.one(TextSpan.unsafe(0, text.length)),
      None,
      Some(InterviewPhase.FreeRecall),
      None
    )
    val interview = InterviewSource.unsafe(
      TranscriptAtlas.unsafe(
        SurfaceAnalyzer.analyze(story),
        Vector(turn),
        Map(participant -> SpeakerRole.Participant)
      ),
      Cue("AA", None, None),
      Vector.empty,
      None
    )
    val graph = InterviewSegmenter.segment(interview).graph
    val details = graph.ordered.flatMap(unit => AtomProjection.fromUnit(unit, turn.id))
    val induction = TargetInduction.induce(graph, details, interview.cue)
    TargetInduction.assess(interview, graph, details, induction)

  private def q(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""
  private def number(d: Double): String = java.lang.Double.toString(d)
  private def estimate(e: ScoreEstimate): String = e match
    case Estimate.Observed(v, _) => s"{\"state\":\"Observed\",\"value\":${number(v)}}"
    case Estimate.Missing(r)     => s"{\"state\":\"Missing\",\"reason\":${q(r.toString)}}"
    case Estimate.Ineligible     => "{\"state\":\"Ineligible\"}"
  private def optEstimate(e: Option[ScoreEstimate]): String = e.fold("null")(estimate)
  private def input(a: DetailAssessment): String =
    val source = a.sourceMonitoring.fold("null")(m => q(m.toString))
    val statements = a.experiential.sourceMonitoringStatements.map(m => q(m.toString)).mkString(",")
    s"{\"unit\":${q(a.detail.sourceUnit.value)},\"id\":${q(a.detail.id.value)},\"firstPerson\":${a.experiential.firstPersonLanguage},\"sourceMonitoring\":$source,\"experientialSourceMonitoring\":[$statements],\"detailRating\":${optEstimate(a.experiential.explicitRating)}}"
  private def output(e: PhenomenologyEvidence): String =
    val counts = e.sourceMonitoringUnitCounts.toVector.sortBy(_._1.toString)
      .map { case (m, n) => q(m.toString) + ":" + n }.mkString(",")
    s"{\"explicitRating\":${optEstimate(e.explicitRating)},\"firstPersonRate\":${estimate(e.firstPersonRate)},\"firstPersonCoverage\":{\"eligible\":${e.firstPersonCoverage.eligible},\"observed\":${e.firstPersonCoverage.observed}},\"sourceMonitoringUnitCounts\":{$counts},\"sourceMonitoringRate\":${estimate(e.sourceMonitoringRate)},\"sourceMonitoringCoverage\":{\"eligible\":${e.sourceMonitoringCoverage.eligible},\"observed\":${e.sourceMonitoringCoverage.observed}}}"
  private def lexicalOutput(assessments: Vector[DetailAssessment]): String =
    val firstPerson = assessments.map(_.experiential.firstPersonLanguage).distinct
    val monitoring = assessments.flatMap { a =>
      a.sourceMonitoring.toVector ++ a.experiential.sourceMonitoringStatements
    }.distinct.sortBy(_.toString)
    s"{\"assessmentCount\":${assessments.size},\"firstPersonFlags\":[${firstPerson.mkString(",")}],\"monitoringKinds\":[${monitoring.map(m => q(m.toString)).mkString(",")}] }"

  def main(args: Array[String]): Unit =
    val mixedOutput = ProfileScoring.phenomenology(mixed, Some(zeroReliving), participantUnits = 5)
    val ratingWithoutAssessments =
      ProfileScoring.phenomenology(Vector.empty, Some(nonmissingReliving), participantUnits = 2)
    val induced = lexicalInduction
    println(
      s"{\"schema\":\"storymodel4s/interview-phenomenology-jvm-witness/v1\",\"referenceSha\":\"2ea4ad3d93b04095b068bf4d8471f7cbf3dfd588\",\"input\":[${mixed.map(input).mkString(",")}],\"participantUnits\":5,\"ratings\":{\"reliving\":${estimate(zeroReliving.reliving.get)}},\"output\":${output(mixedOutput)},\"ratingWithoutAssessments\":{\"participantUnits\":2,\"ratings\":{\"reliving\":${estimate(nonmissingReliving.reliving.get)}},\"output\":${output(ratingWithoutAssessments)}},\"lexicalInduction\":{\"input\":{\"joinedCueFragments\":[\"I remember\",\"photo\",\"my mom said\"]},\"output\":${lexicalOutput(induced)}}}"
    )
