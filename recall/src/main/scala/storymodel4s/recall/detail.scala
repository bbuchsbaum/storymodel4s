package storymodel4s.recall

import cats.data.{NonEmptyVector, ValidatedNec}
import cats.syntax.all.*
import storymodel4s.core.{DetailId, SpanRef, SpanSet, TextSpan}

/** The content kinds of a recall detail (ADR 0030, "Account").
  *
  * Why: a kind says what sort of thing a detail states. Where the detail is addressed in memory is
  * a [[MemoryAddress]], so internal and external are never kinds.
  */
enum DetailContentKind:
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
  case DiscourseAddressOnContent(kind: DetailContentKind, function: InterviewDiscourseFunction)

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

  /** The repetition target shares a code unit with the atom's own support, so the atom would repeat
    * its own words. `target` is the unit the target was stated in; where two units share text it
    * need not be the atom's `unit`.
    */
  case RepetitionOfOwnSupport(unit: RecallUnitId, target: RecallUnitId)

  /** The repetition target is not strictly earlier in discourse order than the atom. */
  case RepetitionTargetNotEarlier(unit: RecallUnitId, target: RecallUnitId)

  /** The atom was checked against another segmentation. */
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
  *   - `unit` is a unit of the segmentation `segmentation`. Word parsing does not enter: recall
  *     inventories that read one segmentation with different word artifacts give the same atoms;
  *   - `support` has no empty span and lies inside that unit's own spans, in the canonical UTF-16
  *     coordinates of the transcript. It is held as maximal runs without surface-unit anchors, so
  *     two supports are equal exactly when they cover the same code units;
  *   - `id` is derived from the segmentation, the unit, the kind and the support, and from nothing
  *     the caller asserts;
  *   - a `Discourse`-kind atom has a discourse function `f` that is not a repetition, and its
  *     address is `MemoryAddress.Discourse(f)`; an atom of any other kind has some other address;
  *   - a repetition's target is held in the same form as a support, lies inside a unit of the same
  *     segmentation, shares no code unit with the atom's support, and is strictly earlier in
  *     discourse order: in an earlier unit, or in the atom's unit and wholly before its support.
  *
  * It does not prove that any atom carries the repeated words. That is a fact about a set of atoms,
  * and [[DetailInventory.repeatedBy]] derives it. It does not prove that a span ends on a
  * code-point boundary either; see [[RecallDetailAtom.content]].
  */
