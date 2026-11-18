package storymodel4s.features

import cats.data.NonEmptyVector
import storymodel4s.core.*

/** Compare direct and transitive queries on a diamond with a separate dependent branch. */
object FeatureLineageJvmWitness:
  private val revision = "c894bdcb278dce070e1ebbbd5a671e29b2bfc519"

  private def quote(value: String): String =
    "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  private def obj(fields: (String, String)*): String =
    fields.map((name, value) => quote(name) + ":" + value).mkString("{", ",", "}")

  private def names(values: Iterable[FeatureSpaceId]): String =
    values.toVector.map(_.value).sorted.map(quote).mkString("[", ",", "]")

  private def derivation(inputs: FeatureSpaceId*): FeatureDerivation =
    FeatureDerivation.unsafe(
      NonEmptyVector.fromVectorUnsafe(inputs.toVector),
      None,
      ReducerId.unsafe("mean"),
      WeightingPolicy.Uniform,
      MissingValuePolicy.IgnoreMissing,
      None,
      "witness"
    )

  def main(args: Array[String]): Unit =
    val rawA = FeatureSpaceId.unsafe("raw-a")
    val rawB = FeatureSpaceId.unsafe("raw-b")
    val left = FeatureSpaceId.unsafe("left")
    val right = FeatureSpaceId.unsafe("right")
    val top = FeatureSpaceId.unsafe("top")
    val other = FeatureSpaceId.unsafe("other")
    val unknown = FeatureSpaceId.unsafe("unknown")
    val graph = (for
      a <- DerivationGraph.empty.add(left, derivation(rawA))
      b <- a.add(right, derivation(rawA, rawB))
      c <- b.add(top, derivation(left, right))
      d <- c.add(other, derivation(rawB))
    yield d).toOption.get

    val keys = Vector(rawA, rawB, left, right, top, other)
    val queries = keys.map { key =>
      obj(
        "key" -> quote(key.value),
        "raw" -> graph.isRaw(key).toString,
        "inputs" -> names(graph.inputsOf(key)),
        "ancestors" -> names(graph.ancestors(key)),
        "stale" -> names(graph.staleDescendants(key))
      )
    }
    println(obj(
      "schema" -> quote("storymodel4s/feature-lineage-jvm-witness/v1"),
      "referenceSha" -> quote(revision),
      "queries" -> queries.mkString("[", ",", "]"),
      "unknownIsRaw" -> graph.isRaw(unknown).toString,
      "refused" -> obj(
        "duplicate" -> graph.add(left, derivation(rawB)).isLeft.toString,
        "self" -> graph.add(unknown, derivation(unknown)).isLeft.toString,
        "cycle" -> graph.add(rawA, derivation(top)).isLeft.toString
      )
    ))
