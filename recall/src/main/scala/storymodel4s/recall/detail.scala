package storymodel4s.recall

import cats.data.{NonEmptyVector, ValidatedNec}
import cats.syntax.all.*
import storymodel4s.core.{Checksum, DetailId, SpanRef, SpanSet, TextSpan}

/** The content kinds of a recall detail (ADR 0030, "Account").
  *
  * Why: a kind says what sort of thing a detail states. Where the detail is addressed in memory is
  * a [[MemoryAddress]], so internal and external are never kinds.
  */
enum DetailKind:
  case Event, Participant, Attribute, Temporal, Spatial, Perceptual, Dialogue, MentalState,
    Relation

  /** Semantic or general knowledge. */
  case Knowledge

  /** Talk about the telling itself. The factory derives its address from its discourse function. */
  case Discourse

/** The earlier words a detail repeats: a support inside one unit of the same recall.
  *
  * Why: a producer can point at the words it repeats and cannot name an atom it never saw. Which
  * atoms carry those words is a join derived on read ([[DetailInventory.repeatedBy]]). On its own
  * this value is only a statement; inside a [[RecallDetailAtom]] it has been checked.
  */
final case class RepetitionTarget(unit: RecallUnitId, support: SpanSet)

/** What a detail does in the telling besides stating content.
  *
  * Why: plain content is a stated value. With an `Option`, `None` could mean plain content or a
  * detail nobody assessed (design contract 7).
  */
enum DetailDiscourse:
  /** The detail states content and does no other discourse work. */
  case Content

  /** The detail does this discourse work. A repetition is never stated here; see `Repetition`. */
  case Function(function: InterviewDiscourseFunction)

  /** The detail repeats earlier words of the same recall. */
  case Repetition(of: RepetitionTarget)

/** Why a detail atom or a detail inventory was refused.
  *
  * Why: a caller that reads producer replies must tell the refusals apart, so each is a case and
  * none is a message string (design contract 12).
  */
enum DetailRefusal:
  /** The identifier names no unit of the recall inventory. */
  case UnknownUnit(unit: RecallUnitId)

  /** One of the support's spans is empty. */
  case EmptySupport(unit: RecallUnitId)

  /** Part of the support lies outside the unit's own spans; `outside` is the first such run. */
  case SupportOutsideUnit(unit: RecallUnitId, outside: TextSpan)

  /** An atom of a content kind was addressed to discourse. */
  case DiscourseAddressOnContent(kind: DetailKind, function: InterviewDiscourseFunction)

  /** An address was stated for a `Discourse`-kind atom, whose address is derived. */
  case AddressStatedForDiscourseKind(address: MemoryAddress)

  /** A `Discourse`-kind atom was given plain content as its discourse function. */
  case DiscourseKindWithoutFunction(unit: RecallUnitId)

  /** A `Discourse`-kind atom was said to repeat earlier words. */
  case RepetitionOnDiscourseKind(unit: RecallUnitId)

  /** A repetition was stated by a `DetailId` instead of by the earlier words. */
  case RepetitionAssertedById(of: DetailId)

  /** The repetition target's unit is no unit of the recall inventory. */
  case RepetitionTargetUnknownUnit(unit: RecallUnitId)

  /** One of the repetition target's spans is empty. */
  case EmptyRepetitionTarget(unit: RecallUnitId)

  /** Part of the repetition target lies outside its unit's own spans. */
  case RepetitionTargetOutsideUnit(unit: RecallUnitId, outside: TextSpan)

  /** The repetition target is the atom's own support. */
  case RepetitionOfOwnSupport(unit: RecallUnitId)

  /** The repetition target is not strictly earlier in discourse order than the atom. */
  case RepetitionTargetNotEarlier(unit: RecallUnitId, target: RecallUnitId)

  /** The atom was checked against another recall inventory. */
  case ForeignAtom(atom: DetailId)

  /** The atom's unit was not declared inventoried. */
  case UnitNotInventoried(atom: DetailId, unit: RecallUnitId)

  /** Two atoms share a unit, a kind and a support. */
  case DuplicateAtom(atom: DetailId)

