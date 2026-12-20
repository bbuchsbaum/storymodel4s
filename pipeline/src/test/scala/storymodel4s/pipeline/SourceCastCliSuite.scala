package storymodel4s.pipeline

import io.circe.Json
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.{Files, Path}
import munit.FunSuite
import storymodel4s.core.{CastId, Checksum, StoryId}

/** Courts for the DL2 `sourceCast build` command on a synthetic table with invented names. No story
  * text enters these fixtures (rule 14d); the action cells are placeholders.
  */
class SourceCastCliSuite extends FunSuite:
  private val header = Vector(
    "Segment Number",
    "Start Time (s) ",
    "End Time (s) ",
    "Scene Details - A Level ",
    "Name - All",
    "Name - Speaking"
  ).mkString("\t")

  private def table(rows: Vector[String]*): String =
    (header +: rows.map(_.mkString("\t"))).mkString("\r\n") + "\r\n"

  // Rows 1-3 are part 1; the clock resets at row 4, which is part 2.
  private val synthetic = table(
    Vector("1", "0", "4", "act-1", "Zelda Quill, Night Porter ", "Zelda Quill"),
    Vector("2", "4", "9", "act-2", "Nobody", ""),
    Vector("3", "9", "12", "act-3", "Orrin Vale, The Stranger", "Zelda Quil"),
    Vector("4", "0", "5", "act-4", "Orrin Vale", "Orrin Vale")
  )

  private val labelsText = """{
    "schemaVersion": "source-cast-labels/v1",
    "film": "film-test",
    "characters": ["Orrin Vale", "Zelda Quill", "Unseen Person"],
    "designations": {"The Stranger": "one unnamed individual"},
    "roleLabels": ["Night Porter"],
    "emptyMarkers": ["Nobody"],
    "aliases": {"Zelda Quil": {"target": "Zelda Quill", "reason": "invented slip"}}
  }"""

  private def input(role: String, text: String) =
    val bytes = text.getBytes(UTF_8)
    SourceCastCli.Input(role, Checksum.ofBytes(bytes), bytes)

  // The synthetic table declares part 2 at row 4, where its clock resets.
  private val Parts = Vector(1, 4)

  private def build(
      annotation: String,
      labels: String = labelsText,
      starts: Vector[Int] = Vector(1)
  ): Either[String, Json] =
    SourceCastCli.record(input("annotation", annotation), input("labels", labels), starts)

  private def ok(annotation: String, labels: String = labelsText, starts: Vector[Int] = Vector(1)) =
    build(annotation, labels, starts).fold(e => fail(e), identity)

  private def summary(j: Json, field: String): Json =
    j.hcursor.downField("summary").downField(field).focus.getOrElse(Json.Null)

  private def id(name: String): String =
    CastId.derive(StoryId.unsafe("film-test"), name.toLowerCase).value

  test("the synthetic table records every row with derived ids, parts and an empty flag") {
    val j = ok(synthetic, starts = Parts)
    assertEquals(summary(j, "recordedRows"), Json.fromInt(4))
    assertEquals(summary(j, "refusedRows"), Json.fromInt(0))
    assertEquals(summary(j, "emptyRows"), Json.fromInt(1))
    assertEquals(summary(j, "rowsWithCastParticipant"), Json.fromInt(3))
    assertEquals(summary(j, "rowsWithSpeaker"), Json.fromInt(3))
    assertEquals(
      summary(j, "castByKind"),
      Json.obj("character" -> Json.fromInt(2), "designation" -> Json.fromInt(1))
    )
    assertEquals(summary(j, "labelsWithoutRows"), Json.arr(Json.fromString("Unseen Person")))
    val rows = j.hcursor.downField("rows").as[Vector[Json]].toOption.get
    assertEquals(rows.map(_.hcursor.get[Int]("part").toOption.get), Vector(1, 1, 1, 2))
    assertEquals(rows(1).hcursor.get[Boolean]("empty"), Right(true))
    assertEquals(rows(1).hcursor.get[Vector[Json]]("participants"), Right(Vector.empty))
    assertEquals(
      rows(0).hcursor.get[Vector[Json]]("participants"),
      Right(
        Vector(
          Json.obj("cast" -> Json.fromString(id("Zelda Quill"))),
          Json.obj("role" -> Json.fromString("Night Porter"))
        )
      )
    )
    // The action cell is cited, never copied.
    assert(!j.noSpaces.contains("act-1"))
  }

  test("an alias in the speaking column resolves and records the written form") {
    val j = ok(synthetic, starts = Parts)
    val row3 = j.hcursor.downField("rows").downN(2)
    assertEquals(
      row3.get[Vector[Json]]("speakers"),
      Right(
        Vector(
          Json.obj(
            "cast" -> Json.fromString(id("Zelda Quill")),
            "alias" -> Json.fromString("Zelda Quil")
          )
        )
      )
    )
    assertEquals(row3.get[Int]("speakersOutsideParticipants"), Right(1))
    assertEquals(summary(j, "aliasUses"), Json.obj("Zelda Quil" -> Json.fromInt(1)))
    assertEquals(summary(j, "rowsWithSpeakerOutsideParticipants"), Json.fromInt(1))
  }

  test("an alias outside the speaking column and an unclassified entry refuse only their row") {
    val j = ok(
      table(
        Vector("1", "0", "4", "act-1", "Zelda Quil", ""),
        Vector("2", "4", "9", "act-2", "Orrin Vale", "Mystery Guest"),
        Vector("3", "9", "12", "act-3", "Orrin Vale", "")
      )
    )
    assertEquals(summary(j, "recordedRows"), Json.fromInt(1))
    assertEquals(
      summary(j, "refusalsByReason"),
      Json.obj(
        "alias-outside-speaking-column" -> Json.fromInt(1),
        "unclassified-entry" -> Json.fromInt(1)
      )
    )
    val refusal = j.hcursor.downField("refusals").downN(1)
    assertEquals(refusal.get[Int]("row"), Right(2))
    assertEquals(refusal.get[String]("column"), Right("Name - Speaking"))
  }

  test("an empty marker beside a participant or in the speaking column refuses the row") {
    val j = ok(
      table(
        Vector("1", "0", "4", "act-1", "Nobody, Orrin Vale", ""),
        Vector("2", "4", "9", "act-2", "Orrin Vale", "Nobody"),
        Vector("3", "9", "12", "act-3", "Orrin Vale", "")
      )
    )
    assertEquals(
      summary(j, "refusalsByReason"),
      Json.obj(
        "empty-marker-outside-participants" -> Json.fromInt(1),
        "empty-marker-with-participants" -> Json.fromInt(1)
      )
    )
  }

  test("reversed and unparseable times and a blank action cell refuse their row") {
    val j = ok(
      table(
        Vector("1", "5", "4", "act-1", "Orrin Vale", ""),
        Vector("2", "x", "9", "act-2", "Orrin Vale", ""),
        Vector("3", "9", "12", " ", "Orrin Vale", ""),
        Vector("4", "12", "13", "act-4", "Orrin Vale", "")
      )
    )
    assertEquals(
      summary(j, "refusalsByReason"),
      Json.obj(
        "blank-action-cell" -> Json.fromInt(1),
        "invalid-time" -> Json.fromInt(1),
        "reversed-time" -> Json.fromInt(1)
      )
    )
    assertEquals(summary(j, "recordedRows"), Json.fromInt(1))
  }

  test("the table refuses a missing column and broken row numbering") {
    assert(build("Segment Number\tName - All\n1\tOrrin Vale\n").isLeft)
    assert(build(table(Vector("2", "0", "4", "act-1", "Orrin Vale", ""))).isLeft)
  }

  test("the labels refuse an entry in two classes, a folding collision and a dangling alias") {
    val twice =
      labelsText.replace("\"roleLabels\": [\"Night Porter\"]", "\"roleLabels\": [\"Orrin Vale\"]")
    assert(build(synthetic, twice, Parts).left.exists(_.contains("two classes")))
    val folded = labelsText.replace("\"Unseen Person\"", "\"orrin  vale\"")
    assert(build(synthetic, folded, Parts).isLeft)
    val dangling = labelsText.replace("\"target\": \"Zelda Quill\"", "\"target\": \"Night Porter\"")
    assert(build(synthetic, dangling, Parts).left.exists(_.contains("not cast")))
    assert(build(synthetic, labelsText.replace("labels/v1", "labels/v0"), Parts).isLeft)
  }

  test("the record is byte-identical across builds") {
    assertEquals(ok(synthetic, starts = Parts).spaces2, ok(synthetic, starts = Parts).spaces2)
  }

  private def withDir[A](f: Path => A): A =
    val dir = Files.createTempDirectory("source-cast-suite-")
    try f(dir)
    finally
      val paths = Files.walk(dir)
      try
        import scala.jdk.CollectionConverters.*
        paths.iterator().asScala.toVector.reverse.foreach(p => { val _ = Files.deleteIfExists(p) })
      finally paths.close()

  private def partsJson(starts: Int*): Json =
    Json.fromValues(starts.zipWithIndex.map { (first, i) =>
      Json.obj("part" -> Json.fromInt(i + 1), "firstRow" -> Json.fromInt(first))
    })

  private def manifest(entries: (String, String, String)*): String =
    manifestWith(partsJson(1, 4), entries*)

  private def manifestWith(parts: Json, entries: (String, String, String)*): String =
    Json
      .obj(
        "schemaVersion" -> Json.fromString("source-cast-inputs/v1"),
        "parts" -> parts,
        "inputs" -> Json.fromValues(entries.map { (role, path, sha) =>
          Json.obj(
            "role" -> Json.fromString(role),
            "path" -> Json.fromString(path),
            "sha256" -> Json.fromString(sha)
          )
        })
      )
      .spaces2

  test("the command checks the manifest's roles and hashes before it reads a row") {
    withDir { dir =>
      val _ = Files.writeString(dir.resolve("a.tsv"), synthetic)
      val _ = Files.writeString(dir.resolve("l.json"), labelsText)
      val a = Checksum.ofText(synthetic).hex
      val l = Checksum.ofText(labelsText).hex
      def run(text: String, out: String): Either[String, Json] =
        val m = dir.resolve(s"$out.inputs.json")
        val _ = Files.writeString(m, text)
        SourceCastCli.run(Vector("build", m.toString, dir.resolve(s"$out.json").toString))
      assert(run(manifest(("annotation", "a.tsv", a)), "missing").left.exists(_.contains("labels")))
      assert(
        run(manifest(("annotation", "a.tsv", a), ("labels", "l.json", a)), "bad").left
          .exists(_.contains("hashes to"))
      )
      assert(
        run(
          manifest(("annotation", "a.tsv", a), ("labels", "l.json", l), ("recall", "a.tsv", a)),
          "extra"
        ).left.exists(_.contains("not admitted"))
      )
      assert(
        run(
          manifest(("annotation", "a.tsv", a), ("labels", "l.json", l), ("labels", "l.json", l)),
          "twice"
        ).left.exists(_.contains("exactly once"))
      )
      val both = Vector(("annotation", "a.tsv", a), ("labels", "l.json", l))
      assert(run(manifestWith(Json.arr(), both*), "noparts").left.exists(_.contains("numbered")))
      assert(run(manifestWith(partsJson(2, 4), both*), "late").left.exists(_.contains("row 1")))
      assert(run(manifestWith(partsJson(1, 4, 3), both*), "down").left.exists(_.contains("higher")))
      assert(run(manifestWith(partsJson(1, 9), both*), "after").left.exists(_.contains("last row")))
      val good = manifest(both*)
      val first = run(good, "good")
      assert(first.isRight, first)
      assert(Files.isRegularFile(dir.resolve("good.json")))
      assertEquals(run(good, "good"), Left("output already exists"))
      val second = run(good, "again")
      assertEquals(
        Files.readAllBytes(dir.resolve("again.json")).toVector,
        Files.readAllBytes(dir.resolve("good.json")).toVector
      )
      assertEquals(
        first.map(_.hcursor.get[String]("recordSha256")),
        second.map(_.hcursor.get[String]("recordSha256"))
      )
    }
  }

  test("an undeclared reset refuses the entire run before publishing later rows") {
    val extended = synthetic + "5\t5\t10\tact-5\tOrrin Vale\t\r\n"
    withDir { dir =>
      val _ = Files.writeString(dir.resolve("a.tsv"), extended)
      val _ = Files.writeString(dir.resolve("l.json"), labelsText)
      val m = dir.resolve("inputs.json")
      val dest = dir.resolve("record.json")
      def run(starts: Int*) =
        val text = manifestWith(
          partsJson(starts*),
          ("annotation", "a.tsv", Checksum.ofText(extended).hex),
          ("labels", "l.json", Checksum.ofText(labelsText).hex)
        )
        val _ = Files.writeString(m, text)
        SourceCastCli.run(Vector("build", m.toString, dest.toString))
      assertEquals(run(1).left.toOption, Some("undeclared clock reset at row 4"))
      assert(!Files.exists(dest))
      assert(run(1, 4).isRight)
      val saved = io.circe.parser.parse(Files.readString(dest)).toOption.get
      assertEquals(saved.hcursor.downField("rows").downN(4).get[Int]("part"), Right(2))
    }
  }

  test("record enforces the first row and strict order even without a manifest") {
    for starts <- Vector(Vector.empty[Int], Vector(2, 4), Vector(1, 4, 4), Vector(1, 4, 3)) do
      assertEquals(
        build(synthetic, starts = starts).left.toOption,
        Some("part 1 must start at row 1 and each later part at a higher row"),
        starts
      )
    assert(build(synthetic, starts = Parts).isRight)
  }

  test("parts are declared: a declared boundary without a clock reset refuses the run") {
    assert(build(synthetic, starts = Vector(1, 3)).left.exists(_.contains("does not reset")))
    // Control: the boundary where the clock does reset is admitted.
    assert(build(synthetic, starts = Parts).isRight)
  }

  test("a row with more or fewer fields than the header is refused, not padded or cut") {
    val j = ok(
      table(
        Vector("1", "0", "4", "act-1", "Orrin Vale"),
        Vector("2", "4", "9", "act-2", "Orrin Vale", "", "extra"),
        Vector("3", "9", "12", "act-3", "Orrin Vale", "")
      )
    )
    assertEquals(
      summary(j, "refusalsByReason"),
      Json.obj("field-count-mismatch" -> Json.fromInt(2))
    )
    assertEquals(summary(j, "recordedRows"), Json.fromInt(1))
  }

  test("the summary counts citations, unnamed participants and unnamed-only speakers") {
    val j = ok(
      table(
        Vector("1", "0", "4", "act-1", "Orrin Vale, Night Porter", "Night Porter"),
        Vector("2", "4", "9", "act-2", "Night Porter", "Orrin Vale, Night Porter"),
        Vector("3", "9", "12", "act-3", "Orrin Vale", "")
      )
    )
    // Orrin Vale: row 1 participant, row 2 speaker, row 3 participant.
    assertEquals(summary(j, "castCitations"), Json.fromInt(3))
    assertEquals(summary(j, "rowsWithUnnamedParticipant"), Json.fromInt(2))
    assertEquals(summary(j, "rowsWithOnlyUnnamedSpeakers"), Json.fromInt(1))
  }
