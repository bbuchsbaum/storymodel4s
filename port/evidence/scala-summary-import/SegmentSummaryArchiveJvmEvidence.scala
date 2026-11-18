package storymodel4s.fixtures

import cats.data.NonEmptyVector
import storymodel4s.codec.StoryModelCodec
import storymodel4s.core.*
import storymodel4s.core.NarrativeKind.SituationK
import storymodel4s.story.*

/** Emits only synthetic canonical StoryModelCodec archives for summary-state import checks. */
object SegmentSummaryArchiveJvmEvidence:
  private def checked[A](value: Either[DomainError, A]): A =
    value.fold(error => throw new IllegalArgumentException(error.message), identity)

  private val source = checked(StorySource.fromText("anchor", Some("synthetic-segment")))
  private val atlas = SurfaceAnalyzer.analyze(source)
  private val support = SpanSet.one(SpanRef(Some(atlas.sentences.head.id), atlas.sentences.head.span))
  private val provenance = Provenance.deterministic(
    "segment-summary-archive-jvm/v1",
    Checksum.ofText("synthetic-segment")
  )

  private def meta(key: String): ClaimMeta = ClaimMeta.unsafe(
    ClaimId.unsafe(s"segment-summary-archive:$key"),
    EpistemicStatus.Hypothesized,
    Credence.unsafeRaw(1.0, ScorerId.unsafe("fixture:segment-summary")),
    NonEmptyVector.one(Evidence(
      EvidenceId.unsafe(s"segment-summary-archive:evidence:$key"), Some(support), Set.empty,
      Fingerprint.unsafe("fixture:segment-summary-archive:v1"), StageId.unsafe("synthetic")
    )),
    provenance
  )

  private def model(summary: SegmentSummary): TextModel[ModelStatus.Validated] =
    val world = ContextId.unsafe("segment-summary-archive:world")
    val situation = SituationId.unsafe("segment-summary-archive:event")
    val root = SegmentId.unsafe("segment-summary-archive:root")
    val event = SituationNode.Event(EventNode(
      situation, Predicate("anchor", None, "anchor"), "anchor", world, Polarity.Positive,
      Modality.Asserted, None, support,
      NonEmptyVector.one(MentionId.unsafe[SituationK]("segment-summary-archive:mention")), meta("event")
    ))
    val graph = NarrativeGraph(
      Map.empty, Map(situation -> event),
      Map(root -> SegmentNode(root, SegmentKind.Story, 1, meta("segment"), summary, support)),
      Map(world -> ContextFrame(world, None, ContextKind.NarratedWorld, support, meta("world"))),
      RelationLayers.empty
    )
    val hierarchy = NarrativeHierarchy(Vector(ContainmentEdge(
      NarrativeMember.Situation(situation), root, HierarchyKind.PrimarySegmentation, 1.0, meta("containment")
    )), Vector.empty)
    val draft = checked(StoryModel.draftText(atlas, graph, hierarchy, checked(DiscourseTrajectory.derive(graph, hierarchy, atlas))))
    StoryValidator.validate(draft).validated.getOrElse(throw new IllegalArgumentException("synthetic model did not validate"))

  private val stated = SegmentSummary.Stated(Resolved(
    "violetmarker", meta("summary"), Vector("ambermarker" -> Credence.unsafeRaw(0.5, ScorerId.unsafe("fixture:rival")))
  ))

  private val cases = Vector(
    "stated" -> stated,
    "not-proposed" -> SegmentSummary.Unsummarized(SummaryGap.NotProposed),
    "not-accepted" -> SegmentSummary.Unsummarized(SummaryGap.NotAccepted),
    "not-emitted" -> SegmentSummary.Unsummarized(SummaryGap.NotEmitted)
  )

  def main(args: Array[String]): Unit =
    cases.foreach { case (name, summary) =>
      println(s"ARCHIVE:$name:${StoryModelCodec.encode(model(summary))}")
    }
