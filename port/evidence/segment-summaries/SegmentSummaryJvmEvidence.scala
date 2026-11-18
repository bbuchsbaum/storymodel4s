package storymodel4s.fixtures

import cats.data.NonEmptyVector
import storymodel4s.align.*
import storymodel4s.align.bridge.StorySourceView
import storymodel4s.core.*
import storymodel4s.core.NarrativeKind.SituationK
import storymodel4s.features.Estimate
import storymodel4s.recall.*
import storymodel4s.recall.RecallGraphStatus.Checked
import storymodel4s.story.*

/** Emits the lexical consequence of each lawful `SegmentSummary` state through `StorySourceView`.
  *
  * The stated case carries a selected summary and a rival. The other cases differ only in their
  * typed reason for not having a selected summary. All inputs are synthetic tokens.
  */
object SegmentSummaryJvmEvidence:
  private val sourceText = "anchor"
  private val winner = "violetmarker"
  private val rival = "ambermarker"

  private def checked[A](value: Either[DomainError, A]): A =
    value.fold(error => throw new IllegalArgumentException(error.message), identity)

  private val source = checked(StorySource.fromText(sourceText, Some("synthetic-segment")))
  private val atlas = SurfaceAnalyzer.analyze(source)
  private val support =
    SpanSet.one(SpanRef(Some(atlas.sentences.head.id), atlas.sentences.head.span))
  private val provenance =
    Provenance.deterministic("segment-summary-jvm/v1", Checksum.ofText("synthetic-segment"))

  private def meta(key: String): ClaimMeta =
    ClaimMeta.unsafe(
      ClaimId.unsafe(s"segment-summary:$key"),
      EpistemicStatus.Hypothesized,
      Credence.unsafeRaw(1.0, ScorerId.unsafe("fixture:segment-summary")),
      NonEmptyVector.one(
        Evidence(
          EvidenceId.unsafe(s"segment-summary:evidence:$key"),
          Some(support),
          Set.empty,
          Fingerprint.unsafe("fixture:segment-summary:v1"),
          StageId.unsafe("synthetic")
        )
      ),
      provenance
    )

  private def model(summary: SegmentSummary): TextModel[ModelStatus.Validated] =
    val world = ContextId.unsafe("segment-summary:world")
    val situation = SituationId.unsafe("segment-summary:event")
    val root = SegmentId.unsafe("segment-summary:root")
    val event = SituationNode.Event(
      EventNode(
        situation,
        Predicate("anchor", None, "anchor"),
        "anchor",
        world,
        Polarity.Positive,
        Modality.Asserted,
        None,
        support,
        NonEmptyVector.one(MentionId.unsafe[SituationK]("segment-summary:mention")),
        meta("event")
      )
    )
    val graph = NarrativeGraph(
      Map.empty,
      Map(situation -> event),
      Map(root -> SegmentNode(root, SegmentKind.Story, 1, meta("segment"), summary, support)),
      Map(world -> ContextFrame(world, None, ContextKind.NarratedWorld, support, meta("world"))),
      RelationLayers.empty
    )
    val hierarchy = NarrativeHierarchy(
      Vector(
        ContainmentEdge(
          NarrativeMember.Situation(situation),
          root,
          HierarchyKind.PrimarySegmentation,
          1.0,
          meta("containment")
        )
      ),
      Vector.empty
    )
    val draft = checked(
      StoryModel.draftText(
        atlas,
        graph,
        hierarchy,
        checked(DiscourseTrajectory.derive(graph, hierarchy, atlas))
      )
    )
    StoryValidator
      .validate(draft)
      .validated
      .getOrElse(
        throw new IllegalArgumentException("synthetic model did not validate")
      )

  private def unit(token: String): RecallUnit =
    val transcript = checked(StorySource.fromText(token, Some("synthetic-recall")))
    val recallAtlas = SurfaceAnalyzer.analyze(transcript)
    val span =
      SpanSet.one(SpanRef(Some(recallAtlas.sentences.head.id), recallAtlas.sentences.head.span))
    RecallUnit(
      RecallUnitId.unsafe(s"segment-summary:recall:$token"),
      0,
      span,
      token,
      DiscourseFunction.EpisodicAssertion,
      ExpressedUncertainty.Unmarked,
      PropositionSketch.empty.copy(lemmas = Lexical.stemSet(token)),
      None
    )

  private def score(summary: SegmentSummary, query: String): Double =
    val view = StorySourceView.validated(model(summary))
    val root = view.nodes
      .find(_.ref == SourceNodeRef.Segment(SegmentId.unsafe("segment-summary:root")))
      .getOrElse(throw new IllegalArgumentException("missing root segment"))
    SemanticDistance.lexicalJaccard(unit(query), root) match
      case Estimate.Observed(value, _) => value
      case other => throw new IllegalArgumentException(s"unexpected score: $other")

  private def quote(value: String): String =
    "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  private def row(name: String, summary: SegmentSummary): String =
    val accepted = summary.text.fold("null")(quote)
    val gap = summary.gapReason.map(_.render).fold("null")(quote)
    s"{\"case\":${quote(name)},\"accepted\":$accepted,\"gap\":$gap,\"supportDistance\":${score(summary, sourceText)},\"winnerDistance\":${score(summary, winner)},\"rivalDistance\":${score(summary, rival)}}"

  def main(args: Array[String]): Unit =
    val stated = SegmentSummary.Stated(
      Resolved(
        winner,
        meta("summary"),
        Vector(rival -> Credence.unsafeRaw(0.5, ScorerId.unsafe("fixture:rival")))
      )
    )
    val rows = Vector(
      row("stated", stated),
      row("not-proposed", SegmentSummary.Unsummarized(SummaryGap.NotProposed)),
      row("not-accepted", SegmentSummary.Unsummarized(SummaryGap.NotAccepted)),
      row("not-emitted", SegmentSummary.Unsummarized(SummaryGap.NotEmitted))
    )
    println(
      s"{\"schema\":\"storymodel4s/segment-summary-jvm/v1\",\"rows\":[${rows.mkString(",")}]}"
    )
