// Copy to embed-grakern/src/test/scala/storymodel4s/embed/grakern/OracleProbe.scala in a
// standalone checkout at sourceRevision, then run the command in wl-grakern-jvm.json.
package storymodel4s.embed.grakern

import storymodel4s.embed.{SensitiveKeyProvider, Sensitivity}
import storymodel4s.features.Estimate
import storymodel4s.proposition.*
import storymodel4s.proposition.CheckState.Checked

object OracleProbe:
  import Charts.*

  private def empty = checked(PropositionChart.empty)

  private def leaves(number: BigDecimal, unknown: Boolean): PropositionChart[Checked] =
    val p = ConceptId.unsafe("p"); val a = ConceptId.unsafe("a")
    val location: ConceptTarget =
      if unknown then ConceptTarget.Unknown else ConceptTarget.Literal(LiteralValue.Text("harbour"))
    checked(
      PropositionChart.unchecked(
        Some(p),
        Map(p -> Concept.predicate("count"), a -> Concept.entity("canoe")),
        Vector(
          PropositionRelation(p, RoleAssignment.arg(0), ConceptTarget.Node(a)),
          PropositionRelation(
            p,
            RoleAssignment.named("quant"),
            ConceptTarget.Literal(LiteralValue.Number(number))
          ),
          PropositionRelation(p, RoleAssignment.named("location"), location)
        ),
        polarity = Map(p -> Polarity.Positive)
      )
    )

  private def orientationChanged: PropositionChart[Checked] =
    val p = ConceptId.unsafe("p"); val a = ConceptId.unsafe("a"); val b = ConceptId.unsafe("b")
    checked(
      PropositionChart.unchecked(
        Some(p),
        Map(
          p -> Concept.predicate("find"),
          a -> Concept.entity("anna"),
          b -> Concept.entity("brother")
        ),
        Vector(
          PropositionRelation(a, RoleAssignment.arg(0), ConceptTarget.Node(p)),
          PropositionRelation(p, RoleAssignment.arg(1), ConceptTarget.Node(b))
        ),
        polarity = Map(p -> Polarity.Positive)
      )
    )

  private def multiplicity(third: String): PropositionChart[Checked] =
    checked(
      PropositionChart.unchecked(
        None,
        Map(
          ConceptId.unsafe("a") -> Concept.entity("same"),
          ConceptId.unsafe("b") -> Concept.entity("same"),
          ConceptId.unsafe("c") -> Concept.entity(third)
        ),
        Vector.empty
      )
    )

  private def kernel(rounds: Int, q: PropositionChart[Checked], s: PropositionChart[Checked]) =
    for
      program <- StructuralProgram.of(rounds).left.map(_.message)
      prepared <- PreparedSources.of(program, Vector(s)).left.map(_.message)
      row <- prepared.kernelRow(q).left.map(_.message)
      value <- row.values.headOption.toRight("no source kernel value")
    yield value

  private def distance(rounds: Int, q: PropositionChart[Checked], s: PropositionChart[Checked]) =
    for
      context <- StructuralReceiptContext
        .of(Sensitivity.Public, Sensitivity.Public, SensitiveKeyProvider.none)
        .left
        .map(_.message)
      prepared <- GrakernStructuralDistance.prepare(Vector(s), context, rounds).left.map(_.message)
      value <- prepared(PropositionEvidence.hand(q), PropositionEvidence.hand(s)) match
        case Estimate.Observed(v, _) => Right(v)
        case other                   => Left(s"expected observed distance, got $other")
    yield value

  private def render(value: Either[String, Double]) =
    value.fold(e => s"{\"error\":\"$e\"}", v => f"$v%.17g")

  def main(args: Array[String]): Unit =
    val straight = transitive("find", "anna", "brother")
    val rows = Vector(
      "empty_empty" -> (kernel(2, empty, empty), distance(2, empty, empty)),
      "identity_r0" -> (kernel(0, straight, straight), distance(0, straight, straight)),
      "identity_r1" -> (kernel(1, straight, straight), distance(1, straight, straight)),
      "identity_r2" -> (kernel(2, straight, straight), distance(2, straight, straight)),
      "identity_r3" -> (kernel(3, straight, straight), distance(3, straight, straight)),
      "arg_filler_swap_r2" -> (
        kernel(2, straight, transitive("find", "brother", "anna")),
        distance(2, straight, transitive("find", "brother", "anna"))
      ),
      "source_orientation_change_r2" -> (
        kernel(2, straight, orientationChanged),
        distance(2, straight, orientationChanged)
      ),
      "unrelated_r2" -> (
        kernel(2, straight, transitive("hear", "anna", "scream")),
        distance(2, straight, transitive("hear", "anna", "scream"))
      ),
      "number_change_r2" -> (
        kernel(2, leaves(5, true), leaves(6, true)),
        distance(2, leaves(5, true), leaves(6, true))
      ),
      "unknown_to_literal_r2" -> (
        kernel(2, leaves(5, true), leaves(5, false)),
        distance(2, leaves(5, true), leaves(5, false))
      ),
      "novel_query_r2" -> (
        kernel(2, transitive("invent", "zeta", "quux"), straight),
        distance(2, transitive("invent", "zeta", "quux"), straight)
      ),
      "multiplicity_r0" -> (
        kernel(0, multiplicity("same"), multiplicity("other")),
        distance(0, multiplicity("same"), multiplicity("other"))
      ),
      "multiplicity_r1" -> (
        kernel(1, multiplicity("same"), multiplicity("other")),
        distance(1, multiplicity("same"), multiplicity("other"))
      ),
      "multiplicity_r2" -> (
        kernel(2, multiplicity("same"), multiplicity("other")),
        distance(2, multiplicity("same"), multiplicity("other"))
      )
    )
    println(
      rows
        .map { case (name, (k, d)) =>
          s"\"$name\":{\"kernel\":${render(k)},\"distance\":${render(d)}}"
        }
        .mkString("{", ",", "}")
    )
