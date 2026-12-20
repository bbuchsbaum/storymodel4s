package storymodel4s.align

import storymodel4s.align.DetailReference.{Assessment, Grade, Source}
import storymodel4s.recall.DetailInventory

/** Evidence for one session at annotation-row grain, derived without a model or threshold.
  *
  * Every admitted detail has a checked reference, even if processing failed. The reverse index
  * holds only cited rows. A search window is not a citation and a grade belongs to the particular
  * hypothesis, never to the whole window or to all its alternatives.
  */
final class DetailCoverage private (
    val source: Source,
    val inventory: DetailInventory,
    val references: Vector[DetailReference]
):
  import DetailCoverage.State
  import DetailReference.Assessment.*
  import DetailReference.Destination.*

  /** Positions in the canonical reference vector and in that reference's hypotheses. */
  private val byRow = references.zipWithIndex
    .flatMap { (ref, i) =>
      ref.members.zipWithIndex.flatMap { (m, j) =>
        m.destination.rows.map(n => n -> (i, j))
      }
    }
    .groupMap(_._1)(_._2)

  /** A completely unattempted session cannot supply negative observations for every row. */
  val attempted: Int = references.count { r =>
    r.members.head.destination match
      case NotAttempted(_) | Failed(_) | SearchLimited(_) => false
      case _                                              => true
  }

  /** Preserve the original member, including its actor, reason, severity and alternatives. */
  def citations(ordinal: Int): Vector[(DetailReference, Int)] =
    byRow.getOrElse(ordinal, Vector.empty).map((i, j) => (references(i), j))

  private def decide(n: Int): State =
    if !source.eligible(n) then State.Excluded
    else if source.evidence(n).isEmpty || attempted == 0 then State.NotAssessable
    else
      val links = citations(n)
      def candidate(r: DetailReference, j: Int): Boolean =
        r.alternative || r.members(j).destination.isInstanceOf[Broad]
      def incomplete(a: Assessment): Boolean = a match
        case Completed(Grade.Unverifiable | Grade.Misread) => true
        case Completed(_)                                  => false
        case Pending | Refused | Unavailable               => true
      if links.exists { (r, j) =>
          !candidate(r, j) && r.members(j).assessment == Completed(Grade.Supported)
        }
      then State.Present
      else if links.exists((r, j) => incomplete(r.members(j).assessment)) then State.NotAssessable
      else if links.exists(candidate) then State.Uncertain
      else State.NotEvidenced

  /** The complete, ordered universe, including exclusions and rows without any binding. */
  val rows: Vector[(Int, State)] = source.ordinals.map(n => n -> decide(n))
  val eligible: Int = source.eligible.size
  val assessable: Int = eligible - rows.count(_._2 == State.NotAssessable)

  override def equals(other: Any): Boolean = other match
    case that: DetailCoverage =>
      source == that.source && inventory == that.inventory && references == that.references
    case _ => false
  override def hashCode: Int = (source, inventory, references).##

object DetailCoverage:
  /** An assessable row without qualifying support says only what the record evidences. */
  enum State:
    case Present, NotAssessable, Uncertain, NotEvidenced, Excluded

  /** Require an exact inventory join, including partial units. Canonicalize by recall order. */
  def of(
      source: Source,
      inventory: DetailInventory,
      references: Vector[DetailReference]
  ): Either[String, DetailCoverage] =
    val indexed = references.map(r => r.atom.id -> r).toMap
    if references.exists(_.source != source) then Left("different source packet")
    else if references.size != inventory.size || indexed.size != references.size ||
      !inventory.atoms.forall(a => indexed.get(a.id).exists(_.atom == a))
    then Left("reference inventory mismatch")
    else Right(new DetailCoverage(source, inventory, inventory.atoms.map(a => indexed(a.id))))
