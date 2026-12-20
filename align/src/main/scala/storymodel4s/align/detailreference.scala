package storymodel4s.align

import cats.data.NonEmptyVector
import storymodel4s.align.bridge.TimedSourceView
import storymodel4s.core.{CastId, Checksum, DetailId, SourceRowId}
import storymodel4s.recall.{DetailContentKind, DetailInventory, RecallDetailAtom}

/** The referent reading of one admitted detail, checked against a fixed source packet.
  *
  * One grade belongs to one hypothesis. Alternative hypotheses are neither a joint claim nor
  * separate observations. Processing failures retain the atom and do not assert a destination.
  */
final class DetailReference private (
    val source: DetailReference.Source,
    val atom: RecallDetailAtom,
    val members: Vector[DetailReference.Proposal]
):
  import DetailReference.*

  def alternative: Boolean = members.size > 1

  /** A normalized row vector would erase composition, unresolved status or an external outcome. No
    * uniform weights are manufactured for unweighted alternatives.
    */
  def singleRow: Option[SourceRowId] = members match
    case Vector(Proposal(Destination.Single(n), _, _, _, _)) => source.rowId(n)
    case _                                                   => None

  /** Reuse the existing temporal measures, including their unavailable-support outcomes. The
    * selection is supplied independently of the meaning, even for an untimed row.
    */
  def onAxis(
      selection: TemporalSupport.Selection
  ): Either[ProvisionalReference.Refusal, ProvisionalReference] =
    import ProvisionalReference.{
      Declaration,
      Hypothesis,
      Member,
      Outcome,
      Shape,
      Weighted,
      WeightCoverage
    }
    def location(d: Destination): Hypothesis =
      val rows = NonEmptyVector.fromVectorUnsafe(d.rows.map(source.nodes))
      d match
        case Destination.Joint(_) => Hypothesis(Shape.Joint, rows.map(n => NonEmptyVector.one(n)))
        case Destination.Broad(_) => Hypothesis(Shape.Broad, NonEmptyVector.one(rows))
        case _                    => Hypothesis(Shape.Single, NonEmptyVector.one(rows))
    val declaration = members match
      case Vector(p) =>
        p.destination match
          case Destination.External(d)     => Declaration.Destination(d)
          case Destination.Unresolved      => Declaration.Unresolved
          case Destination.NotAttempted(r) => Declaration.NotResolved(Outcome.NotAttempted(r))
          case Destination.Failed(r)       =>
            Declaration.NotResolved(Outcome.Failed(ProcessingFailure.InvalidOutput(r)))
          case Destination.SearchLimited(r) => Declaration.NotResolved(Outcome.SearchLimited(r))
          case d                            => Declaration.Definite(location(d), None)
      case alternatives =>
        Declaration.Alternative(alternatives.map { p =>
          val m = p.destination match
            case Destination.External(e) => Member.External(e)
            case d                       => Member.Located(location(d))
          Weighted(m, None)
        })
    ProvisionalReference.of(
      source.view.representation,
      selection,
      declaration,
      WeightCoverage.RemainderUnknown
    )

  override def equals(other: Any): Boolean = other match
    case that: DetailReference =>
      source == that.source && atom == that.atom && members == that.members
    case _ => false
  override def hashCode: Int = (source, atom, members).##