/** One detail of a recall: exact support inside one unit, a kind, an address and a discourse
  * function (ADR 0030).
  *
  * Why: an atom is true only of the unitization it was cut from, and its kind, address and
  * discourse function constrain one another, so only the checked factories build one (design
  * contract 8). An atom proves that:
  *
  *   - `unit` is a unit of the recall inventory whose digest is `recallInventory`;
  *   - `support` has no empty span and lies inside that unit's own spans, in the canonical UTF-16
  *     coordinates of the transcript. It is held as maximal runs without surface-unit anchors, so
  *     two supports are equal exactly when they cover the same code units;
  *   - `id` is derived from the segmentation, the unit, the kind and the support, and from nothing
  *     the caller asserts;
  *   - a `Discourse`-kind atom has a discourse function `f` that is not a repetition, and its
  *     address is `MemoryAddress.Discourse(f)`; an atom of any other kind has some other address;
  *   - a repetition's target is held in the same form as a support, lies inside a unit of the same
  *     recall inventory, and is strictly earlier in discourse order than the atom.
  *
  * It does not prove that any atom carries the repeated words. That is a fact about a set of atoms,
  * and [[DetailInventory.repeatedBy]] derives it.
  */
final class RecallDetailAtom private (
    val id: DetailId,
    val recallInventory: Checksum,
    val unit: RecallUnitId,
    val kind: DetailKind,
    val support: SpanSet,
    val address: MemoryAddress,
    val discourse: DetailDiscourse
):
  /** The first UTF-16 offset of the support. */
  def start: Int = support.minSpan.start

  /** The earlier words this atom repeats, when its discourse function is a repetition. */
  def repeats: Option[RepetitionTarget] = discourse match
    case DetailDiscourse.Repetition(of) => Some(of)
    case _                              => None

  override def equals(other: Any): Boolean = other match
    case that: RecallDetailAtom =>
      id == that.id && recallInventory == that.recallInventory && unit == that.unit &&
      kind == that.kind && support == that.support && address == that.address &&
      discourse == that.discourse
    case _ => false

  override def hashCode: Int = (id, recallInventory, unit, kind, support, address, discourse).##

  override def toString: String = s"RecallDetailAtom(${id.value}, $kind, unit=${unit.value})"

