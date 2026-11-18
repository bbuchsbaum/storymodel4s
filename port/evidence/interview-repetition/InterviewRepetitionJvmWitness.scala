package storymodel4s.interview

import storymodel4s.core.*
import storymodel4s.recall.*

/** Emits production repetition-routing receipts for abstract, non-participant tokens.
  *
  * Why: a repetition must identify the first detail of the actual earlier unit, not merely state
  * that two units have similar words.
  */
object InterviewRepetitionJvmWitness:
  private val schema = "storymodel4s/interview-repetition-jvm-witness/v1"
  private val referenceSha = "20c99749d3625a7a7246527b9407d3553fc39ed7"
  private val repetitionThreshold = 0.75

  private final case class Input(
      text: String,
      predicate: String,
      lemmas: Set[String],
      marker: String,
      location: String
  )
  private final case class Case(name: String, input: Vector[Input])

  private val cases = Vector(
    Case(
      "comparable-positive",
      Vector(
        Input(
          "Alpha marker A0 at locus zero.",
          "act",
          Set("alpha", "shared", "anchor"),
          "A0",
          "locus zero"
        ),
        Input(
          "Alpha marker B1 at locus one.",
          "act",
          Set("alpha", "shared", "anchor"),
          "B1",
          "locus one"
        )
      )
    ),
    Case(
      "changed-predicate-control",
      Vector(
        Input(
          "Predicate marker A0 at predicate zero.",
          "act",
          Set("predicate", "shared", "anchor"),
          "A0",
          "predicate zero"
        ),
        Input(
          "Predicate marker B1 at predicate one.",
          "different-act",
          Set("predicate", "shared", "anchor"),
          "B1",
          "predicate one"
        )
      )
    ),
    Case(
      "below-threshold-control",
      Vector(
        Input(
          "Threshold marker A0 at threshold zero.",
          "act",
          Set("threshold", "shared", "anchor"),
          "A0",
          "threshold zero"
        ),
        Input(
          "Threshold marker B1 at threshold one.",
          "act",
          Set("threshold", "different", "tail"),
          "B1",
          "threshold one"
        )
      )
    )
  )

  private def q(s: String): String =
    "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\""

  private def strings(xs: Iterable[String]): String = xs.toVector.sorted.map(q).mkString("[", ",", "]")
  private def number(d: Double): String = java.lang.Double.toString(d)

  private def source(text: String): StorySource =
    StorySource.fromText(text).fold(e => throw IllegalArgumentException(e.message), identity)

  private def graphFor(c: Case): RecallGraph[RecallGraphStatus.Checked] =
    val segmented = RecallSegmenter.segment(source(c.input.map(_.text).mkString(" ")))
    require(
      segmented.ordered.size == c.input.size,
      s"unexpected segmentation for ${c.name}: ${segmented.ordered.map(_.text)}"
    )
    val units = segmented.ordered.zip(c.input).map { case (u, in) =>
      u.copy(
        function = DiscourseFunction.EpisodicAssertion,
        proposition = PropositionSketch(
          predicate = Some(in.predicate),
          participants = Vector.empty,
          polarity = PolarityTag.Positive,
          modality = ModalityTag.Asserted,
          locations = Vector(in.location),
          times = Vector.empty,
          sensoryTerms = Vector.empty,
          lemmas = in.lemmas
        )
      )
    }
    RecallGraph.validated(segmented.copy(units = units)).fold(
      errors => throw IllegalArgumentException(errors.toString),
      identity
    )

  private def atomKind(d: Detail): String = d.atom match
    case DetailAtom.EventOccurrence(_)       => "EventOccurrence"
    case DetailAtom.SpatialFact(_)           => "SpatialFact"
    case DetailAtom.ParticipantFact(_, _, _) => "ParticipantFact"
    case other => other.toString.takeWhile(_ != '(')

  private def repetitionOrder(d: Detail): Int = d.atom match
    case DetailAtom.SpatialFact(_)     => 0
    case DetailAtom.EventOccurrence(_) => 1
    case _                             => 2

  private def semanticValue(d: Detail, u: RecallUnit): String = d.atom match
    case DetailAtom.EventOccurrence(_)                 => u.proposition.predicate.getOrElse("")
    case DetailAtom.SpatialFact(SpatialClaim.AtLocation(_, place)) => place.value
    case other => other.toString

  private def repetitionTarget(
      d: Detail,
      repetitions: Map[DetailId, DetailId],
      detailPositions: Map[DetailId, (Int, Int)]
  ): String =
    repetitions.get(d.id) match
      case None => "null"
      case Some(id) =>
        val (unitZero, detailZero) = detailPositions(id)
        s"{\"detailId\":${q(id.value)},\"unitOrdinalZeroBased\":$unitZero," +
          s"\"unitOrdinalOneBased\":${unitZero + 1},\"detailOrdinalZeroBased\":$detailZero," +
          s"\"detailOrdinalOneBased\":${detailZero + 1}}"

  private def observedRepetitionMass(d: Detail, result: InductionResult): String =
    result.addresses(d.id).toVector.collectFirst {
      case (MemoryAddress.Discourse(InterviewDiscourseFunction.Repetition(_)), mass) => mass
    }.map(number).getOrElse("null")

  private def run(c: Case): String =
    val graph = graphFor(c)
    val units = graph.ordered
    // The new spatial fact is deliberately first, so the receipt distinguishes it from the shared
    // event occurrence; production will still target the first earlier detail.
    val details = units.flatMap(u =>
      AtomProjection.fromUnit(u, TurnId.unsafe("repetition-witness")).sortBy(repetitionOrder)
    )
    val byUnit = details.groupBy(_.sourceUnit)
    require(byUnit.values.forall(_.size == 2), s"expected two details per unit in ${c.name}")
    val config = InductionConfig.of(repetitionThreshold = repetitionThreshold).fold(
      e => throw IllegalArgumentException(e.message),
      identity
    )
    val result = TargetInduction.induce(graph, details, Cue("absent", None, None), config)
    val earlier = byUnit(units.head.id)
    val later = byUnit(units(1).id)
    require(atomKind(earlier.head) == "SpatialFact" && atomKind(earlier(1)) == "EventOccurrence")
    require(atomKind(later.head) == "SpatialFact" && atomKind(later(1)) == "EventOccurrence")
    c.name match
      case "comparable-positive" =>
        require(
          later.forall(d => result.repetitions.get(d.id).contains(earlier.head.id)),
          "production did not route both later details to the first earlier detail"
        )
        require(
          later.forall(d => observedRepetitionMass(d, result) == "0.9"),
          "production did not retain repetition discourse mass 0.9"
        )
      case _ =>
        require(
          later.forall(d => !result.repetitions.contains(d.id)),
          s"unexpected repetition in ${c.name}"
        )
    val positions = units.zipWithIndex.flatMap { case (u, unitOrdinal) =>
      byUnit(u.id).zipWithIndex.map { case (d, detailOrdinal) =>
        d.id -> (unitOrdinal, detailOrdinal)
      }
    }.toMap
    val inputs = units.zip(c.input).map { case (u, in) =>
      s"{\"unitId\":${q(u.id.value)},\"unitOrdinalZeroBased\":${u.ordinal}," +
        s"\"unitOrdinalOneBased\":${u.ordinal + 1},\"text\":${q(u.text)}," +
        s"\"function\":${q(u.function.toString)},\"predicate\":${q(in.predicate)}," +
        s"\"lemmas\":${strings(in.lemmas)},\"lexicalMarker\":${q(in.marker)}}"
    }.mkString("[", ",", "]")
    val outputs = units.flatMap { u =>
      byUnit(u.id).zipWithIndex.map { case (d, detailOrdinal) =>
        s"{\"unitId\":${q(u.id.value)},\"unitOrdinalZeroBased\":${u.ordinal}," +
          s"\"unitOrdinalOneBased\":${u.ordinal + 1},\"detailId\":${q(d.id.value)}," +
          s"\"detailOrdinalZeroBased\":$detailOrdinal,\"detailOrdinalOneBased\":${detailOrdinal + 1}," +
          s"\"detailKind\":${q(atomKind(d))},\"semanticValue\":${q(semanticValue(d, u))}," +
          s"\"repetitionTarget\":${repetitionTarget(d, result.repetitions, positions)}," +
          s"\"observedRepetitionMass\":${observedRepetitionMass(d, result)}}"
      }
    }.mkString("[", ",", "]")
    s"{\"name\":${q(c.name)},\"input\":$inputs,\"output\":$outputs}"

  def main(args: Array[String]): Unit =
    println(
      s"{\"schema\":${q(schema)},\"referenceSha\":${q(referenceSha)}," +
        s"\"repetitionThreshold\":${number(repetitionThreshold)},\"cases\":[${cases.map(run).mkString(",")}] }"
    )
