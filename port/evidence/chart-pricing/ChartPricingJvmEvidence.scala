package storymodel4s.proposition

import storymodel4s.align.*
import storymodel4s.features.Estimate
import storymodel4s.proposition.CheckState.Checked
import storymodel4s.recall.RecallUnit

/** Emits the historical and order-free chart-pricing oracle from checked synthetic charts.
  *
  * Copy this file into `align/src/test/scala/storymodel4s/proposition/` in the pinned clone.  Its
  * package grants access to the order-free comparison core; its use of AnnaFixture exercises the
  * real source-member reduction and ModeGate paths rather than reimplementing either one.
  */
object ChartPricingJvmEvidence:
  import AnnaFixture.*

  private def checked(u: PropositionChart[CheckState.Unchecked]): PropositionChart[Checked] =
    ChartValidator.check(u).fold(e => throw new IllegalArgumentException(e.toString), identity)

  private def relation(from: ConceptId, argument: Int, to: ConceptId) =
    PropositionRelation(from, RoleAssignment.arg(argument), ConceptTarget.Node(to))

  private val p = ConceptId.unsafe("p")
  private val a = ConceptId.unsafe("a")
  private val b = ConceptId.unsafe("b")

  private def find(agent: String, patient: String, polarity: Polarity = Polarity.Positive) =
    checked(
      PropositionChart.unchecked(
        Some(p),
        Map(p -> Concept.predicate("find"), a -> Concept.entity(agent), b -> Concept.entity(patient)),
        Vector(relation(p, 0, a), relation(p, 1, b)),
        polarity = Map(p -> polarity)
      )
    )

  private def twin(xName: String, yName: String) =
    val x = ConceptId.unsafe(xName)
    val y = ConceptId.unsafe(yName)
    checked(
      PropositionChart.unchecked(
        Some(x),
        Map(
          x -> Concept.predicate("find"),
          y -> Concept.predicate("find"),
          a -> Concept.entity("anna"),
          b -> Concept.entity("brother")
        ),
        Vector(relation(x, 0, a), relation(x, 1, b), relation(y, 0, a), relation(y, 1, b)),
        polarity = Map(x -> Polarity.Positive, y -> Polarity.Negative)
      )
    )

  /** Same lemma and arguments, but the two candidate heads carry different single gates. */
  private def tie(xName: String, yName: String) =
    val x = ConceptId.unsafe(xName)
    val y = ConceptId.unsafe(yName)
    val s = ConceptId.unsafe("s")
    checked(
      PropositionChart.unchecked(
        Some(x),
        Map(
          x -> Concept.predicate("find"),
          y -> Concept.predicate("find"),
          s -> Concept.predicate("say"),
          a -> Concept.entity("anna"),
          b -> Concept.entity("brother")
        ),
        Vector(
          relation(x, 0, a),
          relation(x, 1, b),
          relation(y, 0, a),
          relation(y, 1, b),
          relation(s, 0, a)
        ),
        polarity = Map(x -> Polarity.Negative, y -> Polarity.Positive, s -> Polarity.Positive),
        embedded = Vector(EmbeddedProposition(s, EmbeddingKind.Speech, y))
      )
    )

  private val straight = find("anna", "brother")
  private val reversed = find("brother", "anna")
  private val negated = find("anna", "brother", Polarity.Negative)
  private val twin12 = twin("a1", "a2")
  private val twin21 = twin("a2", "a1")
  private val tie12 = tie("a1", "a2")
  private val tie21 = tie("a2", "a1")
  private val charts = Vector(
    "straight" -> straight,
    "reversed" -> reversed,
    "negated" -> negated,
    "twin-a1-a2" -> twin12,
    "twin-a2-a1" -> twin21,
    "tie-a1-a2" -> tie12,
    "tie-a2-a1" -> tie21
  )

  private def quote(s: String): String =
    "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  private def role(r: RoleAssignment): String =
    val normalized = r.normalizedRole.fold("null")(x => quote(x.toString))
    s"{\"source\":${quote(r.source.render)},\"normalized\":$normalized}"

  private def target(t: ConceptTarget): String = t match
    case ConceptTarget.Node(id)     => s"{\"node\":${quote(id.value)}}"
    case ConceptTarget.Literal(lit) => s"{\"literal\":${quote(lit.render)}}"
    case ConceptTarget.Unknown      => "{\"unknown\":true}"

  private def input(name: String, chart: PropositionChart[Checked]): String =
    val concepts = chart.conceptIds.sortBy(_.value).map { id =>
      val c = chart.concepts(id)
      s"{\"id\":${quote(id.value)},\"kind\":${quote(c.kind.toString)},\"lemma\":${quote(c.lemma.value)},\"polarity\":${quote(chart.polarityOf(id).toString)},\"embedding\":[${chart.embeddingKinds(id).toVector.sortBy(_.toString).map(x => quote(x.toString)).mkString(",")}] }"
    }
    val relations = chart.relations.map { r =>
      s"{\"from\":${quote(r.from.value)},\"role\":${role(r.role)},\"to\":${target(r.to)}}"
    }
    s"{\"id\":${quote(name)},\"concepts\":[${concepts.mkString(",")}],\"relations\":[${relations.mkString(",")}]}"

  private def gates(readings: Set[GateReading]): String =
    readings.toVector.sortBy(x => (x.roleReversal, x.polarityConflict, x.embeddingConflict)).map { x =>
      s"{\"roleReversal\":${x.roleReversal},\"polarityConflict\":${x.polarityConflict},\"embeddingConflict\":${x.embeddingConflict},\"gated\":${x.gated}}"
    }.mkString("[", ",", "]")

  private def report(
      mode: String,
      left: String,
      right: String,
      r: CoreReport[ConceptId, ConceptId]
  ): String =
    val certain = r.certain
    val pairs = r.matched.map((x, y) => s"[${quote(x.value)},${quote(y.value)}]").mkString("[", ",", "]")
    val score = CompareCore.structuralScore(r.conceptMatch, r.argumentMatch, r.partialityPenalty)
    s"{\"mode\":${quote(mode)},\"left\":${quote(left)},\"right\":${quote(right)},\"conceptMatch\":${r.conceptMatch},\"argumentMatch\":${r.argumentMatch},\"partialityPenalty\":${r.partialityPenalty},\"structuralScore\":$score,\"matchedPredicates\":$pairs,\"gateReadings\":${gates(r.gateReadings)},\"roleReversal\":${certain.roleReversal},\"polarityConflict\":${certain.polarityConflict},\"embeddingConflict\":${certain.embeddingConflict},\"gated\":${certain.gated},\"distance\":${1.0 - score}}"

  private def comparison(mode: TiePolicy, left: String, a: PropositionChart[Checked], right: String, b: PropositionChart[Checked]): String =
    report(mode.toString, left, right, CompareCore.compare(new ChartView(a), new ChartView(b), mode))

  private def estimate(e: Estimate[Double]): String = e match
    case Estimate.Observed(value, _) => s"{\"status\":\"observed\",\"value\":$value}"
    case Estimate.Missing(reason)    => s"{\"status\":\"missing\",\"reason\":${quote(reason.toString)}}"
    case Estimate.Ineligible         => "{\"status\":\"ineligible\"}"

  private def reduction(name: String, unit: RecallUnit, node: NodeSummary, source: SourceView): String =
    val r = ChartDistance.reduction(unit, node, source)
    val receipt = r.receipt
    val members = receipt.members.map(m => s"{\"member\":${quote(m.member.key)},\"estimate\":${estimate(m.estimate)}}")
    val excluded = receipt.excludedMembers.map { m =>
      val cs = m.contradictions.toVector.sortBy(_.toString).map(x => quote(x.toString)).mkString("[", ",", "]")
      s"{\"member\":${quote(m.member.key)},\"contradictions\":$cs}"
    }
    val c = receipt.sourceChartCoverage
    val observed = receipt.observedEstimateCoverage
    s"{\"target\":${quote(name)},\"leafOrder\":[${source.structuralMembers(node.ref).map(x => quote(x.ref.key)).mkString(",")}],\"estimate\":${estimate(r.estimate)},\"sourceChartCoverage\":{\"level\":${c.level},\"withEvidence\":${c.membersWithEvidence},\"members\":${c.members}},\"observedEstimateCoverage\":{\"eligible\":${observed.eligible},\"observed\":${observed.observed}},\"members\":[${members.mkString(",")}],\"excluded\":[${excluded.mkString(",")}] }"

  private def gate(name: String, unit: RecallUnit, node: NodeSummary, source: SourceView): String =
    val a = ModeGate.assess(unit, node, source)
    val cs = a.contradictions.map(x => quote(x.toString)).mkString("[", ",", "]")
    val facets = a.facets.toVector.sortBy(_.toString).map(x => quote(x.toString)).mkString("[", ",", "]")
    val modes = a.modes.map(x => quote(x.toString)).mkString("[", ",", "]")
    s"{\"target\":${quote(name)},\"contradictions\":$cs,\"faithful\":${a.faithful},\"facets\":$facets,\"modes\":$modes}"

  def main(args: Array[String]): Unit =
    val charted = InMemorySourceView(
      view.nodes.map(n => n.copy(evidence = Map(e4 -> PropositionEvidence.hand(straight), e5 -> PropositionEvidence.hand(reversed)).get(n.ref))),
      view.edges,
      view.worldOrder,
      view.scoringLength
    )
    val unit = u2.copy(evidence = Some(PropositionEvidence.hand(straight)))
    val pairs = Vector(
      ("straight", straight, "straight", straight),
      ("straight", straight, "reversed", reversed),
      ("straight", straight, "negated", negated),
      ("straight", straight, "twin-a1-a2", twin12),
      ("straight", straight, "twin-a2-a1", twin21),
      ("straight", straight, "tie-a1-a2", tie12),
      ("straight", straight, "tie-a2-a1", tie21)
    )
    val comparisons = pairs.flatMap((left, a, right, b) => Vector(
      comparison(TiePolicy.Historical, left, a, right, b),
      comparison(TiePolicy.OrderFree, left, a, right, b)
    ))
    val e5Node = charted.node(e5).get
    val sc2Node = charted.node(sc2).get
    val inputs = charts.map(input).mkString(",")
    val reductions = Vector(
      reduction("e5-find", unit, e5Node, charted),
      reduction("sc2-discovery", unit, sc2Node, charted)
    ).mkString(",")
    val gates = Vector(
      gate("e5-find", unit, e5Node, charted),
      gate("sc2-discovery", unit, sc2Node, charted)
    ).mkString(",")
    println(
      s"{\"schema\":\"chart-pricing-jvm-oracle/v1\",\"sourceRevision\":\"bb91417c6\",\"inputs\":[$inputs],\"comparisons\":[${comparisons.mkString(",")}],\"reductions\":[$reductions],\"gates\":[$gates]}"
    )