object RecallDetailAtom:
  /** An atom of any kind but `Discourse`, addressed by the caller.
    *
    * Every refusal that applies is returned. The address must not be `MemoryAddress.Discourse`. The
    * discourse function may be `Content`, a `Function` that is not a repetition, or a `Repetition`
    * of earlier words.
    *
    * A repetition's target is checked like a support: its unit belongs to `inventory`, none of its
    * spans is empty, and it lies inside that unit's own spans. It must also be strictly earlier
    * than the atom. The comparison is on the pair (unit ordinal, first offset of the support): the
    * target is earlier when its unit has a smaller ordinal, or when it is in the same unit and
    * begins at a smaller offset. Equal pairs are not earlier, so a target that begins where the
    * atom begins is refused, and a target equal to the atom's own support is refused with its own
    * reason.
    */
  def content(
      inventory: RecallInventory,
      unit: RecallUnitId,
      kind: DetailKind,
      support: SpanSet,
      address: MemoryAddress,
      discourse: DetailDiscourse
  ): ValidatedNec[DetailRefusal, RecallDetailAtom] =
    val stated: ValidatedNec[DetailRefusal, MemoryAddress] = (kind, address) match
      case (DetailKind.Discourse, _) =>
        DetailRefusal.AddressStatedForDiscourseKind(address).invalidNec
      case (_, MemoryAddress.Discourse(f)) =>
        DetailRefusal.DiscourseAddressOnContent(kind, f).invalidNec
      case _ => address.validNec
    val target: ValidatedNec[DetailRefusal, Option[(RecallUnitId, Placed)]] = discourse match
      case DetailDiscourse.Repetition(of) =>
        placed(inventory, of.unit, of.support, targetReasons).map(p => Some(of.unit -> p))
      case DetailDiscourse.Function(InterviewDiscourseFunction.Repetition(of)) =>
        DetailRefusal.RepetitionAssertedById(of).invalidNec
      case DetailDiscourse.Content | DetailDiscourse.Function(_) => None.validNec
    (placed(inventory, unit, support, supportReasons), stated, target).tupled.andThen {
      case (own, admitted, None) =>
        mint(inventory, unit, kind, own, admitted, discourse).validNec
      case (own, admitted, Some((targetUnit, earlier))) =>
        if targetUnit == unit && earlier.runs.toVector == own.runs.toVector then
          DetailRefusal.RepetitionOfOwnSupport(unit).invalidNec
        else if !precedes(earlier, own) then
          DetailRefusal.RepetitionTargetNotEarlier(unit, targetUnit).invalidNec
        else
          val repetition =
            DetailDiscourse.Repetition(RepetitionTarget(targetUnit, canonical(earlier.runs)))
          mint(inventory, unit, kind, own, admitted, repetition).validNec
    }

  /** An atom of kind `Discourse`: talk about the telling itself.
    *
    * Every refusal that applies is returned. `function` must be a `Function` that is not a
    * repetition; `Content` and `Repetition` are each refused. The address is derived as
    * `MemoryAddress.Discourse(f)`, so the caller cannot state another.
    */
  def discourse(
      inventory: RecallInventory,
      unit: RecallUnitId,
      support: SpanSet,
      function: DetailDiscourse
  ): ValidatedNec[DetailRefusal, RecallDetailAtom] =
    val derived: ValidatedNec[DetailRefusal, MemoryAddress] = function match
      case DetailDiscourse.Function(InterviewDiscourseFunction.Repetition(of)) =>
        DetailRefusal.RepetitionAssertedById(of).invalidNec
      case DetailDiscourse.Function(f) => MemoryAddress.Discourse(f).validNec
      case DetailDiscourse.Content     =>
        DetailRefusal.DiscourseKindWithoutFunction(unit).invalidNec
      case DetailDiscourse.Repetition(_) =>
        DetailRefusal.RepetitionOnDiscourseKind(unit).invalidNec
    (placed(inventory, unit, support, supportReasons), derived).mapN { (own, address) =>
      mint(inventory, unit, DetailKind.Discourse, own, address, function)
    }

  /** A support that was found inside a unit: the unit's ordinal and the support's maximal runs. */
  final private class Placed(val ordinal: Int, val runs: NonEmptyVector[TextSpan])

  /** The three ways a support can fail to lie in a unit, named for the support being checked. */
  final private class Reasons(
      val unknown: RecallUnitId => DetailRefusal,
      val empty: RecallUnitId => DetailRefusal,
      val outside: (RecallUnitId, TextSpan) => DetailRefusal
  )

  private val supportReasons = Reasons(
    DetailRefusal.UnknownUnit(_),
    DetailRefusal.EmptySupport(_),
    DetailRefusal.SupportOutsideUnit(_, _)
  )

  private val targetReasons = Reasons(
    DetailRefusal.RepetitionTargetUnknownUnit(_),
    DetailRefusal.EmptyRepetitionTarget(_),
    DetailRefusal.RepetitionTargetOutsideUnit(_, _)
  )

  /** Checks a support against a unit's own spans, not their hull: text between the pieces of a
    * discontiguous unit belongs to no unit, or to another one.
    */
  private def placed(
      inventory: RecallInventory,
      unit: RecallUnitId,
      support: SpanSet,
      reasons: Reasons
  ): ValidatedNec[DetailRefusal, Placed] =
    val nonEmpty: ValidatedNec[DetailRefusal, Unit] =
      if support.spans.exists(_.isEmpty) then reasons.empty(unit).invalidNec else ().validNec
    val known: ValidatedNec[DetailRefusal, InventoryUnit] =
      inventory.units.find(_.id == unit).toValidNec(reasons.unknown(unit))
    (nonEmpty, known).tupled.andThen { case (_, extent) =>
      val wanted = runs(support)
      val owned = runs(extent.span)
      wanted.find(run => !owned.exists(_.contains(run))) match
        case Some(outside) => reasons.outside(unit, outside).invalidNec
        case None          => Placed(extent.ordinal, wanted).validNec
    }

  /** Strictly earlier in discourse order: by unit ordinal, then by the first offset. */
  private def precedes(earlier: Placed, later: Placed): Boolean =
    earlier.ordinal < later.ordinal ||
      (earlier.ordinal == later.ordinal && earlier.runs.head.start < later.runs.head.start)

  /** The maximal runs of code units a support covers: sorted, with overlapping and abutting spans
    * merged. Two supports cover the same code units exactly when their runs are equal.
    */
  private def runs(support: SpanSet): NonEmptyVector[TextSpan] =
    val sorted = support.spans.sorted
    val (closed, open) = sorted.tail.foldLeft((Vector.empty[TextSpan], sorted.head)) {
      case ((closed, open), span) =>
        if span.start <= open.endExclusive then (closed, open.hull(span))
        else (closed :+ open, span)
    }
    closed.headOption.fold(NonEmptyVector.one(open))(NonEmptyVector(_, closed.tail :+ open))

  private def canonical(runs: NonEmptyVector[TextSpan]): SpanSet =
    SpanSet.nev(runs.map(SpanRef(_)))

  private def mint(
      inventory: RecallInventory,
      unit: RecallUnitId,
      kind: DetailKind,
      own: Placed,
      address: MemoryAddress,
      discourse: DetailDiscourse
  ): RecallDetailAtom =
    new RecallDetailAtom(
      idOf(inventory.segmentation, unit, kind, own.runs),
      inventory.digest,
      unit,
      kind,
      canonical(own.runs),
      address,
      discourse
    )

  /** The segmentation binds the unit's identifier to its transcript and extent, so two recalls that
    * both call a unit `u0` never share a detail identifier. Word parsing does not enter.
    */
  private def idOf(
      segmentation: SegmentationId,
      unit: RecallUnitId,
      kind: DetailKind,
      support: NonEmptyVector[TextSpan]
  ): DetailId =
    val digest = InventoryRender.digest(
      Vector(
        "recall-detail-atom/v1",
        segmentation.digest.hex,
        unit.value,
        kindToken(kind),
        InventoryRender.sequence(
          support.toVector.map(run =>
            InventoryRender.sequence(Vector(run.start.toString, run.endExclusive.toString))
          )
        )
      )
    )
    // The prefix and 64 hexadecimal digits always satisfy the identifier rules.
    DetailId.unsafe(s"detail:${digest.hex}")

  /** Identity tokens, kept apart from the case names so that renaming a case changes no identifier.
    */
  private def kindToken(kind: DetailKind): String = kind match
    case DetailKind.Event       => "event"
    case DetailKind.Participant => "participant"
    case DetailKind.Attribute   => "attribute"
    case DetailKind.Temporal    => "temporal"
    case DetailKind.Spatial     => "spatial"
    case DetailKind.Perceptual  => "perceptual"
    case DetailKind.Dialogue    => "dialogue"
    case DetailKind.MentalState => "mental-state"
    case DetailKind.Relation    => "relation"
    case DetailKind.Knowledge   => "knowledge"
    case DetailKind.Discourse   => "discourse"

