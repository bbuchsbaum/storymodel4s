package storymodel4s.pipeline.agentmapping

import io.circe.Json
import java.nio.file.{Files, Path, StandardCopyOption, StandardOpenOption}
import scala.jdk.CollectionConverters.*
import scala.util.control.NonFatal
import storymodel4s.align.bridge.TimedSourceView
import storymodel4s.codec.TimedSourceArtifactCodec
import storymodel4s.core.Checksum
import storymodel4s.pipeline.agentmapping.CrossFilm.CrossFilmPolicy
import storymodel4s.pipeline.agentmapping.StudyReplay.{RecallUnit, UnitReply}

/** Stateless preparation and offline replay of the versioned two-pass study recipe. A provider
  * receives only the system and prompt strings. The prompt key also binds the recording to the
  * session, supplied row keys, source, segmentation and input text.
  */
private[agentmapping] object CrossFilmStudy:
  val Schema = "storymodel4s.agentmapping.cross-film-study/v1"
  private val Jobs = "storymodel4s.agentmapping.cross-film-requests/v1"
  private val Attempts = 3
  private val parser = io.circe.jawn.JawnParser(allowDuplicateKeys = false)
  private val names = "[A-Za-z0-9][A-Za-z0-9_-]*".r

  private final case class CrossFilmRefusal(why: String) extends RuntimeException(why)
  private def check(ok: Boolean, why: String): Unit = if !ok then throw CrossFilmRefusal(why)
  private def need[A](value: Either[?, A], why: String): A =
    value.fold(_ => throw CrossFilmRefusal(why), identity)
  private def str(s: String): Json = Json.fromString(s)
  private def sha(s: String): String = Checksum.ofText(s).hex
  private def read(path: Path): Json =
    need(parser.parse(Files.readString(path)), "invalid JSON input")
  private def string(doc: Json, k: String): String = need(doc.hcursor.get[String](k), s"missing $k")
  private def int(doc: Json, k: String): Int =
    doc.asObject
      .flatMap(_(k))
      .flatMap(CrossFilm.integer)
      .getOrElse(throw CrossFilmRefusal(s"bad $k"))
  private def array(doc: Json, k: String): Vector[Json] =
    need(doc.hcursor.get[Vector[Json]](k), s"missing $k array")

  private final class CrossFilmSession(
      val session: StudyExport.Session,
      val recall: PreparedRecall
  ):
    val name: String = s"${session.participant}_${session.session}"

  private def prepareSession(dir: Path, data: Json): CrossFilmSession =
    val p = string(data, "participant")
    val s = string(data, "session")
    check(names.matches(p) && names.matches(s), "unsafe participant or session")
    val file = need(data.hcursor.get[Option[String]]("transcript"), "invalid transcript path")
    check(
      file.isDefined != data.hcursor.downField("units").succeeded,
      "supply either a transcript or units"
    )
    val session = file match
      case Some(f) =>
        val path = dir.resolve(f).toRealPath()
        check(path.startsWith(dir.toRealPath()), "transcript outside study")
        val automatic =
          need(PreparedRecall.segmented(Files.readAllBytes(path)), "invalid transcript")
        StudyExport.Session(p, s, TranscriptStudy.units(automatic), Vector.empty, Some(automatic))
      case None =>
        val us = array(data, "units").map { row =>
          val key = row.hcursor
            .downField("row")
            .focus
            .filter(j => j.asString.exists(_.nonEmpty) || CrossFilm.integer(j).nonEmpty)
            .getOrElse(throw CrossFilmRefusal("missing or invalid row key"))
          RecallUnit(int(row, "u"), key, string(row, "text"))
        }
        check(
          us.nonEmpty && us.head.u >= 0 && us.indices.forall(i =>
            us(i).u.toLong == us.head.u.toLong + i
          )
            && us.map(_.row).distinct.size == us.size,
          "units must be consecutive with distinct row keys"
        )
        StudyExport.Session(p, s, us, Vector.empty)
    new CrossFilmSession(
      session,
      need(session.preparedRecall(s"${p}_$s"), "invalid unit inventory")
    )

  private final class CrossFilmInput(
      val view: TimedSourceView,
      val source: CrossFilm,
      val model: String,
      val chunkSize: Int,
      val sessions: Vector[CrossFilmSession],
      val manifestHash: String,
      val sourceHash: String
  ):
    def binding(s: CrossFilmSession): String =
      sha(
        Vector(
          CrossFilm.Recipe,
          sourceHash,
          s.session.participant,
          s.session.session,
          StudyExport.unitsChecksum(s.session.units).hex,
          s.recall.segmentation.recipe,
          s.recall.segmentation.artifactSha256.hex
        ).mkString("\n")
      )

  private def load(dir: Path): CrossFilmInput =
    val manifest = dir.resolve("manifest.json")
    val raw = Files.readString(manifest)
    val doc = need(parser.parse(raw), "invalid study manifest")
    check(string(doc, "schema") == Schema, "unknown study recipe")
    val model = string(doc, "model")
    val size = int(doc, "chunkSize")
    check(model.matches("[A-Za-z0-9][A-Za-z0-9._-]*") && size > 0, "invalid model or chunk size")
    val csv = Files.readAllBytes(dir.resolve("source.csv"))
    val parts = Files.readAllBytes(dir.resolve("parts.json"))
    val scales = need(parser.parseByteArray(parts), "invalid part clocks")
    val view = need(TimedSourceArtifactCodec.prepareChecked(csv, parts), "invalid source")
    val supplement = doc.hcursor.downField("supplement").focus.getOrElse(Json.obj())
    val source =
      need(CrossFilm.prepare(view, supplement, scales), "invalid scene inventory or supplement")
    val sessions = array(doc, "sessions").map(prepareSession(dir, _))
    check(
      sessions.nonEmpty && sessions.map(_.name).distinct.size == sessions.size,
      "empty sessions or colliding session names"
    )
    val sourceHash = sha(
      Checksum.ofBytes(csv).hex + Checksum.ofBytes(parts).hex + supplement.noSpaces
    )
    new CrossFilmInput(view, source, model, size, sessions, sha(raw), sourceHash)

  // A single fenced JSON response is a presentation variant. No surrounding commentary,
  // extraction of substrings or rewriting of quoted row identifiers is permitted.
  def items(raw: String): Option[Vector[Json]] =
    val whitespace = Set(' ', '\r', '\n', '\t')
    val text = raw.dropWhile(whitespace).reverse.dropWhile(whitespace).reverse
    val lines = text.split("\n", -1)
    val body =
      if lines.length >= 3 && Set("```", "```json")(
          lines.head.stripSuffix("\r")
        ) && lines.last == "```"
      then lines.slice(1, lines.length - 1).mkString("\n")
      else text
    parser.parse(body).toOption.flatMap(_.hcursor.get[Vector[Json]]("units").toOption)

  private def suffix(n: Int): String =
    if n == 0 then "" else s"\n\nReply with strictly valid JSON only (attempt $n)."

  private final class CrossFilmRequest(
      model: String,
      system: String,
      binding: String,
      prompt: String,
      units: Vector[Int]
  ):
    private val systemSha = sha(system)
    private def key(n: Int): String =
      sha(Vector(model, systemSha, sha(prompt + suffix(n)), binding).mkString("\n"))
    def job: Json = Json.obj(
      "binding" -> str(binding),
      "key" -> str(key(0)),
      "prompt" -> str(prompt),
      "units" -> Json.fromValues(units.map(Json.fromInt))
    )

    // Parse the whole reply without rewriting quoted text, including strings like r17.
    def replay(cache: Path): (Vector[UnitReply], Json) =
      var used = Vector.empty[Json]
      var accepted: Option[Vector[Json]] = None
      while used.size < Attempts && accepted.isEmpty do
        val i = used.size
        val path = cache.resolve(key(i) + ".json")
        check(Files.isRegularFile(path), s"missing recording ${key(i)}")
        val record = read(path)
        check(
          string(record, "model") == model && array(record, "modelUsage") == Vector(str(model)) &&
            string(record, "promptSha") == sha(prompt + suffix(i)) &&
            string(record, "systemSha") == systemSha && string(record, "binding") == binding,
          "recording does not match the requested session, prompt or model"
        )
        val text = string(record, "result")
        accepted = CrossFilmStudy.items(text)
        used = used :+ Json.obj(
          "key" -> str(key(i)),
          "resultSha256" -> str(sha(text)),
          "accepted" -> Json.fromBoolean(accepted.isDefined)
        )
      val items = accepted.getOrElse(Vector.empty)
      val keyed = items.flatMap(x =>
        x.hcursor.downField("u").focus.flatMap(CrossFilm.integer).filter(units.contains).map(_ -> x)
      )
      val groups = keyed.groupMap(_._1)(_._2)
      val answers = units.map { u =>
        groups.get(u) match
          case Some(Vector(x))       => UnitReply.Answered(x)
          case _ if accepted.isEmpty => UnitReply.UnparsableChunk
          case _                     => UnitReply.Omitted
      }
      val receipt = Json.obj(
        "keys" -> Json.fromValues(used),
        "outside" -> Json.fromInt(items.size - keyed.size),
        "repeated" -> Json.fromInt(keyed.size - groups.size),
        "missing" -> Json.fromInt(answers.count(_ == UnitReply.Omitted)),
        "failed" -> Json.fromBoolean(accepted.isEmpty)
      )
      answers -> receipt

  private def firstRequests(input: CrossFilmInput, s: CrossFilmSession): Vector[CrossFilmRequest] =
    val us = s.session.units
    val binding = input.binding(s)
    us.grouped(input.chunkSize)
      .map { chunk =>
        val prompt = input.source.firstPrompt(us, chunk.head.u, chunk.last.u)
        new CrossFilmRequest(input.model, CrossFilm.FirstSystem, binding, prompt, chunk.map(_.u))
      }
      .toVector

  private def jobs(
      input: CrossFilmInput,
      system: String,
      requests: Vector[CrossFilmRequest]
  ): Json =
    Json.obj(
      "schema" -> str(Jobs),
      "recipe" -> str(CrossFilm.Recipe),
      "model" -> str(input.model),
      "system" -> str(system),
      "attempts" -> Json.fromInt(Attempts),
      "requests" -> Json.fromValues(requests.map(_.job))
    )

  private def replayFirst(input: CrossFilmInput, s: CrossFilmSession, cache: Path)(
      policy: CrossFilmPolicy
  ): (Vector[(input.source.CrossFilmPlan, Option[CrossFilmRequest])], Vector[Json]) =
    val (groups, receipts) = firstRequests(input, s).map(_.replay(cache.resolve("first"))).unzip
    val us = s.session.units
    val binding = input.binding(s)
    val plans = groups.flatten.zipWithIndex.map { (first, i) =>
      val plan = input.source.plan(us, i, first)
      val request = plan.secondPrompt(policy).map { prompt =>
        new CrossFilmRequest(input.model, CrossFilm.SecondSystem, binding, prompt, Vector(us(i).u))
      }
      plan -> request
    }
    plans -> receipts

  private def bundle(
      input: CrossFilmInput,
      s: CrossFilmSession,
      cache: Path,
      policy: CrossFilmPolicy
  ): (Json, Json) =
    val (plans, firstLog) = replayFirst(input, s, cache)(policy)
    val response = plans.map { (plan, request) =>
      val result = request.map(_.replay(cache.resolve("second")))
      val (resolved, audit) = plan.resolve(policy, result.map(_._1.head))
      (resolved, audit, result.map(_._2))
    }
    val session = s.session
    val view = input.view
    val protocol = CrossFilm.Recipe
    val condition = need(RecordedCondition.legacy("cross-film-" + policy.token), "bad condition")
    val rendered = need(StudyExport.rendered(condition), "bad condition rendering")
    val instruction = Vector(
      protocol,
      policy.token,
      input.sourceHash,
      input.chunkSize.toString,
      CrossFilm.FirstSystem,
      CrossFilm.SecondSystem
    ).mkString("\n")
    val provider = "claude-code-cli"
    val producer =
      StudyRecord.producer(provider, input.model, instruction, view, s.recall, Some(rendered))
    val extras = Vector(
      "alts",
      "conf",
      "referent_alts",
      "referent_conf",
      "narrative_row",
      "referent_row",
      "path",
      "crossFilm"
    )
    val rows =
      response.zip(session.units).zip(s.recall.unitIds).map { case (((reply, _, _), unit), id) =>
        StudyBundle.row(
          view,
          StudyReplay.ReplyProtocol.StrictChunked,
          unit,
          id.value,
          reply,
          extras
        )
      }
    val records = need(
      StudyBundle.records(condition, protocol, s.recall, view, producer, rows),
      "mapping record refused"
    )
    val provenance = StudyBundle.Provenance(
      session.participant,
      session.session,
      condition,
      input.model,
      provider,
      protocol,
      sha(instruction),
      input.manifestHash,
      s.recall.segmentation
    )
    val doc = StudyBundle.encode(
      provenance,
      view,
      records,
      rows,
      transcript = s.recall.transcriptDescriptor
    )
    val reread = need(
      StudyBundle.decode(
        need(parser.parse(doc.noSpaces), "bundle JSON refused"),
        view,
        s.recall,
        StudyBundle.Expected(
          session.participant,
          session.session,
          session.units,
          producer,
          condition = Some(condition)
        )
      ),
      "bundle readback refused"
    )
    check(
      StudyBundle.Fields.forall(f => reread.records(f).digest == records(f).digest),
      "record changed on readback"
    )
    val receipt = Json.obj(
      "participant" -> str(session.participant),
      "session" -> str(session.session),
      "binding" -> str(input.binding(s)),
      "unitsSha256" -> str(StudyExport.unitsChecksum(session.units).hex),
      "bundleSha256" -> str(sha(doc.noSpaces + "\n")),
      "first" -> Json.fromValues(firstLog),
      "second" -> Json.fromValues(response.flatMap(_._3)),
      "units" -> Json.fromValues(response.map(_._2))
    )
    doc -> receipt

  private def publish(
      input: CrossFilmInput,
      cache: Path,
      policy: CrossFilmPolicy,
      out: Path
  ): Json =
    val parent = out.toAbsolutePath.getParent
    Files.createDirectories(parent): Unit
    val stage = Files.createTempDirectory(parent, ".cross-film-")
    try
      val dir = Files.createDirectory(stage.resolve("bundles"))
      val results = input.sessions.map { s =>
        val (doc, receipt) = bundle(input, s, cache, policy)
        Files.writeString(
          dir.resolve(s.name + ".bundle.json"),
          doc.noSpaces + "\n",
          StandardOpenOption.CREATE_NEW
        ): Unit
        receipt
      }
      val report = Json.obj(
        "recipe" -> str(CrossFilm.Recipe),
        "policy" -> str(policy.token),
        "sourceSha256" -> str(input.sourceHash),
        "manifestSha256" -> str(input.manifestHash),
        "model" -> str(input.model),
        "modelCalls" -> Json.fromInt(0),
        "sessions" -> Json.fromValues(results)
      )
      Files.writeString(stage.resolve("receipt.json"), report.noSpaces + "\n"): Unit
      Files.move(stage, out, StandardCopyOption.ATOMIC_MOVE): Unit
      Json.obj("sessions" -> Json.fromInt(results.size), "modelCalls" -> Json.fromInt(0))
    finally
      if Files.exists(stage) then
        val paths = Files.walk(stage)
        try paths.iterator.asScala.toVector.reverse.foreach(p => { Files.delete(p); () })
        finally paths.close()

  def run(
      mode: String,
      study: Path,
      cache: Path,
      policyName: String,
      out: Path
  ): Either[String, Json] =
    try
      check(!Files.exists(out), "output exists")
      val policy = CrossFilmPolicy.values
        .find(_.token == policyName)
        .getOrElse(throw CrossFilmRefusal("unknown policy"))
      val input = load(study)
      if mode == "replay" then Right(publish(input, cache, policy, out))
      else
        val requests = mode match
          case "prepare" =>
            jobs(input, CrossFilm.FirstSystem, input.sessions.flatMap(firstRequests(input, _)))
          case "rivals" =>
            val second =
              input.sessions.flatMap(s => replayFirst(input, s, cache)(policy)._1.flatMap(_._2))
            jobs(input, CrossFilm.SecondSystem, second)
          case _ => throw CrossFilmRefusal("expected prepare, rivals or replay")
        Files.writeString(out, requests.noSpaces + "\n", StandardOpenOption.CREATE_NEW): Unit
        Right(
          Json.obj(
            "requests" -> Json.fromInt(array(requests, "requests").size),
            "modelCalls" -> Json.fromInt(0)
          )
        )
    catch
      case CrossFilmRefusal(reason) => Left(reason)
      case NonFatal(e) => Left(s"cross-film input or replay refused (${e.getClass.getSimpleName})")

/** Export a pass or reproduce checked bundles locally. This command never opens a model client. */
@main def agentCrossFilm(
    mode: String,
    study: String,
    cache: String,
    policy: String,
    output: String
): Unit =
  CrossFilmStudy.run(mode, Path.of(study), Path.of(cache), policy, Path.of(output)) match
    case Right(counts) => println(counts.noSpaces)
    case Left(reason)  =>
      System.err.println(s"refused: $reason")
      sys.exit(2)
