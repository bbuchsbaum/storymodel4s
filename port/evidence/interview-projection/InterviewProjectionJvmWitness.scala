package storymodel4s.interview

import storymodel4s.core.*
import storymodel4s.recall.*

/** Emits the ordered production `AtomProjection` result for synthetic, supplied recall sketches.
  *
  * The witness avoids parser-derived graph facts: it segments only abstract tokens to obtain valid
  * source spans, then substitutes each case's explicitly visible sketch before calling production
  * projection.
  */
object InterviewProjectionJvmWitness:
  private val schema = "storymodel4s/interview-projection-jvm-witness/v1"
  private val referenceSha = "0b034c4ad919d1095268e41b3e0d2c74ee82f78c"

  private final case class SuppliedSketch(
      predicate: Option[String],
      participants: Vector[SketchParticipant],
      locations: Vector[String],
      times: Vector[String]
  )
  private final case class Case(
      name: String,
      token: String,
      sketch: SuppliedSketch,
      graphDifference: String,
      lexicalDifference: String
  )

  private val cases = Vector(
    Case(
      "episodic-predicate-agent-place-time",
      "AA",
      SuppliedSketch(
        predicate = Some("act"),
        participants = Vector(SketchParticipant(SketchRole.Agent, None, "P0")),
        locations = Vector("L0"),
        times = Vector("K0")
      ),
      "The supplied graph has one predicate, one agent, one location, and one time; it has no duplicate location role.",
      "The token AA supplies no lexical predicate, person, place, or time cue; all four fields are supplied structurally."
    ),
    Case(
      "abstract-cue-free",
      "QQ",
      SuppliedSketch(None, Vector.empty, Vector.empty, Vector.empty),
      "The supplied graph is empty: no predicate, participant, location, or time.",
      "QQ is an abstract cue-free token and supplies no projection cue."
    ),
    Case(
      "place-time-without-predicate",
      "RR",
      SuppliedSketch(None, Vector.empty, Vector("L1"), Vector("K1")),
      "The supplied graph has location and time but no predicate or participants.",
      "The token RR supplies no lexical place or time cue; the two anchors are supplied structurally."
    )
  )

  private def q(s: String): String =
    "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\""

  private def source(token: String): StorySource =
    StorySource.fromText(token).fold(e => throw IllegalArgumentException(e.message), identity)

  private def unitFor(c: Case): RecallUnit =
    val unit = RecallSegmenter.segment(source(c.token)).ordered.head
    unit.copy(
      function = DiscourseFunction.EpisodicAssertion,
      proposition = PropositionSketch(
        c.sketch.predicate,
        c.sketch.participants,
        PolarityTag.Positive,
        ModalityTag.Asserted,
        c.sketch.locations,
        c.sketch.times,
        Vector.empty,
        Set.empty
      )
    )

  private def kind(atom: DetailAtom): String = atom match
    case DetailAtom.EventOccurrence(_)                  => "event-occurrence"
    case DetailAtom.ParticipantFact(_, role, _)         => s"participant-${role.toString}"
    case DetailAtom.SpatialFact(_)                      => "spatial"
    case DetailAtom.TemporalFact(_)                     => "temporal"
    case DetailAtom.PerceptualFact(_, _, _)             => "perceptual"
    case DetailAtom.MentalStateFact(_, _)               => "mental-state"
    case DetailAtom.AttributeFact(_, Attribute(key, _)) => s"attribute-${key.toString}"
    case DetailAtom.RelationalFact(_)                   => "relational"

  private def spans(support: SpanSet): String =
    support.refs.toVector
      .map(ref => s"{\"start\":${ref.span.start},\"endExclusive\":${ref.span.endExclusive}}")
      .mkString("[", ",", "]")

  private def detail(d: Detail): String =
    val mass = d.observedMass.fold("null")(java.lang.Double.toString)
    s"{\"id\":${q(d.id.value)},\"kind\":${q(kind(d.atom))},\"evidenceSpans\":${spans(d.support)},\"countMass\":$mass}"

  private def input(c: Case): String =
    val participants = c.sketch.participants
      .map(p => s"{\"role\":${q(p.role.toString)},\"label\":${q(p.label)}}")
      .mkString("[", ",", "]")
    s"{\"token\":${q(c.token)},\"predicate\":${c.sketch.predicate.map(q).getOrElse("null")}," +
      s"\"participants\":$participants,\"locations\":[${c.sketch.locations.map(q).mkString(",")}]," +
      s"\"times\":[${c.sketch.times.map(q).mkString(",")}] }"

  private def run(c: Case): String =
    val details = AtomProjection.fromUnit(unitFor(c), TurnId.unsafe("projection-witness"))
    s"{\"name\":${q(c.name)},\"input\":${input(c)},\"humanCodedGraphAndLexicalDifferences\":{\"graph\":${q(c.graphDifference)},\"lexical\":${q(c.lexicalDifference)}}," +
      s"\"output\":{\"detailCount\":${details.size},\"details\":[${details.map(detail).mkString(",")}]} }"

  def main(args: Array[String]): Unit =
    println(
      s"{\"schema\":${q(schema)},\"referenceSha\":${q(referenceSha)},\"cases\":[${cases.map(run).mkString(",")}] }"
    )
