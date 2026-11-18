package storymodel4s.interview

import storymodel4s.core.*
import storymodel4s.recall.*

/** Measures production detail-address distributions using abstract markers and supplied sketches.
  *
  * Why: routing is a distribution-valued result; this receipt retains every actual weight rather
  * than turning an address mode into a label. The strings are synthetic markers, not story or
  * participant text.
  */
object InterviewRoutingJvmWitness:
  private val schema = "storymodel4s/interview-routing-jvm-witness/v1"
  private val referenceSha = "1355e4393bc4290a1e5204708dd3b176f628722f"

  private final case class Input(
      text: String,
      function: DiscourseFunction,
      predicate: String,
      lemmas: Set[String],
      participantLabels: Vector[String],
      locations: Vector[String],
      times: Vector[String]
  )
  private final case class Case(name: String, input: Vector[Input], cue: Cue)

  private val cue = Cue("cue-target", None, Some("cue-target"))
  private val cases = Vector(
    Case(
      "unique-target-no-close-alternative",
      Vector(
        Input(
          "T0.",
          DiscourseFunction.EpisodicAssertion,
          "p-target",
          Set("cue-target"),
          Vector("P0"),
          Vector("L0"),
          Vector("K0")
        )
      ),
      cue
    ),
    Case(
      "other-specific",
      Vector(
        Input(
          "T0.",
          DiscourseFunction.EpisodicAssertion,
          "p-target",
          Set("cue-target"),
          Vector("P0"),
          Vector("L0"),
          Vector("K0")
        ),
        Input(
          "Another time O1.",
          DiscourseFunction.EpisodicAssertion,
          "p-other",
          Set("other"),
          Vector("P1"),
          Vector("L1"),
          Vector("K1")
        )
      ),
      cue
    ),
    Case(
      "unattached",
      Vector(
        Input(
          "T0.",
          DiscourseFunction.EpisodicAssertion,
          "p-target",
          Set("cue-target"),
          Vector("P0"),
          Vector("L0"),
          Vector("K0")
        ),
        Input(
          "Another time D1.",
          DiscourseFunction.EpisodicAssertion,
          "p-digression",
          Set("digression"),
          Vector("P1"),
          Vector("L1"),
          Vector("K1")
        ),
        Input(
          "U2.",
          DiscourseFunction.EpisodicAssertion,
          "p-unattached",
          Set("unattached"),
          Vector("P2"),
          Vector("L2"),
          Vector("K2")
        )
      ),
      cue
    ),
    Case(
      "ambiguous",
      Vector(
        Input(
          "T0.",
          DiscourseFunction.EpisodicAssertion,
          "p-target",
          Set("cue-target"),
          Vector("P0"),
          Vector("L0"),
          Vector("K0")
        ),
        Input(
          "Another time D1.",
          DiscourseFunction.EpisodicAssertion,
          "p-digression",
          Set("digression"),
          Vector("P1"),
          Vector("L1"),
          Vector("K1")
        ),
        Input(
          "A2.",
          DiscourseFunction.EpisodicAssertion,
          "p-ambiguous",
          Set("ambiguous"),
          Vector("P2"),
          Vector("L0", "L1"),
          Vector("K2")
        )
      ),
      cue
    ),
    Case(
      "habitual",
      Vector(
        Input(
          "Always H0.",
          DiscourseFunction.EpisodicAssertion,
          "p-habitual",
          Set("habitual"),
          Vector("P0"),
          Vector.empty,
          Vector.empty
        )
      ),
      cue
    ),
    Case(
      "general-fact",
      Vector(
        Input(
          "G0 is a city.",
          DiscourseFunction.EpisodicAssertion,
          "p-general",
          Set("general"),
          Vector("P0"),
          Vector.empty,
          Vector.empty
        )
      ),
      cue
    ),
    Case(
      "discourse-and-uninterpretable",
      Vector(
        Input(
          "M0.",
          DiscourseFunction.SourceMonitoring,
          "p-discourse",
          Set("monitoring"),
          Vector("P0"),
          Vector.empty,
          Vector.empty
        ),
        Input(
          "X1.",
          DiscourseFunction.Uninterpretable,
          "p-uninterpretable",
          Set("uninterpretable"),
          Vector("P1"),
          Vector.empty,
          Vector.empty
        )
      ),
      cue
    )
  )

  private def q(s: String): String =
    "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\""

  private def strings(xs: Iterable[String]): String =
    xs.toVector.sorted.map(q).mkString("[", ",", "]")

  private def source(text: String): StorySource =
    StorySource.fromText(text).fold(e => throw IllegalArgumentException(e.message), identity)

  private def graphFor(c: Case): RecallGraph[RecallGraphStatus.Checked] =
    val src = source(c.input.map(_.text).mkString(" "))
    val segmented = RecallSegmenter.segment(src)
    require(segmented.ordered.size == c.input.size, s"unexpected segmentation for ${c.name}")
    val units = segmented.ordered.zip(c.input).map { case (u, supplied) =>
      val participants =
        supplied.participantLabels.map(label => SketchParticipant(SketchRole.Agent, None, label))
      u.copy(
        function = supplied.function,
        proposition = PropositionSketch(
          predicate = Some(supplied.predicate),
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
    RecallGraph
      .validated(segmented.copy(units = units))
      .fold(
        errors => throw IllegalArgumentException(errors.toString),
        identity
      )

  private def inputJson(u: RecallUnit): String =
    val p = u.proposition
    s"{\"ordinal\":${u.ordinal},\"text\":${q(u.text)},\"function\":${q(u.function.toString)}," +
      s"\"proposition\":{\"predicate\":${q(p.predicate.getOrElse(""))},\"lemmas\":${strings(p.lemmas)}," +
      s"\"participantLabels\":${strings(p.participants.map(_.label))},\"locations\":${strings(p.locations)}," +
      s"\"times\":${strings(p.times)}}}"

  private def addressJson(address: MemoryAddress): String = address match
    case MemoryAddress.Episode(id, scope) =>
      s"{\"kind\":\"Episode\",\"episodeId\":${q(id.value)},\"scope\":${q(scope.toString)}}"
    case MemoryAddress.PersonalKnowledge(kind) =>
      s"{\"kind\":\"PersonalKnowledge\",\"personalKnowledgeKind\":${q(kind.toString)}}"
    case MemoryAddress.GeneralKnowledge    => "{\"kind\":\"GeneralKnowledge\"}"
    case MemoryAddress.Discourse(function) =>
      s"{\"kind\":\"Discourse\",\"function\":${q(function.toString)}}"
    case MemoryAddress.Unresolved => "{\"kind\":\"Unresolved\"}"

  private def distributionJson(d: Distribution[MemoryAddress]): String =
    d.toVector
      .map { case (address, mass) =>
        s"{\"address\":${addressJson(address)},\"mass\":${java.lang.Double.toString(mass)}}"
      }
      .mkString("[", ",", "]")

  private def outputJson(
      units: Vector[RecallUnit],
      details: Vector[Detail],
      result: InductionResult
  ): String =
    val rows = units.map { u =>
      val distributions = details.filter(_.sourceUnit == u.id).map { d =>
        result.addresses.getOrElse(
          d.id,
          throw IllegalStateException(s"no address for ${d.id.value}")
        )
      }
      val first = distributions.headOption.getOrElse(
        throw IllegalStateException(s"no generated details for ordinal ${u.ordinal}")
      )
      require(
        distributions.forall(_ == first),
        s"non-identical atom routing for ordinal ${u.ordinal}"
      )
      s"{\"ordinal\":${u.ordinal},\"detailCount\":${distributions.size}," +
        s"\"addressDistribution\":${distributionJson(first)}}"
    }
    rows.mkString("[", ",", "]")

  private def run(c: Case): String =
    val graph = graphFor(c)
    val units = graph.ordered
    val details = units.flatMap(u => AtomProjection.fromUnit(u, TurnId.unsafe("routing-witness")))
    val result = TargetInduction.induce(graph, details, c.cue)
    require(
      result.repetitions.isEmpty,
      s"unexpected repetitions for ${c.name}: ${result.repetitions}"
    )
    s"{\"name\":${q(c.name)},\"cue\":${q(c.cue.text)},\"input\":[${units.map(inputJson).mkString(",")}]," +
      s"\"output\":${outputJson(units, details, result)}}"

  def main(args: Array[String]): Unit =
    println(
      s"{\"schema\":${q(schema)},\"referenceSha\":${q(referenceSha)},\"cases\":[${cases.map(run).mkString(",")}]}"
    )
