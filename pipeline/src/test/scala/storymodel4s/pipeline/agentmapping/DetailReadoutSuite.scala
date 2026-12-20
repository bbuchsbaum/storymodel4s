package storymodel4s.pipeline.agentmapping

import io.circe.Json
import io.circe.jawn.parse
import munit.FunSuite
import storymodel4s.align.{ContextTag, DetailReference}
import storymodel4s.align.bridge.*
import storymodel4s.core.*

/** Decode the admitted synthetic DL1 resource, then vary the assessment without changing recall. */
class DetailReadoutSuite extends FunSuite:
  import DetailReference.*
  private def ok[A](e: Either[?, A]): A = e.fold(e => fail(e.toString), identity)
  private def field(j: Json, k: String) = ok(j.hcursor.get[Json](k))
  private def array(j: Json, k: String) = ok(j.hcursor.get[Vector[Json]](k))
  private def text(j: Json, k: String) = ok(j.hcursor.get[String](k))
  private lazy val study =
    val stream = getClass.getResourceAsStream("/agentmapping/detail-bundle/synthetic.bundle.json")
    try ok(parse(new String(stream.readAllBytes(), java.nio.charset.StandardCharsets.UTF_8)))
    finally stream.close()
  private lazy val block =
    val detail = field(study, "detail")
    val p = field(detail, "provenance")
    val prov = DetailBundle.Provenance(
      text(detail, "protocol"),
      text(p, "promptRecipe"),
      text(p, "model"),
      text(p, "systemSha256"),
      text(p, "indexSha256")
    )
    val units = array(detail, "units").zip(array(study, "units")).map { (a, b) =>
      StudyReplay.RecallUnit(ok(a.hcursor.get[Int]("u")), field(b, "row"), text(a, "text"))
    }
    val r = ok(
      PreparedRecall.supplied("p_trial", units.map(_.text), StudyExport.unitsChecksum(units))
    )
    ok(DetailBundle.decode(detail, prov, "p", "trial", units, r.inventory))

  private val digest = Checksum.ofText("test")
  private val video = ok(
    SourceBundle.filmEdition(EditionId.unsafe("t"), digest, 0L, 100L, RationalTimebase.Millisecond)
  )
  private val segment = TimedSegment(
    1,
    "x",
    Some(MediaLocus.Extent("a", ok(PlaybackInterval.on(video.primaryAxis, 0L, 100L)))),
    target = true
  )
  private val film = ok(TimedSourceView.of(Vector(segment), Map("a" -> video), digest))
  private val src = ok(
    Source.of(
      film,
      digest,
      None,
      Vector(1 -> Some(Evidence(ContextTag.NarratedWorld, Set.empty, Set.empty)))
    )
  )
  private def bundle(skip: Boolean) =
    val refs = block.units.flatMap(_.atoms).map { a =>
      if skip then ok(DetailBindingReply.skipped(src, block.admitted, a, "other-film"))
      else
        ok(
          DetailReference.of(
            src,
            block.admitted,
            a.id,
            Vector(
              Proposal(
                Destination.Single(1),
                ContextTag.NarratedWorld,
                Actor.Unresolved,
                Assessment.Completed(Grade.Supported),
                "test"
              )
            )
          )
        )
    }
    val account = Json.obj(
      "study" -> study,
      "packetSha256" -> Json.fromString(digest.hex),
      "bindings" -> Json.fromValues(refs.map(r => DetailBindingReply.encode(r, None)))
    )
    DetailReadout.bundle(account, block, src, refs)

  test("the saved account bytes, partial atoms, missing states and actual zero stay distinct"):
    val b = bundle(false)
    val views = field(b, "views")
    assertEquals(
      text(views, "accountSha256"),
      Checksum.ofText(field(b, "account").noSpaces + "\n").hex
    )
    val units = array(field(views, "recall"), "units")
    assertEquals(units.size, 8)
    assertEquals(units.flatMap(u => array(u, "atoms")).size, 10)
    assertEquals(array(units(1), "refusals").size, 1)
    assertEquals(field(units(1), "admitted"), Json.fromInt(3))
    assertEquals(field(units(3), "admitted"), Json.Null)
    assertEquals(field(units(4), "admitted"), Json.fromInt(0))
    assertEquals(field(units(7), "coveredCodeUnits"), Json.Null)
    assertEquals(array(views, "correspondence").size, 10)

  test("changing evidence cannot change either inventory analysis"):
    val yes = field(bundle(false), "views")
    val skip = field(bundle(true), "views")
    assertEquals(field(yes, "recall"), field(skip, "recall"))
    val policy = field(field(yes, "recall"), "policies")
    val counts = field(field(policy, "target-episode-novel-content/v1"), "counts")
    assertEquals(field(counts, "external"), Json.fromInt(2))
    assertEquals(field(counts, "excluded"), Json.fromInt(2))
    def decision(v: Json) = text(array(field(v, "coverage"), "rows").head, "state")
    assertEquals(decision(yes), "present")
    assertEquals(decision(skip), "not-assessable")
    assertEquals(
      array(skip, "correspondence").map(m => text(m, "referenceStatus")).distinct,
      Vector("not-attempted")
    )

  test("a bundle needs both a saved account directory and a new destination"):
    assertEquals(
      DetailBindingStudy.command("bundle" +: Vector.fill(10)("x")),
      Left(DetailBindingStudy.Usage)
    )
    assertEquals(
      DetailBindingStudy.command("replay" +: Vector.fill(11)("x")),
      Left(DetailBindingStudy.Usage)
    )
