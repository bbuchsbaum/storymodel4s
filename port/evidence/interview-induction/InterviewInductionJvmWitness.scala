package storymodel4s.interview

import storymodel4s.core.*
import storymodel4s.recall.*

/**
  * Runs production episode clustering and target induction over small, researcher-authored tokens.
  *
  * The emitted line is intentionally a compact measurement receipt: ordinal inputs retain the
  * surface markers and parser-supplied proposition features that continuity consumes, while
  * outputs retain every assignment's cluster and placement basis. It is not participant material
  * or a validation of the lexical rules.
  */
object InterviewInductionJvmWitness:
  private val schema = "storymodel4s/interview-induction-jvm-witness/v1"
  private val referenceSha = "637121645af2a0623b7e4531506e4935aae8c8c9"

  private final case class Input(
      text: String,
      lemmas: Set[String],
      participantLabels: Vector[String],
      locations: Vector[String],
      times: Vector[String]
  )
  private final case class Case(name: String, input: Vector[Input], cue: Cue)

  private val defaultCue = Cue("cue-target", None, Some("cue-target"))
  private val cases = Vector(
    Case(
      "continuity-stay",
      Vector(
        Input("T0.", Set("target"), Vector("P0"), Vector("L0"), Vector("K0")),
        Input("Another time D1.", Set("digression"), Vector("P1"), Vector("L1"), Vector("K1")),
        Input("U2.", Set("stay"), Vector("P2"), Vector("L1"), Vector("K2"))
      ),
      defaultCue
    ),
    Case(
      "continuity-return",
      Vector(
        Input("T0.", Set("target"), Vector("P0"), Vector("L0"), Vector("K0")),
        Input("Another time D1.", Set("digression"), Vector("P1"), Vector("L1"), Vector("K1")),
        Input("U2.", Set("return"), Vector("P2"), Vector("L0"), Vector("K2"))
      ),
      defaultCue
    ),
    Case(
      "unattached",
      Vector(
        Input("T0.", Set("target"), Vector("P0"), Vector("L0"), Vector("K0")),
        Input("Another time D1.", Set("digression"), Vector("P1"), Vector("L1"), Vector("K1")),
        Input("U2.", Set("unattached"), Vector("P2"), Vector("L2"), Vector("K2"))
      ),
      defaultCue
    ),
    Case(
      "ambiguous",
      Vector(
        Input("T0.", Set("target"), Vector("P0"), Vector("L0"), Vector("K0")),
        Input("Another time D1.", Set("digression"), Vector("P1"), Vector("L1"), Vector("K1")),
        Input("U2.", Set("ambiguous"), Vector("P2"), Vector("L0", "L1"), Vector("K2"))
      ),
      defaultCue
    ),
    // There is deliberately no seed. Both marker-opened clusters have one unit, one anchor, and
    // no cue lemma, so they tie for the top production score; stable cluster order selects one.
    Case(
      "top-nonseed-exact-tie",
      Vector(
        Input("Another time C1.", Set("candidate-one"), Vector("P1"), Vector("L1"), Vector("K1")),
        Input("Another time C2.", Set("candidate-two"), Vector("P2"), Vector("L2"), Vector("K2"))
      ),
      Cue("absent-cue", None, None)
    )
  )

  private def q(s: String): String =
    "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\""

  private def strings(xs: Iterable[String]): String = xs.toVector.sorted.map(q).mkString("[", ",", "]")

  private def feature(u: RecallUnit, supplied: Input): String =
    val ps = u.proposition
    s"{\"ordinal\":${u.ordinal},\"text\":${q(u.text)},\"discourseFunction\":${q(u.function.toString)}," +
      s"\"lemmas\":${strings(ps.lemmas)},\"participantLabels\":${strings(supplied.participantLabels)}," +
      s"\"locations\":${strings(ps.locations)},\"times\":${strings(ps.times)}}"

  private def placement(
      u: RecallUnit,
      assignments: Map[RecallUnitId, TargetInduction.ClusterAssignment]
  ): String =
    assignments.get(u.id) match
      case Some(a) =>
        s"{\"ordinal\":${u.ordinal},\"cluster\":${a.cluster},\"placementBasis\":${q(a.basis.toString)}}"
      case None => s"{\"ordinal\":${u.ordinal},\"cluster\":null,\"placementBasis\":null}"

  private def source(text: String): StorySource =
    StorySource.fromText(text).fold(e => throw IllegalArgumentException(e.message), identity)

  private def selectedCluster(
      units: Vector[RecallUnit],
      assignments: Map[RecallUnitId, TargetInduction.ClusterAssignment],
      result: InductionResult
  ): Option[Int] =
    result.target.flatMap(_.support).flatMap { targetSupport =>
      units.find(u => u.span.refs.toVector.exists(targetSupport.refs.toVector.contains))
        .flatMap(u => assignments.get(u.id).map(_.cluster))
    }

  private def graphFor(c: Case): RecallGraph[RecallGraphStatus.Checked] =
    val src = source(c.input.map(_.text).mkString(" "))
    val segmented = RecallSegmenter.segment(src)
    require(
      segmented.ordered.size == c.input.size,
      s"unexpected segmentation for ${c.name}: ${segmented.ordered.map(_.text)}"
    )
    val units = segmented.ordered.zip(c.input).map { case (u, supplied) =>
      val participants = supplied.participantLabels.map(label =>
        SketchParticipant(SketchRole.Agent, None, label)
      )
      u.copy(
        function = DiscourseFunction.EpisodicAssertion,
        proposition = PropositionSketch(
          predicate = Some("event"),
          participants = participants,
          polarity = PolarityTag.Positive,
          modality = ModalityTag.Asserted,
          locations = supplied.locations,
          times = supplied.times,
          sensoryTerms = Vector.empty,
          lemmas = supplied.lemmas
        )
      )
    }
    RecallGraph.validated(segmented.copy(units = units)).fold(
      errors => throw IllegalArgumentException(errors.toString),
      identity
    )

  private def run(c: Case): String =
    val graph = graphFor(c)
    val units = graph.ordered
    val details = units.flatMap(u => AtomProjection.fromUnit(u, TurnId.unsafe("w")))
    val assignments = TargetInduction.clusterAssignments(graph)
    val result = TargetInduction.induce(graph, details, c.cue)
    val selected = selectedCluster(units, assignments, result)
    val alternatives = result.alternatives.flatMap { case (episode, score) =>
      val cluster = episode.id.value.stripPrefix("interview:episode:other").toIntOption
      cluster.map(k => s"{\"cluster\":$k,\"score\":${java.lang.Double.toString(score)}}")
    }
    val alternativeJson = alternatives.mkString(",")
    val inputs = units.zip(c.input).map { case (u, supplied) => feature(u, supplied) }
      .mkString("[", ",", "]")
    val outputs = units.map(u => placement(u, assignments)).mkString("[", ",", "]")
    s"{\"name\":${q(c.name)},\"cue\":${q(c.cue.text)},\"input\":$inputs," +
      s"\"output\":{\"placements\":$outputs,\"selectedCluster\":${selected.map(_.toString).getOrElse("null")}," +
      s"\"alternativeClusters\":[$alternativeJson]}}"

  def main(args: Array[String]): Unit =
    println(
      s"{\"schema\":${q(schema)},\"referenceSha\":${q(referenceSha)}," +
        s"\"cases\":[${cases.map(run).mkString(",")}]}"
    )
