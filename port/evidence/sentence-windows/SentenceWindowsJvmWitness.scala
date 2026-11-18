package storymodel4s.features

import java.nio.file.{Files, Path}
import scala.jdk.CollectionConverters.*
import storymodel4s.core.*

/** Executes sentence-axis Windowed and TokenTracks.perSentence production APIs. */
object SentenceWindowsJvmWitness:
  private val Revision = "b37258685ab6d930af638bf62180a885ec78ed26"
  private def q(s: String) =
    "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "\\r") + "\""
  private def e(x: Estimate[Double]): String = x match
    case Estimate.Observed(v, _) => s"{\"state\":\"Observed\",\"value\":$v}"
    case Estimate.Missing(r) => s"{\"state\":\"Missing\",\"reason\":${q(r.toString)}}"
    case Estimate.Ineligible => "{\"state\":\"Ineligible\"}"
  private def spans(s: SpanSet): String = s.spans.toVector.map(x => s"{\"start\":${x.start},\"endExclusive\":${x.endExclusive}}").mkString("[", ",", "]")
  private def plan(w: Int, step: Int, edge: EdgePolicy) = WindowPlan(PositiveInt.unsafe(w), PositiveInt.unsafe(step), WindowBasis.Sentences, edge)
  private def coverage(c: Coverage) = s"{\"eligible\":${c.eligible},\"observed\":${c.observed}}"
  private def range(r: TokenRange) = s"{\"start\":${r.start.value},\"endExclusive\":${r.endExclusive.value}}"
  private def windows(id: String, track: FeatureTrack[FeatureTarget.Token, Double], seq: SurfaceSequence, p: WindowPlan): String =
    val out = Windowed(track, seq, p, ScalarReducer.Mean, MissingValuePolicy.IgnoreMissing).toOption.get
    val rows = out.observations.map { o =>
      val r = o.target.asInstanceOf[FeatureTarget.Window].range
      s"{\"target\":${q(o.target.toString)},\"tokenRange\":${range(r)},\"support\":${spans(o.support.get)},\"coverage\":${coverage(o.coverage.get)},\"estimate\":${e(o.estimate)}}"
    }.mkString("[", ",", "]")
    s"{\"id\":${q(id)},\"kind\":\"Windowed\",\"plan\":{\"width\":${p.width.value},\"step\":${p.step.value},\"edge\":${q(p.edgePolicy.toString)}},\"surfaceWindows\":[${seq.windows(p).map(w => s"{\"ordinal\":${w.ordinal},\"tokenRange\":{\"start\":${w.tokenRange.start.value},\"endExclusive\":${w.tokenRange.endExclusive.value}},\"complete\":${w.complete},\"padding\":${w.padding}}").mkString(",")}],\"outputs\":$rows}"
  def main(args: Array[String]): Unit =
    val base = Files.readAllLines(Path.of(sys.props("evidence.sentence.fixture"))).asScala.collectFirst {
      case row if row.startsWith("source\t") => row.drop("source\t".length)
    }.getOrElse(throw new IllegalArgumentException("fixture has no source row"))
    val text = s"$base\n\n$base\n\n_."
    val source = StorySource.fromText(text).toOption.get
    val atlas = SurfaceAnalyzer.analyze(source); val seq = SurfaceSequence(atlas)
    val space = FeatureSpace[Double](FeatureSpaceId.unsafe("sentence-windows-jvm-witness"), "raw", FeatureValueSchema.Scalar(Some("u")), Some("u"), Fingerprint.unsafe("witness:sentence-windows"), false)
    val vals = Vector(1.0, Double.NaN, 3.0, 5.0, 7.0, 9.0, Double.NaN, 11.0, 13.0, 15.0, 17.0, 19.0)
    val obs: Vector[FeatureObservation[FeatureTarget.Token, Double]] = seq.tokens.indices.toVector.map { i =>
      val x = vals.lift(i).getOrElse(21.0)
      val est = if x.isNaN then Estimate.missing(MissingReason.NotInLexicon) else Estimate.observed(x)
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(i)), est, None, None)
    }
    val provenance = TrackProvenance(Provenance.deterministic("witness", Checksum.ofText(text)), Some(source.canonicalChecksum))
    val track: FeatureTrack[FeatureTarget.Token, Double] = FeatureTrack.raw(space, obs, provenance)
    val tokenJson = seq.tokens.zipWithIndex.map { case (t,i) => s"{\"ordinal\":$i,\"text\":${q(atlas.text(t.unit))},\"start\":${t.span.start},\"endExclusive\":${t.span.endExclusive},\"lexical\":${t.isLexical},\"reading\":${e(track.get(FeatureTarget.Token(TokenIndex.unsafe(i))).get)}}" }.mkString("[",",","]")
    val sentenceJson = atlas.sentences.map(s => s"{\"id\":${q(s.id.value)},\"support\":${spans(SpanSet.one(s.span))}}").mkString("[",",","]")
    val per = TokenTracks.perSentence(track, seq).toOption.get.observations.map(o => s"{\"target\":${q(o.target.toString)},\"support\":${spans(o.support.get)},\"coverage\":${coverage(o.coverage.get)},\"estimate\":${e(o.estimate)}}").mkString("[",",","]")
    val orderText = Vector.fill(12)(base).mkString("\n\n")
    val orderSource = StorySource.fromText(orderText).toOption.get
    val orderAtlas = SurfaceAnalyzer.analyze(orderSource)
    val orderSequence = SurfaceSequence(orderAtlas)
    val orderObservations: Vector[FeatureObservation[FeatureTarget.Token, Double]] = orderSequence.tokens.indices.toVector.map { i =>
      FeatureObservation(FeatureTarget.Token(TokenIndex.unsafe(i)), Estimate.observed(i.toDouble), None, None)
    }
    val orderTrack = FeatureTrack.raw(space, orderObservations, TrackProvenance(Provenance.deterministic("order", Checksum.ofText(orderText)), Some(orderSource.canonicalChecksum)))
    val orderSentences = orderAtlas.sentences.zipWithIndex.map { case (s, i) =>
      s"{\"ordinal\":$i,\"id\":${q(s.id.value)},\"support\":${spans(SpanSet.one(s.span))}}"
    }.mkString("[", ",", "]")
    val orderOutputs = TokenTracks.perSentence(orderTrack, orderSequence).toOption.get.observations.map { o =>
      s"{\"target\":${q(o.target.toString)},\"support\":${spans(o.support.get)},\"coverage\":${coverage(o.coverage.get)},\"estimate\":${e(o.estimate)}}"
    }.mkString("[", ",", "]")
    val orderProbe = s"{\"source\":${q(orderText)},\"sentences\":$orderSentences,\"perSentence\":$orderOutputs}"
    val runs = Vector(windows("sentence-1",track,seq,plan(1,1,EdgePolicy.KeepPartial)), windows("sentence-2-keep",track,seq,plan(2,1,EdgePolicy.KeepPartial)), windows("sentence-2-drop",track,seq,plan(2,2,EdgePolicy.DropPartial)), windows("sentence-2-pad",track,seq,plan(2,2,EdgePolicy.Pad))).mkString("[",",","]")
    println(s"{\"schema\":\"storymodel4s/sentence-windows-jvm-witness/v1\",\"referenceSha\":${q(Revision)},\"source\":${q(text)},\"tokens\":$tokenJson,\"sentences\":$sentenceJson,\"runs\":$runs,\"perSentence\":$per,\"orderProbe\":$orderProbe}")
