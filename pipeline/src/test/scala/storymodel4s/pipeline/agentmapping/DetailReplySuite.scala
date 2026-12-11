package storymodel4s.pipeline.agentmapping

import io.circe.Json
import io.circe.jawn.parse
import java.nio.file.{Files, Path}
import munit.FunSuite
import scala.jdk.CollectionConverters.*
import storymodel4s.core.{Checksum, TextSpan}
import storymodel4s.provider.agent.{
  ModelReply,
  ModelStopReason,
  Recordings,
  ReplyEvidence,
  TextExchange
}
import storymodel4s.recall.{
  DetailContentKind,
  DetailDiscourse,
  DetailRefusal,
  EpisodeScope,
  InterviewDiscourseFunction,
  MemoryAddress,
  PersonalKnowledgeKind,
  RecallDetailAtom,
  UnitDetails
}

/** Reads one recorded synthetic detail session and admits it (DL1-4).
  *
  * Every unit text and every reply here was written for this suite (project-authored, 2026): short
  * invented sentences such as "unit one went home". None is a story excerpt, a film annotation or
  * anyone's recall, and no model was called: the replies are hand-written stub output, recorded
  * into a temporary directory and served by the replay path.
  */
class DetailReplySuite extends FunSuite:
  import DetailReply.*

  private def right[E, A](value: Either[E, A]): A = value.fold(e => fail(e.toString), identity)
  private def str(s: String): Json = Json.fromString(s)

  private def removeAll(dir: Path): Unit =
    val walk = Files.walk(dir)
    try walk.iterator.asScala.toVector.reverse.foreach(p => { Files.delete(p); () })
    finally walk.close()

  private val provider = "provider"
  private val model = "detail-model"

  /** The invented recall: unit numbers 101 onward, so that a wire number is never an ordinal. */
  private val texts: Vector[String] = Vector(
    "unit one went home",
    "unit two said hi and went home, I think",
    "the box fell and the box rolled",
    "the star \uD83C\uDF1F shone",
    "went home went home",
    "the cat sat",
    "unit seven waved",
    "unit eight waved",
    "um yeah",
    "unit ten ran",
    "unit eleven hopped",
    "unit twelve hopped",
    "unit thirteen swam",
    "unit fourteen swam",
    "unit fifteen sang",
    "unit sixteen sang",
    "unit seventeen slept",
    "unit eighteen slept",
    "the cart r5 left",
    "unit twenty stayed",
    "unit twenty-one jumped",
    "unit twenty-two jumped",
    "unit twenty-three sat",
    "unit twenty-four sat",
    "unit twenty-five rested",
    "unit twenty-six rested",
    "aardvarks ran",
    "I, I went home",
    "the- the dog ran",
    "went home went home, then sat",
    "ant, ants ran",
    "unit thirty-two rested"
  )
  private val numbers: Vector[Int] = texts.indices.toVector.map(101 + _)

  /** The transcript offset of unit `u`: the texts joined by line breaks. */
  private def startOf(u: Int): Int = texts.take(u - 101).map(_.length + 1).sum

  private def q(s: String): String = Json.fromString(s).noSpaces
  private def atom(
      quote: String,
      kind: String,
      address: String,
      discourse: String,
      more: String = ""
  ): String =
    s"""{"q":${q(quote)},"kind":"$kind","address":"$address","discourse":"$discourse"$more}"""
  private def of(u: Int, quote: String): String = s""","of":{"u":$u,"q":${q(quote)}}"""
  private def unit(u: Int, atoms: String*): String =
    s"""{"u":$u,"atoms":[${atoms.mkString(",")}]}"""
  private def reply(units: String*): String = s"""{"units":[${units.mkString(",")}]}"""

  private val chunk0 = reply(
    unit(
      101,
      atom("went home", "event", "target", "content"),
      atom("unit one", "participant", "target", "content")
    ),
    unit(
      102,
      atom("went home", "event", "target", "repetition", of(101, "went home")),
      atom("I think", "discourse", "telling", "metacognitive"),
      atom("said hi", "dialogue", "target", "inference"),
      atom("unit two", "participant", "other", "content"),
      atom("unit two", "attribute", "other", "content"),
      atom("said hi", "event", "other", "content"),
      atom("and went home", "event", "habit-or-routine", "content")
    )
  )

  private val chunk1 = reply(
    unit(
      103,
      atom("", "event", "target", "content"),
      atom("the box", "participant", "target", "content"),
      atom("went away", "event", "target", "content"),
      atom("box rolled", "action", "target", "content"),
      atom("box fell", "event", "target", "content", ""","confidence":0.9"""),
      atom("box rolled", "event", "target", "content"),
      atom("box rolled", "event", "target", "content"),
      atom("fell", "event", "target", "content"),
      atom("rolled", "event", "elsewhere", "content"),
      atom("rolled", "temporal", "target", "aside"),
      atom("rolled", "spatial", "telling", "editorial"),
      atom("fell and", "discourse", "telling", "content"),
      atom("fell and the", "discourse", "target", "editorial"),
      "\"fell\"",
      """{"q":"fell","kind":"event","address":"target"}""",
      """{"q":5,"kind":"event","address":"target","discourse":"content"}""",
      atom("rolled", "relation", "target", "repetition", of(103, "the box"))
    ),
    unit(
      104,
      // A JSON escape of the high half of the emoji's surrogate pair, alone.
      "{\"q\":\"star \\ud83c\",\"kind\":\"perceptual\",\"address\":\"target\"," +
        "\"discourse\":\"content\"}",
      atom("the\u00a0star", "participant", "target", "content"),
      atom("the  star", "participant", "target", "content"),
      """{"q":"the\tstar","kind":"participant","address":"target","discourse":"content"}""",
      atom("shone", "event", "target", "content"),
      // The low half of the emoji's pair, then the words after it: a quote that starts inside.
      "{\"q\":\"\\udf1f shone\",\"kind\":\"event\",\"address\":\"target\"," +
        "\"discourse\":\"evaluation\"}",
      atom("star \uD83C\uDF1F", "perceptual", "target", "content")
    )
  )

  private val chunk2 = reply(
    unit(105, atom("home went home", "event", "target", "repetition", of(105, "went home"))),
    unit(
      106,
      atom("sat", "event", "target", "repetition", of(101, "went away")),
      atom("cat", "participant", "target", "repetition"),
      atom("the cat", "participant", "target", "content", of(101, "went home")),
      atom("cat sat", "event", "target", "repetition", of(106, "the cat sat")),
      atom("the cat", "attribute", "target", "repetition", of(107, "waved")),
      atom("cat", "event", "target", "repetition", of(999, "x")),
      atom(
        "sat",
        "attribute",
        "target",
        "repetition",
        ""","of":{"u":101,"q":"went home","why":"x"}"""
      ),
      atom("the cat sat", "event", "target", "repetition", of(101, "unit one")),
      atom("cat", "attribute", "target", "repetition", of(105, "home went home"))
    )
  )

  private val chunk3 =
    """{"units":[""" + Vector(
      unit(107),
      unit(107, atom("waved", "event", "target", "content")),
      """{"u":108,"atoms":[],"status":"done"}""",
      unit(103),
      "\"x\"",
      """{"u":"108","atoms":[]}"""
    ).mkString(",") + "]}"

  private val chunk5 = "Here you go:\n" + reply(unit(111), unit(112))
  private val chunk10 = """{"units":[{"u":121,"atoms":[ r4 ]},{"u":122,"atoms":[]}]}"""
  private val outOfOrder = reply(unit(114), unit(113))
  private val extraKey = """{"units":[{"u":115,"atoms":[]},{"u":116,"atoms":[]}],"model":"x"}"""
  private val duplicateKey = """{"units":[{"u":123,"atoms":[],"u":123},{"u":124,"atoms":[]}]}"""
  private val chunk9 = reply(
    unit(119, atom("cart r5 left", "event", "target", "content")),
    unit(120)
  )

  /** The tries recorded for each chunk, in order. */
  private val tries: Vector[Vector[String]] = Vector(
    Vector(chunk0),
    Vector(chunk1),
    Vector(chunk2),
    Vector(chunk3),
    Vector(reply(unit(109))),
    // Each chunk-level refusal is followed by a retry: read from a lawful retry, or refused with
    // the first try's reason when no retry is lawful.
    Vector(chunk5, reply(unit(111), unit(112))),
    Vector(
      outOfOrder,
      reply(unit(113), unit(114)) + "\nThat is all.",
      "```json\n" + reply(unit(113), unit(114)) + "\n```"
    ),
    Vector(extraKey, reply(unit(115), unit(116))),
    Vector("no", "still no", "never"),
    Vector("sorry", chunk9),
    Vector(chunk10, reply(unit(121), unit(122))),
    Vector(duplicateKey, duplicateKey, duplicateKey),
    Vector("""{"units":[{"u":125},{"u":126,"atoms":{}}]}"""),
    Vector(
      reply(
        unit(127, atom("ran", "event", "target", "repetition", of(127, "a"))),
        unit(128, atom("I went home", "event", "target", "repetition", of(128, "I")))
      )
    ),
    Vector(
      reply(
        unit(129, atom("the dog ran", "event", "target", "repetition", of(129, "the"))),
        unit(130, atom("then sat", "event", "target", "repetition", of(105, "went home")))
      )
    ),
    Vector(
      reply(unit(131, atom("ran", "event", "target", "repetition", of(131, "ant"))), unit(132))
    )
  )

  /** A scene study export of the invented recall, then its detail export with two units per chunk,
    * then the recorded replies. Returns the detail export and the recordings.
    */
  private def build(dir: Path): (Path, Path) =
    val scene = Files.createDirectory(dir.resolve("scene"))
    val lines = numbers.zip(texts).map((n, t) => s"[$n] $t").mkString("\n")
    val bounds = Vector((numbers.head, numbers.last))
    val prompts = bounds.map((lo, hi) => s"$lines\nmap $lo-$hi")
    val session = Json.obj(
      "participant" -> str("synthetic"),
      "session" -> str("trial"),
      "units" -> Json.fromValues(numbers.zip(texts).map { (n, t) =>
        Json.obj("u" -> Json.fromInt(n), "row" -> str(s"row-$n"), "text" -> str(t))
      }),
      "chunks" -> Json.fromValues(bounds.zip(prompts).map { case ((lo, hi), p) =>
        Json.obj("lo" -> Json.fromInt(lo), "hi" -> Json.fromInt(hi), "prompt" -> str(p))
      })
    )
    Files.writeString(scene.resolve("session-0.json"), session.noSpaces): Unit
    val system = "Return the requested unit mappings."
    val index = Json.obj(
      "schema" -> str(StudyExport.Schema),
      "model" -> str("scene-model"),
      "condition" -> str("synthetic-scene"),
      "system" -> str(system),
      "systemSha256" -> str(Checksum.ofText(system).hex),
      "replyProtocol" -> str("coercing-open/v1"),
      "attempts" -> Json.fromInt(3),
      "retrySuffix" -> str("\nretry {attempt}"),
      "unitLine" -> str("[{u}] {text}"),
      "chunkLine" -> str("map {lo}-{hi}"),
      "manifestSha256" -> str("0" * 64),
      "extras" -> Json.arr(),
      "sessions" -> Json.arr(
        Json.obj(
          "participant" -> str("synthetic"),
          "session" -> str("trial"),
          "file" -> str("session-0.json"),
          "promptSha256" -> Json.fromValues(prompts.map(p => str(Checksum.ofText(p).hex)))
        )
      )
    )
    Files.writeString(scene.resolve("index.json"), index.noSpaces): Unit
    val detail = dir.resolve("detail")
    right(DetailStudy.exportFrom(scene, model, 2, detail))
    val recordingDir = Files.createDirectory(dir.resolve("recordings"))
    val recordings = right(Recordings.open(recordingDir))
    val exported = right(StudyExport.index(detail))
    val chunks = right(StudyExport.session(detail, exported.sessions.head)).chunks
    assertEquals(chunks.size, tries.size)
    chunks.zip(tries).foreach { (c, replies) =>
      replies.zipWithIndex.foreach { (text, n) =>
        val asked =
          if n == 0 then c.prompt
          else c.prompt + DetailStudy.RetrySuffix.replace("{attempt}", n.toString)
        right(
          recordings.write(
            TextExchange.key(provider, model, DetailStudy.System, asked),
            ModelReply(model, text, ModelStopReason.EndTurn, ReplyEvidence.Authored)
          )
        )
      }
    }
    (detail, recordingDir)

  private def withExport[A](body: (Path, Path) => A): A =
    val dir = Files.createTempDirectory("detail-reply-test-")
    try
      val (detail, recordings) = build(dir)
      body(detail, recordings)
    finally removeAll(dir)

  private lazy val reading: SessionReading = withExport { (detail, recordings) =>
    right(DetailReply.read(detail, recordings, provider)) match
      case Vector(one) => one
      case other       => fail(s"expected one session, got ${other.size}")
  }

  private def outcome(u: Int): UnitOutcome =
    reading.units.find(_.u == u).map(_.outcome).getOrElse(fail(s"no unit $u"))

  private def admitted(u: Int): Vector[RecallDetailAtom] = outcome(u) match
    case UnitOutcome.Answered(atoms)   => atoms
    case UnitOutcome.Partial(atoms, _) => atoms
    case other                         => fail(s"unit $u: $other")

  /** The reasons of each refused atom of unit `u`, by its index in the reply. */
  private def refused(u: Int): Map[Int, List[AtomRefusal]] = outcome(u) match
    case UnitOutcome.Partial(_, refused) =>
      refused.toVector.map(r => r.index -> r.reasons.toChain.toList).toMap
    case other => fail(s"unit $u is not partial: $other")

  private def span(u: Int, from: Int, to: Int): TextSpan =
    TextSpan.unsafe(startOf(u) + from, startOf(u) + to)

  private def chunk(i: Int): ChunkReading = reading.chunks(i)

  // Token map.

  test("every token of the pinned prompt has a type, and every type has a token"):
    assertEquals(DetailTokens.Kinds.keySet, DetailWire.Kinds.toSet)
    assertEquals(DetailTokens.Addresses.keySet, DetailWire.Addresses.toSet)
    assertEquals(DetailTokens.Discourse.keySet, DetailWire.Discourse.toSet)
    DetailWire.Kinds.foreach(k => assert(DetailStudy.System.contains(s"- $k: "), k))
    DetailWire.Addresses.foreach(a => assert(DetailStudy.System.contains(s"- $a: "), a))
    DetailWire.Discourse.foreach(d => assert(DetailStudy.System.contains(s"- $d: "), d))
    assertEquals(DetailTokens.Kinds.values.toSet, DetailContentKind.values.toSet)
    import DetailTokens.{WireAddress, WireDiscourse}
    val addresses = DetailTokens.Addresses.values.toSet
    assertEquals(addresses.size, DetailWire.Addresses.size)
    EpisodeScope.values.foreach(s => assert(addresses(WireAddress.Episode(s)), s))
    PersonalKnowledgeKind.values.foreach(k => assert(addresses(WireAddress.Personal(k)), k))
    Vector(WireAddress.General, WireAddress.Telling, WireAddress.Unresolved)
      .foreach(a => assert(addresses(a), a))
    // Every function but `Repetition(of: DetailId)`, which states a repetition by an identifier
    // and is refused by the factory; a repetition is the `repetition` token with its `of`.
    val functions = Vector(
      InterviewDiscourseFunction.Metacognitive,
      InterviewDiscourseFunction.Editorial,
      InterviewDiscourseFunction.Evaluation,
      InterviewDiscourseFunction.ConversationalRepair,
      InterviewDiscourseFunction.TaskCommentary,
      InterviewDiscourseFunction.Association,
      InterviewDiscourseFunction.Inference
    )
    assertEquals(
      DetailTokens.Discourse.values.toSet,
      (functions.map(WireDiscourse.Function(_)) :+ WireDiscourse.Content :+
        WireDiscourse.Repetition).toSet
    )

  // Spans and admitted atoms.

  test("quotes resolve to exact UTF-16 spans in the transcript"):
    val one = admitted(101)
    assertEquals(
      one.map(a => (a.kind, a.support.spans.toVector)),
      Vector(
        DetailContentKind.Event -> Vector(span(101, 9, 18)),
        DetailContentKind.Participant -> Vector(span(101, 0, 8))
      )
    )
    // Unit 102 starts after unit 101 and its line break: offset 19.
    assertEquals(startOf(102), 19)
    assertEquals(outcome(101), UnitOutcome.Answered(one))
    val two = admitted(102)
    assertEquals(two.size, 7)
    val think = two.find(_.kind == DetailContentKind.Discourse).getOrElse(fail("no remark"))
    assertEquals(think.support.spans.toVector, Vector(TextSpan.unsafe(51, 58)))
    assertEquals(think.address, MemoryAddress.Discourse(InterviewDiscourseFunction.Metacognitive))
    val again = two.find(_.repeats.isDefined).getOrElse(fail("no repetition"))
    assertEquals(again.support.spans.toVector, Vector(TextSpan.unsafe(40, 49)))
    assertEquals(
      again.repeats.map(t => (t.unit, t.support.spans.toVector)),
      Some(reading.units.head.unit -> Vector(TextSpan.unsafe(9, 18)))
    )
    // A whole surrogate pair is quoted and admitted, its two code units counted.
    val star = admitted(104).find(_.kind == DetailContentKind.Perceptual).getOrElse(fail("star"))
    assertEquals(star.support.spans.toVector, Vector(span(104, 4, 11)))

  test(
    "an episode address with a non-content function keeps the episode; the atom has the function"
  ):
    val said = admitted(102).find(_.kind == DetailContentKind.Dialogue).getOrElse(fail("said"))
    assertEquals(said.address, MemoryAddress.Episode(reading.target, EpisodeScope.TargetSpecific))
    assertEquals(said.discourse, DetailDiscourse.Function(InterviewDiscourseFunction.Inference))
    val habit = admitted(102).find(_.address.isInstanceOf[MemoryAddress.PersonalKnowledge])
    assertEquals(
      habit.map(_.address),
      Some(MemoryAddress.PersonalKnowledge(PersonalKnowledgeKind.HabitOrRoutine))
    )

  test("the target episode is the session's; an unidentified episode is one per mention"):
    assertEquals(
      reading.target,
      DetailReply.targetEpisode(
        "synthetic",
        "trial",
        StudyExport
          .unitsChecksum(
            numbers.zip(texts).map((n, t) => StudyReplay.RecallUnit(n, str(s"row-$n"), t))
          )
          .hex
      )
    )
    def episodes(scope: EpisodeScope) = admitted(102).collect { a =>
      a.address match
        case MemoryAddress.Episode(id, `scope`) => (a.kind, a.support.spans.head.start, id)
    }
    val other = episodes(EpisodeScope.OtherSpecific)
    assertEquals(other.size, 3)
    val byStart = other.groupMap(_._2)(_._3).view.mapValues(_.distinct).toMap
    // The two atoms on "unit two" share one episode; "said hi" names another.
    assertEquals(byStart.values.map(_.size).toSet, Set(1))
    assertEquals(byStart.size, 2)
    assertNotEquals(byStart(19), byStart(28))
    assert(!other.map(_._3).contains(reading.target))

  // Atom refusals: the quote.

  test("a quote that is empty is refused"):
    assertEquals(refused(103)(0), List(AtomRefusal.QuoteEmpty))

  test("a quote that is not found is refused"):
    assertEquals(refused(103)(2), List(AtomRefusal.QuoteNotFound))

  test("a quote found twice is refused, never resolved to its first occurrence"):
    assertEquals(refused(103)(1), List(AtomRefusal.QuoteFoundSeveral(2)))

  test("a quote that ends inside a surrogate pair is refused"):
    assertEquals(refused(104)(0), List(AtomRefusal.QuoteSplitsSurrogate))

  test("a no-break space, a doubled space and a tab are not spaces"):
    assertEquals(refused(104)(1), List(AtomRefusal.QuoteNotFound))
    assertEquals(refused(104)(2), List(AtomRefusal.QuoteNotFound))
    assertEquals(refused(104)(3), List(AtomRefusal.QuoteNotFound))
    assertEquals(admitted(104).size, 2)

  // Atom refusals: tokens and keys.

  test("an unknown kind token is refused"):
    assertEquals(refused(103)(3), List(AtomRefusal.UnknownKind("action")))

  test("an unknown address token is refused"):
    assertEquals(refused(103)(8), List(AtomRefusal.UnknownAddress("elsewhere")))

  test("an unknown discourse token is refused"):
    assertEquals(refused(103)(9), List(AtomRefusal.UnknownDiscourse("aside")))

  test("any other key in an atom is refused, an authority field included"):
    assertEquals(refused(103)(4), List(AtomRefusal.ExtraKey("confidence")))

  test("an atom that is not an object, lacks a key or has a non-string value is refused"):
    assertEquals(refused(103)(13), List(AtomRefusal.NotAnObject))
    assertEquals(refused(103)(14), List(AtomRefusal.MissingKey("discourse")))
    assertEquals(refused(103)(15), List(AtomRefusal.NotAString("q")))

  test("an exact duplicate of quote and kind refuses both atoms"):
    assertEquals(refused(103)(5), List(AtomRefusal.DuplicateQuoteAndKind))
    assertEquals(refused(103)(6), List(AtomRefusal.DuplicateQuoteAndKind))

  test("kind discourse exactly when address telling"):
    assertEquals(refused(103)(10), List(AtomRefusal.KindAddressMismatch("spatial", "telling")))
    assertEquals(refused(103)(12), List(AtomRefusal.KindAddressMismatch("discourse", "target")))

  test("a telling atom's discourse is never content"):
    assertEquals(refused(103)(11), List(AtomRefusal.TellingDiscourse("content")))

  test("a partial unit keeps its admitted atoms"):
    assertEquals(
      admitted(103).map(a => (a.kind, a.support.spans.toVector)),
      Vector(DetailContentKind.Event -> Vector(span(103, 8, 12)))
    )
    assertEquals(refused(103).size, 16)

  // Atom refusals: repetitions.

  test("an unresolved repetition target is refused"):
    assertEquals(refused(106)(0), List(AtomRefusal.OfQuoteNotFound))

  test("a repetition needs its of, and only a repetition has one"):
    assertEquals(refused(106)(1), List(AtomRefusal.RepetitionWithoutOf))
    assertEquals(refused(106)(2), List(AtomRefusal.OfWithoutRepetition))

  test("an of naming no unit of the session, or with another key, is refused"):
    assertEquals(refused(106)(5), List(AtomRefusal.OfUnitNotShown(999)))
    assertEquals(refused(106)(6), List(AtomRefusal.OfExtraKey("why")))

  test("the factory decides overlap and earlier-ness of a resolved target"):
    val own = reading.units.find(_.u == 106).map(_.unit).getOrElse(fail("106"))
    val later = reading.units.find(_.u == 107).map(_.unit).getOrElse(fail("107"))
    assertEquals(
      refused(106)(3),
      List(AtomRefusal.Admission(DetailRefusal.RepetitionOfOwnSupport(own, own)))
    )
    assertEquals(
      refused(106)(4),
      List(AtomRefusal.Admission(DetailRefusal.RepetitionTargetNotEarlier(own, later)))
    )
    assertEquals(admitted(106).size, 2)

  test("a quote that starts inside a surrogate pair is refused"):
    assertEquals(refused(104)(5), List(AtomRefusal.QuoteSplitsSurrogate))

  test("an immediate repeat is found by whole words, across punctuation"):
    assertEquals(refused(128)(0), List(AtomRefusal.ImmediateRepeatAtUnitStart))
    assertEquals(refused(129)(0), List(AtomRefusal.ImmediateRepeatAtUnitStart))

  test("letters inside a word are not a repeated word"):
    // "aardvarks ran" does not open with the word "a"; the quote is simply found four times.
    assertEquals(refused(127)(0), List(AtomRefusal.OfQuoteFoundSeveral(4)))
    // "ant, ants" says "ant" once as a word and once inside "ants": no repeat.
    assertEquals(refused(131)(0), List(AtomRefusal.OfQuoteFoundSeveral(2)))

  test("a repeat at the start of the atom's unit does not explain an of in another unit"):
    // Unit 130 opens with "went home went home", but the of names unit 105.
    assertEquals(refused(130)(0), List(AtomRefusal.OfQuoteFoundSeveral(2)))

  test("an immediate repeat at a unit's start has its own reason"):
    assertEquals(refused(105)(0), List(AtomRefusal.ImmediateRepeatAtUnitStart))
    // Control: the same failure in a unit that does not open with a repeat keeps its reason.
    assertEquals(refused(103)(16), List(AtomRefusal.OfQuoteFoundSeveral(2)))

  // Unit refusals.

  test("a unit given twice is unparsable, and neither answer is taken"):
    assertEquals(
      outcome(107),
      UnitOutcome.Unparsable(Unreadable.Unit(UnitRefusal.GivenTwice(2)))
    )

  test("any other key in a unit item refuses the unit"):
    assertEquals(
      outcome(108),
      UnitOutcome.Unparsable(Unreadable.Unit(UnitRefusal.ExtraKey("status")))
    )

  test("items that answer no asked unit are counted as strays"):
    assertEquals(
      chunk(3).stray,
      Vector(StrayItem.NotAsked(103), StrayItem.NotAnObject, StrayItem.UnitKeyInvalid)
    )
    assertEquals(chunk(3).outcome, ChunkOutcome.Read(0))
    // The stray item for unit 103 changed nothing there.
    assertEquals(refused(103).size, 16)

  test("a unit item without atoms, or with atoms that are not an array, is unparsable"):
    assertEquals(outcome(125), UnitOutcome.Unparsable(Unreadable.Unit(UnitRefusal.AtomsMissing)))
    assertEquals(outcome(126), UnitOutcome.Unparsable(Unreadable.Unit(UnitRefusal.AtomsNotArray)))

  test("a unit with no atoms is answered; an asked unit not given is omitted"):
    assertEquals(outcome(109), UnitOutcome.Answered(Vector.empty))
    assertEquals(outcome(110), UnitOutcome.Omitted)

  // Chunk refusals.

  test("each reply shape the driver's old reader took is refused whole by this one"):
    // The shapes `AgentReplay.parseReply` reads and the chunk-level reading refuses. Extra key and
    // out of order are refused by `readChunk`, below: chunks 6 and 7.
    val body = reply(unit(111), unit(112))
    assertEquals(DetailReply.readRaw(body).map(_.keys.toVector), Right(Vector("units")))
    assertEquals(DetailReply.readRaw(chunk5), Left(ChunkRefusal.SurroundingText))
    assertEquals(DetailReply.readRaw(body + "\nThat is all."), Left(ChunkRefusal.SurroundingText))
    assertEquals(
      DetailReply.readRaw("```json\n" + body + "\n```"),
      Left(ChunkRefusal.SurroundingText)
    )
    assertEquals(DetailReply.readRaw(chunk10), Left(ChunkRefusal.NotJson))
    assertEquals(DetailReply.readRaw(duplicateKey), Left(ChunkRefusal.DuplicateKey))
    assertEquals(DetailReply.readRaw("[]"), Left(ChunkRefusal.NotAnObject))

  test("text around the object: the try is refused and the lawful retry is read"):
    assertEquals(chunk(5).outcome, ChunkOutcome.Read(1))
    assertEquals(chunk(5).tries, 2)
    Vector(111, 112).foreach(u => assertEquals(outcome(u), UnitOutcome.Answered(Vector.empty)))

  test("no lawful try: the chunk is refused with the first try's reason"):
    // Try 0 is out of order; tries 1 and 2 have text after the object and a code fence.
    val why = ChunkRefusal.UnitsOutOfOrder(113, 114)
    assertEquals(chunk(6).outcome, ChunkOutcome.Refused(0, why))
    assertEquals(chunk(6).tries, 3)
    assertEquals(outcome(113), UnitOutcome.Unparsable(Unreadable.Chunk(why)))

  test("any other top-level key refuses the try, and the lawful retry is read"):
    assertEquals(chunk(7).outcome, ChunkOutcome.Read(1))
    assertEquals(outcome(115), UnitOutcome.Answered(Vector.empty))

  test("a chunk whose every try is not JSON leaves its units unparsable"):
    assertEquals(chunk(8).outcome, ChunkOutcome.Refused(0, ChunkRefusal.NotJson))
    assertEquals(chunk(8).tries, 3)
    assertEquals(
      outcome(117),
      UnitOutcome.Unparsable(Unreadable.Chunk(ChunkRefusal.NotJson))
    )

  test("the accepted try is read raw, so a row-like word in a quote stays as written"):
    assertEquals(chunk(9).outcome, ChunkOutcome.Read(1))
    assertEquals(
      admitted(119).map(_.support.spans.toVector),
      Vector(Vector(span(119, 4, 16)))
    )
    // The driver's reader would have read the quote as "cart 5 left", which is not in the unit.
    val rewritten = AgentReplay
      .parseReply(chunk9)
      .flatMap(
        _.hcursor.downField("units").downN(0).downField("atoms").downN(0).get[String]("q").toOption
      )
    assertEquals(rewritten, Some("cart 5 left"))

  test("an r-label in place of a unit number refuses the try, and the lawful retry is read"):
    assertEquals(chunk(10).outcome, ChunkOutcome.Read(1))
    assertEquals(outcome(122), UnitOutcome.Answered(Vector.empty))

  test("a key given twice in one object refuses the chunk"):
    assertEquals(chunk(11).outcome, ChunkOutcome.Refused(0, ChunkRefusal.DuplicateKey))
    assertEquals(chunk(11).tries, 3)

  // Counts and the inventory.

  test("refusals are counted by reason"):
    val counts = reading.atomRefusals
    assertEquals(counts.get("QuoteNotFound"), Some(4))
    assertEquals(counts.get("DuplicateQuoteAndKind"), Some(2))
    assertEquals(counts.get("ImmediateRepeatAtUnitStart"), Some(3))
    assertEquals(counts.get("Admission.RepetitionOfOwnSupport"), Some(1))
    assertEquals(
      counts.values.sum,
      reading.units
        .map(_.outcome)
        .collect { case UnitOutcome.Partial(_, r) =>
          r.length
        }
        .sum
    )
    assertEquals(
      reading.outcomes,
      Map("answered" -> 12, "partial" -> 9, "omitted" -> 1, "unparsable" -> 10)
    )

  test("the inventory files the answered units only"):
    val answered = reading.units.collect { case UnitReading(_, id, UnitOutcome.Answered(_)) => id }
    assertEquals(reading.inventory.inventoried, answered)
    val partial = reading.units.find(_.u == 103).map(_.unit).getOrElse(fail("103"))
    assertEquals(reading.inventory.details(partial), UnitDetails.NotInventoried)
    assertEquals(reading.inventory.size, admitted(101).size + admitted(102).size + 1)
    assert(reading.inventory.describes(reading.recall))

  // The export's binding to this build's prompt.

  private def rewriteIndex(detail: Path)(edit: Json => Json): Unit =
    val path = detail.resolve("index.json")
    Files.writeString(path, edit(right(parse(Files.readString(path)))).spaces2): Unit

  test("an export of another protocol, recipe or system text is refused before anything is read"):
    def refusedWith(edit: Json => Json): Either[ExportRefusal, Vector[SessionReading]] =
      withExport { (detail, recordings) =>
        rewriteIndex(detail)(edit)
        DetailReply.read(detail, recordings, provider)
      }
    // Control: unchanged, the export reads.
    assert(refusedWith(identity).isRight)
    assertEquals(
      refusedWith(_.mapObject(_.add("replyProtocol", str("strict-chunked/v1")))),
      Left(ExportRefusal.NotDetailProtocol("strict-chunked/v1"))
    )
    assertEquals(
      refusedWith(_.mapObject(_.add("promptRecipe", str("recall-detail-inventory/v0")))),
      Left(ExportRefusal.RecipeDiffers(Some("recall-detail-inventory/v0")))
    )
    assertEquals(
      refusedWith(_.mapObject(_.remove("promptRecipe"))),
      Left(ExportRefusal.RecipeDiffers(None))
    )
    val other = DetailStudy.System + " "
    assertEquals(
      refusedWith(
        _.mapObject(
          _.add("system", str(other)).add("systemSha256", str(Checksum.ofText(other).hex))
        )
      ),
      Left(ExportRefusal.SystemDiffers(Checksum.ofText(other).hex))
    )
    assertEquals(
      refusedWith(_.mapObject(_.add("chunkLine", str("Units {lo} to {hi}.")))),
      Left(ExportRefusal.ParameterDiffers("chunkLine"))
    )
    assertEquals(
      refusedWith(_.mapObject(_.add("retrySuffix", str("\nRetry ({attempt})")))),
      Left(ExportRefusal.ParameterDiffers("retrySuffix"))
    )
    assertEquals(
      refusedWith(_.mapObject(_.add("unitLine", str("({u}) {text}")))),
      Left(ExportRefusal.ParameterDiffers("unitLine"))
    )

  test("an export that allows another number of tries is refused"):
    val result = withExport { (detail, recordings) =>
      rewriteIndex(detail)(_.mapObject(_.add("attempts", Json.fromInt(2))))
      DetailReply.read(detail, recordings, provider)
    }
    assertEquals(result, Left(ExportRefusal.AttemptsDiffer(2)))

  test("a recorded prompt this build would not render is refused"):
    val result = withExport { (detail, recordings) =>
      val index = right(StudyExport.index(detail))
      val entry = index.sessions.head
      val path = detail.resolve(entry.file)
      val doc = right(parse(Files.readString(path)))
      val chunks = right(doc.hcursor.get[Vector[Json]]("chunks"))
      val prompt = right(chunks.head.hcursor.get[String]("prompt")) + "\nAlso be brief."
      val edited = chunks.updated(0, chunks.head.mapObject(_.add("prompt", str(prompt))))
      Files.writeString(
        path,
        doc.mapObject(_.add("chunks", Json.fromValues(edited))).noSpaces
      ): Unit
      rewriteIndex(detail)(
        _.hcursor
          .downField("sessions")
          .downN(0)
          .downField("promptSha256")
          .downN(0)
          .set(str(Checksum.ofText(prompt).hex))
          .top
          .getOrElse(fail("no hash"))
      )
      DetailReply.read(detail, recordings, provider)
    }
    assertEquals(result, Left(ExportRefusal.PromptDiffers("synthetic_trial", 0)))

  test("a try the replay needs and nobody recorded refuses the session"):
    val result = withExport { (detail, recordings) =>
      val index = right(StudyExport.index(detail))
      val c = right(StudyExport.session(detail, index.sessions.head)).chunks(4)
      val key = TextExchange.key(provider, model, DetailStudy.System, c.prompt)
      val files = Files.list(recordings)
      try
        files.iterator.asScala.filter(_.getFileName.toString.contains(key.checksum.hex)).foreach {
          p =>
            Files.delete(p)
        }
      finally files.close()
      DetailReply.read(detail, recordings, provider)
    }
    assertEquals(result, Left(ExportRefusal.Unrecorded("synthetic_trial", 4, 0)))

  test("a refused try whose retry nobody recorded refuses the session"):
    val result = withExport { (detail, recordings) =>
      val index = right(StudyExport.index(detail))
      val c = right(StudyExport.session(detail, index.sessions.head)).chunks(5)
      val retry = c.prompt + DetailStudy.RetrySuffix.replace("{attempt}", "1")
      val key = TextExchange.key(provider, model, DetailStudy.System, retry)
      val files = Files.list(recordings)
      try
        files.iterator.asScala.filter(_.getFileName.toString.contains(key.checksum.hex)).foreach {
          p =>
            Files.delete(p)
        }
      finally files.close()
      DetailReply.read(detail, recordings, provider)
    }
    assertEquals(result, Left(ExportRefusal.Unrecorded("synthetic_trial", 5, 1)))
