package storymodel4s.pipeline.agentmapping

import io.circe.Json
import java.nio.file.{Files, Path}
import storymodel4s.align.OnsetLevelProjection
import storymodel4s.align.OnsetLevelProjection.*
import storymodel4s.codec.Canonical
import storymodel4s.core.*
import storymodel4s.corpus.intake.{ScannerCrosswalk, ScannerCrosswalkJson}
import storymodel4s.recall.{RecallGraph, RecallGraphStatus, RecallTiming}

/** Categorical point samples for the qualified Sherlock release. Refuse another recording or an
  * incomplete unit join. Feature addresses belong to the supplied-unit transcript, and anchors here
  * belong to the complete word transcript. Only exact equality licenses translation.
  */
private[agentmapping] object DetailOnsets:
  import StudyExecution.required
  private val Job = "2e8204bf48382c181f90031b41342709a15e4f9d25a3b81c5b0d1f4aeea4e0bd"
  private def str(s: String) = Json.fromString(s)
  private def num(n: Int) = Json.fromInt(n)
  private def strings(items: Iterable[String]) = Json.fromValues(items.toVector.sorted.map(str))
  private def check(b: Boolean, msg: String) = required(Either.cond(b, (), msg))
  private def point(n: Int) = required(ExactRational.of(3L * n, 2L))

  /** One support can carry more than one distinct claim. Reduce its set of labels once, and keep
    * all the original addresses. Adjacent and overlapping supports stay distinct.
    */
  def project(
      graph: RecallGraph[RecallGraphStatus.Checked],
      timing: RecallTiming,
      grid: Bins,
      layer: Layer,
      samples: Vector[(TextSpan, String, String)],
      input: Checksum
  ): Json =
    val grouped = samples.groupBy(_._1)
    val levels = grouped.toVector.map { (span, ms) =>
      Sample(SpanSet.one(span), Level.Applicable(ms.map(_._3).toSet))
    }
    val declaration = Declaration(
      layer,
      Interpretation.Referent,
      Checksum.ofText(s"detail-presence/v1/${input.hex}/$layer")
    )
    val request = required(
      Request.checked(
        graph,
        timing,
        declaration,
        Nesting.All,
        grid,
        levels,
        Reducer.Presence[Set[String]]()
      )
    )
    val result = OnsetLevelProjection.project(request)
    def ids(spans: Vector[SpanSet]) = strings(spans.flatMap(s => grouped(s.minSpan).map(_._2)))
    val bins = result.bins.zipWithIndex.map { (bin, i) =>
      val (labels, absence) = bin.value match
        case BinValue.Present(groups) => (strings(groups.flatten), Json.Null)
        case BinValue.Absent(reason)  => (Json.Null, str(reason.toString))
      val counts = bin.ledger
      Json.obj(
        "bin" -> num(i),
        "links" -> ids(bin.applicable),
        "labels" -> labels,
        "absence" -> absence,
        "sampledSupports" -> num(counts.applicableReferences),
        "covered" -> num(counts.coveredWords),
        "uncoveredMember" -> num(counts.uncoveredMemberWords),
        "unassigned" -> num(counts.uncoveredUnassignedWords)
      )
    }
    Json.obj(
      "bins" -> Json.fromValues(bins),
      "wordless" -> ids(result.wordlessReferences),
      "unsampled" -> ids(result.unsampledReferences),
      "outside" -> num(result.outsideBinWords.size),
      "missing" -> num(result.missingTimingWords.size)
    )

  private def release(dir: Path): (Array[Byte], Json, Vector[Checksum]) =
    val bytes = Files.readAllBytes(dir.resolve("job.json"))
    check(Checksum.ofBytes(bytes).hex == Job, "unestablished onset clock")
    val job = required(io.circe.jawn.parseByteArray(bytes))
    def load(pin: Json): Array[Byte] =
      val data = Files.readAllBytes(dir.resolve(required(pin.hcursor.get[String]("path"))))
      check(
        pin.hcursor.get[String]("sha256").contains(Checksum.ofBytes(data).hex),
        "changed timing input"
      )
      data
    val csv = load(required(job.hcursor.get[Json]("csv")))
    val rec = required(job.hcursor.get[Json]("recording"))
    val evidence =
      required(rec.hcursor.get[Vector[Json]]("evidence")).map(pin => Checksum.ofBytes(load(pin)))
    (csv, job, evidence)

  // Pin only the job, participant, session and supplied units. Neither mappings nor assessments
  // enter this join. A renamed session with identical speech cannot borrow the recording.
  private val Recording = "51b5020393cb1bfeaa50c5700d465754ebcecc05f2f8295d333c15718bb7587a"

  private[agentmapping] def checkSession(study: Json): Unit =
    val p = study.hcursor.downField("provenance")
    val record = Json.arr(
      str(Job),
      required(p.get[Json]("participant")),
      required(p.get[Json]("session")),
      required(p.downField("segmentation").get[Json]("artifactSha256"))
    )
    check(Checksum.ofText(record.noSpaces).hex == Recording, "unverified recording and session")

  def read(dir: Path, block: DetailBundle.Block, study: Json, account: Checksum): Json =
    checkSession(study)
    val (csv, job, evidence) = release(dir)
    val (graph, inventory) = required(ReferenceParity.recall(csv))
    val (timing, _) = required(ReferenceParity.timing(csv, graph, inventory))
    val run = required(
      ScannerCrosswalkJson.admitRunDeclaration(required(job.hcursor.get[Json]("run")))
    )
    val recording = required(job.hcursor.get[Json]("recording"))
    val ref = ScannerCrosswalk.Reference.recall(timing.clock)
    val domain = required(ScannerCrosswalk.Window.of(ExactRational.Zero, point(run.sampleCount)))
    val support = ScannerCrosswalk.Evidence(
      ref.digest,
      run.digest,
      Checksum.ofText(Canonical.print(recording)),
      evidence
    )
    val binding = required(
      ScannerCrosswalk.Binding
        .declared(ref, run, domain, ExactRational.One, ExactRational.Zero, support)
    )
    val grid = required(
      Bins.checked(timing.clock, Vector.tabulate(run.sampleCount)(n => point(n) -> point(n + 1)))
    )
    check(graph.ordered.map(_.text) == block.units.map(_.text), "different recall segmentation")
    val pairs = graph.ordered.zip(block.units)
    val units = pairs.map { (raw, unit) =>
      check(
        raw.span.spans.length == 1 && raw.minSpan.length == unit.text.length,
        "non-contiguous unit"
      )
      (raw.minSpan, unit.unit.value, DetailReadout.state(unit.state))
    }
    val kinds = DetailTokens.Kinds.map(_.swap)
    val atoms = pairs.flatMap { (raw, unit) =>
      val shift = raw.minSpan.start - unit.span.start
      unit.atoms.map { a =>
        val span = a.support.minSpan
        (TextSpan.unsafe(span.start + shift, span.endExclusive + shift), a.id.value, kinds(a.kind))
      }
    }
    Json.obj(
      "schema" -> str("detail-onsets/v1"),
      "projection" -> str(OnsetLevelProjection.Version),
      "accountSha256" -> str(account.hex),
      "jobSha256" -> str(Job),
      "csvSha256" -> str(Checksum.ofBytes(csv).hex),
      "clock" -> str(ReferenceParity.Clock.value),
      "authority" -> str("declared-not-independently-verified"),
      "bindingSha256" -> str(Checksum.ofText(ScannerCrosswalkJson.encodeBinding(binding)).hex),
      "secondsPerBin" -> str("3/2"),
      "origin" -> str("first-stored-sample"),
      "interpretation" -> str("referent"),
      "nesting" -> str("all"),
      "reducer" -> str("category-presence"),
      "additive" -> Json.False,
      "durationAllocation" -> Json.Null,
      "units" -> project(graph, timing, grid, Layer.Unit, units, account),
      "atoms" -> project(graph, timing, grid, Layer.Atom, atoms, account)
    )
