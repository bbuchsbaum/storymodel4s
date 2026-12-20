package storymodel4s.recall

import storymodel4s.core.{DetailId, EpisodeId}

/** Two explicit, repeatable questions about the same inventory (ADR 0030). */
enum DetailCountingPolicy(val version: String):
  case NovelContent extends DetailCountingPolicy("target-episode-novel-content/v1")
  case EventOnly extends DetailCountingPolicy("target-event-only/v1")

/** Each admitted atom contributes once, even when its placement or countability is unresolved. */
enum DetailBucket:
  case Internal, External, Unresolved, Excluded

/** Counts and their contributing atoms, always derived together for one target and policy.
  *
  * Missing units and refused proposals are outside the admitted inventory. A count of zero
  * describes that inventory only. Fidelity and scene assignment never enter this calculation.
  */
final class DetailCounts private (
    val inventory: DetailInventory,
    val target: EpisodeId,
    val policy: DetailCountingPolicy
):
  import DetailBucket.*

  /** Original atoms carry the evidence, including the address of an excluded repetition. */
  lazy val contributions: Vector[(RecallDetailAtom, DetailBucket)] =
    inventory.atoms.map(atom => atom -> DetailCounts.classify(atom, policy))

  private lazy val totals = contributions.groupMapReduce(_._2)(_ => 1)(_ + _)

  def count(bucket: DetailBucket): Int = totals.getOrElse(bucket, 0)
  def denominator: Int = count(Internal) + count(External)
  def fractionInternal: Option[Double] =
    Option.when(denominator > 0)(count(Internal).toDouble / denominator)

  override def equals(other: Any): Boolean = other match
    case that: DetailCounts =>
      inventory == that.inventory && target == that.target && policy == that.policy
    case _ => false
  override def hashCode: Int = (inventory, target, policy).##

object DetailCounts:
  /** Refuse a target inconsistent with an explicit episode scope, even for an excluded atom. The
    * left value names the first conflicting atom in discourse order.
    */
  def of(
      inventory: DetailInventory,
      target: EpisodeId,
      policy: DetailCountingPolicy
  ): Either[DetailId, DetailCounts] =
    inventory.atoms
      .collectFirst {
        case atom if conflicts(atom.address, target) => atom.id
      }
      .toLeft(new DetailCounts(inventory, target, policy))

  private def conflicts(address: MemoryAddress, target: EpisodeId): Boolean = address match
    case MemoryAddress.Episode(id, EpisodeScope.TargetSpecific) => id != target
    case MemoryAddress.Episode(id, EpisodeScope.OtherSpecific)  => id == target
    case _                                                      => false

  private def classify(atom: RecallDetailAtom, policy: DetailCountingPolicy): DetailBucket =
    import DetailBucket.*
    val placement = atom.address match
      case MemoryAddress.Episode(_, EpisodeScope.TargetSpecific) => Internal
      case MemoryAddress.Episode(_, EpisodeScope.OtherSpecific) |
          MemoryAddress.PersonalKnowledge(_) | MemoryAddress.GeneralKnowledge =>
        External
      case MemoryAddress.Episode(_, EpisodeScope.Extended | EpisodeScope.RepeatedOrCategoric) |
          MemoryAddress.Unresolved =>
        Unresolved
      case MemoryAddress.Discourse(_) => Excluded
    if atom.repeats.nonEmpty then Excluded
    else if policy == DetailCountingPolicy.EventOnly && atom.kind != DetailContentKind.Event then
      Excluded
    else placement
