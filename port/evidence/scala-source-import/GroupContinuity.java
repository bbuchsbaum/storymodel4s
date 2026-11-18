import java.nio.file.Files;
import java.nio.file.Path;
import scala.Tuple2;
import storymodel4s.align.SourceNodeRef;
import storymodel4s.align.bridge.StorySourceView$;
import storymodel4s.codec.StoryModelCodec$;
import storymodel4s.story.AlignmentSource$;
import storymodel4s.story.NarrativeNodeId;
import storymodel4s.story.NarrativeNodeId.Situation;
import storymodel4s.story.PropositionEvidenceSource$;
import storymodel4s.story.RelationLayer$;
import storymodel4s.story.StoryValidator$;

/** Checks the intentionally different native expanded-cast and bridge-direct continuity views. */
class GroupContinuity {
    public static void main(String[] args) throws Exception {
        if (args.length != 1) {
            throw new IllegalArgumentException("usage: GroupContinuity <groups-0.7.0.json>");
        }
        var decoded = StoryModelCodec$.MODULE$.decode(Files.readString(Path.of(args[0])));
        if (decoded.isLeft()) throw new IllegalArgumentException(decoded.toString());
        var outcome = StoryValidator$.MODULE$.validate(decoded.toOption().get());
        if (outcome.validated().isEmpty()) throw new IllegalArgumentException(outcome.report().render());
        var model = outcome.validated().get();

        var event = "segment-summary-archive:event";
        var target = "outcome";
        var eventCast = model.graph().expandedEntitiesOf(event);
        var outcomeCast = model.graph().expandedEntitiesOf(target);
        if (eventCast.size() != 2 || !eventCast.contains("person") || !eventCast.contains("group")) {
            throw new AssertionError("unexpected event cast: " + eventCast);
        }
        if (
            outcomeCast.size() != 3 || !outcomeCast.contains("group") ||
            !outcomeCast.contains("person") || !outcomeCast.contains("peer")
        ) {
            throw new AssertionError("unexpected outcome cast: " + outcomeCast);
        }

        var nativeSource = AlignmentSource$.MODULE$.apply(model);
        Tuple2<NarrativeNodeId, NarrativeNodeId> nativeEdge =
            new Tuple2<>(Situation.apply(event), Situation.apply(target));
        var nativeValue = nativeSource
            .relationMatrix(RelationLayer$.MODULE$.EntityContinuity)
            .get(nativeEdge);
        if (nativeValue.isEmpty() || ((Double) nativeValue.get()) != 2.0 / 3.0) {
            throw new AssertionError("unexpected native continuity: " + nativeValue);
        }

        var bridge = StorySourceView$.MODULE$.validated(
            model,
            PropositionEvidenceSource$.MODULE$.none()
        );
        SourceNodeRef bridgeEvent = SourceNodeRef.Situation.apply(event);
        SourceNodeRef bridgeOutcome = SourceNodeRef.Situation.apply(target);
        var bridgeValue = bridge.weight(
            storymodel4s.align.RelationLayer$.MODULE$.EntityContinuity,
            bridgeEvent,
            bridgeOutcome
        );
        if (bridgeValue != 0.0) {
            throw new AssertionError("unexpected direct-only bridge continuity: " + bridgeValue);
        }

        System.out.println(
            "event=" + eventCast + " outcome=" + outcomeCast +
            " intersection=2 union=3 nativeJaccard=" + nativeValue.get() +
            " bridgeDirectOnly=" + bridgeValue
        );
    }
}