/** What a detail inventory says about one unit identifier.
  *
  * Why: a unit nobody inventoried has no atom count, and that is not a count of zero (design
  * contract 7).
  */
enum UnitDetails:
  /** The unit was inventoried. `atoms` are all of its atoms in discourse order, possibly none. */
  case Inventoried(atoms: Vector[RecallDetailAtom])

  /** The unit belongs to the recall inventory and its details were not inventoried. */
  case NotInventoried

  /** The identifier names no unit of the recall inventory. */
  case NoSuchUnit

/** What a detail inventory says about the atoms that carry the words an atom repeats.
  *
  * Why: the link from a repetition to atoms is a join derived on read, and "no atom carries those
  * words" is not "nobody inventoried that unit" (design contract 7).
  */
enum RepeatedAtoms:
  /** The target unit was inventoried. `atoms` are its other atoms whose support shares a code unit
    * with the repeated words, in discourse order, possibly none.
    */
  case Joined(atoms: Vector[RecallDetailAtom])

  /** The target unit was not inventoried, so nothing is known about what carries the words. */
  case TargetNotInventoried(unit: RecallUnitId)

  /** The atom states no repetition. */
  case NotARepetition

  /** The atom is not held by this inventory. */
  case NotHeld

/** The detail atoms of one recall inventory, unit by unit (ADR 0030, DL1).
  *
  * Why: an atom count is true only of one unitization, so the inventory is bound to the recall
  * inventory it was built against and only [[DetailInventory.of]] builds one (design contract 8). A
  * detail inventory proves that:
  *
  *   - every atom was checked against the recall inventory whose digest is `recallInventory`;
  *   - no two atoms share a unit, a kind and a support, so a `DetailId` names at most one atom;
  *   - every atom lies in a unit that was declared inventoried;
  *   - each unit is inventoried, with all of its atoms and possibly none, or not inventoried.
  *
  * Atoms are held in discourse order: by unit ordinal, then by support (its spans in order, so the
  * first offset decides first), then by kind in the order [[DetailKind]] declares.
  */
