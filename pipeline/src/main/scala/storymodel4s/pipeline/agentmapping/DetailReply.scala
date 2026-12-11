package storymodel4s.pipeline.agentmapping

import cats.data.{NonEmptyChain, NonEmptyVector, Validated, ValidatedNec}
import cats.syntax.all.*
import io.circe.{Json, JsonObject}
import java.nio.file.{Files, Path}
import scala.util.control.NonFatal
import storymodel4s.core.{Checksum, EpisodeId, SpanSet, TextSpan}
import storymodel4s.provider.agent.{ExchangeFailure, ModelReply, Recordings, TextExchange}
import storymodel4s.recall.{
  DetailContentKind,
  DetailDiscourse,
  DetailInventory,
  DetailRefusal,
  EpisodeScope,
  InterviewDiscourseFunction,
  MemoryAddress,
  PersonalKnowledgeKind,
  RecallDetailAtom,
  RecallInventory,
  RecallUnitId,
  RepetitionTarget
}

/** The one map from the detail wire's tokens (`DetailWire`) to the types of `storymodel4s.recall`.
  *
  * Why one place: the prompt prints `DetailWire`'s lists, the reader admits through these maps, and
  * a test holds the two together, so a token the prompt offers always has a type and every type is
  * reachable from some token.
  *
  * An address token says what an atom is about; it is not yet a `MemoryAddress`, because the four
  * episode tokens name no episode. Admission supplies the episode (see `DetailReply`). A discourse
  * token is not yet a `DetailDiscourse` either: `repetition` needs the earlier words.
  *
  * Kind `discourse` goes with address `telling` and with nothing else, and the address of such an
  * atom is derived from its discourse function by the recall factory. An atom of any other kind
  * keeps the address it was given whatever its discourse function: an episode address with a
  * function such as `inference` (`"address":"target","discourse":"inference"`) is admitted as that
  * episode's address, and the atom's own `DetailDiscourse` carries the function.
  */
object DetailTokens:
  /** What an address token says, before any episode is named.
    *
    * Why: the four episode tokens name no episode, so the token cannot yet be a `MemoryAddress`.
    */
  enum WireAddress:
    case Episode(scope: EpisodeScope)
    case Personal(kind: PersonalKnowledgeKind)
    case General
    case Telling
    case Unresolved

  /** What a discourse token says, before a repetition's earlier words are found.
    *
    * Why: `repetition` needs the earlier words, so the token cannot yet be a `DetailDiscourse`.
    */
  enum WireDiscourse:
    case Content
    case Function(function: InterviewDiscourseFunction)
    case Repetition

  val Kinds: Map[String, DetailContentKind] = Map(
    "event" -> DetailContentKind.Event,
    "participant" -> DetailContentKind.Participant,
    "attribute" -> DetailContentKind.Attribute,
    "temporal" -> DetailContentKind.Temporal,
    "spatial" -> DetailContentKind.Spatial,
    "perceptual" -> DetailContentKind.Perceptual,
    "dialogue" -> DetailContentKind.Dialogue,
    "mental" -> DetailContentKind.MentalState,
    "relation" -> DetailContentKind.Relation,
    "knowledge" -> DetailContentKind.Knowledge,
    "discourse" -> DetailContentKind.Discourse
  )

  val Addresses: Map[String, WireAddress] = Map(
    "target" -> WireAddress.Episode(EpisodeScope.TargetSpecific),
    "other" -> WireAddress.Episode(EpisodeScope.OtherSpecific),
    "extended" -> WireAddress.Episode(EpisodeScope.Extended),
    "repeated" -> WireAddress.Episode(EpisodeScope.RepeatedOrCategoric),
    "general" -> WireAddress.General,
    "autobiographical-fact" -> WireAddress.Personal(PersonalKnowledgeKind.AutobiographicalFact),
    "self-knowledge" -> WireAddress.Personal(PersonalKnowledgeKind.SelfKnowledge),
    "relationship-knowledge" -> WireAddress.Personal(PersonalKnowledgeKind.RelationshipKnowledge),
    "life-period-knowledge" -> WireAddress.Personal(PersonalKnowledgeKind.LifePeriodKnowledge),
    "habit-or-routine" -> WireAddress.Personal(PersonalKnowledgeKind.HabitOrRoutine),
    "telling" -> WireAddress.Telling,
    "unresolved" -> WireAddress.Unresolved
  )

  val Discourse: Map[String, WireDiscourse] = Map(
    "content" -> WireDiscourse.Content,
    "metacognitive" -> WireDiscourse.Function(InterviewDiscourseFunction.Metacognitive),
    "editorial" -> WireDiscourse.Function(InterviewDiscourseFunction.Editorial),
    "evaluation" -> WireDiscourse.Function(InterviewDiscourseFunction.Evaluation),
    "repair" -> WireDiscourse.Function(InterviewDiscourseFunction.ConversationalRepair),
    "task-commentary" -> WireDiscourse.Function(InterviewDiscourseFunction.TaskCommentary),
    "association" -> WireDiscourse.Function(InterviewDiscourseFunction.Association),
    "inference" -> WireDiscourse.Function(InterviewDiscourseFunction.Inference),
    "repetition" -> WireDiscourse.Repetition
  )

