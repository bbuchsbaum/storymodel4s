package storymodel4s.pipeline.agentmapping

import io.circe.Json
import io.circe.jawn.parse
import java.nio.file.{Files, Path, Paths}
import munit.FunSuite
import scala.jdk.CollectionConverters.*
import storymodel4s.provider.agent.{HarnessCacheImport, Recordings, TextExchange}

/** Holds the cache that `tools/agentmapping/run_export.py` writes to the two commands that read it:
  * the import behind `agentHarnessImport` and the replay behind `agentStudyBundle`.
  *
  * The resources under `agentmapping/run-export` are an export as `agentStudyPrepare` wrote it and
  * the cache the Python driver wrote for it from a stubbed client; no model was called. The
  * driver's own test (`RetriedChunkFixture` in `tools/agentmapping/test_run_export.py`) fails
  * unless the driver writes those cache files again byte for byte, so this suite reads the driver's
  * bytes and not a hand-made likeness. The second chunk was asked twice: its first reply holds a
  * `NaN`, which Python's JSON reader takes and this side's does not.
  *
  * Source: the project-authored geometric diagnostic of `TranscriptStudySuite`, 2026, whose header
  * records its admission; the raw transcript, source rows and parts are that suite's, unchanged.
  * Synthetic; no participant material or story excerpt. Modifications: a chunk size of 2 in the
  * manifest, so that the three units fall in two chunks. The replies are invented stub output.
  */
class RunExportCacheSuite extends FunSuite:
  private def right[E, A](v: Either[E, A]): A = v.fold(e => fail(e.toString), identity)
  private val fixture: Path = Paths.get(getClass.getResource("/agentmapping/run-export").toURI)
  private val exportDir: Path = fixture.resolve("export")
  private val provider: String = TextExchange.SubscriptionCliProvider
  private val unparsed: String =
    "Voilà — unit 3:\n" +
      """{"units": [{"u": 3, "narrative": 10, "narrative_film": null, "referent": 10, """ +
      """"referent_film": null, "confidence": NaN}]}"""
  private val answer: String =
    """{"units": [{"u": 3, "narrative": 30, "narrative_film": null, "referent": 30, """ +
      """"referent_film": null}]}"""

  /** Import the cache as `agentHarnessImport` does, into a directory removed afterwards. */
  private def imported(f: (Path, Recordings, HarnessCacheImport.Imported) => Unit): Unit =
    val dir = Files.createTempDirectory("run-export-cache-")
    try
      val recordingDir = dir.resolve("recordings")
      val recordings = right(Recordings.at(recordingDir))
      f(
        recordingDir,
        recordings,
        right(HarnessCacheImport.run(fixture.resolve("cache"), recordings))
      )
    finally
      val files = Files.walk(dir)
      try files.iterator.asScala.toVector.reverse.foreach(p => Files.delete(p))
      finally files.close()

  test("the driver's records import under the export's own prompts, one for each try it made"):
    imported { (_, recordings, done) =>
      assertEquals(done.records, 3)
      assertEquals(done.models, Map("synthetic-model" -> 3))
      val index = right(StudyExport.index(exportDir))
      val session = right(StudyExport.session(exportDir, index.sessions.head, transcript = true))
      assertEquals(session.chunks.map(c => (c.lo, c.hi)), Vector((1, 2), (3, 3)))
      val retried = session.chunks(1).prompt
      // The prompt holds an emoji and a combining accent, so the driver hashed such text as this
      // side does: a record is found by the hash of the prompt rendered here.
      assert(retried.exists(Character.isSurrogate), "no character outside the basic plane")
      def tried(n: Int) =
        val asked =
          if n == 0 then retried else retried + index.retrySuffix.replace("{attempt}", s"$n")
        TextExchange.replay(recordings, provider, index.model, index.system, asked).map(_.text)
      assertEquals(tried(0), Right(unparsed))
      assertEquals(AgentReplay.parseReply(unparsed), None)
      assertEquals(tried(1), Right(answer))
      // The second try was accepted, so the driver made no third.
      assert(tried(2).isLeft)
    }

  test("the imported cache bundles with no model call, the retried chunk from its second reply"):
    imported { (recordingDir, _, _) =>
      // What `agentStudyBundle` does.
      val out = recordingDir.resolveSibling("bundles")
      assertEquals(
        StudyExecution.legacy(
          exportDir.resolve("source.csv"),
          exportDir.resolve("parts.json"),
          exportDir,
          recordingDir,
          provider,
          out
        ),
        Right(1)
      )
      val bundle = right(parse(Files.readString(out.resolve("synthetic_trial.bundle.json"))))
      val rows = right(bundle.hcursor.get[Vector[Json]]("units"))
      assertEquals(rows.map(_.hcursor.get[Int]("u")), Vector(1, 2, 3).map(Right(_)))
      assertEquals(
        rows.map(_.hcursor.get[String]("processing")),
        Vector.fill(3)(Right("answered"))
      )
      // Unit 3 is at scene 30, the retry's answer. The reply that did not parse named scene 10.
      StudyBundle.Fields.foreach { field =>
        assertEquals(
          rows.map(_.hcursor.downField(field).downField("judgement").get[Int]("scene")),
          Vector(10, 30, 30).map(Right(_))
        )
      }
      val provenance = bundle.hcursor.downField("provenance")
      assertEquals(provenance.get[Int]("modelCalls"), Right(0))
      assertEquals(provenance.get[String]("provider"), Right(provider))
      assertEquals(provenance.get[String]("model"), Right("synthetic-model"))
    }