final class DetailInventory private (
    val recallInventory: Checksum,
    val segmentation: SegmentationId,
    val units: Vector[RecallUnitId],
    private val held: Map[RecallUnitId, Vector[RecallDetailAtom]]
):
  /** True when this inventory was built against exactly `inventory`. */
  def describes(inventory: RecallInventory): Boolean = recallInventory == inventory.digest

  /** The inventoried units, in recall order. */
  def inventoried: Vector[RecallUnitId] = units.filter(held.contains)

  /** What is held for `unit`. */
  def details(unit: RecallUnitId): UnitDetails = held.get(unit) match
    case Some(atoms)                  => UnitDetails.Inventoried(atoms)
    case None if units.contains(unit) => UnitDetails.NotInventoried
    case None                         => UnitDetails.NoSuchUnit

  /** Every atom, in discourse order. */
  lazy val atoms: Vector[RecallDetailAtom] = units.flatMap(held.getOrElse(_, Vector.empty))

  private lazy val byId: Map[DetailId, RecallDetailAtom] = atoms.iterator.map(a => a.id -> a).toMap

  /** The atom that `id` names, if this inventory holds it. */
  def atom(id: DetailId): Option[RecallDetailAtom] = byId.get(id)

  def size: Int = atoms.size

  /** The atoms that carry the words `atom` repeats. Derived on every call and stored nowhere: an
    * atom records the earlier words and never the identifier of another atom.
    */
  def repeatedBy(atom: RecallDetailAtom): RepeatedAtoms =
    if !byId.get(atom.id).contains(atom) then RepeatedAtoms.NotHeld
    else
      atom.repeats match
        case None         => RepeatedAtoms.NotARepetition
        case Some(target) =>
          held.get(target.unit) match
            case None             => RepeatedAtoms.TargetNotInventoried(target.unit)
            case Some(candidates) =>
              RepeatedAtoms.Joined(
                candidates.filter(other =>
                  other.id != atom.id && DetailInventory.overlap(other.support, target.support)
                )
              )

  override def equals(other: Any): Boolean = other match
    case that: DetailInventory =>
      recallInventory == that.recallInventory && segmentation == that.segmentation &&
      units == that.units && held == that.held
    case _ => false

  override def hashCode: Int = (recallInventory, segmentation, units, held).##

  override def toString: String =
    s"DetailInventory(units=${units.size}, inventoried=${held.size}, atoms=$size)"

object DetailInventory:
  /** Files `atoms` under the units of `inventory` that were `inventoried`.
    *
    * Every refusal that applies is returned. Each unit in `inventoried` must be a unit of
    * `inventory`. Each atom must have been checked against `inventory` itself, must lie in a unit
    * that is in `inventoried`, and must not share its unit, kind and support with another atom. A
    * unit in `inventoried` with no atom is held as inventoried with nothing found; a unit outside
    * `inventoried` is held as not inventoried. The order of `atoms` does not matter.
    */
  def of(
      inventory: RecallInventory,
      inventoried: Set[RecallUnitId],
      atoms: Vector[RecallDetailAtom]
  ): ValidatedNec[DetailRefusal, DetailInventory] =
    val units = inventory.units.map(_.id)
    val known = units.toSet
    val (own, foreign) = atoms.partition(_.recallInventory == inventory.digest)
    val unitsKnown = inventoried.toVector
      .filterNot(known)
      .sortBy(_.value)
      .traverse_(unit => DetailRefusal.UnknownUnit(unit).invalidNec[Unit])
    val noneForeign = foreign.traverse_(a => DetailRefusal.ForeignAtom(a.id).invalidNec[Unit])
    val allFiled = own.traverse_ { a =>
      if inventoried(a.unit) then ().validNec[DetailRefusal]
      else DetailRefusal.UnitNotInventoried(a.id, a.unit).invalidNec[Unit]
    }
    val noDuplicate = own
      .groupBy(_.id)
      .collect { case (id, sharing) if sharing.sizeIs > 1 => id }
      .toVector
      .sortBy(_.value)
      .traverse_(id => DetailRefusal.DuplicateAtom(id).invalidNec[Unit])
    (unitsKnown, noneForeign, allFiled, noDuplicate).mapN { (_, _, _, _) =>
      val byUnit = own.groupBy(_.unit)
      val held = inventoried.iterator
        .map(unit =>
          unit -> byUnit.getOrElse(unit, Vector.empty).sortBy(a => (a.support, a.kind.ordinal))
        )
        .toMap
      new DetailInventory(inventory.digest, inventory.segmentation, units, held)
    }

  private def overlap(a: SpanSet, b: SpanSet): Boolean =
    a.spans.exists(x => b.spans.exists(_.overlaps(x)))