/** Reads and admits the recorded replies of a detail-inventory export (`detail-inventory/v1`).
  *
  * Why its own reader: a reply holds quotes of recall, so it is read whole and raw with a plain
  * JSON parser. `AgentReplay.parseReply` rewrites a row label such as `r12` wherever it stands, and
  * `StudyReplay.session` keeps one item per unit and drops the rest, so neither can say what a
  * detail reply held. Every producer value is either admitted through the recall factories or
  * refused with a typed reason; nothing here throws on a reply.
  *
  * Which try is read: the try the Python driver and `StudyReplay.session` accept, the first whose
  * text `AgentReplay.parseReply` reads as an object with a `units` array. The driver stops there,
  * so no later try was recorded. This reader may then refuse that try (for example prose around the
  * object, which the driver's reader strips): that is the mismatch case, counted as
  * `ChunkOutcome.Refused`, and its units are unparsable.
  *
  * Refusals are made at the narrowest level that is sound:
  *
  *   - the export, when it was not written for this build's prompt (protocol, recipe, pinned system
  *     text, unit and chunk lines, retry suffix, or a prompt this build would not render). A reply
  *     to another prompt answers another question;
  *   - the chunk, when the reply as a whole breaks the contract: not one JSON object, text around
  *     the object, a key given twice anywhere, a top-level key other than `units`, or the asked
  *     units out of order. Order is a property of the sequence, so no unit can be singled out, and
  *     a top-level key could be an authority field over every unit;
  *   - the unit, when its item breaks the contract: given twice (neither item can be chosen), or
  *     with a key other than `u` and `atoms`, which could qualify all of its atoms. An item that
  *     names no asked unit is counted as a stray item of the chunk and changes no unit;
  *   - the atom, for everything about one atom: its keys, its quote, its tokens, its `of`, a
  *     duplicate of another atom's quote and kind, and the recall factory's refusals.
  */
