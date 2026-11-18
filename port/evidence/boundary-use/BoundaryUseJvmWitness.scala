package storymodel4s.features

import cats.data.NonEmptyVector
import storymodel4s.core.*

/** Record the score and the effective feature use from the same production call. */
object BoundaryUseJvmWitness:
  private val revision = "46f4223e8827313e3b237cd86517eaca73d29189"

  private def obj(fields: (String, String)*): String =
    fields.map((key, value) => "\"" + key + "\":" + value).mkString("{", ",", "}")

  private def names(values: Set[FeatureSpaceId]): String =
    values.toVector.map(_.value).sorted.map(s => "\"" + s + "\"").mkString("[", ",", "]")

  def main(args: Array[String]): Unit =
    val raw = FeatureSpaceId.unsafe("raw")
    val smooth = FeatureSpaceId.unsafe("smooth")
    val place = FeatureSpaceId.unsafe("place")
    val affect = FeatureSpaceId.unsafe("affect")
    val stage = StageId.unsafe("hierarchy")
    val graph = DerivationGraph.empty.add(
      smooth,
      FeatureDerivation.unsafe(
        NonEmptyVector.one(raw), Some(WindowPlan.words(2, 1)), ScalarReducer.Mean.id,
        WeightingPolicy.Uniform, MissingValuePolicy.IgnoreMissing, None, "witness"
      )
    ).toOption.get
    val evidence = BoundaryEvidence(
      FeatureTarget.Boundary(SurfaceUnitId.unsafe("sentence-0")),
      Map(
        BoundarySignal.Semantic -> Estimate.observed(0.8),
        BoundarySignal.Location -> Estimate.observed(1.0),
        BoundarySignal.Affect -> Estimate.Missing(MissingReason.Excluded)
      ),
      Map(
        BoundarySignal.Semantic -> Set(smooth),
        BoundarySignal.Location -> Set(place),
        BoundarySignal.Affect -> Set(affect)
      ),
      level = 1
    )
    val weights = BoundaryBeliefInput(Map(1 -> Map(
      BoundarySignal.Semantic -> 2.0, BoundarySignal.Location -> 1.0,
      BoundarySignal.Affect -> 5.0
    )))
    def run(name: String, ev: BoundaryEvidence, w: BoundaryBeliefInput,
            excluded: Set[FeatureSpaceId] = Set.empty): String =
      val (ledger, score) = FeatureUseLedger.empty.scoreBoundary(w, ev, stage, excluded)
      def warns(space: FeatureSpaceId): Boolean =
        CircularityCheck.dependsOn(Set(space), ledger.inductionUses, graph).nonEmpty
      obj(
        "case" -> ("\"" + name + "\""),
        "rawScore" -> score.map(_.rawScore.toString).getOrElse("null"),
        "entries" -> ledger.size.toString,
        "recorded" -> names(ledger.uses.flatMap(_.spaces).toSet),
        "effective" -> names(ledger.uses.flatMap(_.effective).toSet),
        "warnRaw" -> warns(raw).toString, "warnPlace" -> warns(place).toString,
        "warnAffect" -> warns(affect).toString
      )
    val rows = Vector(
      run("ordinary", evidence, weights),
      run("excluded-smooth", evidence, weights, Set(smooth)),
      run("zero-weight-only", evidence,
        BoundaryBeliefInput(Map(1 -> Map(BoundarySignal.Semantic -> 0.0)))),
      run("missing-level", evidence.copy(level = 2), weights),
      run("observed-zero", evidence.copy(signals = Map(BoundarySignal.Location -> Estimate.observed(0.0))), weights)
    )
    println(obj("referenceSha" -> ("\"" + revision + "\""),
                "rows" -> rows.mkString("[", ",", "]")))
