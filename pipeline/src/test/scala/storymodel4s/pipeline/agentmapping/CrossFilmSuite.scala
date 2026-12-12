package storymodel4s.pipeline.agentmapping

import io.circe.Json
import java.nio.charset.StandardCharsets.UTF_8
import munit.FunSuite
import storymodel4s.codec.TimedSourceArtifactCodec
import storymodel4s.pipeline.agentmapping.CrossFilm.CrossFilmPolicy.*
import storymodel4s.pipeline.agentmapping.StudyReplay.{RecallUnit, UnitReply}

/** Synthetic labels, codes and Unicode sentinels only. No film, story or participant text. */
class CrossFilmSuite extends FunSuite:
  private def right[A](value: Either[?, A]): A = value.fold(x => fail(x.toString), identity)
  private def json(text: String): Json = right(io.circe.jawn.parse(text))
  private def get(doc: Json, k: String): Json = doc.hcursor.downField(k).focus.getOrElse(fail(k))
  private val parts = """[{"part":"p","start":"0","end":"99","numerator":"1","denominator":"1"}]"""
  private def fixture(a: Int = 40, b: Int = 9): CrossFilm =
    val csv =
      "ordinal,text,part,onset,end,group,group_label,locations,characters,collection,collection_label,target\n" +
        s"11,X1,p,0,1,$a,X,,,7,P,\n" +
        "13,X2,p,1,2,41,X,,,7,P,no\n" +
        s"15,X3,,,,$b,X,,,7,P,\n" +
        "16,X4,p,4,5,21,Y,,,7,P,\n" +
        "17,X5,p,6,7,20,Y,,,7,P,\n" +
        "18,X6,p,8,9,22,Y,,,3,Q,\n"
    val view = right(
      TimedSourceArtifactCodec.prepareChecked(csv.getBytes(UTF_8), parts.getBytes(UTF_8))
    )
    right(CrossFilm.prepare(view, json("""{"unaligned":{"7":"ZZ"}}"""), json(parts)))
  private val inventory = fixture()
  private val u = RecallUnit(3, Json.fromInt(70), "A😀 B C")
  private val us = Vector(u)
  private val base = json(
    """{"u":3,"opening":"A😀","narrative":40,"narrative_film":7,"narrative_row":11,
    "conf":0.9,"alts":[[40,0.9],[22,0.1]],"referent":40,"referent_film":7,"referent_row":11,
    "referent_conf":0.8,"referent_alts":[[40,0.8],[20,0.2]],"mentions":[]}"""
  )
  private def reading(edit: String = "{}"): inventory.CrossFilmPlan =
    inventory.plan(us, 0, UnitReply.Answered(base.deepMerge(json(edit))))
  private val change = json("""{"scene":9,"quote":"A😀","row":15,"rival":40,"rival_row":11,
     "contrast":"X3/X1","conf":0.9,"alts":[[9,0.9],[40,0.1]]}""")
  private def compareWith(edits: String = "{}", other: Json = Json.Null, id: Int = 3) =
    val proposal = change.deepMerge(json(edits))
    val answer = UnitReply.Answered(
      Json.obj("u" -> Json.fromInt(id), "narrative" -> proposal, "referent" -> other)
    )
    val (reply, audit) = reading("""{"conf":0.4}""").resolve(Full, Some(answer))
    val values = reply match
      case UnitReply.Answered(item) => item
      case _                        => fail("unexpected failure")
    (values, get(get(get(audit, "fields"), "narrative"), "reason").asString.getOrElse(""))

  test("neighbours follow source order, skip title rows and stop at film boundaries"):
    assertEquals(inventory.neighbours(40), Vector(9))
    assertEquals(inventory.neighbours(9), Vector(40, 21))
    assertEquals(inventory.neighbours(20), Vector(21))
    assertEquals(inventory.neighbours(22), Vector.empty)
    assertEquals(fixture(70, 4).neighbours(4), Vector(70, 21))

  test("repeated settings, gaps, a silent row and film-level speech remain distinct"):
    val prompt = inventory.firstPrompt(us, 3, 3)
    assert(prompt.contains("r15 untimed") && !prompt.contains("r13 "))
    assert(prompt.contains("dialogue (unaligned to rows)") && prompt.endsWith("3 inclusive."))
    val rival = reading("""{"conf":null}""").secondPrompt(Full).getOrElse(fail("no candidates"))
    assert(!rival.contains("ZZ") && !rival.contains("0.9") && !rival.contains("narrative"))
    assert(rival.contains("r18 ") && rival.contains("r17 ") && !rival.contains("r16 "))

  test("a short move and a genuine return trigger review even at high confidence"):
    val plan = reading("""{"mentions":[[9,"move","B"],[40,"move","C"]]}""")
    assert(plan.secondPrompt(Full).isDefined)
    assertEquals(plan.secondPrompt(Uncertain), None)
    val (reply, log) = plan.resolve(First, None)
    assertEquals(get(log, "opening"), json("""{"start":0,"endExclusive":3}"""))
    reply match
      case UnitReply.Answered(item) => assertEquals(get(item, "path"), json("[40,9,40]"))
      case _                        => fail("lost a return")

  test("a brief explanation is a mention and does not move the narrative"):
    val plan = reading("""{"mentions":[[9,"mention","B"]]}""")
    assert(!plan.shift && !plan.uncertain && plan.secondPrompt(Full).isEmpty)
    assert(
      reading(
        """{"referent":22,"referent_film":3,"referent_row":18,"referent_alts":[[22,1]]}"""
      ).different
    )
    val long =
      inventory.plan(Vector(u.copy(text = "A😀" + " Z" * 500)), 0, UnitReply.Answered(base))
    assert(long.secondPrompt(Full).isEmpty)

  test("use the lower score, including missing, and use identical isolated requests"):
    val high = reading()
    assertEquals(high.secondPrompt(Full), None)
    val low = reading("""{"referent_conf":0.79}""")
    assert(low.uncertain)
    assertEquals(low.secondPrompt(Full), low.secondPrompt(Uncertain))
    assertEquals(low.secondPrompt(Full), reading("""{"conf":null}""").secondPrompt(Full))
    assertEquals(low.candidates.toSet, Set(40, 9, 20, 22))

  test("a supported change affects its field alone"):
    val (item, reason) = compareWith()
    assertEquals(reason, "changed")
    assertEquals(get(item, "narrative"), Json.fromInt(9))
    assertEquals(get(item, "referent"), Json.fromInt(40))
    assertEquals(get(item, "referent_alts"), get(base, "referent_alts"))
    assertEquals(get(item, "path"), json("[9]"))

  test("a swapped row refuses the opening but retains valid referent evidence"):
    val (item, reason) = compareWith("""{"row":11}""", change.deepMerge(json("""{"quote":"B"}""")))
    assertEquals(reason, "row-mismatch")
    assertEquals(get(item, "narrative"), Json.fromInt(40))
    assertEquals(get(item, "referent"), Json.fromInt(9))

  test("a later phrase, an unsupported rival or a tie cannot relabel the opening"):
    assertEquals(compareWith("""{"quote":"B"}""")._2, "quote-mismatch")
    assertEquals(compareWith("""{"rival_row":18}""")._2, "row-mismatch")
    assertEquals(compareWith("""{"scene":21,"row":16}""")._2, "outside-candidates")
    assertEquals(compareWith("""{"alts":[[9,0.5],[40,0.5]]}""")._2, "tie-or-lower")
    assertEquals(compareWith("""{"contrast":""}""")._2, "no-contrast")
    assertEquals(compareWith(id = 4)._2, "unit-mismatch")

  test("film-only, none, a bad film link and failed processing stay distinct"):
    val plan = reading("""{"narrative":null,"referent":null,"referent_film":null,
      "alts":[],"referent_alts":[],"conf":0.1}""")
    assertEquals(plan.secondPrompt(Full), None)
    val (reply, doc) = plan.resolve(Full, None)
    assert(get(doc, "review").asBoolean.contains(true))
    val p = StudyReplay.ReplyProtocol.StrictChunked
    reply match
      case UnitReply.Answered(item) =>
        assertEquals(StudyReplay.stated(p, item, "narrative"), StudyReplay.Stated.Collection(7))
        assertEquals(StudyReplay.stated(p, item, "referent"), StudyReplay.Stated.NoAssignment)
      case _ => fail("lost title-only answer")
    val (invalid, _) = reading("""{"narrative_film":3}""").resolve(First, None)
    invalid match
      case UnitReply.Answered(item) =>
        assertEquals(
          StudyReplay.stated(p, item, "narrative"),
          StudyReplay.Stated.Invalid("missing-field")
        )
      case _ => fail("lost independent field")
    assertEquals(inventory.plan(us, 0, UnitReply.Omitted).resolve(Full, None)._1, UnitReply.Omitted)

  test("admit exactly one fenced object and preserve quote bytes"):
    val body = """{"units":[{"u":1,"quote":"r17 😀"}]}"""
    val fenced = "```json\r\n" + body + "\r\n```\n"
    assertEquals(CrossFilmStudy.items(fenced), Some(Vector(json("""{"u":1,"quote":"r17 😀"}"""))))
    assertEquals(CrossFilmStudy.items("x" + fenced), None)
    assertEquals(CrossFilmStudy.items(fenced + "x"), None)
    assertEquals(CrossFilmStudy.items("""{"units":[],"units":[]}"""), None)

  test("a redundant film number cannot erase a real scene or create a film level"):
    val csv = "ordinal,text,part,onset,end,group,group_label,locations,characters\n" +
      "11,X1,p,0,1,40,X,,\n"
    val view =
      right(TimedSourceArtifactCodec.prepareChecked(csv.getBytes(UTF_8), parts.getBytes(UTF_8)))
    val source = right(CrossFilm.prepare(view, Json.obj(), json(parts)))
    val (reply, audit) = source.plan(us, 0, UnitReply.Answered(base)).resolve(First, None)
    reply match
      case UnitReply.Answered(item) =>
        assertEquals(get(item, "narrative"), Json.fromInt(40))
        assertEquals(get(item, "narrative_film"), Json.Null)
      case _ => fail("lost valid scene")
    assertEquals(get(get(audit, "initialFilmNumbers"), "narrative"), Json.fromInt(7))
    val only = base.deepMerge(json("""{"narrative":null}"""))
    val (_, invalid) = source.plan(us, 0, UnitReply.Answered(only)).resolve(First, None)
    assertEquals(
      get(get(get(invalid, "fields"), "narrative"), "reason"),
      Json.fromString("invalid-first")
    )
