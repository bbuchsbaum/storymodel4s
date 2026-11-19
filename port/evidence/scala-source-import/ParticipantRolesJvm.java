import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.TreeMap;
import storymodel4s.fixtures.wog.WarOfTheGhostsModel$;

/** Summarize role occurrences from the fixture's Scala API without exporting narrative text. */
class ParticipantRolesJvm {
  public static void main(String[] args) throws Exception {
    var edges = WarOfTheGhostsModel$.MODULE$.model().graph().relations().participants();
    var digest = MessageDigest.getInstance("SHA-256");
    var roles = new TreeMap<String, Integer>();
    var rows = edges.iterator();
    while (rows.hasNext()) {
      var edge = rows.next();
      String role = edge.role().toString();
      String line = String.join("\t", edge.meta().id(), edge.situation(), edge.entity(),
                                role, edge.meta().status().toString()) + "\n";
      digest.update(line.getBytes(StandardCharsets.UTF_8));
      roles.merge(role, 1, Integer::sum);
    }
    System.out.println("claims=" + edges.size());
    System.out.println("sha256=" + HexFormat.of().formatHex(digest.digest()));
    System.out.println("roles=" + roles);
  }
}
