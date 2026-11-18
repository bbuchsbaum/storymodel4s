package storymodel4s.fixtures.wog

import storymodel4s.core.*
import storymodel4s.features.{Estimate, MissingReason}
import storymodel4s.story.*

/**
  * Executes `DiscourseTrajectory.derive` against the admitted fixture and two bounded variants.
  *
  * Output deliberately contains only stable identifiers, enum labels, sentence ordinals, and
  * measurements; it never emits fixture text.
  */
object DiscourseTrajectoryJvmWitness:
  private val schema = "storymodel4s/discourse-trajectory-jvm-witness/v1"
  private val referenceSha = "491b3a1fff88a4bb9f5f951d1f328490ef47018a"

  private def quote(value: String): String =
    "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  private def field(name: String, value: String): String = quote(name) + ":" + value

  private def step(trajectory: DiscourseTrajectory, from: SituationId): FlowStep =
    trajectory.stepFrom(from).getOrElse(sys.error(s"missing trajectory step from ${from.value}"))

  private def turnoverJson(estimate: ScoreEstimate): String = estimate match
    case Estimate.Observed(value, _) => s"{\"kind\":\"observed\",\"value\":$value}"
    case Estimate.Missing(reason)    => s"{\"kind\":\"missing\",\"reason\":${quote(reason.toString)}}"
    case Estimate.Ineligible         => "{\"kind\":\"ineligible\"}"

  private def transitionJson(step: FlowStep): String =
    Vector(
      field("from", quote(step.from.value)),
      field("to", quote(step.to.value)),
      field("worldTimeContext", step.worldTimeContext.map(c => quote(c.value)).getOrElse("null")),
      field("transition", quote(step.worldTime.value.toString)),
      field("contextChange", step.contextChange.toString)
    ).mkString("{", ",", "}")

  def main(args: Array[String]): Unit =
    val graph = WarOfTheGhostsModel.graph
    val hierarchy = WarOfTheGhostsModel.hierarchy
    val atlas = WarOfTheGhostsModel.atlas
    val direct = DiscourseTrajectory.derive(graph, hierarchy, atlas)
      .fold(e => throw IllegalArgumentException(e.message), identity)

    // This pair has the expanded casts {ym2, canoe, young-men} and {ym1, young-men}.
    // Thus Jaccard is 1/4 and production turnover (1 - Jaccard) is 3/4.
    val castStep = step(direct, WarOfTheGhostsModel.S.ym2EntersCanoe)
    require(castStep.to == WarOfTheGhostsModel.S.ym1GoesHome)
    require(castStep.entityTurnover == Estimate.observed(0.75))

    val incomplete = DiscourseTrajectory
      .derive(graph, hierarchy, atlas, castResolved = _ != WarOfTheGhostsModel.S.ym1GoesHome)
      .fold(e => throw IllegalArgumentException(e.message), identity)
    val incompleteCastStep = step(incomplete, WarOfTheGhostsModel.S.ym2EntersCanoe)
    require(incompleteCastStep.entityTurnover == Estimate.Missing(MissingReason.InputUnresolved))

    // Fixture order is let-us-go-home then reported-shot, but its canonical speech-local edge is
    // reported-shot Before let-us-go-home. `derive` therefore finds the reverse edge and reports
    // its converse, After, as a backward jump in speech-warriors-3 rather than in the root world.
    val reverseStep = step(direct, WarOfTheGhostsModel.S.letUsGoHome)
    require(reverseStep.to == WarOfTheGhostsModel.S.reportedShot)
    require(reverseStep.worldTimeContext.contains(WarOfTheGhostsModel.C.speechWarriors3))
    require(reverseStep.worldTime.value == WorldTimeTransition.JumpBackward(None))

    // Synthetic hierarchy-only variant: the boundary is after the destination's *own* sentence.
    // `derive` selects it because the unit begins before the destination's mid-sentence anchor.
    val destinationSentence = atlas.sentences(30)
    val ownSentenceBoundary = hierarchy.boundaryBeliefs.find(_.afterUnit == atlas.sentences(29).id)
      .getOrElse(sys.error("missing fixture boundary after sentence 29"))
      .copy(afterUnit = destinationSentence.id)
    val boundaryVariant = hierarchy.copy(boundaryBeliefs = hierarchy.boundaryBeliefs :+ ownSentenceBoundary)
    val boundaryTrajectory = DiscourseTrajectory.derive(graph, boundaryVariant, atlas)
      .fold(e => throw IllegalArgumentException(e.message), identity)
    val boundaryStep = step(boundaryTrajectory, WarOfTheGhostsModel.S.carryIntoCanoe)
    require(boundaryStep.to == WarOfTheGhostsModel.S.warriorsSayGoHome)
    require(boundaryStep.boundaryBeliefs.exists(_.afterUnit == destinationSentence.id))

    val output = Vector(
      field("schema", quote(schema)),
      field("referenceSha", quote(referenceSha)),
      field("case", quote("expanded-cast-jaccard")),
      field("from", quote(castStep.from.value)),
      field("to", quote(castStep.to.value)),
      field("jaccard", "0.25"),
      field("turnover", turnoverJson(castStep.entityTurnover)),
      field("incompleteCastTurnover", turnoverJson(incompleteCastStep.entityTurnover)),
      field("reverseTemporal", transitionJson(reverseStep)),
      field("boundaryOwnDestinationSentence", quote(destinationSentence.id.toString)),
      field("boundaryOwnDestinationSentenceIncluded", "true"),
      field("boundaryFrom", quote(boundaryStep.from.value)),
      field("boundaryTo", quote(boundaryStep.to.value))
    ).mkString("{", ",", "}")
    println(output)
