import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.TreeMap;
import storymodel4s.fixtures.wog.WarOfTheGhostsModel$;
import storymodel4s.story.SituationNode;

/** Hash event identity, original context and declared qualifiers without exporting source text. */
class EventQualifiersJvm {
  public static void main(String[] args) throws Exception {
    var sorted = new TreeMap<String, String>();
    var situations = WarOfTheGhostsModel$.MODULE$.model().graph().situations().valuesIterator();
    while (situations.hasNext()) {
      if (situations.next() instanceof SituationNode.Event wrapped) {
        var event = wrapped.node();
        String aspect = event.aspect().isDefined() ? event.aspect().get().toString() : "";
        sorted.put(event.id(), String.join("\t", event.id(), event.context(),
            event.polarity().toString(), event.modality().toString(), aspect) + "\n");
      }
    }
    var sha = MessageDigest.getInstance("SHA-256");
    sorted.values().forEach(row -> sha.update(row.getBytes(StandardCharsets.UTF_8)));
    System.out.println(sorted.size() + " events " + HexFormat.of().formatHex(sha.digest()));
  }
}