final class RecallDetailAtom private (
    val id: DetailId,
    val segmentation: SegmentationId,
    val unit: RecallUnitId,
    val kind: DetailContentKind,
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
      id == that.id && segmentation == that.segmentation && unit == that.unit &&
      kind == that.kind && support == that.support && address == that.address &&
      discourse == that.discourse
    case _ => false

  override def hashCode: Int = (id, segmentation, unit, kind, support, address, discourse).##

  override def toString: String = s"RecallDetailAtom(${id.value}, $kind, unit=${unit.value})"

object RecallDetailAtom:
  /** An atom of any kind but `Discourse`, addressed by the caller.
    *
    * The address must not be `MemoryAddress.Discourse`. The discourse function may be `Content`, a
    * `Function` that is not a repetition, or a `Repetition` of earlier words.
    *
    * A repetition's target is checked like a support: its unit belongs to `inventory`, none of its
    * spans is empty, and it lies inside that unit's own spans. Two order checks follow. The target
    * must share no code unit with the atom's support, in whatever unit it was stated, because two
    * units may share text. And it must be strictly earlier than the atom: in a unit with a smaller
    * ordinal, or in the atom's own unit and ending at or before the first offset of the support. So
    * inside one unit a target may end exactly where the atom begins; it may not begin where the
    * atom begins, run into it, follow it, or stand on both sides of it.
    *
    * Refusals accumulate across three independent checks, each of which reports: the support, the
    * address, and the discourse function. The other checks depend on an earlier one and report only
    * when it passes:
    *
    *   - inside the support, and likewise inside a repetition target, an unknown unit and an empty
    *     span are both reported, and containment is checked only when neither applies;
    *   - the two order checks are made only when the support, the address and the target are all
    *     admitted. A target that shares a code unit with the support is refused for that alone, and
    *     is not also reported as not earlier.
    *
    * Code-point alignment is the caller's duty. A `RecallInventory` holds extents and no text, so
    * this factory cannot tell whether a span ends between the two halves of a surrogate pair.
    */
  def content(
      inventory: RecallInventory,
      unit: RecallUnitId,
      kind: DetailContentKind,
      support: SpanSet,
      address: MemoryAddress,
      discourse: DetailDiscourse
  ): ValidatedNec[DetailRefusal, RecallDetailAtom] =
    val stated: ValidatedNec[DetailRefusal, MemoryAddress] = (kind, address) match
      case (DetailContentKind.Discourse, _) =>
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
        if shares(earlier, own) then
          DetailRefusal.RepetitionOfOwnSupport(unit, targetUnit).invalidNec
        else if !precedes(earlier, own) then
          DetailRefusal.RepetitionTargetNotEarlier(unit, targetUnit).invalidNec
        else
          val repetition =
            DetailDiscourse.Repetition(RepetitionTarget(targetUnit, canonical(earlier.runs)))
          mint(inventory, unit, kind, own, admitted, repetition).validNec
    }

  /** An atom of kind `Discourse`: talk about the telling itself.
    *
    * `function` must be a `Function` that is not a repetition; `Content` and `Repetition` are each
    * refused. The address is derived as `MemoryAddress.Discourse(f)`, so the caller cannot state
    * another.
    *
    * Refusals accumulate across two independent checks, each of which reports: the support and the
    * function. Inside the support, an unknown unit and an empty span are both reported, and
    * containment is checked only when neither applies.
    *
    * Code-point alignment is the caller's duty. A `RecallInventory` holds extents and no text, so
    * this factory cannot tell whether a span ends between the two halves of a surrogate pair.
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
      mint(inventory, unit, DetailContentKind.Discourse, own, address, function)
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

  /** True when the two supports share a code unit, whatever units they were placed in. Offsets are
    * transcript coordinates, so they compare across units, and two units may share text.
    */
  private def shares(a: Placed, b: Placed): Boolean =
    a.runs.exists(x => b.runs.exists(_.overlaps(x)))

  /** Strictly earlier in discourse order: in an earlier unit, or in the same unit and ending at or
    * before the first offset of the later support. A first offset alone would admit a target that
    * runs into the later support or stands on both sides of it.
    */
  private def precedes(earlier: Placed, later: Placed): Boolean =
    earlier.ordinal < later.ordinal ||
      (earlier.ordinal == later.ordinal &&
        earlier.runs.last.endExclusive <= later.runs.head.start)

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
      kind: DetailContentKind,
      own: Placed,
      address: MemoryAddress,
      discourse: DetailDiscourse
  ): RecallDetailAtom =
    new RecallDetailAtom(
      idOf(inventory.segmentation, unit, kind, own.runs),
      inventory.segmentation,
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
      kind: DetailContentKind,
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
  private def kindToken(kind: DetailContentKind): String = kind match
    case DetailContentKind.Event       => "event"
    case DetailContentKind.Participant => "participant"
    case DetailContentKind.Attribute   => "attribute"
    case DetailContentKind.Temporal    => "temporal"
    case DetailContentKind.Spatial     => "spatial"
    case DetailContentKind.Perceptual  => "perceptual"
    case DetailContentKind.Dialogue    => "dialogue"
    case DetailContentKind.MentalState => "mental-state"
    case DetailContentKind.Relation    => "relation"
    case DetailContentKind.Knowledge   => "knowledge"
    case DetailContentKind.Discourse   => "discourse"

/** What a detail inventory says about one unit identifier.
  *
  * Why: a unit nobody inventoried has no atom count, and that is not a count of zero (design
  * contract 7).
  */
enum UnitDetails:
  /** The unit was inventoried. `atoms` are all of its atoms in discourse order, possibly none. */
  case Inventoried(atoms: Vector[RecallDetailAtom])

  /** The unit belongs to the segmentation and its details were not inventoried. */
  case NotInventoried

  /** The identifier names no unit of the segmentation. */
  case NoSuchUnit

/** What a detail inventory says about the atoms that carry the words an atom repeats.
  *
  * Why: the link from a repetition to atoms is a join derived on read, and "no atom carries those
  * words" is not "nobody inventoried that unit" (design contract 7).
  */
enum RepeatedAtoms:
  /** The target unit was inventoried. `atoms` are its atoms whose support shares a code unit with
    * the repeated words, in discourse order, possibly none.
    */
  case Joined(atoms: Vector[RecallDetailAtom])

  /** The target unit was not inventoried, so nothing is known about what carries the words. */
  case TargetNotInventoried(unit: RecallUnitId)

  /** The atom states no repetition. */
  case NotARepetition

  /** The atom is not held by this inventory. */
  case NotHeld

/** The detail atoms of one segmentation of a recall, unit by unit (ADR 0030, DL1).
  *
  * Why: an atom count is true only of one unitization, so the inventory is bound to the
  * segmentation it was built against and only [[DetailInventory.of]] builds one (design contract
  * 8). Word parsing does not enter the binding. A detail inventory proves that:
  *
  *   - every atom was checked against a recall inventory whose segmentation is `segmentation`;
  *   - no two atoms share a unit, a kind and a support, so a `DetailId` names at most one atom;
  *   - every atom lies in a unit that was declared inventoried;
  *   - each unit is inventoried, with all of its atoms and possibly none, or not inventoried.
  *
  * Atoms are held in discourse order: by unit ordinal, then by support (its spans in order, so the
  * first offset decides first), then by kind in the order [[DetailContentKind]] declares.
  */
final class DetailInventory private (
    val segmentation: SegmentationId,
    val units: Vector[RecallUnitId],
    private val held: Map[RecallUnitId, Vector[RecallDetailAtom]]
):
  /** True when `inventory` reads the segmentation this inventory was built against, whatever word
    * artifact it reads it with.
    */
  def describes(inventory: RecallInventory): Boolean = segmentation == inventory.segmentation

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
    * atom records the earlier words and never the identifier of another atom. The atom is never
    * among them, because its target shares no code unit with its own support.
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
                candidates.filter(other => DetailInventory.overlap(other.support, target.support))
              )

  override def equals(other: Any): Boolean = other match
    case that: DetailInventory =>
      segmentation == that.segmentation && units == that.units && held == that.held
    case _ => false

  override def hashCode: Int = (segmentation, units, held).##

  override def toString: String =
    s"DetailInventory(units=${units.size}, inventoried=${held.size}, atoms=$size)"

