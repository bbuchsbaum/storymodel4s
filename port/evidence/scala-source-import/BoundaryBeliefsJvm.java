import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import scala.Option;
import scala.collection.Iterator;
import storymodel4s.codec.StoryModelCodec$;
import storymodel4s.core.SpanRef;
import storymodel4s.core.SurfaceUnit;
import storymodel4s.core.TextSpan;
import storymodel4s.fixtures.wog.WarOfTheGhostsModel$;
import storymodel4s.story.BoundaryBelief;
import storymodel4s.story.SegmentNode;

/** Emits the checked WOG model and a source-free boundary/support audit from the pinned JVM API. */
class BoundaryBeliefsJvm {
  record Candidate(String afterUnit, int ordinal, int offset, int level, double rawScore,
                   List<String> endingSegments, List<String> interiorSegments) {}
  record Support(String id, int level, int start, int end) {}

  static String quote(String value) {
    return "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
  }

  static List<SpanRef> refs(Option<?> maybeSpans) {
    var out = new ArrayList<SpanRef>();
    if (maybeSpans.isDefined()) {
      var spans = (storymodel4s.core.SpanSet) maybeSpans.get();
      Iterator<?> it = spans.refs().iterator();
      while (it.hasNext()) out.add((SpanRef) it.next());
    }
    return out;
  }

  static String ids(List<String> values) {
    return values.stream().map(BoundaryBeliefsJvm::quote).collect(java.util.stream.Collectors.joining(", ", "[", "]"));
  }

  static String audit(List<Candidate> candidates, int supportCount) {
    var out = new StringBuilder();
    out.append("{\n  \"schema\": \"storymodel.boundary-beliefs-wog/v1\",\n");
    out.append("  \"candidateCount\": ").append(candidates.size()).append(",\n");
    out.append("  \"positiveTextSupportCount\": ").append(supportCount).append(",\n");
    out.append("  \"candidates\": [\n");
    for (int i = 0; i < candidates.size(); i++) {
      var c = candidates.get(i);
      out.append("    {\"afterUnit\": ").append(quote(c.afterUnit())).append(", \"ordinal\": ")
          .append(c.ordinal()).append(", \"offset\": ").append(c.offset())
          .append(", \"level\": ").append(c.level()).append(", \"rawScore\": ")
          .append(c.rawScore()).append(", \"endingSegments\": ").append(ids(c.endingSegments()))
          .append(", \"interiorSegments\": ").append(ids(c.interiorSegments())).append("}");
      out.append(i + 1 == candidates.size() ? "\n" : ",\n");
    }
    return out.append("  ]\n}\n").toString();
  }

  public static void main(String[] args) throws Exception {
    if (args.length != 2) {
      throw new IllegalArgumentException("usage: BoundaryBeliefsJvm <archive-output> <source-free-audit-output>");
    }
    var model = WarOfTheGhostsModel$.MODULE$.model();
    var atlas = model.atlas();
    var supports = new ArrayList<Support>();
    Iterator<scala.Tuple2<String, SegmentNode>> segments = model.graph().segments().iterator();
    while (segments.hasNext()) {
      var pair = segments.next();
      var segment = pair._2();
      for (SpanRef ref : refs(segment.support().textSpans())) {
        TextSpan span = ref.span();
        if (span.endExclusive() > span.start()) supports.add(new Support(segment.id(), segment.level(), span.start(), span.endExclusive()));
      }
    }
    var candidates = new ArrayList<Candidate>();
    Iterator<BoundaryBelief> beliefs = model.hierarchy().boundaryBeliefs().iterator();
    while (beliefs.hasNext()) {
      var belief = beliefs.next();
      SurfaceUnit unit = atlas.byId().apply(belief.afterUnit());
      int boundary = unit.span().endExclusive();
      var atLevel = supports.stream().filter(s -> s.level() == belief.level()).toList();
      var ending = atLevel.stream()
          .filter(s -> atLevel.stream().filter(t -> t.id().equals(s.id())).mapToInt(Support::end).max().orElse(-1) == boundary)
          .map(Support::id).distinct().sorted().toList();
      var interior = atLevel.stream().filter(s -> s.start() < boundary && boundary <= s.end())
          .filter(s -> atLevel.stream().filter(t -> t.id().equals(s.id())).mapToInt(Support::end).max().orElse(-1) > boundary)
          .map(Support::id).distinct().sorted().toList();
      candidates.add(new Candidate(belief.afterUnit(), unit.ordinal(), boundary,
          belief.level(), belief.rawScore(), ending, interior));
    }
    candidates.sort(Comparator.comparingInt(Candidate::ordinal).thenComparingInt(Candidate::level));
    boolean rejected = candidates.stream().anyMatch(c -> c.ordinal() == 25 && c.level() == 1 && c.rawScore() == 0.3);
    if (!rejected) throw new AssertionError("missing rejected WOG boundary candidate");

    Files.writeString(Path.of(args[0]), StoryModelCodec$.MODULE$.encode(model) + "\n");
    Files.writeString(Path.of(args[1]), audit(candidates, supports.size()));
    System.out.println("candidateCount=" + candidates.size() + " positiveTextSupports=" + supports.size()
        + " rejectedOrdinal=25 rejectedLevel=1 rejectedRawScore=0.3");
  }
}
