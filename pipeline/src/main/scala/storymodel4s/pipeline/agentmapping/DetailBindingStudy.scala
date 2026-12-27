package storymodel4s.pipeline.agentmapping

import io.circe.Json
import java.nio.file.{Files, Path}
import scala.jdk.CollectionConverters.*
import storymodel4s.align.DetailReference
import storymodel4s.core.{Checksum, DetailId}
import storymodel4s.provider.agent.{Recordings, TextExchange}
import storymodel4s.recall.RecallDetailAtom

/** Prepare the DL3 producer requests or reconstruct every answer from pinned recordings. No
  * operation opens a client. The separate account envelope preserves the original checked study and
  * prevents older scene-only readers from silently accepting an unchecked extension.
  */
object DetailBindingStudy:
  import DetailBindingReply.{Question, Protocol, Recipe}
  import StudyExecution.{guard, required}

  val Schema = "storymodel4s.detail-account/v1"
  val ExportSchema = "storymodel4s.agentmapping.binding-export/v1"
  val Usage =
    "agentDetailBinding [--recipe detail-binding-prompt/v2] export|replay|verify|bundle|onsets SOURCE PARTS SCENE_EXPORT RECORDINGS PROVIDER DETAIL_EXPORT DL2_INPUTS COLLECTION_OR_DASH MODEL [VERIFIED_ACCOUNTS for bundle or onsets] [CLOCK_DIR for onsets] OUT"
  private val Search = "referent-scene-or-small-film/v1"
  private val Size = 12

  private def str(s: String) = Json.fromString(s)
  private def digest(text: String) = Checksum.ofText(text).hex
  private def line(j: Json) = j.noSpaces + "\n"
  private def check(b: Boolean, reason: String) = required(Either.cond(b, (), reason))

  private final class Chunk(val questions: Vector[Question], val prompt: String):
    val lo = questions.head.i
    val hi = questions.last.i
    val sha = digest(prompt)
    def json: Json =
      Json.obj("lo" -> Json.fromInt(lo), "hi" -> Json.fromInt(hi), "prompt" -> str(prompt))

  private final class Plan(
      val name: String,
      val loaded: StudyBundle.Loaded,
      val study: Json,
      val packet: DetailSourcePacket
  ):
    val detail = required(loaded.detail.toRight("detail block missing"))
    val studySha = digest(line(study))
    val atoms: Vector[RecallDetailAtom] = detail.units.flatMap(_.atoms)
    private val entries = detail.units.map(u => u.unit -> u).toMap
    private val selected = detail.units.zip(loaded.units).flatMap { (unit, row) =>
      val judgement = row.hcursor.downField("referent").downField("judgement")
      val film = judgement.get[Int]("collection").toOption
      val scene = judgement.get[Int]("scene").toOption
      if packet.source.collection == film then
        val allowed = packet.candidates(scene)
        unit.atoms.map(_ -> allowed)
      else Vector.empty
    }
    private val questions = selected.zipWithIndex.map { case ((atom, allowed), index) =>
      Question(index + 1, atom, allowed)
    }
    val byAtom: Map[DetailId, Question] = questions.map(q => q.atom.id -> q).toMap
    private val kinds = DetailTokens.Kinds.map(_.swap)
    private def show(q: Question): Json =
      val unit = entries(q.atom.unit)
      val span = q.atom.support.minSpan
      val text =
        unit.text.substring(span.start - unit.span.start, span.endExclusive - unit.span.start)
      Json.obj(
        "i" -> Json.fromInt(q.i),
        "unit" -> str(unit.text),
        "detail" -> str(text),
        "kind" -> str(kinds(q.atom.kind)),
        "allowed" -> Json.fromValues(q.allowed.map(Json.fromInt))
      )
    val chunks: Vector[Chunk] = questions
      .grouped(Size)
      .map { qs =>
        val values = Json.obj(
          "policy" -> str(Search),
          "packetSha256" -> str(packet.id),
          "studySha256" -> str(studySha),
          "evidence" -> packet.show(qs.flatMap(_.allowed).distinct.sorted),
          "details" -> Json.fromValues(qs.map(show))
        )
        new Chunk(qs, values.noSpaces)
      }
      .toVector
    private val identity =
      Json.obj("participant" -> str(loaded.participant), "session" -> str(loaded.session))
    def index(file: String) = identity.deepMerge(
      Json.obj("file" -> str(file), "promptSha256" -> Json.fromValues(chunks.map(c => str(c.sha))))
    )
    def session = identity.deepMerge(Json.obj("chunks" -> Json.fromValues(chunks.map(_.json))))

  private def requests(
      plans: Vector[Plan],
      model: String,
      recipe: Recipe
  ): Vector[(String, String)] =
    val files = plans.zipWithIndex.map((p, i) => (s"session-$i.json", p))
    val index = Json.obj(
      "schema" -> str(ExportSchema),
      "model" -> str(model),
      "system" -> str(recipe.system),
      "systemSha256" -> str(digest(recipe.system)),
      "replyProtocol" -> str(Protocol),
      "attempts" -> Json.fromInt(1),
      "retrySuffix" -> str(" {attempt}"),
      "search" -> str(Search),
      "sessions" -> Json.fromValues(files.map((file, p) => p.index(file)))
    )
    ("index.json" -> line(recipe.stamp(index))) +: files.map((file, p) => file -> line(p.session))

  private final class Resolved(plan: Plan, account: Json, references: Vector[DetailReference]):
    private val stem = plan.name.stripSuffix(".bundle.json")
    def original = stem + ".account.json" -> line(account)
    def onsets(clock: Path) =
      "onsets.json" -> line(
        DetailOnsets.read(clock, plan.detail, plan.study, Checksum.ofText(original._2))
      )
    def bundle = stem + ".detail.json" -> line(
      DetailReadout.bundle(account, plan.detail, plan.packet.source, references)
    )

  private def resolve(
      plan: Plan,
      provider: String,
      model: String,
      recordings: Recordings,
      indexSha: String,
      recipe: Recipe
  ): Resolved =
    val inv = plan.detail.admitted
    val source = plan.packet.source
    val cast = plan.packet.members.map(_.id)
    val replies = plan.chunks.map { chunk =>
      val reply = required(
        TextExchange
          .replay(recordings, provider, model, recipe.system, chunk.prompt)
          .left
          .map(_ => "unavailable or invalid binding recording for prompt " + chunk.sha)
      )
      val references =
        required(DetailBindingReply.read(reply.text, chunk.questions, source, cast, inv))
      val receipt = Json.obj(
        "lo" -> Json.fromInt(chunk.lo),
        "hi" -> Json.fromInt(chunk.hi),
        "promptSha256" -> str(chunk.sha),
        "replySha256" -> str(digest(reply.text)),
        "key" -> str(TextExchange.key(provider, model, recipe.system, chunk.prompt).checksum.hex)
      )
      references -> receipt
    }
    val read = replies.flatMap(_._1).map(r => r.atom.id -> r).toMap
    check(read.keySet == plan.byAtom.keySet, "question account mismatch")
    val all = plan.atoms.map { atom =>
      read.getOrElse(
        atom.id,
        required(DetailBindingReply.skipped(source, inv, atom, "outside-selected-film"))
      )
    }
    check(
      all.size == inv.atoms.size && all.map(_.atom.id).toSet == inv.atoms.map(_.id).toSet,
      "binding inventory mismatch"
    )
    val provenance = Json.obj(
      "protocol" -> str(Protocol),
      "interpretation" -> str("referent"),
      "grain" -> str("annotation-row"),
      "search" -> str(Search),
      "model" -> str(model),
      "provider" -> str(provider),
      "systemSha256" -> str(digest(recipe.system)),
      "indexSha256" -> str(indexSha),
      "modelCalls" -> Json.fromInt(0),
      "chunks" -> Json.fromValues(replies.map(_._2))
    )
    val account = Json.obj(
      "schema" -> str(Schema),
      "studySha256" -> str(plan.studySha),
      "study" -> plan.study,
      "packetSha256" -> str(plan.packet.id),
      "packet" -> plan.packet.json,
      "provenance" -> recipe.stamp(provenance),
      "bindings" -> Json.fromValues(
        all.map(r => DetailBindingReply.encode(r, plan.byAtom.get(r.atom.id)))
      )
    )
    new Resolved(plan, account, all)

  private def verify(files: Vector[(String, String)], out: Path): Unit =
    val stream = Files.list(out)
    val names =
      try stream.iterator.asScala.map(_.getFileName.toString).toSet
      finally stream.close()
    check(names == files.map(_._1).toSet, "unexpected account file set")
    files.foreach { (file, text) =>
      check(
        Files.readString(out.resolve(file)) == text,
        "account differs from checked offline reconstruction"
      )
    }

  /** Verify means rebuild from recorded evidence and compare all bytes, including the file set.
    * Bundle verifies the complete saved account set before deriving a new output. All writers
    * refuse existing directories. A missing recording cannot publish a partial run.
    */
  def command(args: Seq[String]): Either[String, String] = args match
    case Seq("--recipe", DetailBindingReply.ClosedName, more*) => execute(more, Recipe.Closed)
    case _                                                     => execute(args, Recipe.Original)

  private def execute(args: Seq[String], recipe: Recipe): Either[String, String] = args match
    case Seq(mode, source, parts, scene, dir, provider, details, inputs, film, model, path, tail*)
        if ((Set("export", "replay", "verify")(mode) && tail.isEmpty) ||
          (mode == "bundle" && tail.size == 1) || (mode == "onsets" && tail.size == 2)) && model.trim.nonEmpty && provider.trim.nonEmpty =>
      guard {
        val collection =
          if film == "-" then None
          else
            Some(
              required(
                film.toIntOption
                  .filter(_ > 0)
                  .toRight("expected a positive film ordinal or -")
              )
            )
        val out = Path.of(tail.lastOption.getOrElse(path))
        val recordings = Path.of(dir)
        var packet = Option.empty[DetailSourcePacket]
        val plans = StudyExecution.offline(
          Path.of(source),
          Path.of(parts),
          Path.of(scene),
          recordings,
          provider,
          Some(Path.of(details))
        ) { (name, view, loaded, doc) =>
          val fixed =
            packet.getOrElse(required(DetailSourcePacket.read(view, Path.of(inputs), collection)))
          packet = Some(fixed)
          new Plan(name, loaded, doc, fixed)
        }
        check(plans.nonEmpty, "no sessions")
        val exportFiles = requests(plans, model, recipe)
        val files =
          if mode == "export" then exportFiles
          else
            val recorded = required(Recordings.open(recordings))
            val indexSha = digest(exportFiles.head._2)
            val resolved = plans.map(p => resolve(p, provider, model, recorded, indexSha, recipe))
            val originals = resolved.map(_.original)
            if mode == "bundle" || mode == "onsets" then
              verify(originals, Path.of(path))
              if mode == "bundle" then resolved.map(_.bundle)
              else
                check(
                  resolved.size == 1 && collection.isEmpty,
                  "expected one single-film timing session"
                )
                Vector(resolved.head.onsets(Path.of(tail.head)))
            else originals
        check(files.map(_._1).distinct.size == files.size, "repeated output name")
        if mode == "verify" then verify(files, out) else StudyExecution.publish(out, files, None)
        s"prompts=${plans.map(_.chunks.size).sum} sessions=${plans.size} atoms=${plans.map(_.atoms.size).sum} asked=${plans.map(_.byAtom.size).sum} mode=$mode modelCalls=0"
      }
    case _ => Left(Usage)

/** Prepare or replay a local detail account without a live model. Outputs contain restricted text.
  */
@main def agentDetailBinding(args: String*): Unit =
  DetailBindingStudy.command(args) match
    case Right(summary) => println(summary)
    case Left(reason)   =>
      System.err.println("refused: " + reason)
      sys.exit(2)
