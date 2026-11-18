import java.nio.file.Files;
import java.nio.file.Path;
import scala.None$;
import scala.Option;
import scala.Some;
import scala.collection.immutable.Set$;
import scala.collection.immutable.Vector;
import storymodel4s.codec.StoryModelCodec$;
import storymodel4s.core.*;
import storymodel4s.story.*;

/** Produces the narrow synthetic boundary-belief archive from the admitted caused archive. */
class BoundaryBeliefs {
  static Vector<Evidence> one(Evidence value) {
    var b = Vector.<Evidence>newBuilder(); b.addOne(value); return b.result();
  }
  static Evidence evidence(String id, String unit, int start, int end) {
    var span = SpanSet$.MODULE$.one(new SpanRef(new Some<>(unit), TextSpan$.MODULE$.unsafe(start, end)));
    return new Evidence(id, new Some<>(span), Set$.MODULE$.<String>empty(),
      "fixture:boundary-beliefs-archive:v1", "synthetic", (Option) None$.MODULE$);
  }
  static BoundaryBelief belief(
      String afterUnit, int level, double raw, Option calibrated, String id, String evidenceUnit, int end) {
    return new BoundaryBelief(afterUnit, level, raw, calibrated, one(evidence(id, evidenceUnit, 0, end)));
  }
  static Vector<SurfaceUnit> extendedUnits(SurfaceAtlas atlas) {
    var sentence = atlas.sentences().head();
    var sourceId = atlas.source().id();
    var b = Vector.<SurfaceUnit>newBuilder(); b.addAll(atlas.units());
    b.addOne(new SurfaceUnit(sourceId + ":c0", SurfaceUnitKind$.MODULE$.Clause,
      TextSpan$.MODULE$.unsafe(0, 2), 0, new Some<>(sentence.id())));
    b.addOne(new SurfaceUnit(sourceId + ":c1", SurfaceUnitKind$.MODULE$.Clause,
      TextSpan$.MODULE$.unsafe(2, 4), 1, new Some<>(sentence.id())));
    b.addOne(new SurfaceUnit(sourceId + ":c2", SurfaceUnitKind$.MODULE$.Clause,
      TextSpan$.MODULE$.unsafe(4, 6), 2, new Some<>(sentence.id())));
    return b.result();
  }
  public static void main(String[] args) throws Exception {
    if (args.length != 2) throw new IllegalArgumentException("usage: BoundaryBeliefs <relations.json> <output.json>");
    var codec = StoryModelCodec$.MODULE$;
    var decoded = codec.decode(Files.readString(Path.of(args[0])));
    if (decoded.isLeft()) throw new IllegalArgumentException(decoded.toString());
    var original = decoded.toOption().get();
    var surface = original.atlas();
    var atlas = SurfaceAtlas$.MODULE$.unsafe(surface.source(), extendedUnits(surface));
    String c0 = surface.source().id() + ":c0";
    String c2 = surface.source().id() + ":c2";
    String sentence = surface.sentences().head().id();
    var boundaries = Vector.<BoundaryBelief>newBuilder();
    boundaries.addOne(belief(c0, 1, 0.25, (Option) None$.MODULE$, "boundary-interior-absent", sentence, 4));
    boundaries.addOne(belief(c2, 1, 0.875, new Some<>(0.0), "boundary-end-calibrated-zero", sentence, 6));
    boundaries.addOne(belief(c2, 2, 0.625, new Some<>(0.4), "boundary-end-calibrated", sentence, 6));
    var hierarchy = new NarrativeHierarchy(original.hierarchy().containment(), boundaries.result());
    var derive = DiscourseTrajectory$.MODULE$;
    var trajectory = derive.derive(original.graph(), hierarchy, atlas, original.schemaVersion(),
      derive.derive$default$5()).toOption().get();
    var drafted = StoryModel$.MODULE$.draftText(atlas, original.graph(), hierarchy, trajectory,
      original.featureSpaces(), original.sidecars(), original.featureRefs(), original.descriptors(),
      original.hypotheses(), original.sensoryProfiles(), original.receipt(), original.schemaVersion()).toOption().get();
    var result = StoryValidator$.MODULE$.validate(drafted);
    if (result.validated().isEmpty()) throw new IllegalArgumentException(result.report().render());
    Files.writeString(Path.of(args[1]), codec.encode(result.validated().get()) + "\n");
  }
}