object DetailInventory:
  /** Files `atoms` under the units of `inventory` that were `inventoried`.
    *
    * Each unit in `inventoried` must be a unit of `inventory`. Each atom must have been checked
    * against the segmentation of `inventory`, by this recall inventory or by another that reads the
    * same segmentation with other words; it must lie in a unit that is in `inventoried`, and must
    * not share its unit, kind and support with another atom. A unit in `inventoried` with no atom
    * is held as inventoried with nothing found; a unit outside `inventoried` is held as not
    * inventoried. The order of `atoms` does not matter.
    *
    * Refusals accumulate: every unknown inventoried unit, every atom of another segmentation, and,
    * among the atoms of this segmentation, every atom in a unit that was not declared and every
    * identifier stated twice are reported together. An atom of another segmentation is reported
    * only as foreign, because its unit and identifier belong to that segmentation.
    */
  def of(
      inventory: RecallInventory,
      inventoried: Set[RecallUnitId],
      atoms: Vector[RecallDetailAtom]
  ): ValidatedNec[DetailRefusal, DetailInventory] =
    val units = inventory.units.map(_.id)
    val known = units.toSet
    val (own, foreign) = atoms.partition(_.segmentation == inventory.segmentation)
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
      new DetailInventory(inventory.segmentation, units, held)
    }

  private def overlap(a: SpanSet, b: SpanSet): Boolean =
    a.spans.exists(x => b.spans.exists(_.overlaps(x)))
