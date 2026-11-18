import java.nio.file.Files;
import java.nio.file.Path;
import scala.None$;
import scala.Option;
import scala.collection.immutable.Set$;
import scala.collection.immutable.Vector;
import storymodel4s.codec.StoryModelCodec$;
import storymodel4s.core.*;
import storymodel4s.story.*;

class ThreadMemberships {
  static Vector<Evidence> one(Evidence evidence) {
    var b = Vector.<Evidence>newBuilder(); b.addOne(evidence); return b.result();
  }
  static ClaimMeta directMeta(SituationNode node) {
    var e = new Evidence("condition-root-theme-evidence", node.support().textSpans(),
      Set$.MODULE$.<String>empty(), "fixture:thread-memberships-archive:v1", "synthetic",
      (Option) None$.MODULE$);
    return ClaimMeta$.MODULE$.unsafe("condition-root-theme", EpistemicStatus$.SurfaceExplicit,
      Credence.unsafeRaw(0.5, "fixture:thread-memberships"), one(e), node.meta().provenance());
  }
  static ClaimMeta derivedMeta(SituationNode node) {
    var e = new Evidence("outcome-root-theme-derived-evidence", (Option) None$.MODULE$,
      Set$.MODULE$.<String>empty().incl("condition-root-theme"),
      "fixture:thread-memberships-archive:v1", "synthetic", (Option) None$.MODULE$);
    return ClaimMeta$.MODULE$.unsafe("outcome-root-theme-derived",
      EpistemicStatus$.StructurallyDerived, Credence.unsafeRaw(0.0, "fixture:thread-memberships"),
      one(e), node.meta().provenance());
  }
  public static void main(String[] args) throws Exception {
    var codec = StoryModelCodec$.MODULE$;
    var read = codec.decode(Files.readString(Path.of(args[0])));
    if (read.isLeft()) throw new IllegalArgumentException(read.toString());
    var original = read.toOption().get();
    var graph = original.graph();
    var direct = new ContainmentEdge(NarrativeMember.Situation.apply("condition"),
      "segment-summary-archive:root", HierarchyKind$.Theme, 0.5,
      directMeta(graph.situations().apply("condition")));
    var derived = new ContainmentEdge(NarrativeMember.Situation.apply("outcome"),
      "segment-summary-archive:root", HierarchyKind$.Theme, 0.0,
      derivedMeta(graph.situations().apply("outcome")));
    var b = Vector.<ContainmentEdge>newBuilder(); b.addAll(original.hierarchy().containment());
    b.addOne(direct); b.addOne(derived);
    var hierarchy = new NarrativeHierarchy(b.result(), original.hierarchy().boundaryBeliefs());
    var derive = DiscourseTrajectory$.MODULE$;
    var trajectory = derive.derive(graph, hierarchy, original.atlas(), original.schemaVersion(),
      derive.derive$default$5()).toOption().get();
    var regenerated = StoryModel$.MODULE$.draftText(original.atlas(), graph, hierarchy, trajectory,
      original.featureSpaces(), original.sidecars(), original.featureRefs(), original.descriptors(),
      original.hypotheses(), original.sensoryProfiles(), original.receipt(), original.schemaVersion())
      .toOption().get();
    var checked = StoryValidator$.MODULE$.validate(regenerated);
    if (checked.validated().isEmpty()) throw new IllegalArgumentException(checked.report().toString());
    Files.writeString(Path.of(args[1]), codec.encode(checked.validated().get()) + "\\n");
  }
}
