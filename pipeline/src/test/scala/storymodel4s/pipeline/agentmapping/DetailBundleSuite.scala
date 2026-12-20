package storymodel4s.pipeline.agentmapping

import cats.data.NonEmptyChain
import io.circe.{ACursor, Json}
import io.circe.jawn.parse
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.{Files, Path}
import munit.FunSuite
import scala.compiletime.constValueTuple
import scala.deriving.Mirror
import scala.jdk.CollectionConverters.*
import storymodel4s.codec.TimedSourceArtifactCodec
import storymodel4s.core.{Checksum, DetailId, SpanSet, TextSpan}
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
  RecallDetailAtom,
  RecallUnitId,
  RepetitionTarget
}

/** The detail block of a study bundle (DL1-5), on one recorded synthetic study.
  *
  * Every unit text, source row and reply here was written for this suite (project-authored, 2026):
  * short invented sentences such as "the red kite rose over the hill". None is a story excerpt, a
  * film annotation or anyone's recall, and no model was called: the replies are hand-written stub
  * output, recorded into a temporary directory and served by the replay path. The committed bundle
  * `agentmapping/detail-bundle/synthetic.bundle.json` is this suite's output; its admission record
  * is the `ADMISSION.txt` beside it.
  */
class DetailBundleSuite extends FunSuite:
  import DetailBundle.{Invalid, Unbound}

  private def right[E, A](value: Either[E, A]): A = value.fold(e => fail(e.toString), identity)
  private def str(s: String): Json = Json.fromString(s)

  private def removeAll(dir: Path): Unit =
    val walk = Files.walk(dir)
    try walk.iterator.asScala.toVector.reverse.foreach(p => { Files.delete(p); () })
    finally walk.close()

  private def withDir[A](body: Path => A): A =
    val dir = Files.createTempDirectory("detail-bundle-test-")
    try body(dir)
    finally removeAll(dir)

  private val provider = "provider"
  private val sceneModel = "scene-model"
  private val detailModel = "detail-model"
  private val sceneSystem = "Return the requested unit mappings."

  /** The invented recall, numbered 11 onward so that a wire number is never an ordinal. */
  private val texts: Vector[String] = Vector(
    "the red kite rose over the hill",
    "I think it rose again over the hill",
    "my aunt flew kites on Sundays",
    "then the string broke",
    "um sorry",
    "a star 🌟 fell",
    "the end",
    "yes that was all"
  )
  private val numbers: Vector[Int] = texts.indices.toVector.map(11 + _)

  /** A scene export of the invented recall, with source, parts and one recorded scene reply. */
  private def sceneExport(
      dir: Path,
      name: String,
      session: String = "trial",
      row: Int => String = n => s"row-$n",
      participant: String = "p"
  ): Path =
    val scene = Files.createDirectory(dir.resolve(name))
    def write(file: String, text: String): Unit = Files.writeString(scene.resolve(file), text): Unit
    write(
      "source.csv",
      "ordinal,text,part,onset,end,group,group_label,locations,characters\n" +
        "1,a kite in the wind,part,0,10,10,kite,,\n2,a string that snaps,part,10,20,30,string,,\n"
    )
    write(
      "parts.json",
      """[{"part":"part","start":"0","end":"20","numerator":"1","denominator":"1"}]"""
    )
    val shown = numbers.zip(texts).map((n, t) => s"[$n] $t").mkString("\n")
    val prompt = s"$shown\nmap ${numbers.head}-${numbers.last}"
    write(
      "session.json",
      Json
        .obj(
          "participant" -> str(participant),
          "session" -> str(session),
          "units" -> Json.fromValues(numbers.zip(texts).map { (n, t) =>
            Json.obj("u" -> Json.fromInt(n), "row" -> str(row(n)), "text" -> str(t))
          }),
          "chunks" -> Json.arr(
            Json.obj(
              "lo" -> Json.fromInt(numbers.head),
              "hi" -> Json.fromInt(numbers.last),
              "prompt" -> str(prompt)
            )
          )
        )
        .noSpaces
    )
    write(
      "index.json",
      Json
        .obj(
          "schema" -> str(StudyExport.Schema),
          "model" -> str(sceneModel),
          "condition" -> str("synthetic-scene"),
          "system" -> str(sceneSystem),
          "systemSha256" -> str(Checksum.ofText(sceneSystem).hex),
          "replyProtocol" -> str("coercing-open/v1"),
          "attempts" -> Json.fromInt(3),
          "retrySuffix" -> str(" retry {attempt}"),
          "unitLine" -> str("[{u}] {text}"),
          "chunkLine" -> str("map {lo}-{hi}"),
          "manifestSha256" -> str("0" * 64),
          "extras" -> Json.arr(),
          "sessions" -> Json.arr(
            Json.obj(
              "participant" -> str(participant),
              "session" -> str(session),
              "file" -> str("session.json"),
              "promptSha256" -> Json.arr(str(Checksum.ofText(prompt).hex))
            )
          )
        )
        .noSpaces
    )
    scene

  private def q(s: String): String = Json.fromString(s).noSpaces
  private def atom(quote: String, kind: String, address: String, discourse: String): String =
    s"""{"q":${q(quote)},"kind":"$kind","address":"$address","discourse":"$discourse"}"""
  private def unit(u: Int, atoms: String*): String =
    s"""{"u":$u,"atoms":[${atoms.mkString(",")}]}"""
  private def reply(units: String*): String = s"""{"units":[${units.mkString(",")}]}"""

  private val aunt = reply(
    unit(
      13,
      atom("my aunt", "participant", "other", "content"),
      atom("flew kites on Sundays", "event", "habit-or-routine", "content")
    )
  )

  /** The tries recorded for each detail chunk of two units, in order. */
  private val tries: Vector[Vector[String]] = Vector(
    Vector(
      reply(
        unit(
          11,
          atom("the red kite", "participant", "target", "content"),
          atom("red", "attribute", "target", "content"),
          atom("rose over the hill", "event", "target", "content")
        ),
        unit(
          12,
          atom("I think", "discourse", "telling", "metacognitive"),
          """{"q":"rose again","kind":"event","address":"target","discourse":"repetition",""" +
            """"of":{"u":11,"q":"rose"}}""",
          atom("over the hill", "spatial", "target", "content"),
          atom("flew", "event", "target", "content")
        )
      )
    ),
    // The first try has text before the object, which the chunk reading refuses; the retry is
    // the same object alone, and it is the one read.
    Vector("Here are the atoms:\n" + aunt, aunt),
    Vector(
      reply(
        unit(15),
        unit(
          16,
          atom("star 🌟", "perceptual", "target", "content"),
          atom("fell", "event", "target", "content")
        )
      )
    ),
    Vector("no", "still no", "never")
  )

  /** Record the scene reply of `scene` and the detail replies of `detail` into `recordings`. */
  private def record(scene: Path, detail: Option[Path], recordingDir: Path): Unit =
    val recordings = right(Recordings.open(recordingDir))
    def put(model: String, system: String, prompt: String, text: String): Unit =
      right(
        recordings.write(
          TextExchange.key(provider, model, system, prompt),
          ModelReply(model, text, ModelStopReason.EndTurn, ReplyEvidence.Authored)
        )
      )
    val sceneIndex = right(StudyExport.index(scene))
    val sceneChunk = right(StudyExport.session(scene, sceneIndex.sessions.head)).chunks.head
    put(
      sceneModel,
      sceneSystem,
      sceneChunk.prompt,
      numbers
        .map(n => s"""{"u":$n,"narrative":10,"referent":30}""")
        .mkString(
          """{"units":[""",
          ",",
          "]}"
        )
    )
    detail.foreach { d =>
      val index = right(StudyExport.index(d))
      val chunks = right(StudyExport.session(d, index.sessions.head)).chunks
      assertEquals(chunks.size, tries.size)
      chunks.zip(tries).foreach { (c, replies) =>
        replies.zipWithIndex.foreach { (text, n) =>
          val asked =
            if n == 0 then c.prompt
            else c.prompt + DetailStudy.RetrySuffix.replace("{attempt}", n.toString)
          put(detailModel, DetailStudy.System, asked, text)
        }
      }
    }

  /** The scene export, its detail export and the recordings of both. */
  final private case class Fixture(scene: Path, detail: Path, recordings: Path)

  private def fixture(dir: Path): Fixture =
    val scene = sceneExport(dir, "scene")
    val detail = dir.resolve("detail")
    right(DetailStudy.exportFrom(scene, detailModel, 2, detail))
    val recordings = Files.createDirectory(dir.resolve("recordings"))
    record(scene, Some(detail), recordings)
    Fixture(scene, detail, recordings)

  private def bundle(
      scene: Path,
      recordings: Path,
      out: Path,
      detail: Option[Path]
  ): Either[String, Int] =
    StudyExecution.legacy(
      scene.resolve("source.csv"),
      scene.resolve("parts.json"),
      scene,
      recordings,
      provider,
      out,
      detail
    )

  private def bundleText(f: Fixture, dir: Path, out: String, detail: Boolean): String =
    assertEquals(
      bundle(f.scene, f.recordings, dir.resolve(out), Option.when(detail)(f.detail)),
      Right(1)
    )
    Files.readString(dir.resolve(out).resolve("p_trial.bundle.json"))

  /** The scene session as the bundle writer holds it. */
  private def sceneSessions(scene: Path): Vector[DetailBundle.SceneSession] =
    val index = right(StudyExport.index(scene))
    index.sessions.map { entry =>
      val s = right(StudyExport.session(scene, entry))
      DetailBundle.SceneSession(
        entry.participant,
        entry.session,
        s.units,
        right(s.preparedRecall(entry.name)).inventory
      )
    }

  private val committedPath = "/agentmapping/detail-bundle/synthetic.bundle.json"

  private lazy val committed: String =
    val stream = getClass.getResourceAsStream(committedPath)
    assert(stream != null, "copy target/detail-study.bundle.json into the test resources")
    try new String(stream.readAllBytes(), UTF_8)
    finally stream.close()

  /** What a reader regenerates from the study to hold the committed bundle against. */
  final private case class Reader(
      view: storymodel4s.align.bridge.TimedSourceView,
      recall: PreparedRecall,
      expected: StudyBundle.Expected,
      units: Vector[StudyReplay.RecallUnit]
  ):
    def decode(doc: Json): Either[String, StudyBundle.Loaded] =
      StudyBundle.decode(doc, view, recall, expected)
    def detail(doc: Json): Either[Invalid, DetailBundle.Block] =
      DetailBundle.decode(
        doc.hcursor.downField("detail").focus.getOrElse(Json.Null),
        right(expected.detail.toRight("no provenance")),
        "p",
        "trial",
        units,
        recall.inventory
      )

  private lazy val reader: Reader = withDir { dir =>
    val f = fixture(dir)
    val bound = right(
      DetailBundle.bind(f.detail, f.recordings, provider, sceneSessions(f.scene))
    )
    val view = right(
      TimedSourceArtifactCodec.prepareChecked(
        Files.readAllBytes(f.scene.resolve("source.csv")),
        Files.readAllBytes(f.scene.resolve("parts.json"))
      )
    )
    val index = right(StudyExport.index(f.scene))
    val entry = index.sessions.head
    val session = right(StudyExport.session(f.scene, entry))
    val recall = right(session.preparedRecall(entry.name))
    val producer =
      StudyRecord.producer(provider, sceneModel, sceneSystem, view, recall, Some(index.condition))
    Reader(
      view,
      recall,
      StudyBundle.Expected(
        "p",
        "trial",
        session.units,
        producer,
        condition = Some(index.condition.recorded),
        detail = Some(bound.provenance)
      ),
      session.units
    )
  }

  private lazy val doc: Json = right(parse(committed))

  /** The committed bundle with the detail block's cursor edited. */
  private def edited(path: ACursor => ACursor)(change: Json => Json): Json =
    path(doc.hcursor.downField("detail").downField("units"))
      .withFocus(change)
      .top
      .getOrElse(
        fail("no such path")
      )

  private def atomAt(unitIndex: Int, atomIndex: Int)(c: ACursor): ACursor =
    c.downN(unitIndex).downField("atoms").downN(atomIndex)

  private def set(key: String, value: Json)(j: Json): Json = j.mapObject(_.add(key, value))

  // Writing.

  test("the committed fixture is what the writer produces, byte for byte, every time"):
    val (first, second) = withDir { dir =>
      val f = fixture(dir)
      (bundleText(f, dir, "first", true), bundleText(f, dir, "second", true))
    }
    Files.createDirectories(Path.of("target")): Unit
    Files.writeString(Path.of("target/detail-study.bundle.json"), first): Unit
    assertEquals(first, second)
    assertEquals(first, committed)

  test("without a detail export the bundle is the same bundle with no detail key"):
    val (plain, withDetail) = withDir { dir =>
      val f = fixture(dir)
      (bundleText(f, dir, "plain", false), bundleText(f, dir, "with-detail", true))
    }
    assert(!plain.contains("\"detail\""))
    val stripped = right(parse(withDetail)).mapObject(_.remove("detail")).noSpaces + "\n"
    assertEquals(plain, stripped)
    assertNotEquals(plain, withDetail)

  test("the block holds the protocol, the provenance and one entry per unit, index-aligned"):
    val c = doc.hcursor.downField("detail")
    assertEquals(c.get[String]("protocol"), Right("detail-inventory/v1"))
    assertEquals(
      c.downField("provenance").focus.flatMap(_.asObject).map(_.keys.toVector),
      Some(Vector("promptRecipe", "model", "systemSha256", "indexSha256"))
    )
    assertEquals(
      c.downField("provenance").get[String]("systemSha256"),
      Right(Checksum.ofText(DetailStudy.System).hex)
    )
    val rows = right(c.get[Vector[Json]]("units"))
    val bundleUnits = right(doc.hcursor.get[Vector[Json]]("units"))
    assertEquals(
      rows.map(r => (r.hcursor.get[Int]("u").toOption, r.hcursor.get[String]("unit").toOption)),
      bundleUnits.map(r =>
        (r.hcursor.get[Int]("u").toOption, r.hcursor.get[String]("unit").toOption)
      )
    )
    assertEquals(
      rows.map(r => right(r.hcursor.get[String]("state"))),
      Vector(
        "answered",
        "partial",
        "answered",
        "omitted",
        "answered",
        "answered",
        "unparsable",
        "unparsable"
      )
    )

  test("an admitted atom carries its id, span, text and the wire's tokens"):
    val first = doc.hcursor.downField("detail").downField("units").downN(0)
    val atoms = right(first.get[Vector[Json]]("atoms"))
    val loaded = right(reader.detail(doc))
    val ids = loaded.units.head.atoms.map(_.id.value)
    assertEquals(
      atoms.map(_.noSpaces),
      Vector(
        s"""{"id":"${ids(0)}","start":0,"endExclusive":12,"text":"the red kite",""" +
          """"kind":"participant","address":"target","discourse":"content"}""",
        s"""{"id":"${ids(1)}","start":4,"endExclusive":7,"text":"red",""" +
          """"kind":"attribute","address":"target","discourse":"content"}""",
        s"""{"id":"${ids(2)}","start":13,"endExclusive":31,"text":"rose over the hill",""" +
          """"kind":"event","address":"target","discourse":"content"}"""
      )
    )
    assert(ids.forall(_.startsWith("detail:")), ids)
    // A repetition names its earlier words by unit number, span and text.
    val repetition = right(
      doc.hcursor
        .downField("detail")
        .downField("units")
        .downN(1)
        .downField("atoms")
        .downN(1)
        .downField("of")
        .focus
        .toRight("no of")
    )
    assertEquals(repetition.noSpaces, """{"u":11,"start":13,"endExclusive":17,"text":"rose"}""")

  test("refused atoms carry their position and one token per reason"):
    val partial = doc.hcursor.downField("detail").downField("units").downN(1)
    assertEquals(
      partial.downField("refused").focus.map(_.noSpaces),
      Some("""[{"index":3,"reasons":["quote-not-found"]}]""")
    )
    assertEquals(
      doc.hcursor.downField("detail").downField("units").downN(6).get[String]("reason"),
      Right("chunk:not-json")
    )

  test("a chunk whose first try is refused is written from its lawful retry"):
    val aunt = doc.hcursor.downField("detail").downField("units").downN(2)
    assertEquals(aunt.get[Int]("u"), Right(13))
    assertEquals(aunt.get[String]("state"), Right("answered"))

  test("coverage counts distinct covered code units; omitted and unparsable have none"):
    val rows = right(doc.hcursor.downField("detail").get[Vector[Json]]("units"))
    def covered(i: Int) = rows(i).hcursor.downField("coveredCodeUnits").focus
    def total(i: Int) = rows(i).hcursor.get[Int]("totalCodeUnits")
    // "the red kite" [0,12) holds "red" [4,7); with "rose over the hill" [13,31): 12 + 18.
    assertEquals(covered(0), Some(Json.fromInt(30)))
    assertEquals(total(0), Right(31))
    // An answered unit with no atom covers nothing, and that is a measurement.
    assertEquals(covered(4), Some(Json.fromInt(0)))
    Vector(3, 6, 7).foreach { i =>
      assertEquals(covered(i), None)
      assertEquals(rows(i).hcursor.downField("atoms").focus, None)
      assertEquals(total(i), Right(texts(i).length))
    }

  // Reading.

  test("the committed fixture decodes, and every atom is admitted again"):
    val loaded = right(reader.decode(doc))
    val block = loaded.detail.getOrElse(fail("no detail block"))
    assertEquals(block.units.map(_.u), numbers)
    assertEquals(
      block.units.map(_.covered),
      Vector(Some(30), Some(30), Some(28), None, Some(0), Some(11), None, None)
    )
    assertEquals(
      block.units.map(_.state.productPrefix),
      Vector(
        "Answered",
        "Partial",
        "Answered",
        "Omitted",
        "Answered",
        "Answered",
        "Unparsable",
        "Unparsable"
      )
    )
    val remark = block.units(1).atoms.head
    assertEquals(remark.kind, DetailContentKind.Discourse)
    assertEquals(remark.address, MemoryAddress.Discourse(InterviewDiscourseFunction.Metacognitive))
    assertEquals(block.inventory.size, 3 + 2 + 0 + 2)
    assertEquals(reader.detail(doc), Right(block))

  test("both policies account for partial admissions in the replayed bundle"):
    import storymodel4s.recall.{DetailBucket, DetailCountingPolicy, DetailCounts}
    val block = right(reader.decode(doc)).detail.getOrElse(fail("no detail block"))
    assertEquals(block.inventory.size, 7)
    assertEquals(block.admitted.size, 10)
    assertEquals(block.admitted.inventoried, block.units.filter(_.covered.isDefined).map(_.unit))
    val accepted = block.units.flatMap(_.atoms).map(_.id)
    val results = DetailCountingPolicy.values.toVector.map { policy =>
      val tally = right(DetailCounts.of(block.admitted, block.target, policy))
      assertEquals(tally.contributions.map(_._1.id).toSet, accepted.toSet)
      assertEquals(tally.contributions.size, accepted.size)
      DetailBucket.values.toVector.map(tally.count)
    }
    assertEquals(results, Vector(Vector(6, 2, 0, 2), Vector(2, 1, 0, 7)))

  test("zero admitted claims in a partial unit is measured without becoming a complete answer"):
    import storymodel4s.recall.UnitDetails
    val revised = edited(_.downN(1)) { u =>
      u.mapObject(
        _.add("atoms", Json.arr())
          .add(
            "refused",
            Json.arr(
              Json.obj("index" -> Json.fromInt(0), "reasons" -> Json.arr(str("quote-not-found")))
            )
          )
          .add("coveredCodeUnits", Json.fromInt(0))
      )
    }
    val block = right(reader.decode(revised)).detail.getOrElse(fail("no detail block"))
    val partial = block.units(1)
    assertEquals(partial.covered, Some(0))
    assert(partial.state.isInstanceOf[DetailBundle.State.Partial])
    assertEquals(block.admitted.details(partial.unit), UnitDetails.Inventoried(Vector.empty))
    assertEquals(block.inventory.details(partial.unit), UnitDetails.NotInventoried)
    assertEquals(block.admitted.details(block.units(3).unit), UnitDetails.NotInventoried)
    assertEquals(block.admitted.size, 7)

  test("one changed offset refuses the bundle"):
    val moved = edited(atomAt(0, 2))(set("start", Json.fromInt(14)))
    assertEquals(reader.detail(moved), Left(Invalid.TextDoesNotSlice(11, 2)))
    assertEquals(
      reader.decode(moved).left.toOption,
      Some("detail: " + Invalid.TextDoesNotSlice(11, 2).message)
    )

  test("one changed kind token refuses the bundle, because the identifier is derived again"):
    val rekinded = edited(atomAt(0, 2))(set("kind", str("spatial")))
    assertEquals(reader.detail(rekinded), Left(Invalid.AtomDiffers(11, 2, "id")))
    assert(reader.decode(rekinded).isLeft)

  test("a stored identifier is never trusted"):
    val other = DetailId.unsafe("detail:" + "0" * 64).value
    val renamed = edited(atomAt(0, 0))(set("id", str(other)))
    assertEquals(reader.detail(renamed), Left(Invalid.AtomDiffers(11, 0, "id")))

  test("an atom moved outside its unit refuses the bundle"):
    // Unit 12's "over the hill", moved onto the same words of unit 11: its text still slices.
    val moved = edited(atomAt(1, 2))(
      set("start", Json.fromInt(18)).andThen(set("endExclusive", Json.fromInt(31)))
    )
    assertEquals(reader.detail(moved), Left(Invalid.AtomOutsideUnit(12, 2)))

  test("an atom that splits a surrogate pair refuses the bundle"):
    // "star 🌟" ends after the pair; one code unit less ends between its halves.
    val start = texts.take(5).map(_.length + 1).sum
    val split = edited(atomAt(5, 0))(
      set("endExclusive", Json.fromInt(start + 2 + 6))
        .andThen(set("text", str("star \uD83C")))
    )
    assertEquals(reader.detail(split), Left(Invalid.AtomSplitsSurrogate(16, 0)))

  test("a changed coverage number, or one given to an omitted unit, refuses the bundle"):
    val more = edited(_.downN(0))(set("coveredCodeUnits", Json.fromInt(31)))
    assertEquals(
      reader.detail(more),
      Left(Invalid.CoverageDiffers(11, Some(Json.fromInt(31)), Some(30)))
    )
    val zero = edited(_.downN(3))(set("coveredCodeUnits", Json.fromInt(0)))
    assertEquals(
      reader.detail(zero),
      Left(Invalid.CoverageDiffers(14, Some(Json.fromInt(0)), None))
    )

  test("a detail block is held exactly when the study expects one"):
    val without = doc.mapObject(_.remove("detail"))
    assertEquals(reader.decode(without).left.toOption, Some("the bundle holds no detail block"))
    val unexpected = reader.copy(expected = reader.expected.copy(detail = None))
    assertEquals(
      unexpected.decode(doc).left.toOption,
      Some("the bundle holds a detail block the study does not expect")
    )
    val otherIndex = reader.expected.detail.map(_.copy(indexSha256 = "0" * 64))
    val other = reader.copy(expected = reader.expected.copy(detail = otherIndex))
    assertEquals(
      other.decode(doc).left.toOption,
      Some("detail: " + Invalid.ProvenanceDiffers("indexSha256").message)
    )

  // Binding.

  test("a detail export of other sessions is refused, naming both"):
    withDir { dir =>
      val f = fixture(dir)
      val elsewhere = sceneExport(dir, "elsewhere", session = "other")
      val otherDetail = dir.resolve("other-detail")
      right(DetailStudy.exportFrom(elsewhere, detailModel, 2, otherDetail))
      val why = Unbound.SessionsDiffer(Vector(("p", "trial")), Vector(("p", "other")))
      assertEquals(
        DetailBundle
          .bind(otherDetail, f.recordings, provider, sceneSessions(f.scene))
          .left
          .toOption,
        Some(why)
      )
      assertEquals(
        bundle(f.scene, f.recordings, dir.resolve("out"), Some(otherDetail)),
        Left(why.message)
      )
      assert(!Files.exists(dir.resolve("out")))
    }

  test("a detail export of another participant-session that joins to the same name is refused"):
    // Participant a_b with session c and participant a with session b_c join to one name, a_b_c,
    // and their recall, units and detail replies are the same. Only the two fields tell them apart.
    withDir { dir =>
      val scene = sceneExport(dir, "scene", session = "c", participant = "a_b")
      val elsewhere = sceneExport(dir, "elsewhere", session = "b_c", participant = "a")
      val own = dir.resolve("own-detail")
      val other = dir.resolve("other-detail")
      right(DetailStudy.exportFrom(scene, detailModel, 2, own))
      right(DetailStudy.exportFrom(elsewhere, detailModel, 2, other))
      val recordings = Files.createDirectory(dir.resolve("recordings"))
      record(scene, Some(other), recordings)
      assertEquals(
        right(StudyExport.index(scene)).sessions.map(_.name),
        right(StudyExport.index(other)).sessions.map(_.name)
      )
      // Positive control: the scene's own detail export binds from the same recordings.
      assert(DetailBundle.bind(own, recordings, provider, sceneSessions(scene)).isRight)
      val why = Unbound.SessionsDiffer(Vector(("a_b", "c")), Vector(("a", "b_c")))
      assertEquals(
        DetailBundle.bind(other, recordings, provider, sceneSessions(scene)).left.toOption,
        Some(why)
      )
      assertEquals(
        why.message,
        "the detail export's sessions [a/b_c] are not the scene export's [a_b/c]"
      )
      assertEquals(bundle(scene, recordings, dir.resolve("out"), Some(other)), Left(why.message))
      assert(!Files.exists(dir.resolve("out")))
    }

  test("a detail export whose units differ is refused, naming the units"):
    withDir { dir =>
      val f = fixture(dir)
      val relabelled = sceneExport(dir, "relabelled", row = n => if n == 13 then "x" else s"row-$n")
      val otherDetail = dir.resolve("other-detail")
      right(DetailStudy.exportFrom(relabelled, detailModel, 2, otherDetail))
      assertEquals(
        DetailBundle
          .bind(otherDetail, f.recordings, provider, sceneSessions(f.scene))
          .left
          .toOption,
        Some(Unbound.UnitsDiffer("p/trial", 8, 8, Vector(13)))
      )
      // Positive control: the fixture's own detail export binds.
      assert(DetailBundle.bind(f.detail, f.recordings, provider, sceneSessions(f.scene)).isRight)
    }

  // Tokens.

  private inline def labels[T](using m: Mirror.SumOf[T]): Set[String] =
    constValueTuple[m.MirroredElemLabels].toList.map(_.toString).toSet

  private val unitId = RecallUnitId.unsafe("u1")
  private val detailId = DetailId.unsafe("detail:" + "0" * 64)
  private val span = TextSpan.unsafe(0, 1)

  /** One value of every factory refusal case. */
  private val admissionSamples: Vector[DetailRefusal] = Vector(
    DetailRefusal.UnknownUnit(unitId),
    DetailRefusal.EmptySupport(unitId),
    DetailRefusal.SupportOutsideUnit(unitId, span),
    DetailRefusal.DiscourseAddressOnContent(
      DetailContentKind.Event,
      InterviewDiscourseFunction.Editorial
    ),
    DetailRefusal.AddressStatedForDiscourseKind(MemoryAddress.Unresolved),
    DetailRefusal.DiscourseKindWithoutFunction(unitId),
    DetailRefusal.RepetitionOnDiscourseKind(unitId),
    DetailRefusal.RepetitionAssertedById(detailId),
    DetailRefusal.RepetitionTargetUnknownUnit(unitId),
    DetailRefusal.EmptyRepetitionTarget(unitId),
    DetailRefusal.RepetitionTargetOutsideUnit(unitId, span),
    DetailRefusal.RepetitionOfOwnSupport(unitId, unitId),
    DetailRefusal.RepetitionTargetNotEarlier(unitId, unitId),
    DetailRefusal.ForeignAtom(detailId),
    DetailRefusal.UnitNotInventoried(detailId, unitId),
    DetailRefusal.DuplicateAtom(detailId)
  )

  /** One value of every atom refusal case but `Admission`, which `admissionSamples` stand for. */
  private val atomSamples: Vector[DetailReply.AtomRefusal] =
    import DetailReply.AtomRefusal.*
    Vector(
      NotAnObject,
      MissingKey("q"),
      ExtraKey("x"),
      NotAString("q"),
      QuoteEmpty,
      QuoteNotFound,
      QuoteFoundSeveral(2),
      QuoteSplitsSurrogate,
      UnknownKind("x"),
      UnknownAddress("x"),
      UnknownDiscourse("x"),
      KindAddressMismatch("x", "y"),
      TellingDiscourse("content"),
      RepetitionWithoutOf,
      OfWithoutRepetition,
      OfNotAnObject,
      OfMissingKey("u"),
      OfExtraKey("x"),
      OfUnitInvalid,
      OfQuoteNotAString,
      OfUnitNotShown(9),
      OfQuoteEmpty,
      OfQuoteNotFound,
      OfQuoteFoundSeveral(2),
      OfQuoteSplitsSurrogate,
      ImmediateRepeatAtUnitStart,
      DuplicateQuoteAndKind
    )

  test("every refusal reason has exactly one token, and the tokens are distinct"):
    assertEquals(
      atomSamples.map(_.productPrefix).toSet + "Admission",
      labels[DetailReply.AtomRefusal]
    )
    assertEquals(admissionSamples.map(_.productPrefix).toSet, labels[DetailRefusal])
    val all = atomSamples ++ admissionSamples.map(DetailReply.AtomRefusal.Admission(_))
    val tokens = all.map(DetailBundle.atomReasonToken)
    assertEquals(tokens.distinct.size, all.size)
    assertEquals(tokens.toSet, DetailBundle.AtomReasonTokens)
    // A reason's parameters do not change its token.
    assertEquals(
      DetailBundle.atomReasonToken(DetailReply.AtomRefusal.ExtraKey("other")),
      DetailBundle.atomReasonToken(DetailReply.AtomRefusal.ExtraKey("x"))
    )

  test("every unreadable reason has exactly one token, and the tokens are distinct"):
    import DetailReply.{ChunkRefusal, UnitRefusal, Unreadable}
    val chunks = Vector(
      ChunkRefusal.NotJson,
      ChunkRefusal.SurroundingText,
      ChunkRefusal.DuplicateKey,
      ChunkRefusal.NotAnObject,
      ChunkRefusal.ExtraKey("x"),
      ChunkRefusal.UnitsMissing,
      ChunkRefusal.UnitsNotArray,
      ChunkRefusal.UnitsOutOfOrder(1, 2)
    )
    val units = Vector(
      UnitRefusal.GivenTwice(2),
      UnitRefusal.ExtraKey("x"),
      UnitRefusal.AtomsMissing,
      UnitRefusal.AtomsNotArray
    )
    assertEquals(chunks.map(_.productPrefix).toSet, labels[ChunkRefusal])
    assertEquals(units.map(_.productPrefix).toSet, labels[UnitRefusal])
    assertEquals(labels[Unreadable], Set("Chunk", "Unit"))
    val all = chunks.map(Unreadable.Chunk(_)) ++ units.map(Unreadable.Unit(_))
    val tokens = all.map(DetailBundle.unreadableToken)
    assertEquals(tokens.distinct.size, all.size)
    assertEquals(tokens.toSet, DetailBundle.UnreadableTokens)

  test("a reason token the reader does not know refuses the bundle"):
    val unknown = edited(_.downN(1).downField("refused").downN(0))(
      set("reasons", Json.arr(str("not-a-reason")))
    )
    assertEquals(reader.detail(unknown), Left(Invalid.UnknownReason(12, "not-a-reason")))
    val state = edited(_.downN(6))(set("reason", str("chunk:unheard-of")))
    assertEquals(reader.detail(state), Left(Invalid.UnknownReason(17, "chunk:unheard-of")))

  // The reader's own admission rules, applied again on read.

  /** The identifier the recall factory mints for a target-episode atom of unit `unitIndex`. */
  private def mint(
      unitIndex: Int,
      kind: DetailContentKind,
      from: Int,
      to: Int,
      discourse: DetailDiscourse
  ): String =
    val inventory = reader.recall.inventory
    val target =
      DetailReply.targetEpisode("p", "trial", StudyExport.unitsChecksum(reader.units).hex)
    RecallDetailAtom
      .content(
        inventory,
        inventory.units(unitIndex).id,
        kind,
        SpanSet.one(TextSpan.unsafe(from, to)),
        MemoryAddress.Episode(target, EpisodeScope.TargetSpecific),
        discourse
      )
      .fold(r => fail(r.toString), _.id.value)

  private def atomsOf(j: Json): Vector[Json] = j.asArray.getOrElse(fail("not an array"))

  test("an atom given twice in a partial unit refuses the bundle"):
    val doubled =
      edited(_.downN(1).downField("atoms"))(j => Json.fromValues(atomsOf(j) :+ atomsOf(j)(2)))
    assertEquals(
      reader.detail(doubled),
      Left(
        Invalid.WireRefused(12, 2, NonEmptyChain.one(DetailReply.AtomRefusal.DuplicateQuoteAndKind))
      )
    )

  test("an atom on words that occur twice in its unit refuses the bundle, though its id is minted"):
    // The second "the" of unit 11, at 23-26, with the identifier the factory gives it.
    val id = mint(0, DetailContentKind.Attribute, 23, 26, DetailDiscourse.Content)
    val the = Json.obj(
      "id" -> str(id),
      "start" -> Json.fromInt(23),
      "endExclusive" -> Json.fromInt(26),
      "text" -> str("the"),
      "kind" -> str("attribute"),
      "address" -> str("target"),
      "discourse" -> str("content")
    )
    val added = edited(_.downN(0).downField("atoms"))(j => Json.fromValues(atomsOf(j) :+ the))
    assertEquals(
      reader.detail(added),
      Left(
        Invalid.WireRefused(11, 3, NonEmptyChain.one(DetailReply.AtomRefusal.QuoteFoundSeveral(2)))
      )
    )

  test("a repetition of earlier words that occur twice refuses the bundle"):
    val inventory = reader.recall.inventory
    val earlier = RepetitionTarget(inventory.units(0).id, SpanSet.one(TextSpan.unsafe(23, 26)))
    val id = mint(1, DetailContentKind.Event, 43, 53, DetailDiscourse.Repetition(earlier))
    val moved = edited(atomAt(1, 1))(
      set("id", str(id)).andThen(
        set(
          "of",
          Json.obj(
            "u" -> Json.fromInt(11),
            "start" -> Json.fromInt(23),
            "endExclusive" -> Json.fromInt(26),
            "text" -> str("the")
          )
        )
      )
    )
    assertEquals(
      reader.detail(moved),
      Left(
        Invalid.WireRefused(
          12,
          1,
          NonEmptyChain.one(DetailReply.AtomRefusal.OfQuoteFoundSeveral(2))
        )
      )
    )

  test("a key an omitted unit does not have refuses the bundle"):
    val padded = edited(_.downN(3))(set("atoms", Json.arr()))
    assertEquals(reader.detail(padded), Left(Invalid.NotCanonical))

  test("refused positions must rise and lie among the unit's reply atoms"):
    // Unit 12's reply held four atoms: three admitted, one refused.
    val beyond = edited(_.downN(1).downField("refused").downN(0))(set("index", Json.fromInt(4)))
    assertEquals(reader.detail(beyond), Left(Invalid.UnitMalformed(1, "refused")))
    val twice =
      edited(_.downN(1).downField("refused"))(j => Json.fromValues(atomsOf(j) ++ atomsOf(j)))
    assertEquals(reader.detail(twice), Left(Invalid.UnitMalformed(1, "refused")))

  test("a refused atom's reason tokens are distinct, written and read"):
    val repeated = edited(_.downN(1).downField("refused").downN(0))(
      set("reasons", Json.arr(str("quote-not-found"), str("quote-not-found")))
    )
    assertEquals(reader.detail(repeated), Left(Invalid.UnitMalformed(1, "refused")))
    // Two reasons of one case, with different parameters, are written as one token.
    val entry = DetailBundle.refusedEntry(
      DetailReply.RefusedAtom(
        0,
        NonEmptyChain(
          DetailReply.AtomRefusal.ExtraKey("a"),
          DetailReply.AtomRefusal.ExtraKey("b"),
          DetailReply.AtomRefusal.QuoteNotFound
        )
      )
    )
    assertEquals(entry.reasons.toVector, Vector("extra-key", "quote-not-found"))

  test("the same supplied units with another input artifact cannot borrow a detail reading"):
    withDir { dir =>
      val f = fixture(dir)
      val sessions = sceneSessions(f.scene)
      val original = sessions.head.recall
      val other = right(
        PreparedRecall.supplied("p_trial", texts, Checksum.ofText("different unit artifact"))
      ).inventory
      assertEquals(other.segmentation, original.segmentation)
      assertEquals(other.units.map(_.id), original.units.map(_.id))
      assertNotEquals(other.idPolicy.artifact, original.idPolicy.artifact)
      assert(DetailBundle.bind(f.detail, f.recordings, provider, sessions).isRight)
      val swapped = sessions.map(_.copy(recall = other))
      assertEquals(
        DetailBundle.bind(f.detail, f.recordings, provider, swapped).left.toOption,
        Some(Unbound.RecallDiffers("p/trial"))
      )
    }

  test("a scene session whose recall is another segmentation is refused"):
    // A caller of bind can present the same supplied units with a different recall inventory.
    withDir { dir =>
      val f = fixture(dir)
      val sessions = sceneSessions(f.scene)
      val other = right(
        PreparedRecall.supplied(
          "another-title",
          texts.map(_ + " again"),
          Checksum.ofText("another recall")
        )
      )
      val swapped = sessions.map(_.copy(recall = other.inventory))
      // Positive control: the scene's own recall binds.
      assert(DetailBundle.bind(f.detail, f.recordings, provider, sessions).isRight)
      assertEquals(
        DetailBundle.bind(f.detail, f.recordings, provider, swapped).left.toOption,
        Some(Unbound.RecallDiffers("p/trial"))
      )
    }