object DetailReply:
  import DetailTokens.{WireAddress, WireDiscourse}

  /** Why no session of an export was read. */
  enum ExportRefusal:
    case Unreadable(what: String)

    /** The export records another reply protocol. */
    case NotDetailProtocol(protocol: String)

    /** The export records no prompt recipe, or another one. */
    case RecipeDiffers(found: Option[String])

    /** The export's system text is not this build's pinned `DetailStudy.System`. */
    case SystemDiffers(foundSha256: String)

    /** A replay parameter frozen under the recipe differs: `unitLine`, `chunkLine`, `retrySuffix`.
      */
    case ParameterDiffers(field: String)

    /** The export allows another number of tries than the recipe's `DetailStudy.Attempts`. The
      * number decides which try is read and when a chunk has none, so it decides what is admitted.
      */
    case AttemptsDiffer(found: Int)
    case SessionUnreadable(session: String, reason: String)
    case PromptsInvalid(session: String, failure: StudyReplay.Failure)

    /** A recorded prompt is not the prompt this build renders for its chunk. */
    case PromptDiffers(session: String, chunk: Int)

    /** The session's units do not make a recall inventory. */
    case RecallUnusable(session: String, reason: String)

    /** A try the replay needs was never recorded. */
    case Unrecorded(session: String, chunk: Int, attempt: Int)
    case Exchange(session: String, chunk: Int, attempt: Int, code: String)

    /** The admitted atoms did not make a detail inventory. Never expected: duplicates are refused
      * before the factory runs. Kept as a value so that a defect cannot throw.
      */
    case InventoryRefused(session: String, reasons: NonEmptyChain[DetailRefusal])

  /** Why the accepted try of a chunk was refused whole.
    *
    * Why: a caller must tell apart the ways a whole reply breaks the contract, and count each.
    */
  enum ChunkRefusal:
    /** This reader finds no JSON in the reply, though the driver's reader did (it rewrites `r12`
      * labels and strips a code fence).
      */
    case NotJson

    /** The reply holds one JSON object with other text around it. */
    case SurroundingText

    /** Some object of the reply gives one key twice. */
    case DuplicateKey
    case NotAnObject
    case ExtraKey(key: String)
    case UnitsMissing
    case UnitsNotArray

    /** Asked unit `later` is given before asked unit `earlier`. */
    case UnitsOutOfOrder(earlier: Int, later: Int)

  /** What became of one chunk.
    *
    * Why: "no try was accepted" and "the accepted try was refused here" are different findings, and
    * the second measures how often the driver's reader and this one disagree.
    */
  enum ChunkOutcome:
    /** No try gave a reply the driver accepts; `tries` were made. */
    case NoAcceptedTry(tries: Int)

    /** Try `attempt` (0-based) was accepted by the driver and refused here: the mismatch case. */
    case Refused(attempt: Int, reason: ChunkRefusal)

    /** Try `attempt` (0-based) was read. */
    case Read(attempt: Int)

  /** An item of `units` that answers no asked unit. It changes no unit's outcome.
    *
    * Why: such an item is evidence about the producer, not about any unit, so it is counted apart.
    */
  enum StrayItem:
    case NotAnObject
    case UnitKeyInvalid

    /** The item names a unit this chunk did not ask about. */
    case NotAsked(unit: Int)

  /** Why the item for an asked unit was refused whole.
    *
    * Why: a unit-level refusal leaves the unit unparsable, and its reason must be countable.
    */
  enum UnitRefusal:
    case GivenTwice(items: Int)
    case ExtraKey(key: String)
    case AtomsMissing
    case AtomsNotArray

  /** Why one atom was refused.
    *
    * Why: every producer value is admitted or refused with a reason a caller can count (design
    * contract 12), so that, for example, tabs and no-break spaces show up as numbers.
    */
  enum AtomRefusal:
    case NotAnObject
    case MissingKey(key: String)
    case ExtraKey(key: String)
    case NotAString(key: String)
    case QuoteEmpty
    case QuoteNotFound

    /** The quote occurs `count` times in its unit, counting overlapping occurrences. */
    case QuoteFoundSeveral(count: Int)

    /** The quote begins or ends between the two halves of a surrogate pair. */
    case QuoteSplitsSurrogate
    case UnknownKind(token: String)
    case UnknownAddress(token: String)
    case UnknownDiscourse(token: String)

    /** Kind `discourse` without address `telling`, or address `telling` with another kind. */
    case KindAddressMismatch(kind: String, address: String)

    /** A `telling` atom whose discourse is `content` or `repetition`. */
    case TellingDiscourse(discourse: String)
    case RepetitionWithoutOf
    case OfWithoutRepetition
    case OfNotAnObject
    case OfMissingKey(key: String)
    case OfExtraKey(key: String)
    case OfUnitInvalid
    case OfQuoteNotAString

    /** `of.u` names no unit of the session. */
    case OfUnitNotShown(unit: Int)
    case OfQuoteEmpty
    case OfQuoteNotFound
    case OfQuoteFoundSeveral(count: Int)
    case OfQuoteSplitsSurrogate

    /** The atom's unit opens with whole words said again at once ("A A", "A B A B C", "I, I"), and
      * its `of` names exactly those words in that unit, which occur there twice. Under the contract
      * such a repeat has no lawful `of`: the earlier words occur twice, and a quote long enough to
      * occur once runs into the repeat. Counted apart so that a real run measures how often it
      * happens.
      */
    case ImmediateRepeatAtUnitStart

    /** Another atom of the unit has the same `q` and `kind`; every such atom is refused, because
      * nothing says which one was meant.
      */
    case DuplicateQuoteAndKind

    /** The recall factory refused the atom. */
    case Admission(reason: DetailRefusal)

  /** One refused atom: its position in its unit's `atoms`, and every reason found.
    *
    * Why: independent checks accumulate, so one atom may have several reasons; the position ties
    * them to the reply without keeping its text.
    */
  final case class RefusedAtom(index: Int, reasons: NonEmptyChain[AtomRefusal])

  /** Why an asked unit has no read answer.
    *
    * Why: an unparsable unit says nothing about its details, and the level of the failure says
    * whether the whole chunk or only this unit's item was at fault.
    */
  enum Unreadable:
    case NoAcceptedTry
    case Chunk(reason: ChunkRefusal)
    case Unit(reason: UnitRefusal)

  /** What the replies established for one asked unit.
    *
    * Why: answered, partial, omitted and unparsable are different states, and none may be read as
    * another (design contract 7): an omitted unit is not a unit with no details.
    */
  enum UnitOutcome:
    /** Every atom was admitted; possibly none was given. */
    case Answered(atoms: Vector[RecallDetailAtom])

    /** Some atom was refused. `atoms` are those admitted, possibly none. */
    case Partial(atoms: Vector[RecallDetailAtom], refused: NonEmptyVector[RefusedAtom])

    /** The chunk's reply was read and did not give this unit. */
    case Omitted
    case Unparsable(why: Unreadable)

  /** One asked unit: its number as the export gives it, its recall identifier and its outcome.
    *
    * Why: the wire number is the export's own, so both it and the recall identifier are kept.
    */
  final case class UnitReading(u: Int, unit: RecallUnitId, outcome: UnitOutcome)

  /** One chunk: the tries made, what became of it, and the items that answered no asked unit.
    *
    * Why: the receipt of a chunk is where retries, mismatches and stray items are counted.
    */
  final case class ChunkReading(
      chunk: Int,
      lo: Int,
      hi: Int,
      tries: Int,
      outcome: ChunkOutcome,
      stray: Vector[StrayItem]
  )

  /** One session read and admitted.
    *
    * Why: one value holds everything a reading established, so that a report can be built from it.
    * It is a report value, not a boundary: it can be constructed freely, and only the atoms and the
    * inventory it holds carry the recall factories' guarantees.
    *
    * `inventory` files the answered units only. A partial unit is not inventoried, because an
    * inventory's unit holds all of its atoms and a partial unit's refused atoms are missing; its
    * admitted atoms stay on its `UnitReading`.
    */
  final case class SessionReading(
      participant: String,
      session: String,
      target: EpisodeId,
      recall: RecallInventory,
      units: Vector[UnitReading],
      chunks: Vector[ChunkReading],
      inventory: DetailInventory
  ):
    /** Each atom refusal reason by its case name, counted once per refused atom that has it. */
    def atomRefusals: Map[String, Int] =
      units
        .flatMap(_.outcome match
          case UnitOutcome.Partial(_, refused) => refused.toVector
          case _                               => Vector.empty)
        .flatMap(_.reasons.toChain.toVector.map(reasonName).distinct)
        .groupMapReduce(identity)(_ => 1)(_ + _)

    /** Each unit outcome by name: `answered`, `partial`, `omitted`, `unparsable`. */
    def outcomes: Map[String, Int] =
      units
        .map(_.outcome match
          case UnitOutcome.Answered(_)   => "answered"
          case UnitOutcome.Partial(_, _) => "partial"
          case UnitOutcome.Omitted       => "omitted"
          case UnitOutcome.Unparsable(_) => "unparsable")
        .groupMapReduce(identity)(_ => 1)(_ + _)

  /** The case name of a refusal, for counting. */
  def reasonName(reason: AtomRefusal): String = reason match
    case AtomRefusal.Admission(r) => s"Admission.${r.productPrefix}"
    case other                    => other.productPrefix

  /** The target episode of a session: what its prompt calls "the event, story or film the speaker
    * was asked to recall". A detail export records no source identity, so the episode is derived
    * from the session's own identity (participant, session and `StudyExport.unitsChecksum`), and
    * two sessions' targets are never claimed to be the same episode.
    */
  def targetEpisode(participant: String, session: String, unitsSha256: String): EpisodeId =
    episode(Vector("detail-target-episode/v1", participant, session, unitsSha256))

  /** The episode an `other`, `extended` or `repeated` atom names, which nobody has identified: one
    * episode per mention, derived from the segmentation, the unit, the scope and the quoted span.
    * Two atoms on the same words with the same scope share it; nothing else does.
    */
  def unidentifiedEpisode(
      recall: RecallInventory,
      unit: RecallUnitId,
      scope: EpisodeScope,
      support: TextSpan
  ): EpisodeId =
    episode(
      Vector(
        "detail-unidentified-episode/v1",
        recall.segmentation.digest.hex,
        unit.value,
        scope.productPrefix,
        support.start.toString,
        support.endExclusive.toString
      )
    )

  private def sequence(values: Vector[String]): String =
    values.size.toString + ":" + values.map(v => s"${v.length}:$v").mkString

  // The prefix and 64 hexadecimal digits always satisfy the identifier rules.
  private def episode(values: Vector[String]): EpisodeId =
    EpisodeId.unsafe(s"episode:${Checksum.ofText(sequence(values)).hex}")

  /** Whether the driver accepts a reply, as `StudyReplay.session` does. */
  def driverAccepts(text: String): Boolean =
    AgentReplay.parseReply(text).flatMap(_.hcursor.get[Vector[Json]]("units").toOption).isDefined

  private val strictParser = io.circe.jawn.JawnParser(allowDuplicateKeys = false)

  /** The reply read whole and raw: one JSON object and nothing else. */
  def readRaw(text: String): Either[ChunkRefusal, JsonObject] =
    strictParser.parse(text) match
      case Right(doc) => doc.asObject.toRight(ChunkRefusal.NotAnObject)
      case Left(_)    =>
        val i = text.indexOf('{')
        val j = text.lastIndexOf('}')
        if io.circe.jawn.parse(text).isRight then Left(ChunkRefusal.DuplicateKey)
        else if i != -1 && j > i && io.circe.jawn.parse(text.substring(i, j + 1)).isRight then
          Left(ChunkRefusal.SurroundingText)
        else Left(ChunkRefusal.NotJson)

  /** One unit of the session as the reader needs it: the export's number, the recall identifier,
    * the text as the export gave it, and the offset of its first code unit in the transcript.
    */
  final private[agentmapping] case class Shown(u: Int, id: RecallUnitId, text: String, start: Int)

  /** Where a quote lies in a unit, or why it lies nowhere. */
  private enum Located:
    case At(span: TextSpan)
    case Empty, NotFound, SplitsSurrogate
    case Several(count: Int)

  private def locate(unit: Shown, quote: String): Located =
    if quote.isEmpty then Located.Empty
    else
      val hits = Iterator
        .iterate(unit.text.indexOf(quote))(at => unit.text.indexOf(quote, at + 1))
        .takeWhile(_ >= 0)
        // A quote occurs at most once at each offset, so the search ends even for an empty one.
        .take(unit.text.length + 1)
        .toVector
      hits match
        case Vector(at) =>
          val end = at + quote.length
          def splits(i: Int): Boolean =
            i > 0 && i < unit.text.length && unit.text(i - 1).isHighSurrogate &&
              unit.text(i).isLowSurrogate
          if splits(at) || splits(end) then Located.SplitsSurrogate
          else
            TextSpan
              .of(unit.start + at, unit.start + end)
              .fold(_ => Located.NotFound, Located.At(_))
        case Vector() => Located.NotFound
        case several  => Located.Several(several.size)

  /** True when `text` opens with `quote` as whole words and, after only whitespace or punctuation,
    * says the same words again: "A A", "A B A B C", "I, I went", "the- the dog". A word character
    * is a letter or a digit; "aardvarks" does not open with the word "a".
    */
  private def opensWithRepeat(text: String, quote: String): Boolean =
    def word(c: Char): Boolean = c.isLetterOrDigit
    def wholeAt(at: Int): Boolean =
      text.startsWith(quote, at) && (at + quote.length == text.length ||
        !word(text(at + quote.length)) || !word(quote.last))
    quote.exists(word) && word(quote.head) && wholeAt(0) && {
      val gap = text.drop(quote.length).takeWhile(!word(_)).length
      gap > 0 && wholeAt(quote.length + gap)
    }

  /** An atom whose keys and string values are all present and lawful. */
  final private case class RawAtom(
      q: String,
      kind: String,
      address: String,
      discourse: String,
      of: Option[Json]
  )

  private def shape(atom: Json): ValidatedNec[AtomRefusal, RawAtom] =
    atom.asObject match
      case None         => AtomRefusal.NotAnObject.invalidNec
      case Some(fields) =>
        val allowed = DetailWire.AtomKeys :+ DetailWire.RepetitionKey
        val extra = fields.keys.toVector
          .filterNot(allowed.contains)
          .traverse_(k => AtomRefusal.ExtraKey(k).invalidNec[Unit])
        def string(key: String): ValidatedNec[AtomRefusal, String] = fields(key) match
          case None    => AtomRefusal.MissingKey(key).invalidNec
          case Some(v) => v.asString.toValidNec(AtomRefusal.NotAString(key))
        (
          extra,
          string("q"),
          string("kind"),
          string("address"),
          string("discourse")
        ).mapN { (_, q, kind, address, discourse) =>
          RawAtom(q, kind, address, discourse, fields(DetailWire.RepetitionKey))
        }

  private def token[A](
      table: Map[String, A],
      value: String,
      unknown: String => AtomRefusal
  ): ValidatedNec[AtomRefusal, A] = table.get(value).toValidNec(unknown(value))

  /** The admission context of one session. */
  final private[agentmapping] class Context(
      val recall: RecallInventory,
      val target: EpisodeId,
      val shown: Map[Int, Shown]
  )

  /** The earlier words of a repetition, resolved by the same exact-match rule as a quote. */
  private def earlier(ctx: Context, of: Json): ValidatedNec[AtomRefusal, RepetitionTarget] =
    of.asObject match
      case None         => AtomRefusal.OfNotAnObject.invalidNec
      case Some(fields) =>
        val extra = fields.keys.toVector
          .filterNot(DetailWire.OfKeys.contains)
          .traverse_(k => AtomRefusal.OfExtraKey(k).invalidNec[Unit])
        val unit: ValidatedNec[AtomRefusal, Int] = fields("u") match
          case None    => AtomRefusal.OfMissingKey("u").invalidNec
          case Some(v) =>
            StudyReplay
              .strictInteger(v)
              .filter(_.isValidInt)
              .map(_.toInt)
              .toValidNec(AtomRefusal.OfUnitInvalid)
        val quote: ValidatedNec[AtomRefusal, String] = fields("q") match
          case None    => AtomRefusal.OfMissingKey("q").invalidNec
          case Some(v) => v.asString.toValidNec(AtomRefusal.OfQuoteNotAString)
        (extra, unit, quote).tupled.andThen { (_, u, q) =>
          ctx.shown.get(u) match
            case None        => AtomRefusal.OfUnitNotShown(u).invalidNec
            case Some(named) =>
              locate(named, q) match
                case Located.At(span) => RepetitionTarget(named.id, SpanSet.one(span)).validNec
                case Located.Empty    => AtomRefusal.OfQuoteEmpty.invalidNec
                case Located.NotFound => AtomRefusal.OfQuoteNotFound.invalidNec
                case Located.SplitsSurrogate => AtomRefusal.OfQuoteSplitsSurrogate.invalidNec
                case Located.Several(n)      => AtomRefusal.OfQuoteFoundSeveral(n).invalidNec
        }

  /** The `of` of a repetition named in the atom's own unit, and its quote, when both are given. */
  private def ownUnitOf(unit: Shown, of: Option[Json]): Option[String] =
    of.flatMap(_.asObject).flatMap { fields =>
      val sameUnit = fields("u").flatMap(StudyReplay.strictInteger).contains(BigInt(unit.u))
      fields("q").flatMap(_.asString).filter(_ => sameUnit)
    }

  /** The refusal that an immediate repeat at the unit's start explains. The repeated words occur at
    * least twice in the unit (`opensWithRepeat`), so an `of` that names exactly them is always
    * found several times; no factory refusal can arise from it.
    */
  private def explainedByRepeat(reason: AtomRefusal): Boolean = reason match
    case AtomRefusal.OfQuoteFoundSeveral(_) => true
    case _                                  => false

  private def admitAtom(ctx: Context, unit: Shown, raw: RawAtom) =
    val located: ValidatedNec[AtomRefusal, TextSpan] = locate(unit, raw.q) match
      case Located.At(span)        => span.validNec
      case Located.Empty           => AtomRefusal.QuoteEmpty.invalidNec
      case Located.NotFound        => AtomRefusal.QuoteNotFound.invalidNec
      case Located.SplitsSurrogate => AtomRefusal.QuoteSplitsSurrogate.invalidNec
      case Located.Several(n)      => AtomRefusal.QuoteFoundSeveral(n).invalidNec
    val kind = token(DetailTokens.Kinds, raw.kind, AtomRefusal.UnknownKind(_))
    val address = token(DetailTokens.Addresses, raw.address, AtomRefusal.UnknownAddress(_))
    // The discourse function, with a repetition's earlier words found.
    val discourse: ValidatedNec[AtomRefusal, DetailDiscourse] =
      token(DetailTokens.Discourse, raw.discourse, AtomRefusal.UnknownDiscourse(_)).andThen {
        case WireDiscourse.Repetition =>
          raw.of.fold(AtomRefusal.RepetitionWithoutOf.invalidNec)(
            earlier(ctx, _).map(DetailDiscourse.Repetition(_))
          )
        case _ if raw.of.isDefined     => AtomRefusal.OfWithoutRepetition.invalidNec
        case WireDiscourse.Content     => DetailDiscourse.Content.validNec
        case WireDiscourse.Function(f) => DetailDiscourse.Function(f).validNec
      }
    // Kind `discourse` exactly when address `telling`, and then a function that is a function.
    // Checked from the tokens alone, so it is reported whatever else is wrong with the atom.
    val consistent: ValidatedNec[AtomRefusal, Unit] =
      (
        DetailTokens.Kinds.get(raw.kind),
        DetailTokens.Addresses.get(raw.address),
        DetailTokens.Discourse.get(raw.discourse)
      ) match
        case (Some(k), Some(a), Some(d)) =>
          val telling = a == WireAddress.Telling
          if (k == DetailContentKind.Discourse) != telling then
            AtomRefusal.KindAddressMismatch(raw.kind, raw.address).invalidNec
          else if telling && (d == WireDiscourse.Content || d == WireDiscourse.Repetition) then
            AtomRefusal.TellingDiscourse(raw.discourse).invalidNec
          else ().validNec
        case _ => ().validNec
    val admitted = (located, kind, address, discourse, consistent).tupled.andThen {
      case (span, kind, address, stated, _) =>
        val support = SpanSet.one(span)
        def content(memory: MemoryAddress) =
          RecallDetailAtom.content(ctx.recall, unit.id, kind, support, memory, stated)
        val built = address match
          case WireAddress.Telling =>
            RecallDetailAtom.discourse(ctx.recall, unit.id, support, stated)
          case WireAddress.Episode(EpisodeScope.TargetSpecific) =>
            content(MemoryAddress.Episode(ctx.target, EpisodeScope.TargetSpecific))
          case WireAddress.Episode(scope) =>
            content(
              MemoryAddress.Episode(unidentifiedEpisode(ctx.recall, unit.id, scope, span), scope)
            )
          case WireAddress.Personal(k) => content(MemoryAddress.PersonalKnowledge(k))
          case WireAddress.General     => content(MemoryAddress.GeneralKnowledge)
          case WireAddress.Unresolved  => content(MemoryAddress.Unresolved)
        built.leftMap(_.map(AtomRefusal.Admission(_)))
    }
    admitted.leftMap { reasons =>
      ownUnitOf(unit, raw.of) match
        case Some(quote)
            if reasons.exists(explainedByRepeat) && opensWithRepeat(unit.text, quote) =>
          val rest = reasons.filterNot(explainedByRepeat)
          NonEmptyChain
            .fromChain(rest)
            .fold(NonEmptyChain.one(AtomRefusal.ImmediateRepeatAtUnitStart))(
              _ :+ AtomRefusal.ImmediateRepeatAtUnitStart
            )
        case _ => reasons
    }

  /** Every atom of one unit's item, admitted or refused. */
  private[agentmapping] def admitUnit(ctx: Context, unit: Shown, atoms: Vector[Json]): UnitOutcome =
    val shaped = atoms.map(shape)
    val duplicated: Set[Int] = shaped.zipWithIndex
      .collect { case (Validated.Valid(raw), i) => (raw.q, raw.kind) -> i }
      .groupMap(_._1)(_._2)
      .values
      .filter(_.sizeIs > 1)
      .flatten
      .toSet
    val results = shaped.zipWithIndex.map { (s, i) =>
      val checked =
        if duplicated(i) then AtomRefusal.DuplicateQuoteAndKind.invalidNec
        else s.andThen(admitAtom(ctx, unit, _))
      checked.leftMap(RefusedAtom(i, _)).toEither
    }
    val admitted = results.collect { case Right(atom) => atom }
    NonEmptyVector.fromVector(results.collect { case Left(r) => r }) match
      case None          => UnitOutcome.Answered(admitted)
      case Some(refused) => UnitOutcome.Partial(admitted, refused)

  /** One chunk's accepted reply, read against the units it asked about. */
  private def readChunk(
      ctx: Context,
      asked: Vector[Shown],
      reply: JsonObject
  ): Either[ChunkRefusal, (Vector[(Shown, UnitOutcome)], Vector[StrayItem])] =
    for
      _ <- reply.keys.toVector
        .find(k => !DetailWire.ReplyKeys.contains(k))
        .map(ChunkRefusal.ExtraKey(_))
        .toLeft(())
      units <- reply("units").toRight(ChunkRefusal.UnitsMissing)
      items <- units.asArray.toRight(ChunkRefusal.UnitsNotArray)
      position = asked.map(_.u).zipWithIndex.toMap
      sorted = items.map { item =>
        item.asObject match
          case None         => Left(StrayItem.NotAnObject)
          case Some(fields) =>
            fields("u").flatMap(StudyReplay.strictInteger).filter(_.isValidInt).map(_.toInt) match
              case None                            => Left(StrayItem.UnitKeyInvalid)
              case Some(u) if position.contains(u) => Right(u -> fields)
              case Some(u)                         => Left(StrayItem.NotAsked(u))
      }
      named = sorted.collect { case Right(pair) => pair }
      order = named.map(_._1).distinct
      _ <- order
        .zip(order.drop(1))
        .collectFirst {
          case (a, b) if position(b) < position(a) => ChunkRefusal.UnitsOutOfOrder(b, a)
        }
        .toLeft(())
    yield
      val byUnit = named.groupMap(_._1)(_._2)
      val outcomes = asked.map { unit =>
        val outcome = byUnit.get(unit.u) match
          case None                                => UnitOutcome.Omitted
          case Some(several) if several.sizeIs > 1 =>
            UnitOutcome.Unparsable(Unreadable.Unit(UnitRefusal.GivenTwice(several.size)))
          case Some(one) =>
            val fields = one.head
            fields.keys.toVector.find(k => !DetailWire.UnitKeys.contains(k)) match
              case Some(key) => UnitOutcome.Unparsable(Unreadable.Unit(UnitRefusal.ExtraKey(key)))
              case None      =>
                fields("atoms") match
                  case None => UnitOutcome.Unparsable(Unreadable.Unit(UnitRefusal.AtomsMissing))
                  case Some(atoms) =>
                    atoms.asArray.fold(
                      UnitOutcome.Unparsable(Unreadable.Unit(UnitRefusal.AtomsNotArray))
                    )(admitUnit(ctx, unit, _))
        unit -> outcome
      }
      (outcomes, sorted.collect { case Left(stray) => stray })

  /** Check that an export was written for this build's prompt. */
  def bound(index: StudyExport.Index, recipe: Option[String]): Either[ExportRefusal, Unit] =
    val pinned = Checksum.ofText(DetailStudy.System).hex
    for
      _ <- Either.cond(
        index.protocol == StudyReplay.ReplyProtocol.DetailInventory,
        (),
        ExportRefusal.NotDetailProtocol(index.protocolName)
      )
      _ <- Either.cond(
        recipe.contains(DetailStudy.PromptRecipe),
        (),
        ExportRefusal.RecipeDiffers(recipe)
      )
      found = Checksum.ofText(index.system).hex
      _ <- Either.cond(found == pinned, (), ExportRefusal.SystemDiffers(found))
      _ <- Either.cond(
        index.attempts == DetailStudy.Attempts,
        (),
        ExportRefusal.AttemptsDiffer(index.attempts)
      )
      _ <- Vector(
        "unitLine" -> (index.unitLine == DetailStudy.UnitLine),
        "chunkLine" -> (index.chunkLine == DetailStudy.ChunkLine),
        "retrySuffix" -> (index.retrySuffix == DetailStudy.RetrySuffix)
      ).collectFirst { case (field, false) => ExportRefusal.ParameterDiffers(field) }.toLeft(())
    yield ()

  /** Read and admit one session of a bound export. `serve` answers one prompt from recordings and
    * never calls a model. A missing recording for a try the replay needs refuses the session, as
    * `StudyReplay.session` does.
    */
  def session(
      index: StudyExport.Index,
      session: StudyExport.Session,
      name: String,
      serve: String => Either[ExchangeFailure, ModelReply]
  ): Either[ExportRefusal, SessionReading] =
    def asks(c: StudyReplay.Chunk): String =
      index.chunkLine.replace("{lo}", c.lo.toString).replace("{hi}", c.hi.toString)
    def suffix(n: Int): String =
      if n == 0 then "" else index.retrySuffix.replace("{attempt}", n.toString)
    def attempt(ci: Int, prompt: String, n: Int): Either[ExportRefusal, (Option[String], Int)] =
      if n == DetailStudy.Attempts then Right(None -> n)
      else
        serve(prompt + suffix(n)) match
          case Left(ExchangeFailure.RecordingMissing(_)) =>
            Left(ExportRefusal.Unrecorded(name, ci, n))
          case Left(other) => Left(ExportRefusal.Exchange(name, ci, n, other.code.toString))
          case Right(reply) if driverAccepts(reply.text) => Right(Some(reply.text) -> (n + 1))
          case Right(_)                                  => attempt(ci, prompt, n + 1)
    for
      _ <- StudyReplay
        .validate(session.units, session.chunks, index.line, asks)
        .left
        .map(ExportRefusal.PromptsInvalid(name, _))
      _ <- session.chunks.zipWithIndex
        .collectFirst {
          case (c, i) if c.prompt != DetailStudy.prompt(session.units, c.lo, c.hi) =>
            ExportRefusal.PromptDiffers(name, i)
        }
        .toLeft(())
      prepared <- session.preparedRecall(name).left.map(ExportRefusal.RecallUnusable(name, _))
      shown <- session.units
        .zip(prepared.inventory.units)
        .traverse { (u, extent) =>
          val span = extent.span.minSpan
          Either.cond(
            extent.span.spans.length == 1 && span.length == u.text.length,
            Shown(u.u, extent.id, u.text, span.start),
            ExportRefusal.RecallUnusable(name, s"unit ${u.u} is not one run of its own text")
          )
        }
      target = targetEpisode(
        session.participant,
        session.session,
        StudyExport.unitsChecksum(session.units).hex
      )
      ctx = Context(prepared.inventory, target, shown.map(s => s.u -> s).toMap)
      chunks <- session.chunks.zipWithIndex.traverse { (c, ci) =>
        val asked = shown.filter(s => c.lo <= s.u && s.u <= c.hi)
        attempt(ci, c.prompt, 0).map { (accepted, tries) =>
          def all(why: Unreadable) = asked.map(_ -> UnitOutcome.Unparsable(why))
          accepted match
            case None =>
              (
                ChunkReading(
                  ci,
                  c.lo,
                  c.hi,
                  tries,
                  ChunkOutcome.NoAcceptedTry(tries),
                  Vector.empty
                ),
                all(Unreadable.NoAcceptedTry)
              )
            case Some(text) =>
              readRaw(text).flatMap(readChunk(ctx, asked, _)) match
                case Left(reason) =>
                  (
                    ChunkReading(
                      ci,
                      c.lo,
                      c.hi,
                      tries,
                      ChunkOutcome.Refused(tries - 1, reason),
                      Vector.empty
                    ),
                    all(Unreadable.Chunk(reason))
                  )
                case Right((outcomes, stray)) =>
                  (
                    ChunkReading(ci, c.lo, c.hi, tries, ChunkOutcome.Read(tries - 1), stray),
                    outcomes
                  )
        }
      }
      units = chunks.flatMap(_._2).map((s, o) => UnitReading(s.u, s.id, o))
      answered = units.collect { case UnitReading(_, id, UnitOutcome.Answered(atoms)) =>
        id -> atoms
      }
      inventory <- DetailInventory
        .of(prepared.inventory, answered.map(_._1).toSet, answered.flatMap(_._2))
        .toEither
        .left
        .map(ExportRefusal.InventoryRefused(name, _))
    yield SessionReading(
      session.participant,
      session.session,
      target,
      prepared.inventory,
      units,
      chunks.map(_._1),
      inventory
    )

  /** Read every session of the detail export at `exportDir` from the recordings at `recordings`, as
    * `provider` recorded them. Nothing is written and no model is called.
    */
  def read(
      exportDir: Path,
      recordings: Path,
      provider: String
  ): Either[ExportRefusal, Vector[SessionReading]] =
    def unreadable(what: String): ExportRefusal = ExportRefusal.Unreadable(what)
    val raw =
      try Right(Files.readString(exportDir.resolve("index.json")))
      catch case NonFatal(_) => Left(unreadable("cannot read index.json"))
    for
      text <- raw
      doc <- io.circe.jawn.parse(text).left.map(_ => unreadable("index.json is not JSON"))
      index <- StudyExport.parseIndex(doc).left.map(unreadable)
      _ <- bound(index, doc.hcursor.get[String]("promptRecipe").toOption)
      store <- Recordings.open(recordings).left.map(e => unreadable(e.message))
      readings <- index.sessions.traverse { entry =>
        StudyExport
          .session(exportDir, entry)
          .left
          .map(ExportRefusal.SessionUnreadable(entry.name, _))
          .flatMap { s =>
            session(
              index,
              s,
              entry.name,
              p => TextExchange.replay(store, provider, index.model, index.system, p)
            )
          }
      }
    yield readings
