package storymodel4s.interview

import storymodel4s.core.*
import storymodel4s.recall.RecallSegmenter

/** Emits synthetic, JVM-produced turn-attribution evidence for the Python port.
  *
  * Copy this file into `interview/src/test/scala/storymodel4s/interview/` of a clean clone pinned
  * to 565a7e6be, then run it as documented in the neighbouring README.
  */
object InterviewTurnsJvmEvidence:
  private final case class Case(name: String, text: String, source: InterviewSource)

  private val participant = SpeakerId.unsafe("P")
  private val interviewer = SpeakerId.unsafe("I")
  private val roles = Map(participant -> SpeakerRole.Participant, interviewer -> SpeakerRole.Interviewer)

  private def support(parts: (Int, Int)*): SpanSet =
    SpanSet.unsafe(parts.map { case (start, end) => SpanRef(TextSpan.unsafe(start, end)) }*)

  private def turn(
      id: String,
      speaker: SpeakerId,
      parts: Seq[(Int, Int)],
      phase: InterviewPhase,
      prompt: Option[PromptId] = None
  ): TranscriptTurn =
    TranscriptTurn(TurnId.unsafe(id), speaker, support(parts*), None, Some(phase), prompt)

  private def source(text: String, turns: Vector[TranscriptTurn], probes: Vector[Probe]): InterviewSource =
    val story = StorySource.fromText(text).fold(e => throw new IllegalArgumentException(e.message), identity)
    val transcript = TranscriptAtlas.unsafe(SurfaceAnalyzer.analyze(story), turns, roles)
    InterviewSource.unsafe(transcript, Cue("AA", None, None), probes, None)

  private val ordinary =
    val prompt = PromptId.unsafe("general-1")
    val turns = Vector(
      turn("p-free", participant, Seq(0 -> 3), InterviewPhase.FreeRecall),
      turn("i-general", interviewer, Seq(4 -> 7), InterviewPhase.GeneralProbe, Some(prompt)),
      turn("p-general", participant, Seq(8 -> 11), InterviewPhase.GeneralProbe)
    )
    Case("ordinary-participant-interviewer-probe", "AA. BB. CC.", source("AA. BB. CC.", turns, Vector(Probe(prompt, ProbeKind.General, TurnId.unsafe("i-general")))))

  private val adjacent =
    val text = "AA BB."
    val turns = Vector(
      turn("p-left", participant, Seq(0 -> 2), InterviewPhase.FreeRecall),
      turn("i-right", interviewer, Seq(2 -> text.length), InterviewPhase.FreeRecall)
    )
    Case("adjacent-speakers-one-undelimited-clause", text, source(text, turns, Vector.empty))

  private val discontinuous =
    val text = "AA XX CC."
    val turns = Vector(
      turn("p-discontinuous", participant, Seq(0 -> 2, 6 -> text.length), InterviewPhase.FreeRecall)
    )
    Case("discontinuous-participant-support-with-unsupplied-gap", text, source(text, turns, Vector.empty))

  private val uncoveredEnd =
    val text = "AA XX."
    val turns = Vector(turn("p-start", participant, Seq(0 -> 2), InterviewPhase.FreeRecall))
    Case("participant-start-uncovered-end", text, source(text, turns, Vector.empty))

  private def quote(value: String): String =
    "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\""

  private def phase(value: InterviewPhase): String = value match
    case InterviewPhase.Other(label) => s"Other($label)"
    case other                       => other.toString

  private def spans(support: SpanSet): String =
    support.spans.toVector.map(s => s"{\"start\":${s.start},\"endExclusive\":${s.endExclusive}}").mkString("[", ",", "]")

  private def optional[A](value: Option[A])(f: A => String): String = value.fold("null")(f)

  private def turnJson(t: TranscriptTurn, src: InterviewSource): String =
    val role = src.transcript.roleOf(t.speaker).fold("undeclared")(_.toString)
    s"{\"id\":${quote(t.id.value)},\"speaker\":${quote(t.speaker.value)},\"role\":${quote(role)},\"support\":${spans(t.support)},\"phase\":${optional(t.phase)(p => quote(phase(p)))},\"prompt\":${optional(t.prompt)(p => quote(p.value))}}"

  private def probeJson(probe: Probe): String =
    s"{\"id\":${quote(probe.id.value)},\"kind\":${quote(probe.kind.toString)},\"turn\":${quote(probe.turn.value)}}"

  private def unitJson(unit: storymodel4s.recall.RecallUnit): String =
    s"{\"id\":${quote(unit.id.value)},\"ordinal\":${unit.ordinal},\"start\":${unit.minSpan.start},\"endExclusive\":${unit.minSpan.endExclusive},\"text\":${quote(unit.text)}}"

  private def participantUnitJson(
      unit: storymodel4s.recall.RecallUnit,
      segmented: InterviewSegmenter.Segmented,
      src: InterviewSource
  ): String =
    val probe = optional(src.probeBefore(unit.minSpan.start))(probeJson)
    s"{\"id\":${quote(unit.id.value)},\"ordinal\":${unit.ordinal},\"start\":${unit.minSpan.start},\"endExclusive\":${unit.minSpan.endExclusive},\"text\":${quote(unit.text)},\"turn\":${quote(segmented.turnOf(unit.id).value)},\"phase\":${quote(phase(src.phaseAt(unit.minSpan.start)))},\"precedingProbe\":$probe}"

  private def caseJson(c: Case): String =
    val full = RecallSegmenter.segment(c.source.transcript.atlas.source)
    val segmented = InterviewSegmenter.segment(c.source)
    val inputs = c.source.transcript.turns.map(turnJson(_, c.source)).mkString("[", ",", "]")
    val probes = c.source.probes.map(probeJson).mkString("[", ",", "]")
    val allUnits = full.ordered.map(unitJson).mkString("[", ",", "]")
    val kept = segmented.graph.ordered.map(participantUnitJson(_, segmented, c.source)).mkString("[", ",", "]")
    val crossing = segmented.crossing.map(id => quote(id.value)).mkString("[", ",", "]")
    s"{\"name\":${quote(c.name)},\"text\":${quote(c.text)},\"inputs\":{\"turns\":$inputs,\"probes\":$probes},\"fullRecallSegmenterUnits\":$allUnits,\"participantUnits\":$kept,\"crossing\":$crossing}"

  def main(args: Array[String]): Unit =
    val cases = Vector(ordinary, adjacent, discontinuous, uncoveredEnd).map(caseJson).mkString("[", ",", "]")
    println(s"{\"schema\":\"interview-turns-jvm-oracle/v1\",\"producer\":\"storymodel4s-565a7e6be\",\"coordinate\":\"UTF-16-half-open\",\"cases\":$cases}")
