package storymodel4s.pipeline.agentmapping

import io.circe.Json
import io.circe.jawn.parse
import java.nio.file.{Files, Path}
import munit.FunSuite
import scala.compiletime.testing.typeCheckErrors
import scala.jdk.CollectionConverters.*
import storymodel4s.codec.TimedSourceArtifactCodec
import storymodel4s.core.Checksum
import storymodel4s.provider.agent.{
  LiveAuthorization,
  ModelReply,
  ModelStopReason,
  Recordings,
  ReplyEvidence,
  TextExchange
}

/** The detail-inventory export and its reply protocol, on an invented scene study.
  *
  * Every sentence here was written for this suite (project-authored geometric diagnostics, 2026).
  * None is a story excerpt, a film annotation or anyone's recall.
  */
class DetailStudySuite extends FunSuite:
  import DetailStudy.Refusal
  import StudyReplay.{RecallUnit, ReplyProtocol, UnitReply}

  private def right[E, A](value: Either[E, A]): A = value.fold(e => fail(e.toString), identity)
  private def str(s: String): Json = Json.fromString(s)
  private def read(path: Path): Json = right(parse(Files.readString(path)))

  private def withDir(body: Path => Unit): Unit =
    val dir = Files.createTempDirectory("detail-study-test-")
    try body(dir)
    finally
      val walk = Files.walk(dir)
      try walk.iterator.asScala.toVector.reverse.foreach(p => { Files.delete(p); () })
      finally walk.close()

  /** One session of the invented scene study: unit numbers with gaps, the study's own row keys, and
    * the bounds of its scene prompts.
    */
  private final case class SceneSession(
      participant: String,
      session: String,
      numbers: Vector[Int],
      rows: Vector[Json],
      texts: Vector[String],
      bounds: Vector[(Int, Int)]
  ):
    def units: Vector[RecallUnit] =
      numbers.zip(rows).zip(texts).map { case ((n, row), text) => RecallUnit(n, row, text) }
    def prompt(lo: Int, hi: Int): String =
      numbers.zip(texts).map((n, t) => s"[$n] $t").mkString("\n") + s"\nmap $lo-$hi"
    def prompts: Vector[String] = bounds.map(prompt(_, _))

  private val sceneSystem = "Return the requested unit mappings."
  private val ada = SceneSession(
    "ada",
    "trial",
    Vector(0, 3, 4, 9, 12),
    Vector(0, 3, 4, 9, 12).map(n => str(s"row-$n")),
    Vector(
      "The square moved left.",
      "Then it stopped, I think.",
      "The circle rested on the line.",
      "The square moved left again.",
      "Um, that is all."
    ),
    Vector((0, 3), (4, 12))
  )
  private val bo = SceneSession(
    "bo",
    "trial",
    Vector(1, 2),
    Vector(Json.fromInt(101), Json.fromInt(102)),
    Vector("A triangle fell.", "It was red."),
    Vector((1, 2))
  )

  /** Write the scene study as a `study-export/v1` directory with its source beside it. */
  private def sceneExport(
      dir: Path,
      sessions: Vector[SceneSession] = Vector(ada, bo),
      name: String = "scene"
  ): Path =
    val out = Files.createDirectory(dir.resolve(name))
    Files.writeString(
      out.resolve("source.csv"),
      "ordinal,text,part,onset,end,group,group_label,locations,characters\n" +
        "11,square moves,part,0,10,10,first,,\n22,circle rests,part,10,20,30,second,,\n"
    ): Unit
    Files.writeString(
      out.resolve("parts.json"),
      """[{"part":"part","start":"0","end":"20","numerator":"1","denominator":"1"}]"""
    ): Unit
    sessions.zipWithIndex.foreach { (s, i) =>
      val doc = Json.obj(
        "participant" -> str(s.participant),
        "session" -> str(s.session),
        "units" -> Json.fromValues(s.units.map { u =>
          Json.obj("u" -> Json.fromInt(u.u), "row" -> u.row, "text" -> str(u.text))
        }),
        "chunks" -> Json.fromValues(s.bounds.map { (lo, hi) =>
          Json.obj(
            "lo" -> Json.fromInt(lo),
            "hi" -> Json.fromInt(hi),
            "prompt" -> str(s.prompt(lo, hi))
          )
        })
      )
      Files.writeString(out.resolve(s"scene-session-$i.json"), doc.noSpaces): Unit
    }
    val index = Json.obj(
      "schema" -> str(StudyExport.Schema),
      "model" -> str("scene-model"),
      "condition" -> str("synthetic-scene"),
      "system" -> str(sceneSystem),
      "systemSha256" -> str(Checksum.ofText(sceneSystem).hex),
      "replyProtocol" -> str("coercing-open/v1"),
      "attempts" -> Json.fromInt(3),
      "retrySuffix" -> str("\nretry {attempt}"),
      "unitLine" -> str("[{u}] {text}"),
      "chunkLine" -> str("map {lo}-{hi}"),
      "manifestSha256" -> str("0" * 64),
      "extras" -> Json.arr(str("conf")),
      "sessions" -> Json.fromValues(sessions.zipWithIndex.map { (s, i) =>
        Json.obj(
          "participant" -> str(s.participant),
          "session" -> str(s.session),
          "file" -> str(s"scene-session-$i.json"),
          "promptSha256" -> Json.fromValues(s.prompts.map(p => str(Checksum.ofText(p).hex)))
        )
      })
    )
    Files.writeString(out.resolve("index.json"), index.noSpaces): Unit
    out

  private def writeDetail(scene: Path, out: Path, chunk: Int = 2): Either[Refusal, Json] =
    DetailStudy.exportFrom(scene, "detail-model", chunk, out)

  private def files(dir: Path): Map[String, Vector[Byte]] =
    val walk = Files.walk(dir)
    try
      walk.iterator.asScala
        .filter(Files.isRegularFile(_))
        .map(p => dir.relativize(p).toString -> Files.readAllBytes(p).toVector)
        .toMap
    finally walk.close()

  private def asks(index: StudyExport.Index)(c: StudyReplay.Chunk): String =
    index.chunkLine.replace("{lo}", c.lo.toString).replace("{hi}", c.hi.toString)

  /** The sessions of an export as the common reader gives them. */
  private def sessionsOf(dir: Path): (StudyExport.Index, Vector[StudyExport.Session]) =
    val index = right(StudyExport.parseIndex(read(dir.resolve("index.json"))))
    index -> index.sessions.map(e => right(StudyExport.parseSession(read(dir.resolve(e.file)), e)))

  test("a detail export reads back through the common reader with the scene export's units"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val out = dir.resolve("detail")
      val receipt = right(writeDetail(scene, out))
      assertEquals(receipt.hcursor.get[Int]("sessions"), Right(2))
      assertEquals(receipt.hcursor.get[Int]("units"), Right(7))
      assertEquals(receipt.hcursor.get[Int]("chunks"), Right(4))
      assertEquals(receipt.hcursor.get[Int]("modelCalls"), Right(0))
      val (sceneIndex, sceneSessions) = sessionsOf(scene)
      val (index, sessions) = sessionsOf(out)
      assertEquals(index.protocol, ReplyProtocol.DetailInventory)
      assertEquals(index.protocolName, "detail-inventory/v1")
      assertEquals(index.model, "detail-model")
      assertEquals(index.condition.name, DetailStudy.Condition)
      assertEquals(index.system, DetailStudy.System)
      assertEquals(index.attempts, DetailStudy.Attempts)
      assertEquals(index.retrySuffix, DetailStudy.RetrySuffix)
      assertEquals(index.extras, Vector.empty)
      assertEquals(index.transcriptSource, None)
      assertEquals(
        index.sessions.map(e => e.participant -> e.session),
        sceneIndex.sessions.map(e => e.participant -> e.session)
      )
      assertEquals(sessions.size, 2)
      sessions.zip(sceneSessions).foreach { (detail, original) =>
        assertEquals(
          StudyReplay.validate(detail.units, detail.chunks, index.line, asks(index)),
          Right(())
        )
        // The same units, in order: numbers, the study's own row keys and texts.
        assertEquals(detail.units, original.units)
        assertEquals(
          StudyExport.unitsChecksum(detail.units),
          StudyExport.unitsChecksum(original.units)
        )
      }
      assertEquals(sessions.map(_.units), Vector(ada.units, bo.units))
      // The manifest records each session's recall identity, and the index records the manifest.
      val manifestText = Files.readString(out.resolve("manifest.json"))
      assertEquals(index.manifestSha256, Checksum.ofText(manifestText).hex)
      val manifest = right(parse(manifestText))
      assertEquals(
        manifest.hcursor
          .get[Vector[Json]]("sessions")
          .map(_.map(_.hcursor.get[String]("unitsSha256"))),
        Right(sceneSessions.map(s => Right(StudyExport.unitsChecksum(s.units).hex)))
      )
      // The prompt's version is part of the export, so a changed prompt is a changed export.
      val indexDoc = read(out.resolve("index.json"))
      assertEquals(indexDoc.hcursor.get[String]("promptRecipe"), Right(DetailStudy.PromptRecipe))
      assertEquals(manifest.hcursor.get[String]("promptRecipe"), Right(DetailStudy.PromptRecipe))
      assertEquals(indexDoc.hcursor.get[Int]("chunkSize"), Right(2))
    }

  test("prompts show the recall alone: every unit, the units asked about, and no source"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val out = dir.resolve("detail")
      right(writeDetail(scene, out))
      val (_, sessions) = sessionsOf(out)
      assertEquals(
        sessions.head.chunks.head.prompt,
        Vector(
          "Recall units:",
          "[0] The square moved left.",
          "[3] Then it stopped, I think.",
          "[4] The circle rested on the line.",
          "[9] The square moved left again.",
          "[12] Um, that is all.",
          "List the details of every unit numbered 0 through 3 inclusive."
        ).mkString("\n")
      )
      sessions.foreach { s =>
        s.chunks.foreach(c => assertEquals(c.prompt, DetailStudy.prompt(s.units, c.lo, c.hi)))
      }
      val written = files(out)
      assertEquals(
        written.keySet,
        Set("index.json", "manifest.json", "session-0.json", "session-1.json")
      )
      // Nothing of the scene study's source, instruction or prompts is carried over.
      val text = written.values.map(bytes => new String(bytes.toArray, "UTF-8")).mkString("\n")
      Vector("square moves", "circle rests", sceneSystem, "map 0-3", "synthetic-scene").foreach {
        foreign => assert(!text.contains(foreign), foreign)
      }
    }

  test("chunks take the units in order, CHUNK at a time, and the last chunk is short"):
    withDir { dir =>
      val scene = sceneExport(dir)
      def bounds(chunk: Int): Vector[Vector[(Int, Int)]] =
        val out = dir.resolve(s"detail-$chunk")
        right(writeDetail(scene, out, chunk))
        sessionsOf(out)._2.map(_.chunks.map(c => c.lo -> c.hi))
      // Five units numbered 0, 3, 4, 9, 12 and two numbered 1, 2.
      assertEquals(bounds(2), Vector(Vector((0, 3), (4, 9), (12, 12)), Vector((1, 2))))
      assertEquals(bounds(3), Vector(Vector((0, 4), (9, 12)), Vector((1, 2))))
      assertEquals(
        bounds(1),
        Vector(Vector((0, 0), (3, 3), (4, 4), (9, 9), (12, 12)), Vector((1, 1), (2, 2)))
      )
      assertEquals(bounds(5), Vector(Vector((0, 12)), Vector((1, 2))))
      assertEquals(bounds(20), Vector(Vector((0, 12)), Vector((1, 2))))
      // Each chunk owns the next CHUNK units: its bounds are its first and last unit's numbers.
      val out = dir.resolve("detail-2")
      val (index, sessions) = sessionsOf(out)
      sessions.foreach { s =>
        val owned = s.chunks.map(c => s.units.filter(u => c.lo <= u.u && u.u <= c.hi))
        assertEquals(owned.flatten, s.units)
        assertEquals(owned, s.units.grouped(2).toVector)
        s.chunks.foreach(c => assert(c.prompt.split('\n').contains(asks(index)(c))))
      }
      // Five units asked about two at a time: the last chunk holds the one that is left.
      assertEquals(
        sessions.head.chunks.map(c => ada.numbers.count(n => c.lo <= n && n <= c.hi)),
        Vector(2, 2, 1)
      )
    }

  test("writing the same export twice gives byte-identical files"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val once = dir.resolve("once")
      val twice = dir.resolve("nested").resolve("twice")
      val receipts = Vector(once, twice).map(out => right(writeDetail(scene, out)))
      assertEquals(receipts(0), receipts(1))
      assertEquals(files(once), files(twice))
      assertEquals(files(once).size, 4)
      // A different chunk size or model is a different export.
      val other = dir.resolve("other")
      right(DetailStudy.exportFrom(scene, "another-model", 2, other))
      assertNotEquals(files(other)("index.json"), files(once)("index.json"))
    }

  test("an existing output is refused and left as it was"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val taken = Files.createDirectory(dir.resolve("taken"))
      Files.writeString(taken.resolve("keep.txt"), "kept"): Unit
      assertEquals(writeDetail(scene, taken), Left(Refusal.OutputExists))
      assertEquals(files(taken), Map("keep.txt" -> "kept".getBytes("UTF-8").toVector))
      val file = dir.resolve("a-file")
      Files.writeString(file, "kept"): Unit
      assertEquals(writeDetail(scene, file), Left(Refusal.OutputExists))
      assertEquals(Files.readString(file), "kept")
      // A finished export is not overwritten by a second run either.
      val out = dir.resolve("detail")
      right(writeDetail(scene, out))
      val before = files(out)
      assertEquals(writeDetail(scene, out, 1), Left(Refusal.OutputExists))
      assertEquals(files(out), before)
    }

  /** After a refusal: no output, and no staging directory left beside it. */
  private def nothingWritten(dir: Path, out: Path): Unit =
    assert(!Files.exists(out))
    val listing = Files.list(dir)
    try assert(!listing.iterator.asScala.exists(_.getFileName.toString.startsWith(".detail-study")))
    finally listing.close()

  test("a scene export that does not validate is refused before anything is written"):
    withDir { dir =>
      val out = dir.resolve("detail")
      def refused(scene: Path, reason: String): Unit =
        writeDetail(scene, out) match
          case Left(Refusal.SceneExportInvalid(why)) => assert(why.contains(reason), why)
          case other                                 => fail(s"expected a refusal, got $other")
        nothingWritten(dir, out)
      // Positive control: the untouched fixture exports.
      assert(writeDetail(sceneExport(dir, name = "sound"), dir.resolve("sound-detail")).isRight)
      // A prompt edited after export no longer has its recorded hash.
      val edited = sceneExport(dir, name = "edited")
      val session = edited.resolve("scene-session-0.json")
      Files.writeString(session, Files.readString(session).replace("map 0-3", "map 0-4")): Unit
      refused(edited, "recorded hash")
      // Bounds that are not the first and last unit a chunk owns.
      val shifted = sceneExport(
        dir,
        Vector(ada.copy(bounds = Vector((0, 4), (4, 12))), bo),
        "shifted"
      )
      refused(shifted, "ada_trial: UnitOutsideChunks(4)")
      // A session file the index names and the directory lacks.
      val missing = sceneExport(dir, name = "missing")
      Files.delete(missing.resolve("scene-session-1.json"))
      refused(missing, "cannot read scene-session-1.json")
      // An index that is not a study export, and a directory with no index.
      val foreign = sceneExport(dir, name = "foreign")
      val index = foreign.resolve("index.json")
      Files.writeString(
        index,
        read(index).mapObject(_.add("schema", str("another/v1"))).noSpaces
      ): Unit
      refused(foreign, "not a study export")
      refused(Files.createDirectory(dir.resolve("empty")), "cannot read index.json")
    }

  test("a detail export is refused as the source of another detail export"):
    withDir { dir =>
      val detail = dir.resolve("detail")
      right(writeDetail(sceneExport(dir), detail))
      val again = dir.resolve("again")
      assertEquals(
        writeDetail(detail, again),
        Left(
          Refusal.NotASceneExport(ReplyProtocol.NotSceneMapping(ReplyProtocol.DetailInventory))
        )
      )
      nothingWritten(dir, again)
    }

  private val transcriptRaw =
    "The square moved 😀.\r\n\r\nThe circle rested. The circle rested.\r\n"

  private def transcriptExport(dir: Path, raw: String = transcriptRaw): Path =
    Files.writeString(dir.resolve("recall.txt"), raw): Unit
    val src = sceneExport(dir)
    val manifest = Json.obj(
      "schema" -> str(TranscriptStudy.Schema),
      "model" -> str("scene-model"),
      "condition" -> str("transcript-test"),
      "chunkSize" -> Json.fromInt(50),
      "sessions" -> Json.arr(
        Json.obj(
          "participant" -> str("ada"),
          "session" -> str("trial"),
          "transcript" -> str("recall.txt")
        )
      )
    )
    Files.writeString(dir.resolve("manifest.json"), manifest.noSpaces): Unit
    val out = dir.resolve("transcript-export")
    right(
      TranscriptStudy.prepare(
        src.resolve("source.csv"),
        src.resolve("parts.json"),
        dir.resolve("manifest.json"),
        out
      )
    )
    out

  test("transcript detail replay keeps original offsets for repeated text and a blank line"):
    withDir { dir =>
      val scene = transcriptExport(dir)
      val detail = dir.resolve("detail")
      right(writeDetail(scene, detail, 3))
      val sceneIndex = right(StudyExport.index(scene))
      val base = right(StudyExport.session(scene, sceneIndex.sessions.head, transcript = true))
      val index = right(StudyExport.index(detail))
      val saved = read(detail.resolve("index.json"))
      val inventory = right(DetailStudy.readSession(detail, saved, index.sessions.head, 0))
      assertEquals(inventory.units, base.units)
      assertEquals(inventory.units.size, 3)
      assertEquals(inventory.transcript, base.transcript)
      assert(!inventory.chunks.head.prompt.contains("Source dictionary"))
      assert(!inventory.chunks.head.prompt.contains("square moves"))
      assertEquals(inventory.chunks.head.prompt, DetailStudy.prompt(base.units, 1, 3))

      val store = Files.createDirectory(dir.resolve("recordings"))
      val recordings = right(Recordings.open(store))
      def put(i: StudyExport.Index, s: StudyExport.Session, items: Vector[String]): Unit =
        right(
          recordings.write(
            TextExchange.key("provider", i.model, i.system, s.chunks.head.prompt),
            ModelReply(
              i.model,
              items.mkString("""{"units":[""", ",", "]}"),
              ModelStopReason.EndTurn,
              ReplyEvidence.Authored
            )
          )
        )
      put(
        sceneIndex,
        base,
        Vector(1, 2, 3).map(n =>
          s"""{"u":$n,"narrative":10,"narrative_film":null,"referent":10,"referent_film":null}"""
        )
      )
      put(
        index,
        inventory,
        Vector("""{"u":1,"atoms":[]}""") ++ Vector(2, 3).map(n =>
          s"""{"u":$n,"atoms":[{"q":"rested","kind":"event","address":"target","discourse":"content"}]}"""
        )
      )
      val out = dir.resolve("bundles")
      val count = StudyExecution.legacy(
        scene.resolve("source.csv"),
        scene.resolve("parts.json"),
        scene,
        store,
        "provider",
        out,
        Some(detail)
      )
      assertEquals(count, Right(1))
      val bundle = read(out.resolve("ada_trial.bundle.json")).hcursor
      val recall = bundle.downField("recall")
      val canonical = transcriptRaw.replace("\r\n", "\n").stripSuffix("\n")
      assertEquals(recall.get[String]("rawSha256"), Right(Checksum.ofText(transcriptRaw).hex))
      assertEquals(recall.get[String]("canonicalText"), Right(canonical))
      val rows = right(bundle.downField("detail").get[Vector[Json]]("units"))
      val starts =
        rows.tail.map(u => right(u.hcursor.downField("atoms").downN(0).get[Int]("start")))
      assertEquals(starts, Vector(canonical.indexOf("rested"), canonical.lastIndexOf("rested")))
      assertEquals(
        rows.map(_.hcursor.get[String]("unit")),
        right(recall.get[Vector[Json]]("units")).map(_.hcursor.get[String]("unit"))
      )
    }

  test("a transcript unit containing a line break cannot use the one-line detail recipe"):
    withDir { dir =>
      val scene = transcriptExport(dir, "The square\nmoved. The circle rested.")
      val out = dir.resolve("detail")
      assertEquals(writeDetail(scene, out), Left(Refusal.UnitSpansLines("ada_trial", 1)))
      nothingWritten(dir, out)
    }

  test("a changed source or parts file cannot feed a transcript inventory"):
    Vector("source.csv", "parts.json").foreach { name =>
      withDir { dir =>
        val scene = transcriptExport(dir)
        val file = scene.resolve(name)
        Files.writeString(file, Files.readString(file) + "\n"): Unit
        val out = dir.resolve("detail")
        assertEquals(
          writeDetail(scene, out),
          Left(
            Refusal.SceneExportInvalid(
              "the transcript export was prepared for another source or parts file"
            )
          )
        )
        nothingWritten(dir, out)
      }
    }

  test("even a rehashed added instruction must match the regenerated transcript prompt"):
    withDir { dir =>
      val scene = transcriptExport(dir)
      val file = scene.resolve("session-0.json")
      val index = scene.resolve("index.json")
      val input = read(file)
      val chunk = input.hcursor.downField("chunks").downN(0)
      val edited = "extra\n" + right(chunk.get[String]("prompt"))
      Files.writeString(file, chunk.downField("prompt").set(str(edited)).top.get.noSpaces): Unit
      val hashes = read(index).hcursor.downField("sessions").downN(0).downField("promptSha256")
      Files.writeString(
        index,
        hashes.set(Json.arr(str(Checksum.ofText(edited).hex))).top.get.noSpaces
      ): Unit
      val out = dir.resolve("detail")
      assertEquals(
        writeDetail(scene, out),
        Left(
          Refusal.SceneExportInvalid("transcript prompt differs from the checked source and recall")
        )
      )
      nothingWritten(dir, out)
    }

  test("an altered descriptor fails before a detail prompt is exported"):
    withDir { dir =>
      val scene = transcriptExport(dir)
      val file = scene.resolve("session-0.json")
      val descriptor = read(file).hcursor.downField("transcript")
      val changed = descriptor.downField("rawText").set(str(transcriptRaw.trim))
      Files.writeString(file, changed.top.get.noSpaces): Unit
      val out = dir.resolve("detail")
      assertEquals(
        writeDetail(scene, out),
        Left(Refusal.SceneExportInvalid("transcript descriptor differs"))
      )
      nothingWritten(dir, out)
    }

  test("a stale detail transcript pin is rejected even when raw variants have the same units"):
    withDir { dir =>
      val scene = transcriptExport(dir)
      val detail = dir.resolve("detail")
      right(writeDetail(scene, detail))
      val index = read(detail.resolve("index.json"))
      val entry = right(StudyExport.parseIndex(index)).sessions.head
      val path = detail.resolve(entry.file)
      assert(DetailStudy.readSession(detail, index, entry, 0).isRight)
      val changed = right(PreparedRecall.segmented(transcriptRaw.trim.getBytes("UTF-8")))
      val different = TranscriptStudy.exportDescriptor(changed)
      val file = read(path).mapObject(_.add("transcript", different))
      Files.writeString(path, file.noSpaces): Unit
      assertEquals(
        DetailStudy.readSession(detail, index, entry, 0),
        Left("detail transcript checksum differs")
      )
      val deleted =
        index.hcursor.downField("sessions").downN(0).downField("rawSha256").delete.top.get
      assert(DetailStudy.readSession(detail, deleted, entry, 0).isLeft)
    }

  test("a different transcript with identical canonical units cannot borrow a scene inventory"):
    withDir { dir =>
      val scene = transcriptExport(dir)
      val index = right(StudyExport.index(scene))
      val session = right(StudyExport.session(scene, index.sessions.head, transcript = true))
      val recall = right(session.preparedRecall("ada_trial"))
      val other = right(PreparedRecall.segmented(transcriptRaw.trim.getBytes("UTF-8")))
      assertEquals(recall.texts, other.texts)
      assertEquals(recall.inventory.segmentation, other.inventory.segmentation)
      assertNotEquals(recall.inventory.digest, other.inventory.digest)
      val detail = dir.resolve("detail")
      right(writeDetail(scene, detail))
      val swapped = DetailBundle.SceneSession("ada", "trial", session.units, other.inventory)
      val result =
        DetailBundle.bind(detail, dir.resolve("no-recordings"), "provider", Vector(swapped))
      assertEquals(result.left.toOption, Some(DetailBundle.Unbound.RecallDiffers("ada/trial")))
    }

  test("units whose numbers do not rise as they are told are refused, whatever the chunk size"):
    withDir { dir =>
      def numbered(numbers: Vector[Int]): SceneSession = ada.copy(
        numbers = numbers,
        rows = numbers.map(n => str(s"row-$n")),
        texts = ada.texts.take(numbers.size),
        bounds = Vector((numbers.head, numbers.last))
      )
      val out = dir.resolve("detail")
      // One scene chunk owns 3, 9, 5, 12 in that order, which a scene replay accepts: its bounds
      // are its first and last unit, and the others lie between them.
      val scene = sceneExport(dir, Vector(bo, numbered(Vector(3, 9, 5, 12))))
      val (index, sessions) = sessionsOf(scene)
      sessions.foreach { s =>
        assertEquals(StudyReplay.validate(s.units, s.chunks, index.line, asks(index)), Right(()))
      }
      // Two at a time the chunks would be 3-9 and 5-12, and unit 9 would belong to both. Four at a
      // time the units would stay one chunk, as in the scene export, and "in order" would have two
      // readings: as shown, or by number. Every size is refused, for the same pair of units.
      Vector(1, 2, 4, 20).foreach { chunk =>
        assertEquals(
          writeDetail(scene, out, chunk),
          Left(Refusal.UnitsNotRising("ada_trial", 9, 5)),
          s"CHUNK $chunk"
        )
        nothingWritten(dir, out)
      }
      // Of two falls, the refusal names the first as the units are told.
      assertEquals(
        writeDetail(sceneExport(dir, Vector(numbered(Vector(0, 9, 4, 3, 12))), "twice"), out),
        Left(Refusal.UnitsNotRising("ada_trial", 9, 4))
      )
      nothingWritten(dir, out)
      // A number that repeats stays the scene reader's own refusal.
      writeDetail(sceneExport(dir, Vector(numbered(Vector(3, 9, 9, 12))), "repeat"), out) match
        case Left(Refusal.SceneExportInvalid(why)) => assert(why.contains("repeats"), why)
        case other                                 => fail(s"expected a refusal, got $other")
      nothingWritten(dir, out)
      // Positive control: the same four numbers, rising with their gaps, are written.
      right(writeDetail(sceneExport(dir, Vector(numbered(Vector(3, 5, 9, 12))), "rising"), out))
      val (_, written) = sessionsOf(out)
      assertEquals(written.map(_.chunks.map(c => c.lo -> c.hi)), Vector(Vector(3 -> 5, 9 -> 12)))
    }

  test("a unit whose text holds any line terminator is refused, though a scene export may hold it"):
    withDir { dir =>
      val out = dir.resolve("detail")
      def circle(between: String): SceneSession =
        ada.copy(texts = ada.texts.updated(2, s"The circle rested${between}on the line."))
      // The eight beyond "\n" and "\r" at which Python's `str.splitlines` breaks.
      val beyond =
        Vector('\u000B', '\u000C', '\u001C', '\u001D', '\u001E', '\u0085', '\u2028', '\u2029')
      beyond.zipWithIndex.foreach { (c, i) =>
        val scene = sceneExport(dir, Vector(bo, circle(c.toString)), s"scene-$i")
        // The scene export reads back and validates as it is: only this export is stricter.
        val (index, sessions) = sessionsOf(scene)
        sessions.foreach { s =>
          assertEquals(StudyReplay.validate(s.units, s.chunks, index.line, asks(index)), Right(()))
        }
        assertEquals(
          writeDetail(scene, out),
          Left(Refusal.UnitSpansLines("ada_trial", 4)),
          f"U+${c.toInt}%04X"
        )
        nothingWritten(dir, out)
      }
      // The two the scene reader refuses itself stay its refusals.
      Vector("\n", "\r").zipWithIndex.foreach { (c, i) =>
        writeDetail(sceneExport(dir, Vector(bo, circle(c)), s"reader-$i"), out) match
          case Left(Refusal.SceneExportInvalid(why)) => assert(why.contains("spans lines"), why)
          case other                                 => fail(s"expected a refusal, got $other")
        nothingWritten(dir, out)
      }
      assertEquals(DetailStudy.LineTerminators, beyond.toSet ++ Set('\n', '\r'))
      assertEquals(DetailStudy.LineTerminators.size, 10)
      // Positive control: a tab, a unit separator and a no-break space are not line terminators.
      assert(
        writeDetail(sceneExport(dir, Vector(bo, circle("\t\u001F\u00A0")), "plain"), out).isRight
      )
    }

  test("a session with no units is kept, with no prompt"):
    withDir { dir =>
      val silent =
        SceneSession("cy", "trial", Vector.empty, Vector.empty, Vector.empty, Vector.empty)
      val scene = sceneExport(dir, Vector(ada, silent, bo))
      val out = dir.resolve("detail")
      val receipt = right(writeDetail(scene, out))
      assertEquals(receipt.hcursor.get[Int]("sessions"), Right(3))
      assertEquals(receipt.hcursor.get[Int]("units"), Right(7))
      assertEquals(receipt.hcursor.get[Int]("chunks"), Right(4))
      val (sceneIndex, sceneSessions) = sessionsOf(scene)
      val (index, sessions) = sessionsOf(out)
      // The sessions are the scene export's, in its order, and the silent one is among them.
      assertEquals(index.sessions.map(_.name), sceneIndex.sessions.map(_.name))
      assertEquals(index.sessions.map(_.name), Vector("ada_trial", "cy_trial", "bo_trial"))
      assertEquals(sessions.map(_.units), Vector(ada.units, Vector.empty, bo.units))
      assertEquals(sessions(1).chunks, Vector.empty)
      assertEquals(index.sessions(1).hashes, Vector.empty)
      assertEquals(
        StudyReplay.validate(sessions(1).units, sessions(1).chunks, index.line, asks(index)),
        Right(())
      )
      assertEquals(
        StudyExport.unitsChecksum(sessions(1).units),
        StudyExport.unitsChecksum(sceneSessions(1).units)
      )
      // A study in which nobody said anything is still an export: no prompt, no call to make.
      val nobody = sceneExport(dir, Vector(silent), "nobody")
      val none = right(writeDetail(nobody, dir.resolve("nobody-detail")))
      assertEquals(none.hcursor.get[Int]("sessions"), Right(1))
      assertEquals(none.hcursor.get[Int]("chunks"), Right(0))
    }

  test("the command takes SCENE_EXPORT MODEL CHUNK OUT and names what it refuses"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val out = dir.resolve("detail")
      assertEquals(DetailStudy.command(Seq.empty), Left(Refusal.BadArguments))
      assertEquals(
        DetailStudy.command(Seq(scene.toString, "m", "2", out.toString, "extra")),
        Left(Refusal.BadArguments)
      )
      assertEquals(
        DetailStudy.command(Seq(scene.toString, "m", "twenty", out.toString)),
        Left(Refusal.BadArguments)
      )
      assertEquals(Refusal.BadArguments.message, DetailStudy.Usage)
      assertEquals(
        DetailStudy.Usage,
        "usage: agentDetailStudyExport SCENE_EXPORT MODEL CHUNK OUT"
      )
      assertEquals(
        DetailStudy.command(Seq(scene.toString, "m", "0", out.toString)),
        Left(Refusal.ChunkNotPositive(0))
      )
      assertEquals(
        DetailStudy.command(Seq(scene.toString, "  ", "2", out.toString)),
        Left(Refusal.EmptyModel)
      )
      nothingWritten(dir, out)
      // The generated launcher, as a shell would call it. It ends the process when it refuses, which
      // here would end the test run without totals, so the same export is first shown to succeed.
      val direct = dir.resolve("direct")
      right(writeDetail(scene, direct))
      val launcher = Class
        .forName("storymodel4s.pipeline.agentmapping.agentDetailStudyExport")
        .getMethod("main", classOf[Array[String]])
      val args = Array(scene.toString, "detail-model", "2", out.toString)
      val _ = launcher.invoke(null, args.asInstanceOf[Object])
      assertEquals(files(out), files(direct))
    }

  // --- The prompt and the wire vocabulary -------------------------------------------------------

  private val promptLines = DetailStudy.System.split('\n').toVector

  /** The tokens the prompt lists under `header`, in the order it prints them. */
  private def listed(header: String): Vector[String] =
    val start = promptLines.indexOf(header)
    assert(start >= 0, s"the prompt has no line '$header'")
    promptLines.drop(start + 1).takeWhile(_.startsWith("- ")).map { line =>
      assert(line.contains(": "), s"a token line needs a gloss: $line")
      line.stripPrefix("- ").takeWhile(_ != ':')
    }

  test("the prompt prints exactly the tokens and keys of DetailWire"):
    assertEquals(listed("kind is one of:"), DetailWire.Kinds)
    assertEquals(listed("address is one of:"), DetailWire.Addresses)
    assertEquals(listed("discourse is one of:"), DetailWire.Discourse)
    // No fourth list, and no token line outside the three.
    assertEquals(promptLines.count(_.endsWith(" is one of:")), 3)
    assertEquals(
      promptLines.count(_.startsWith("- ")),
      DetailWire.Kinds.size + DetailWire.Addresses.size + DetailWire.Discourse.size
    )
    // The sentence that closes the key set names the keys of each level, and only those.
    val closing = promptLines.filter(_.startsWith("The only keys are: "))
    assertEquals(closing.size, 1)
    val verdict = ". Any other key, anywhere, makes the reply invalid."
    assert(closing.head.endsWith(verdict), closing.head)
    val quoted = "\"([^\"]+)\"".r
    val levels = closing.head
      .stripPrefix("The only keys are: ")
      .stripSuffix(verdict)
      .split("; ")
      .toVector
      .map { clause =>
        val (place, keys) = clause.splitAt(clause.indexOf(", "))
        place -> quoted.findAllMatchIn(keys).map(_.group(1)).toVector
      }
    assertEquals(
      levels,
      Vector(
        "at the top level" -> DetailWire.ReplyKeys,
        "in a unit" -> DetailWire.UnitKeys,
        "in an atom" -> (DetailWire.AtomKeys :+ DetailWire.RepetitionKey),
        s"in \"${DetailWire.RepetitionKey}\"" -> DetailWire.OfKeys
      )
    )
    // Every key the prompt writes in JSON is a key of the wire, and every key of the wire is shown.
    val written = "\"([^\"]+)\":".r.findAllMatchIn(DetailStudy.System).map(_.group(1)).toSet
    assertEquals(written, DetailWire.Keys.toSet)
    assertEquals(
      DetailWire.Keys,
      Vector("units", "u", "atoms", "q", "kind", "address", "discourse", "of")
    )
    // The rules that tie tokens together are stated in the wire's own words.
    assert(
      promptLines.contains(
        s"kind is ${DetailWire.TellingKind} exactly when address is ${DetailWire.Telling}. " +
          "The discourse of such an atom says what the remark does; it is never " +
          s"${DetailWire.Content} and never ${DetailWire.Repetition}."
      )
    )
    assertEquals(
      promptLines.count(
        _.startsWith(
          s"An atom whose discourse is ${DetailWire.Repetition} has a fifth field, " +
            s"\"${DetailWire.RepetitionKey}\": "
        )
      ),
      1
    )
    // The vocabulary is well formed: no token twice, and the named members are members.
    Vector(DetailWire.Kinds, DetailWire.Addresses, DetailWire.Discourse, DetailWire.Keys).foreach {
      list => assertEquals(list.distinct, list)
    }
    assertEquals(DetailWire.Addresses.size, 12)
    assert(DetailWire.Kinds.contains(DetailWire.TellingKind))
    assert(DetailWire.Addresses.contains(DetailWire.Telling))
    assert(DetailWire.PersonalKnowledge.forall(DetailWire.Addresses.contains))
    assert(DetailWire.EpisodeScopes.forall(DetailWire.Addresses.contains))
    assertEquals(
      DetailWire.TellingDiscourse,
      Vector(
        "metacognitive",
        "editorial",
        "evaluation",
        "repair",
        "task-commentary",
        "association",
        "inference"
      )
    )

  /** Whether a reply obeys the contract the prompt states. `shown` is every unit of the session in
    * the order the prompt shows them, and `asked` the numbers it asks about. This is the suite's
    * reading of the prompt, used to check the prompt's own example; it is not the admission reader.
    * A left names the rule that was broken.
    */
  private def obeys(
      reply: Json,
      shown: Vector[(Int, String)],
      asked: Vector[Int]
  ): Either[String, Unit] =
    def keys(j: Json, allowed: Set[String], what: String): Either[String, Unit] =
      j.asObject.map(_.keys.toSet).toRight(s"keys: $what is not an object").flatMap { found =>
        Either.cond(found == allowed, (), s"keys: $what has ${found.toVector.sorted}")
      }
    def token(atom: Json, key: String, allowed: Vector[String]): Either[String, String] =
      atom.hcursor.get[String](key).left.map(_ => s"token: no $key").flatMap { value =>
        Either.cond(allowed.contains(value), value, s"token: $key $value")
      }
    // Where the words begin, when they occur exactly once.
    def once(words: String, text: String): Either[String, Int] =
      val at = text.indexOf(words)
      Either.cond(
        words.nonEmpty && at >= 0 && at == text.lastIndexOf(words),
        at,
        s"quote: '$words' does not occur exactly once in '$text'"
      )
    def each[A](items: Vector[A])(f: A => Either[String, Unit]): Either[String, Unit] =
      items.foldLeft[Either[String, Unit]](Right(()))((acc, item) => acc.flatMap(_ => f(item)))
    def earlier(of: Json, position: Int, at: Int): Either[String, Unit] =
      for
        _ <- keys(of, DetailWire.OfKeys.toSet, "of")
        u <- of.hcursor.get[Int]("u").left.map(_ => "of: u is not a number")
        words <- of.hcursor.get[String]("q").left.map(_ => "of: q is not a string")
        where = shown.indexWhere(_._1 == u)
        _ <- Either.cond(
          where >= 0 && where <= position,
          (),
          s"of: unit $u is not the atom's own or one shown before it"
        )
        start <- once(words, shown(where)._2)
        // In a unit shown before the atom's, the words end before the atom's begin wherever they
        // lie. In the atom's own unit they must end at or before the place its quote begins.
        _ <- Either.cond(
          where < position || start + words.length <= at,
          (),
          s"of: '$words' does not end before the atom's own words begin"
        )
      yield ()
    def atom(a: Json, position: Int): Either[String, (String, String)] =
      for
        _ <- Either.cond(a.isObject, (), "an atom is not an object")
        q <- a.hcursor.get[String]("q").left.map(_ => "quote: no q")
        at <- once(q, shown(position)._2)
        kind <- token(a, "kind", DetailWire.Kinds)
        address <- token(a, "address", DetailWire.Addresses)
        discourse <- token(a, "discourse", DetailWire.Discourse)
        telling = address == DetailWire.Telling
        _ <- Either.cond(
          (kind == DetailWire.TellingKind) == telling,
          (),
          s"telling: kind $kind with address $address"
        )
        _ <- Either.cond(
          !telling || DetailWire.TellingDiscourse.contains(discourse),
          (),
          s"telling: discourse $discourse"
        )
        repeats = discourse == DetailWire.Repetition
        _ <- keys(
          a,
          DetailWire.AtomKeys.toSet ++ Option.when(repeats)(DetailWire.RepetitionKey),
          s"atom '$q'"
        )
        _ <-
          if repeats then
            earlier(a.hcursor.downField(DetailWire.RepetitionKey).focus.get, position, at)
          else Right(())
      yield (q, kind)
    for
      _ <- keys(reply, DetailWire.ReplyKeys.toSet, "the reply")
      items <- reply.hcursor.get[Vector[Json]]("units").left.map(_ => "units is not an array")
      _ <- each(items)(keys(_, DetailWire.UnitKeys.toSet, "a unit"))
      numbers <- items.foldLeft[Either[String, Vector[Int]]](Right(Vector.empty)) { (acc, item) =>
        acc.flatMap(done => item.hcursor.get[Int]("u").left.map(_ => "units: no u").map(done :+ _))
      }
      _ <- Either.cond(numbers == asked, (), s"units: $numbers, asked $asked")
      _ <- each(items.zip(numbers)) { (item, n) =>
        val position = shown.indexWhere(_._1 == n)
        for
          _ <- Either.cond(position >= 0, (), s"units: $n is not shown")
          atoms <- item.hcursor.get[Vector[Json]]("atoms").left.map(_ => "atoms is not an array")
          found <- atoms.foldLeft[Either[String, Vector[(String, String)]]](Right(Vector.empty)) {
            (acc, a) => acc.flatMap(done => atom(a, position).map(done :+ _))
          }
          _ <- Either.cond(found.distinct == found, (), s"twice: unit $n repeats a quote and kind")
        yield ()
      }
    yield ()

  test("the prompt's reply shape and worked example obey the contract it states"):
    // The one-line shape.
    val shapeAt = promptLines.indexOf("Reply with one JSON object and no other text:")
    assert(shapeAt >= 0)
    val shape = right(parse(promptLines(shapeAt + 1)))
    assertEquals(obeys(shape, Vector(12 -> "a unit that says ... once"), Vector(12)), Right(()))
    // The worked example: its units as the prompt shows them, and its reply. Its unit numbers are
    // far from a real session's first units, and it says it is not part of the recall.
    val exampleAt = promptLines.indexOf(
      "Example. These three units are not part of the recall; they only show the form of a reply."
    )
    val replyAt = promptLines.indexOf("Asked about units 901 through 903, the reply is")
    assert(exampleAt >= 0 && replyAt > exampleAt)
    assertEquals(promptLines.count(_.startsWith("Example.")), 1)
    val unitLine = """\[(\d+)\] (.*)""".r
    val units = promptLines.slice(exampleAt + 1, replyAt).map {
      case unitLine(n, text) => n.toInt -> text
      case other             => fail(s"not a unit line: $other")
    }
    val asked = units.map(_._1)
    assertEquals(asked, Vector(901, 902, 903))
    // The example's unit lines are laid out as the export lays out a session's.
    assertEquals(
      units.map((n, text) => s"[$n] $text"),
      units.map((n, text) =>
        DetailStudy.UnitLine.replace("{u}", n.toString).replace("{text}", text)
      )
    )
    val example = right(parse(promptLines.drop(replyAt + 1).mkString("\n")))
    assertEquals(obeys(example, units, asked), Right(()))
    // The example shows each case the contract singles out: an empty unit, two atoms of different
    // kinds that share words, a repetition that points to a unit shown before its own, and a
    // remark about the telling.
    def atomsOf(reply: Json): Vector[Vector[Json]] =
      reply.hcursor.get[Vector[Json]]("units").toOption.get.map { item =>
        item.hcursor.get[Vector[Json]]("atoms").toOption.get
      }
    def field(atom: Json, key: String): String = atom.hcursor.get[String](key).toOption.get
    val atoms = atomsOf(example)
    assertEquals(atoms(1), Vector.empty)
    assert(atoms(0).forall(field(_, "q").contains("man")), atoms(0).toString)
    assertEquals(atoms(0).map(field(_, "kind")).distinct.size, 2)
    val repetitions = atoms.flatten.filter(field(_, "discourse") == DetailWire.Repetition)
    assertEquals(
      repetitions.map(_.hcursor.downField("of").focus),
      Vector(Some(Json.obj("u" -> Json.fromInt(901), "q" -> str(field(atoms(0).head, "q")))))
    )
    val telling = atoms.flatten.filter(field(_, "address") == DetailWire.Telling)
    assertEquals(telling.map(field(_, "q")), Vector("I think"))
    assertEquals(telling.map(field(_, "kind")), Vector(DetailWire.TellingKind))
    // The checker itself refuses what the prompt forbids, each for its own rule. `at(i, j)` edits
    // atom j of the example's unit i.
    def at(unit: Int, index: Int)(f: Json => Json)(reply: Json): Json =
      reply.hcursor
        .downField("units")
        .downN(unit)
        .downField("atoms")
        .downN(index)
        .withFocus(f)
        .top
        .get
    def set(key: String, value: Json)(atom: Json): Json = atom.mapObject(_.add(key, value))
    def broken(rule: String)(f: Json => Json): Unit =
      obeys(f(example), units, asked) match
        case Left(reason) => assert(reason.startsWith(s"$rule: "), s"expected $rule, got: $reason")
        case Right(_)     => fail(s"the checker accepted a reply that breaks the $rule rule")
    def of(u: Int, q: String): Json = Json.obj("u" -> Json.fromInt(u), "q" -> str(q))
    // Keys: none outside the allowed set, at any depth.
    broken("keys")(_.mapObject(_.add("note", str("x"))))
    broken("keys")(_.hcursor.downField("units").downN(0).withFocus(set("note", str("x"))).top.get)
    broken("keys")(at(0, 0)(set("authority", str("gold"))))
    broken("keys")(
      at(2, 0)(set("of", of(901, "man opened the door").mapObject(_.add("k", str("x")))))
    )
    // Tokens.
    broken("token")(at(0, 0)(set("kind", str("internal"))))
    broken("token")(at(0, 0)(set("address", str("film"))))
    broken("token")(at(0, 0)(set("discourse", str("filler"))))
    // Quotes: found in the atom's own unit, exactly once.
    broken("quote")(at(0, 0)(set("q", str("a tall woman"))))
    broken("quote")(at(0, 0)(set("q", str("laughed"))))
    broken("quote")(at(0, 0)(set("q", str("o"))))
    broken("twice")(at(0, 1)(_ => atoms(0).head))
    // A repetition has `of`, an object; nothing else has it.
    broken("keys")(at(2, 0)(_.mapObject(_.remove("of"))))
    broken("keys")(at(0, 0)(set("of", of(901, "tall man"))))
    broken("keys")(at(2, 0)(set("of", str("man opened the door"))))
    // `of` names the atom's own unit or one shown before it, its words occur once there, and they
    // end before the atom's own begin. The prompt states that rule in these words.
    assert(
      DetailStudy.System.contains(
        " The earlier words end before the atom's own words begin: within one unit, the two " +
          "quotes do not overlap. "
      )
    )
    assert(!DetailStudy.System.contains("begin before"))
    broken("of")(
      at(0, 0)(a => set("of", of(903, "laughed"))(set("discourse", str("repetition"))(a)))
    )
    broken("of")(at(2, 0)(set("of", of(7, "man opened the door"))))
    broken("quote")(at(2, 0)(set("of", of(902, "man opened the door"))))
    broken("quote")(at(2, 0)(set("of", of(901, "o"))))
    broken("of")(at(2, 0)(set("of", of(903, "laughed"))))
    // Within one unit: `repeating(q, words)` makes the example's "laughed" atom, with `q` as its
    // quote, a repetition of `words` in its own unit, "He opened the door and laughed, I think."
    def repeating(q: String, words: String): Json => Json =
      at(2, 1)(a =>
        set("of", of(903, words))(set("discourse", str("repetition"))(set("q", str(q))(a)))
      )
    // "laughed" may repeat "He opened", and words that end exactly where it begins.
    assertEquals(obeys(repeating("laughed", "He opened")(example), units, asked), Right(()))
    assertEquals(
      obeys(repeating("laughed", "He opened the door and ")(example), units, asked),
      Right(())
    )
    // It may not repeat words that begin before it and run into it: one letter in, all of it, past
    // it, or the whole unit.
    broken("of")(repeating("laughed", "He opened the door and l"))
    broken("of")(repeating("laughed", "the door and laughed"))
    broken("of")(repeating("laughed", "and laughed, I"))
    broken("of")(repeating("laughed", "He opened the door and laughed, I think."))
    // Nor its own words, nor words that begin inside it or after it.
    broken("of")(repeating("laughed", "laughed"))
    broken("of")(repeating("door and laughed", "and"))
    broken("of")(repeating("laughed", "I think"))
    // A quote that begins inside the earlier words overlaps them, though they begin first.
    broken("of")(repeating("door and laughed", "He opened the door"))
    // Telling: the kind and the address go together, and the discourse says what the remark does.
    broken("telling")(at(2, 2)(set("kind", str("event"))))
    broken("telling")(at(2, 2)(set("address", str("target"))))
    broken("telling")(at(0, 0)(set("kind", str("discourse"))))
    broken("telling")(at(2, 2)(set("discourse", str("content"))))
    broken("telling")(
      at(2, 2)(a => set("of", of(901, "tall man"))(set("discourse", str("repetition"))(a)))
    )
    // Units: each one asked about, once, in order.
    broken("units")(
      _.mapObject(
        _.add(
          "units",
          Json.fromValues(example.hcursor.get[Vector[Json]]("units").toOption.get.reverse)
        )
      )
    )
    broken("units")(
      _.mapObject(
        _.add(
          "units",
          Json.fromValues(example.hcursor.get[Vector[Json]]("units").toOption.get.take(2))
        )
      )
    )

  test("the prompt wording is frozen under its recipe name"):
    assertEquals(DetailStudy.PromptRecipe, "recall-detail-inventory/v1")
    assertEquals(
      Checksum.ofText(DetailStudy.System).hex,
      "3683d2c8957164caf2eaddb7e6ea508a32020ee1f71ac8bac96396dfc160e19d",
      "the instruction changed: recordings made under the old wording no longer match. Name a " +
        "new recipe, then pin the new text."
    )
    assertEquals(
      DetailStudy.prompt(bo.units, 1, 2),
      "Recall units:\n[1] A triangle fell.\n[2] It was red.\n" +
        "List the details of every unit numbered 1 through 2 inclusive."
    )
    assertEquals(
      DetailStudy.RetrySuffix,
      "\n\nReply with the required JSON object only (attempt {attempt})."
    )
    assert(!DetailStudy.System.contains('\r'))
    assert(promptLines.forall(line => line == line.stripTrailing), "trailing whitespace")

  // --- The protocol in the reply family ----------------------------------------------------------

  test("the protocol has a versioned name, and every protocol reads back by its name"):
    assertEquals(ReplyProtocol.DetailInventory.name, "detail-inventory/v1")
    assertEquals(ReplyProtocol.named("detail-inventory/v1"), Some(ReplyProtocol.DetailInventory))
    assertEquals(ReplyProtocol.named("detail-inventory"), None)
    ReplyProtocol.values.foreach(p => assertEquals(ReplyProtocol.named(p.name), Some(p)))
    assertEquals(ReplyProtocol.values.map(_.name).distinct.length, ReplyProtocol.values.length)
    // Only the detail inventory holds no scene judgements.
    assertEquals(
      ReplyProtocol.values.toVector.filter(p => ReplyProtocol.scene(p).isLeft),
      Vector(ReplyProtocol.DetailInventory)
    )
    assertEquals(
      ReplyProtocol.scene(ReplyProtocol.DetailInventory),
      Left(ReplyProtocol.NotSceneMapping(ReplyProtocol.DetailInventory))
    )
    assertEquals(
      ReplyProtocol.scene(ReplyProtocol.StrictChunkedTime),
      Right(ReplyProtocol.StrictChunkedTime)
    )

  test("a detail reply cannot be given to the scene replay, whose reading would alter a quote"):
    // Why: the scene replay reads a reply as the scene harnesses did, and that reading rewrites a
    // row label such as r2 to its number wherever it stands, inside a quoted word too.
    assertEquals(
      AgentReplay
        .parseReply("""{"units":[{"u":1,"atoms":[{"q":"Then the robot r2 beeped"}]}]}""")
        .map(_.noSpaces),
      Some("""{"units":[{"u":1,"atoms":[{"q":"Then the robot 2 beeped"}]}]}""")
    )
    // So `session` takes only a scene protocol, and the detail protocol does not compile there.
    val refused = typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.StudyReplay
      import StudyReplay.{Chunk, RecallUnit, ReplyProtocol}
      import storymodel4s.provider.agent.{ExchangeFailure, ModelReply}
      def replay(us: Vector[RecallUnit], cs: Vector[Chunk], serve: String => Either[ExchangeFailure, ModelReply]) =
        StudyReplay.session(us, cs, ReplyProtocol.DetailInventory, 3, _ => "", _.text, _.prompt, serve)
    """)
    assert(refused.exists(_.message.contains("Scene")), refused.map(_.message).toString)
    // Positive control: the same call compiles with a scene protocol.
    assertEquals(
      typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.StudyReplay
      import StudyReplay.{Chunk, RecallUnit, ReplyProtocol}
      import storymodel4s.provider.agent.{ExchangeFailure, ModelReply}
      def replay(us: Vector[RecallUnit], cs: Vector[Chunk], serve: String => Either[ExchangeFailure, ModelReply]) =
        StudyReplay.session(us, cs, ReplyProtocol.StrictChunked, 3, _ => "", _.text, _.prompt, serve)
    """).map(_.message),
      Nil
    )
    // A protocol that has not been narrowed is refused too, whatever its value; one that has been
    // is accepted.
    assert(
      typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.StudyReplay
      import StudyReplay.{Chunk, RecallUnit, ReplyProtocol}
      import storymodel4s.provider.agent.{ExchangeFailure, ModelReply}
      def replay(p: ReplyProtocol, us: Vector[RecallUnit], cs: Vector[Chunk], serve: String => Either[ExchangeFailure, ModelReply]) =
        StudyReplay.session(us, cs, p, 3, _ => "", _.text, _.prompt, serve)
    """).exists(_.message.contains("Scene"))
    )
    assertEquals(
      typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.StudyReplay
      import StudyReplay.{Chunk, RecallUnit, ReplyProtocol}
      import storymodel4s.provider.agent.{ExchangeFailure, ModelReply}
      def replay(p: ReplyProtocol.Scene, us: Vector[RecallUnit], cs: Vector[Chunk], serve: String => Either[ExchangeFailure, ModelReply]) =
        StudyReplay.session(us, cs, p, 3, _ => "", _.text, _.prompt, serve)
    """).map(_.message),
      Nil
    )
    // The export itself still validates as any study does; that needs no protocol.
    withDir { dir =>
      val out = dir.resolve("detail")
      right(writeDetail(sceneExport(dir), out))
      val (index, sessions) = sessionsOf(out)
      assertEquals(index.protocol, ReplyProtocol.DetailInventory)
      sessions.foreach { s =>
        assertEquals(StudyReplay.validate(s.units, s.chunks, index.line, asks(index)), Right(()))
      }
    }

  /** Recorded scene replies for the fixture, so that the scene commands run on it to the end. */
  private def recordScene(dir: Path): Path =
    val recordingDir = Files.createDirectory(dir.resolve("recordings"))
    val recordings = right(Recordings.open(recordingDir))
    Vector(ada, bo).foreach { s =>
      s.bounds.foreach { (lo, hi) =>
        val items = s.numbers
          .filter(n => lo <= n && n <= hi)
          .map(n => s"""{"u":$n,"narrative":10,"referent":30}""")
        right(
          recordings.write(
            TextExchange.key("provider", "scene-model", sceneSystem, s.prompt(lo, hi)),
            ModelReply(
              "scene-model",
              items.mkString("""{"units":[""", ",", "]}"),
              ModelStopReason.EndTurn,
              ReplyEvidence.Authored
            )
          )
        )
      }
    }
    recordingDir

  private val notSceneMapping = ReplyProtocol.NotSceneMapping(ReplyProtocol.DetailInventory)

  test("the bundle path refuses a detail export by name, and bundles the scene export"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val detail = dir.resolve("detail")
      right(writeDetail(scene, detail))
      val recordings = recordScene(dir)
      def bundle(exportDir: Path, out: String) = StudyExecution.legacy(
        scene.resolve("source.csv"),
        scene.resolve("parts.json"),
        exportDir,
        recordings,
        "provider",
        dir.resolve(out)
      )
      // Positive control: the same command, source and recordings bundle the scene export.
      assertEquals(bundle(scene, "scene-bundles"), Right(2))
      assertEquals(
        StudyExport.sceneProtocol(right(StudyExport.index(detail))),
        Left(notSceneMapping)
      )
      assertEquals(bundle(detail, "detail-bundles"), Left(notSceneMapping.message))
      assert(!Files.exists(dir.resolve("detail-bundles")))
      assert(notSceneMapping.message.contains("detail-inventory/v1"))
    }

  test("the execute path refuses a detail export before authorization, live or replay"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val detail = dir.resolve("detail")
      right(writeDetail(scene, detail))
      def execute(exportDir: Path, mode: StudyExecution.Mode, out: String) = StudyExecution.run(
        scene.resolve("source.csv"),
        scene.resolve("parts.json"),
        exportDir,
        dir.resolve("run"),
        dir.resolve(out),
        mode,
        Map.empty
      )
      // Positive control: the scene export passes the protocol check and stops at the next gate,
      // the live authorization this test does not give.
      val unauthorized = right(LiveAuthorization.from(Map.empty).swap).toString
      assertEquals(execute(scene, StudyExecution.Mode.Live, "scene-live"), Left(unauthorized))
      assertNotEquals(unauthorized, notSceneMapping.message)
      Vector(StudyExecution.Mode.Live, StudyExecution.Mode.Replay).foreach { mode =>
        assertEquals(execute(detail, mode, s"detail-$mode"), Left(notSceneMapping.message))
        assert(!Files.exists(dir.resolve(s"detail-$mode")))
      }
      assert(!Files.exists(dir.resolve("run")))
    }

  /** A refusal a test can see. The launchers' own refusal ends the process. */
  private final class Refused(val reason: String) extends scala.util.control.ControlThrowable
  private def refusing(reason: String): Nothing = throw new Refused(reason)

  /** The reason a command refused with, or `None` when it ran to its end. */
  private def reasonOf(command: => Unit): Option[String] =
    try
      command
      None
    catch case refused: Refused => Some(refused.reason)

  test("agentStudyReplay refuses a detail export by name, and replays the scene export"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val detail = dir.resolve("detail")
      right(writeDetail(scene, detail))
      val recordings = recordScene(dir)
      def replay(exportDir: Path, out: String): Option[String] = reasonOf(
        agentStudyReplayOr(refusing)(
          exportDir.toString,
          recordings.toString,
          "provider",
          dir.resolve(out).toString
        )
      )
      // Positive control: the same command and recordings replay the scene export to the end.
      assertEquals(replay(scene, "scene-replies"), None)
      assertEquals(
        files(dir.resolve("scene-replies")).keySet,
        Set("ada_trial.json", "bo_trial.json")
      )
      assertEquals(replay(detail, "detail-replies"), Some(notSceneMapping.message))
      assert(!Files.exists(dir.resolve("detail-replies")))
    }

  test("agentStudyRecords refuses a detail export by name, and records the scene export"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val detail = dir.resolve("detail")
      right(writeDetail(scene, detail))
      val recordings = recordScene(dir)
      def records(exportDir: Path, out: String): Option[String] = reasonOf(
        agentStudyRecordsOr(refusing)(
          scene.resolve("source.csv").toString,
          scene.resolve("parts.json").toString,
          exportDir.toString,
          recordings.toString,
          "provider",
          dir.resolve(out).toString
        )
      )
      // Positive control: the same command, source and recordings build the scene export's records.
      assertEquals(records(scene, "scene-records.json"), None)
      assertEquals(
        read(dir.resolve("scene-records.json")).hcursor.get[Int]("units"),
        Right(7)
      )
      assertEquals(records(detail, "detail-records.json"), Some(notSceneMapping.message))
      assert(!Files.exists(dir.resolve("detail-records.json")))
    }

  test("a mapping bundle cannot be built or read under the detail protocol's name"):
    withDir { dir =>
      val scene = sceneExport(dir)
      val recordings = recordScene(dir)
      val bundles = dir.resolve("bundles")
      assertEquals(
        StudyExecution.legacy(
          scene.resolve("source.csv"),
          scene.resolve("parts.json"),
          scene,
          recordings,
          "provider",
          bundles
        ),
        Right(2)
      )
      val view = right(
        TimedSourceArtifactCodec.prepareChecked(
          Files.readAllBytes(scene.resolve("source.csv")),
          Files.readAllBytes(scene.resolve("parts.json"))
        )
      )
      val (index, sessions) = sessionsOf(scene)
      val entry = index.sessions.head
      val session = sessions.head
      val recall = right(
        PreparedRecall.supplied(
          entry.name,
          session.units.map(_.text),
          StudyExport.unitsChecksum(session.units)
        )
      )
      val producer = StudyRecord.producer("provider", index.model, index.system, view, recall)
      val expected =
        StudyBundle.Expected(entry.participant, entry.session, session.units, producer)
      val bundle = read(bundles.resolve("ada_trial.bundle.json"))
      // Positive control: the bundle reads back as written.
      assert(StudyBundle.decode(bundle, view, recall, expected).isRight)
      val renamed = bundle.mapObject { o =>
        o.add(
          "provenance",
          o("provenance").get.mapObject(_.add("protocol", str("detail-inventory/v1")))
        )
      }
      assertEquals(
        StudyBundle.decode(renamed, view, recall, expected).left.toOption,
        Some(notSceneMapping.message)
      )
      // The records of a bundle: built under a scene protocol's name, refused under this one.
      val rows = session.units.zip(recall.unitIds).map { (u, id) =>
        StudyBundle.row(
          view,
          ReplyProtocol.StrictChunked,
          u,
          id.value,
          UnitReply.Omitted,
          Vector.empty
        )
      }
      val condition = right(RecordedCondition.legacy("synthetic-scene"))
      def records(protocolName: String) =
        StudyBundle.records(condition, protocolName, recall, view, producer, rows)
      assert(records("strict-chunked/v1").isRight)
      assertEquals(records("detail-inventory/v1").left.toOption, Some(notSceneMapping.message))
    }

  test("no function that reads a scene judgement can be given the detail protocol"):
    // Each refusal has a positive control: the same call compiles with a scene protocol.
    assert(typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.StudyReplay
      import StudyReplay.ReplyProtocol
      def read(item: io.circe.Json) = StudyReplay.stated(ReplyProtocol.DetailInventory, item, "x")
    """).nonEmpty)
    assert(typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.StudyReplay
      import StudyReplay.ReplyProtocol
      def read(item: io.circe.Json) = StudyReplay.stated(ReplyProtocol.StrictChunked, item, "x")
    """).isEmpty)
    // A protocol that has not been narrowed is refused too, whatever its value.
    assert(typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.StudyReplay
      import StudyReplay.{RecallUnit, ReplyProtocol, UnitReply}
      def row(p: ReplyProtocol, u: RecallUnit, r: UnitReply) =
        StudyReplay.unitRow(p, u, r, Vector.empty)
    """).nonEmpty)
    assert(typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.StudyReplay
      import StudyReplay.{RecallUnit, ReplyProtocol, UnitReply}
      def row(p: ReplyProtocol.Scene, u: RecallUnit, r: UnitReply) =
        StudyReplay.unitRow(p, u, r, Vector.empty)
    """).isEmpty)
    assert(typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.{StudyBundle, StudyRecord, StudyReplay}
      import storymodel4s.align.bridge.TimedSourceView
      import StudyReplay.{RecallUnit, ReplyProtocol, UnitReply}
      def row(view: TimedSourceView, p: ReplyProtocol, u: RecallUnit, r: UnitReply) =
        (StudyBundle.row(view, p, u, "id", r, Vector.empty), StudyRecord.judge(view, p, r, "x", None))
    """).nonEmpty)
    assert(typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.{StudyBundle, StudyRecord, StudyReplay}
      import storymodel4s.align.bridge.TimedSourceView
      import StudyReplay.{RecallUnit, ReplyProtocol, UnitReply}
      def row(view: TimedSourceView, p: ReplyProtocol.Scene, u: RecallUnit, r: UnitReply) =
        (StudyBundle.row(view, p, u, "id", r, Vector.empty), StudyRecord.judge(view, p, r, "x", None))
    """).isEmpty)
    // The scene set is closed: no value outside this file's enum can claim to hold judgements.
    assert(typeCheckErrors("""
      import storymodel4s.pipeline.agentmapping.StudyReplay.ReplyProtocol
      object Forged extends ReplyProtocol.SceneJudgements
    """).nonEmpty)
    assert(typeCheckErrors("""
      sealed trait SceneJudgements
      object Local extends SceneJudgements
    """).isEmpty)
