package storymodel4s.pipeline.agentmapping

import io.circe.Json
import java.nio.file.Files
import munit.FunSuite
import scala.jdk.CollectionConverters.*
import storymodel4s.pipeline.SourceCastCli
import storymodel4s.align.*
import storymodel4s.align.bridge.*
import storymodel4s.core.*
import storymodel4s.recall.*

/** Refusal controls for the recorded detail protocol, using only synthetic spans and row keys. */
class DetailBindingSuite extends FunSuite:
  import DetailReference.*
  import DetailReference.Assessment.*
  import DetailReference.Destination.*
  private val sum = Checksum.ofText("source")
  private val movie = SourceBundle
    .filmEdition(EditionId.unsafe("edition"), sum, 0L, 100L, RationalTimebase.Millisecond)
    .toOption
    .get
  private val rows = (1 to 3).toVector.map(n =>
    TimedSegment(
      n,
      "x" * n,
      Some(
        MediaLocus.Extent(
          "p",
          PlaybackInterval.on(movie.primaryAxis, n * 10L, n * 10L + 10L).toOption.get
        )
      )
    )
  )
  private val view = TimedSourceView.of(rows, Map("p" -> movie), sum).toOption.get
  private val cast = Vector(CastId.derive(StoryId.unsafe("film"), "a"))
  private val source = Source
    .of(
      view,
      sum,
      None,
      rows.map { r =>
        r.ordinal -> Some(Evidence(ContextTag.NarratedWorld, cast.toSet, Set.empty))
      }
    )
    .toOption
    .get
  private val text = "x" * 8
  private val story = StorySource.fromText(text).toOption.get
  private val span = TextSpan.unsafe(0, 8)
  private val unit = RecallUnit(
    RecallUnitId.unsafe("u"),
    0,
    SpanSet.one(span),
    text,
    DiscourseFunction.NotAssessed,
    ExpressedUncertainty.Unmarked,
    PropositionSketch.empty,
    None
  )
  private val graph = RecallGraph
    .validated(story, SurfaceAnalyzer.analyze(story), Vector(unit), RecallRelations.empty)
    .toOption
    .get
  private val recall =
    RecallInventory.of(graph, Vector(span), WordIdPolicy.inputArtifact(sum)).toOption.get
  private val atoms = Vector(DetailContentKind.Event, DetailContentKind.Attribute).map { k =>
    RecallDetailAtom
      .content(
        recall,
        unit.id,
        k,
        SpanSet.one(span),
        MemoryAddress.Unresolved,
        DetailDiscourse.Content
      )
      .toOption
      .get
  }
  private val inv = DetailInventory.of(recall, Set(unit.id), atoms).toOption.get
  private val questions =
    atoms.zipWithIndex.map((a, i) => DetailBindingReply.Question(i + 1, a, Vector(i + 1, i + 2)))
  private val first =
    """{"kind":"single","rows":[1],"context":"NarratedWorld","actor":"none","status":"completed","grade":"supported","severity":null,"reason":"ok"}"""
  private val second = first.replace("[1]", "[2]")
  private def reply(a: String, b: String = second): String =
    s"""{"bindings":[{"i":1,"members":[$a]},{"i":2,"members":[$b]}]}"""
  private def read(raw: String) =
    DetailBindingReply.read(raw, questions, source, cast, inv).fold(e => fail(e), identity)
  private def failFirst(raw: String, reason: String): Unit =
    val refs = read(raw)
    assertEquals(refs.map(_.atom), atoms)
    assertEquals(refs.head.members.map(_.destination), Vector(Failed(reason)))
    assertEquals(refs.head.members.map(_.assessment), Vector(Refused))
    assertEquals(refs.last.singleRow, source.rowId(2))

  private def packet(
      action: String = "x ",
      first: String = "0.010",
      end: String = "0.020",
      second: String = "0.020",
      validHash: Boolean = true
  ) =
    val dir = Files.createTempDirectory("detail-packet-")
    try
      val header = Vector(
        SourceCastCli.RowColumn,
        SourceCastCli.StartColumn,
        SourceCastCli.EndColumn,
        SourceCastCli.ActionColumn,
        SourceCastCli.ParticipantColumn,
        SourceCastCli.SpeakingColumn
      ).mkString("\t")
      val table = Vector(
        header,
        s"1\t$first\t$end\t$action\tA\t",
        s"2\t$second\t0.030\txx\t\t",
        "3\t?\t?\txxx\t\t"
      ).mkString("\n")
      val labels =
        """{"schemaVersion":"source-cast-labels/v1","film":"film","characters":["A"],"designations":{},"roleLabels":[],"emptyMarkers":[],"aliases":{}}"""
      def input(role: String, data: String) =
        Files.writeString(dir.resolve(role), data): Unit
        Json.obj(
          "role" -> Json.fromString(role),
          "path" -> Json.fromString(role),
          "sha256" -> Json.fromString(Checksum.ofText(if validHash then data else "wrong").hex)
        )
      val manifest = Json.obj(
        "schemaVersion" -> Json.fromString(SourceCastCli.InputSchema),
        "parts" -> Json.arr(Json.obj("part" -> Json.fromInt(1), "firstRow" -> Json.fromInt(1))),
        "inputs" -> Json.arr(input("annotation", table), input("labels", labels))
      )
      val path = Files.writeString(dir.resolve("inputs.json"), manifest.noSpaces)
      DetailSourcePacket.read(view, path, None)
    finally
      val paths = Files.walk(dir)
      try paths.iterator.asScala.toVector.reverse.foreach(Files.delete)
      finally paths.close()

  test("bind the exact DL2 action, allowing only its study edge trimming"):
    val fixed = packet().fold(e => fail(e), identity)
    assertEquals(fixed.available, Vector(1, 2))
    assertEquals(fixed.source.eligible, Set(1, 2, 3))
    assertEquals(fixed.source.evidence(3), None)
    assertEquals(fixed.source.evidence(1).get.participants, cast.toSet)
    assertEquals(
      packet(action = "z").left.toOption,
      Some("DL2 row count or action differs from source")
    )
    assert(packet(validHash = false).isLeft)

  test("one sub-tick difference cannot become a valid clock link"):
    assertEquals(
      packet(first = "0.010000000000000000000000000000000000001").left.toOption,
      Some("DL2 row time differs from source")
    )
    assertEquals(packet(end = "0.021").left.toOption, Some("DL2 row time differs from source"))

  test("a row shown for another question in the same chunk is refused"):
    assertEquals(read(reply(first)).map(_.singleRow), Vector(source.rowId(1), source.rowId(2)))
    failFirst(reply(first.replace("[1]", "[3]")), "row outside detail search")

  test("a wrong role, cast number or context cannot be admitted"):
    val who = """{"role":"participant","row":1,"id":1}"""
    def proposed(s: String) = reply(first.replace("\"none\"", s))
    val member = read(proposed(who)).head.members.head
    assertEquals(member.actor, Actor.Participant(1, cast.head))
    failFirst(proposed(who.replace("participant", "speaker")), "uncited speaker")
    failFirst(proposed(who.replace("\"id\":1", "\"id\":0")), "unknown cast member")
    failFirst(reply(first.replace("NarratedWorld", "Belief")), "cross-context citation")

  test("a refusal stays local unless the chunk framing itself is ambiguous"):
    val valid = reply(first)
    failFirst(
      valid.replace("\"i\":1,", "\"i\":1,\"verified\":true,"),
      "invalid keys or producer authority"
    )
    failFirst(
      reply(first.replace("\"kind\":", "\"admit\":true,\"kind\":")),
      "invalid keys or producer authority"
    )
    for bad <- Vector(
        "prefix " + valid,
        valid + " prose",
        valid.replace("\"i\":1", "\"i\":1,\"i\":1"),
        valid.replace("\"i\":1", "\"i\":1.0"),
        valid.replace("\"i\":1", "\"i\":2"),
        valid.replace("\"bindings\":", "\"accepted\":true,\"bindings\":")
      )
    do
      val refs = read(bad)
      assertEquals(refs.map(_.atom), atoms)
      assert(refs.forall(_.members.head.destination.isInstanceOf[Failed]), bad)

  test("one grade per assessed hypothesis with severity exactly when required"):
    val gist = second.replace("supported", "gist-detail-error")
    failFirst(reply(gist), "missing or invalid severity")
    failFirst(reply(first.replace("null", "\"major\"")), "stray severity")
    failFirst(
      reply(first.replace("completed", "pending")),
      "unknown status or grade without assessment"
    )
    failFirst(reply(first.replace("supported", "invented")), "no independent evidence of absence")
    val mixed = read(reply(first + "," + gist.replace("null", "\"major\""))).head
    assert(mixed.alternative)
    assertEquals(
      mixed.members.map(_.assessment),
      Vector(Completed(Grade.Supported), Completed(Grade.GistDetailError(Severity.Major)))
    )
    val again = DetailBindingReply.encode(mixed, Some(questions.head))
    assertEquals(again.hcursor.get[String]("referenceStatus").toOption, Some("attempted"))
    assertEquals(again.hcursor.get[Vector[Json]]("members").toOption.get.size, 2)

  test("a scoped skip, an unsuccessful search and an unresolved judgement remain distinct"):
    val skipped =
      DetailBindingReply.skipped(source, inv, atoms.head, "outside-selected-film").toOption.get
    val pending = first
      .replace("\"supported\"", "null")
      .replace("completed", "unavailable")
      .replace("[1]", "[]")
    val limited = read(reply(pending.replace("single", "search-limited"))).head
    val unresolved = read(reply(pending.replace("single", "unresolved"))).head
    assertEquals(
      Vector(skipped, limited, unresolved).map(r =>
        DetailBindingReply.encode(r, None).hcursor.get[String]("referenceStatus").toOption.get
      ),
      Vector("not-attempted", "search-limited", "attempted")
    )
    assertEquals(unresolved.members.head.destination, Unresolved)

  test("the original and closed prompts have distinct, frozen system identities"):
    import DetailBindingReply.Recipe
    assertEquals(
      Checksum.ofText(Recipe.Original.system).hex,
      "fe3d47094eba7d37858b17350486cf8d65ff4630cb6a3e21cd3643628420971b"
    )
    assertEquals(
      Checksum.ofText(Recipe.Closed.system).hex,
      "de12d87d05ab00d29105cc3ad692a973c47a63a926f0ad7511a5dd9d47431e3d"
    )

  test("only the closed recipe labels the export and the account"):
    import DetailBindingReply.Recipe
    val payload = Json.obj("source" -> Json.fromInt(1))
    assertEquals(Recipe.Original.stamp(payload), payload)
    val named = Recipe.Closed.stamp(payload).hcursor
    assertEquals(named.get[String]("promptRecipe").toOption, Some("detail-binding-prompt/v2"))
    assertEquals(named.get[Int]("source").toOption, Some(1))

  test("closed prompt lists the context vocabulary exactly and the destination forms"):
    val lines = DetailBindingReply.Recipe.Closed.system.linesIterator.toVector
    val vocabulary = lines.filter(_.startsWith("context: "))
    assertEquals(vocabulary, Vector("context: " + ContextTag.values.mkString(", ") + "."))
    val forms = lines.dropWhile(_ != "kind and rows:").drop(1).take(5)
    assertEquals(
      forms.flatMap(_.takeWhile(_ != ':').split(", ").toVector),
      Vector(
        "single",
        "joint",
        "broad",
        "external-commentary",
        "external-association",
        "external-inference",
        "unresolved",
        "search-limited"
      )
    )

  test("unknown context stays local and the valid adjacent item survives"):
    failFirst(reply(first.replace("NarratedWorld", "Dialogue")), "unknown context")

  test("unknown kinds and wrong row arity stay local while joint and broad retain their rows"):
    val arity = "unknown meaning or wrong evidence arity"
    failFirst(reply(first.replace("single", "supported")), arity)
    failFirst(reply(first.replace("[1]", "[1,2]")), arity)
    failFirst(reply(first.replace("single", "external-association")), arity)
    failFirst(reply(first.replace("single", "joint")), "joint needs distinct ordered rows")
    val pair = first.replace("[1]", "[1,2]")
    assertEquals(
      read(reply(pair.replace("single", "joint"))).head.members.head.destination,
      Joint(Vector(1, 2))
    )
    assertEquals(
      read(reply(pair.replace("single", "broad"))).head.members.head.destination,
      Broad(Vector(1, 2))
    )

  test("a speech act and the claim it reports can have different assessments"):
    val report = DetailBindingReply.Recipe.Closed.system.linesIterator.toVector.last
    val refs = read(reply(first, report))
    assertEquals(refs.head.singleRow, source.rowId(1))
    assertEquals(refs.head.members.head.assessment, Completed(Grade.Supported))
    val embedded = refs.last.members.head
    assertEquals(embedded.context, ContextTag.Speech)
    assertEquals(embedded.destination, Unresolved)
    assertEquals(embedded.assessment, Unavailable)
    failFirst(reply(first.replace("NarratedWorld", "Speech")), "cross-context citation")