object DetailReference:
  /** A row coordinate is the ordinal in the study, which can differ from the local DL2 row. The
    * annotation reader supplies the independent context and the row's cited cast.
    */
  final case class Evidence(
      context: ContextTag,
      participants: Set[CastId],
      speakers: Set[CastId]
  )

  /** Exactly one film in a validated study. Absent evidence preserves an unavailable row. The order
    * of the film's rows, including separators, defines its DL2 row numbers.
    */
  final class Source private (
      val view: TimedSourceView,
      val annotation: Checksum,
      val collection: Option[Int],
      val evidence: Map[Int, Option[Evidence]],
      private val ids: Map[Int, SourceRowId],
      private[DetailReference] val nodes: Map[Int, SourceNodeRef]
  ):
    val ordinals: Vector[Int] = ids.keys.toVector.sorted
    val eligible: Set[Int] =
      view.segments.iterator.filter(s => s.target && ids.contains(s.ordinal)).map(_.ordinal).toSet
    def rowId(n: Int): Option[SourceRowId] = ids.get(n)
    private val fields =
      (view.artifact, view.representation.digest, annotation, collection, evidence, ids, eligible)
    override def equals(other: Any): Boolean = other match
      case that: Source => fields == that.fields
      case _            => false
    private lazy val digest = fields.##
    override def hashCode: Int = digest

  object Source:
    /** Refuse a missing, duplicated, foreign or reordered study row instead of shrinking the
      * denominator.
      */
    def of(
        view: TimedSourceView,
        annotation: Checksum,
        collection: Option[Int],
        entries: Vector[(Int, Option[Evidence])]
    ): Either[String, Source] =
      val selected = view.segments.filter(_.collection.map(_.ordinal) == collection).map(_.ordinal)
      val leaves = view.nodes.filter(_.level == 0).sortBy(_.discoursePosition)
      for
        _ <- Either.cond(
          selected.nonEmpty && entries.map(_._1) == selected,
          (),
          "source row universe mismatch"
        )
        _ <- Either.cond(leaves.size == view.segments.size, (), "source node universe mismatch")
        ids = selected.zipWithIndex.map((n, i) => n -> SourceRowId.derive(annotation, i + 1)).toMap
        nodes = view.segments.zip(leaves).map((s, n) => s.ordinal -> n.ref).toMap
      yield new Source(view, annotation, collection, entries.toMap, ids, nodes)

  /** A competing meaning is located or external. Outcomes without a hypothesis stand alone. */
  enum Destination:
    case Single(row: Int)
    case Joint(ordinals: Vector[Int])
    case Broad(ordinals: Vector[Int])
    case External(state: ExternalState)
    case Unresolved
    case NotAttempted(reason: String)
    case Failed(reason: String)
    case SearchLimited(reason: String)

    def rows: Vector[Int] = this match
      case Single(n) => Vector(n)
      case Joint(ns) => ns
      case Broad(ns) => ns
      case _         => Vector.empty

  /** Severity is reported separately and grants no coverage credit. */
  enum Severity:
    case Minor, Major

  /** A completed fidelity assessment has a substantive grade. */
  enum Grade:
    case Supported, Contradicted, RecallerInference, External, Invented, Unverifiable, Misread
    case GistDetailError(severity: Severity)

  /** Failure to assess is distinct from an assessment that the record is inadequate. */
  enum Assessment:
    case Completed(grade: Grade)
    case Pending, Unavailable, Refused

  /** An actor ID is grounded by a particular participant or speaker citation in the hypothesis. */
  enum Actor:
    case NotApplicable, Unresolved
    case Participant(row: Int, id: CastId)
    case Speaker(row: Int, id: CastId)

  /** An untrusted proposal. Only a checked reference may enter a derived analysis. */
  final case class Proposal(
      destination: Destination,
      context: ContextTag,
      actor: Actor,
      assessment: Assessment,
      reason: String
  )

  /** The packet and inventory come from the study, independently of the reply. Missing evidence
    * never licenses an invention judgement. The recorded producer has no negative evidence
    * authority. An independent review of this exact claim and packet would be required.
    */
  def of(
      source: Source,
      inventory: DetailInventory,
      id: DetailId,
      proposals: Vector[Proposal]
  ): Either[String, DetailReference] =
    for
      atom <- inventory.atom(id).toRight("foreign detail")
      _ <- Either.cond(proposals.nonEmpty, (), "no assessment state")
      _ <- Either.cond(
        proposals.map(_.destination).distinct.size == proposals.size,
        (),
        "duplicate alternative"
      )
      _ <- proposals.foldLeft[Either[String, Unit]](Right(())) { (ok, p) =>
        ok.flatMap(_ => check(source, atom, p, proposals.size > 1))
      }
    yield new DetailReference(source, atom, proposals)

  private def check(
      source: Source,
      atom: RecallDetailAtom,
      p: Proposal,
      alternative: Boolean
  ): Either[String, Unit] =
    import Assessment.*
    import Destination.*
    val rows = p.destination.rows
    val evidence = source.evidence
    val reason = p.destination match
      case NotAttempted(r)  => Some(r)
      case Failed(r)        => Some(r)
      case SearchLimited(r) => Some(r)
      case _                => None
    def ensure(test: Boolean, message: String) = Either.cond(test, (), message)
    for
      _ <- ensure(p.reason.trim.nonEmpty && reason.forall(_.trim.nonEmpty), "missing reason")
      _ <- ensure(
        !alternative || rows.nonEmpty || p.destination.isInstanceOf[External],
        "outcome among alternatives"
      )
      _ <- p.destination match
        case Joint(rs) =>
          ensure(rs.size >= 2 && rs == rs.distinct.sorted, "joint needs distinct ordered rows")
        case Broad(rs) =>
          ensure(
            rs.nonEmpty && rs == rs.distinct.sorted &&
              rs.zip(rs.drop(1)).forall((a, b) => b.toLong == a.toLong + 1),
            "broad needs a contiguous interval"
          )
        case _ => Right(())
      _ <- ensure(rows.forall(source.eligible), "foreign or excluded citation")
      _ <- ensure(rows.forall(n => evidence.get(n).flatten.isDefined), "unavailable citation")
      _ <- ensure(
        rows.forall(n => evidence(n).exists(_.context == p.context)),
        "cross-context citation"
      )
      _ <- p.actor match
        case Actor.NotApplicable =>
          ensure(atom.kind != DetailContentKind.Participant, "participant requires a cast decision")
        case Actor.Unresolved         => Right(())
        case Actor.Participant(n, id) =>
          ensure(rows.contains(n) && evidence(n).exists(_.participants(id)), "uncited participant")
        case Actor.Speaker(n, id) =>
          ensure(rows.contains(n) && evidence(n).exists(_.speakers(id)), "uncited speaker")
      _ <- p.destination match
        case External(
              ExternalState.Unranked | ExternalState.Uninterpretable | ExternalState.Intrusion
            ) =>
          Left("processing or unsupported intrusion is not an external destination")
        case _ => Right(())
      _ <- p.assessment match
        case Completed(_) if reason.nonEmpty =>
          Left("unattempted or failed reference cannot carry a completed grade")
        case Completed(Grade.Invented) => Left("no independent evidence of absence")
        case Completed(Grade.External) =>
          ensure(p.destination.isInstanceOf[External], "external needs an external destination")
        case Completed(Grade.Misread | Grade.Unverifiable) => Right(())
        case Completed(_) => ensure(rows.nonEmpty, "completed source claim needs evidence")
        case Pending | Unavailable | Refused => Right(())
    yield ()
