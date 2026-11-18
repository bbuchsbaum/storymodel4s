package storymodel4s.fixtures.wog

import storymodel4s.story.*

/** Records the fixture's auxiliary theme membership alongside its one primary parent. */
object HierarchyThreadsJvmWitness:
  private val referenceSha = "f36bbe13687f60a6bd68536959f54827b5b70fa0"

  private def quote(value: String): String =
    "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  private def field(name: String, value: String): String = quote(name) + ":" + value

  private def edgeJson(edge: ContainmentEdge): String =
    Vector(
      field("kind", quote(edge.kind.toString)),
      field("parent", quote(edge.parent.value)),
      field("weight", edge.weight.toString),
      field("status", quote(edge.meta.status.toString)),
      field("credenceRaw", edge.meta.credence.rawScore.map(_.toString).getOrElse("null"))
    ).mkString("{", ",", "}")

  def main(args: Array[String]): Unit =
    val hierarchy = WarOfTheGhostsModel.hierarchy
    val member = NarrativeMember.Situation(WarOfTheGhostsModel.S.weFought)
    val auxiliary = hierarchy.auxiliaryOf.getOrElse(member, Vector.empty)
    val primary = hierarchy.primary.filter(_.member == member)
    val primaryParent = hierarchy.primaryParent.get(member)

    require(auxiliary.size == 1)
    require(auxiliary.head.kind == HierarchyKind.Theme)
    require(primary.size == 1)
    require(primaryParent.contains(primary.head.parent))

    println(
      Vector(
        field("referenceSha", quote(referenceSha)),
        field("member", quote(member.render)),
        field("auxiliary", auxiliary.map(edgeJson).mkString("[", ",", "]")),
        field("primaryParent", quote(primaryParent.get.value)),
        field("primary", edgeJson(primary.head)),
        field("primaryParentCount", primary.size.toString),
        field("hasExtraPrimaryParent", (primary.size != 1).toString)
      ).mkString("{", ",", "}")
    )
