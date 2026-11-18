package storymodel4s.fixtures

import cats.data.NonEmptyVector
import storymodel4s.codec.StoryModelCodec
import storymodel4s.core.*
import storymodel4s.core.NarrativeKind.SituationK
import storymodel4s.story.*

/** Emits a synthetic 0.5.0 canonical stated-summary archive. */
object SegmentSummaryArchive050JvmEvidence:
  private def checked[A](value: Either[DomainError, A]): A =
    value.fold(error => throw new IllegalArgumentException(error.message), identity)

  private val source = checked(StorySource.fromText("anchor", Some("synthetic-segment")))
  private val atlas = SurfaceAnalyzer.analyze(source)
  private val support = SpanSet.one(SpanRef(Some(atlas.sentences.head.id), atlas.sentences.head.span))
  private val provenance = Provenance.deterministic("segment-summary-archive-jvm/v1", Checksum.ofText("synthetic-segment"))
  private def meta(key: String): ClaimMeta = ClaimMeta.unsafe(
    ClaimId.unsafe(s"segment-summary-archive:$key"), EpistemicStatus.Hypothesized,
    Credence.unsafeRaw(1.0, ScorerId.unsafe("fixture:segment-summary")),
    NonEmptyVector.one(Evidence(EvidenceId.unsafe(s"segment-summary-archive:evidence:$key"), Some(support), Set.empty,
      Fingerprint.unsafe("fixture:segment-summary-archive:v1"), StageId.unsafe("synthetic"))), provenance)

  def main(args: Array[String]): Unit =
    val world = ContextId.unsafe("segment-summary-archive:world")
    val situation = SituationId.unsafe("segment-summary-archive:event")
    val root = SegmentId.unsafe("segment-summary-archive:root")
    val event = SituationNode.Event(EventNode(
      situation, Predicate("anchor", None, "anchor"), "anchor", world, Polarity.Positive, Modality.Asserted,
      None, support, NonEmptyVector.one(MentionId.unsafe[SituationK]("segment-summary-archive:mention")), meta("event")
    ))
    val summary = Resolved(
      "violetmarker", meta("summary"),
      Vector("ambermarker" -> Credence.unsafeRaw(0.5, ScorerId.unsafe("fixture:rival")))
    )
    val segment = SegmentNode(root, SegmentKind.Story, 1, summary, support)
    val graph = NarrativeGraph(
      Map.empty,
      Map(situation -> event),
      Map(root -> segment),
      Map(world -> ContextFrame(world, None, ContextKind.NarratedWorld, support, meta("world"))),
      RelationLayers.empty
    )
    val hierarchy = NarrativeHierarchy(Vector(ContainmentEdge(NarrativeMember.Situation(situation), root,
      HierarchyKind.PrimarySegmentation, 1.0, meta("containment"))), Vector.empty)
    val draft = StoryModel.draft(source, atlas, graph, hierarchy, DiscourseTrajectory.derive(graph, hierarchy, atlas))
    val model = StoryValidator.validate(draft).validated.getOrElse(throw new IllegalArgumentException("synthetic model did not validate"))
    println(StoryModelCodec.encode(model))
