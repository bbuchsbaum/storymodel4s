package storymodel4s.pipeline.agentmapping

import cats.data.{NonEmptyChain, NonEmptyVector}
import cats.syntax.all.*
import io.circe.{Json, JsonObject}
import java.nio.file.{Files, Path}
import scala.util.control.NonFatal
import storymodel4s.core.{Checksum, EpisodeId, SpanSet, TextSpan}
import storymodel4s.recall.{
  DetailContentKind,
  DetailDiscourse,
  DetailInventory,
  DetailRefusal,
  EpisodeScope,
  MemoryAddress,
  RecallDetailAtom,
  RecallInventory,
  RecallUnitId,
  RepetitionTarget
}

/** The detail block of a study bundle (DL1-5): what a detail-inventory export's recorded replies
  * established for each unit of the session, beside the scene judgements.
  *
  * Why its own block: a scene judgement and a detail inventory answer different questions from
  * different prompts, so the detail block keeps its own protocol and provenance and changes nothing
  * else in the bundle. A bundle written without a detail export has no `detail` key and is
  * byte-identical to one written before this block existed.
  *
  * What binds the two exports: the detail export must be a second export of the same study as the
  * scene export the bundle is built from. It must list the same participant-sessions in the same
  * order, each with the same units (number, row key and text, in order), and each session's recall
  * must read as the same segmentation. `bind` refuses anything else, naming what differs, before a
  * reply is read. Because the units are the same, the block's units are index-aligned with the
  * bundle's `units`.
  *
  * The block holds, per unit: its state (`answered`, `partial`, `omitted` or `unparsable` with a
  * reason token), its span in the transcript, its text, the admitted atoms (identifier, span,
  * quoted text and the wire's tokens for kind, address and discourse, and for a repetition the
  * earlier words), the refused atoms by their position in the reply with one stable token per
  * reason, and the number of code units covered by at least one admitted atom out of the unit's
  * length. An omitted or unparsable unit has no coverage number at all (design contract 7).
  *
  * Reading a block proves that the block is internally consistent, not that it says what the
  * replies said. Every stated atom is admitted again, both through the reader's own rules
  * (`DetailReply.admitUnit`: a quote and a repetition's earlier words occur exactly once in their
  * unit, no two atoms of a unit share quote and kind) and through the recall factories, and the
  * atom it gives must be the atom stated, identifier included. The coverage numbers are derived
  * again, and the whole block is written again from what was read and must be what was stored. What
  * the block cannot show is checked by no one here: atoms reordered or dropped (with coverage fixed
  * to match), a partial unit restated as answered with its refusals removed, or changed reason
  * tokens all still read back. Only the recorded replies can settle those.
  */
object DetailBundle:
  import DetailReply.{AtomRefusal, ChunkRefusal, SessionReading, UnitOutcome, UnitRefusal}
  import DetailTokens.{WireAddress, WireDiscourse}

  private def str(s: String): Json = Json.fromString(s)

  /** Where a detail block came from: the detail export's reply protocol, prompt recipe, model,
    * pinned system-text hash and the hash of its index file. No time and no path.
    *
    * Why: the block's atoms are only as good as the prompt that asked for them, and the index hash
    * names the export (its model, chunking and sessions) exactly.
    */
  final case class Provenance(
      protocol: String,
      promptRecipe: String,
      model: String,
      systemSha256: String,
      indexSha256: String
  ):
    def json: Json = Json.obj(
      "promptRecipe" -> str(promptRecipe),
      "model" -> str(model),
      "systemSha256" -> str(systemSha256),
      "indexSha256" -> str(indexSha256)
    )

  /** One refused atom as the block holds it: its position in its unit's reply `atoms`, and one
    * token for each distinct reason, in the order first found.
    *
    * Why tokens: a reason's parameters (a key, a count) are about the reply, and the block keeps
    * the countable case only.
    */
  final case class RefusedEntry(index: Int, reasons: NonEmptyVector[String])

  /** What the block says about one unit.
    *
    * Why: answered, partial, omitted and unparsable are different states, and none may be read as
    * another (design contract 7).
    */
  enum State:
    case Answered(atoms: Vector[RecallDetailAtom])
    case Partial(atoms: Vector[RecallDetailAtom], refused: NonEmptyVector[RefusedEntry])
    case Omitted

    /** `reason` is one of `UnreadableTokens`. */
    case Unparsable(reason: String)

  /** One unit of the block: the study's number, the recall identifier, its span and text, and its
    * state.
    *
    * Why: a report value that the writer and the reader both pass through, so that reading back is
    * writing again.
    */
  final case class UnitEntry(
      u: Int,
      unit: RecallUnitId,
      span: TextSpan,
      text: String,
      state: State
  ):
    /** The admitted atoms; none for an omitted or unparsable unit. */
    def atoms: Vector[RecallDetailAtom] = state match
      case State.Answered(atoms)   => atoms
      case State.Partial(atoms, _) => atoms
      case _                       => Vector.empty

    /** The number of distinct code units covered by at least one admitted atom. `None` when the
      * unit was omitted or unparsable: nothing was measured, which is not a count of zero.
      */
    def covered: Option[Int] = state match
      case State.Answered(_) | State.Partial(_, _) =>
        Some(SpanSet.of(atoms.flatMap(_.support.refs.toVector)).fold(0)(_.coveredLength))
      case _ => None

    /** The unit's length in UTF-16 code units. */
    def total: Int = text.length

  /** A detail block read back and checked. Built only by `decode`.
    *
    * Why: a loaded block is one whose every atom was admitted again; `inventory` files the answered
    * units, as `DetailReply` does. `admitted` also includes accepted atoms from partial units. Use
    * `units` for completeness and refusal counts. The target is derived from the session.
    */
  final class Block private[DetailBundle] (
      val provenance: Provenance,
      val units: Vector[UnitEntry],
      val inventory: DetailInventory,
      val admitted: DetailInventory,
      val target: EpisodeId
  ):
    override def equals(other: Any): Boolean = other match
      case that: Block =>
        provenance == that.provenance && units == that.units && inventory == that.inventory &&
        admitted == that.admitted && target == that.target
      case _ => false
    override def hashCode: Int = (provenance, units, inventory, admitted, target).##
    override def toString: String = s"DetailBundle.Block(units=${units.size})"

  // Tokens.

  private val KindToken: Map[DetailContentKind, String] = DetailTokens.Kinds.map(_.swap)
  private val AddressToken: Map[WireAddress, String] = DetailTokens.Addresses.map(_.swap)
  private val DiscourseToken: Map[WireDiscourse, String] = DetailTokens.Discourse.map(_.swap)

  /** What an address says on the wire. Every address the wire can produce has a token. */
  private def wireOf(address: MemoryAddress): WireAddress = address match
    case MemoryAddress.Episode(_, scope)    => WireAddress.Episode(scope)
    case MemoryAddress.PersonalKnowledge(k) => WireAddress.Personal(k)
    case MemoryAddress.GeneralKnowledge     => WireAddress.General
    case MemoryAddress.Discourse(_)         => WireAddress.Telling
    case MemoryAddress.Unresolved           => WireAddress.Unresolved

  /** The stable token of a factory refusal. */
  def admissionToken(reason: DetailRefusal): String = reason match
    case DetailRefusal.UnknownUnit(_)                    => "unknown-unit"
    case DetailRefusal.EmptySupport(_)                   => "empty-support"
    case DetailRefusal.SupportOutsideUnit(_, _)          => "support-outside-unit"
    case DetailRefusal.DiscourseAddressOnContent(_, _)   => "discourse-address-on-content"
    case DetailRefusal.AddressStatedForDiscourseKind(_)  => "address-stated-for-discourse-kind"
    case DetailRefusal.DiscourseKindWithoutFunction(_)   => "discourse-kind-without-function"
    case DetailRefusal.RepetitionOnDiscourseKind(_)      => "repetition-on-discourse-kind"
    case DetailRefusal.RepetitionAssertedById(_)         => "repetition-asserted-by-id"
    case DetailRefusal.RepetitionTargetUnknownUnit(_)    => "repetition-target-unknown-unit"
    case DetailRefusal.EmptyRepetitionTarget(_)          => "empty-repetition-target"
    case DetailRefusal.RepetitionTargetOutsideUnit(_, _) => "repetition-target-outside-unit"
    case DetailRefusal.RepetitionOfOwnSupport(_, _)      => "repetition-of-own-support"
    case DetailRefusal.RepetitionTargetNotEarlier(_, _)  => "repetition-target-not-earlier"
    case DetailRefusal.ForeignAtom(_)                    => "foreign-atom"
    case DetailRefusal.UnitNotInventoried(_, _)          => "unit-not-inventoried"
    case DetailRefusal.DuplicateAtom(_)                  => "duplicate-atom"

  /** The stable token of an atom refusal: one per case, a factory refusal by its own case. */
  def atomReasonToken(reason: AtomRefusal): String = reason match
    case AtomRefusal.NotAnObject                => "not-an-object"
    case AtomRefusal.MissingKey(_)              => "missing-key"
    case AtomRefusal.ExtraKey(_)                => "extra-key"
    case AtomRefusal.NotAString(_)              => "not-a-string"
    case AtomRefusal.QuoteEmpty                 => "quote-empty"
    case AtomRefusal.QuoteNotFound              => "quote-not-found"
    case AtomRefusal.QuoteFoundSeveral(_)       => "quote-found-several"
    case AtomRefusal.QuoteSplitsSurrogate       => "quote-splits-surrogate"
    case AtomRefusal.UnknownKind(_)             => "unknown-kind"
    case AtomRefusal.UnknownAddress(_)          => "unknown-address"
    case AtomRefusal.UnknownDiscourse(_)        => "unknown-discourse"
    case AtomRefusal.KindAddressMismatch(_, _)  => "kind-address-mismatch"
    case AtomRefusal.TellingDiscourse(_)        => "telling-discourse"
    case AtomRefusal.RepetitionWithoutOf        => "repetition-without-of"
    case AtomRefusal.OfWithoutRepetition        => "of-without-repetition"
    case AtomRefusal.OfNotAnObject              => "of-not-an-object"
    case AtomRefusal.OfMissingKey(_)            => "of-missing-key"
    case AtomRefusal.OfExtraKey(_)              => "of-extra-key"
    case AtomRefusal.OfUnitInvalid              => "of-unit-invalid"
    case AtomRefusal.OfQuoteNotAString          => "of-quote-not-a-string"
    case AtomRefusal.OfUnitNotShown(_)          => "of-unit-not-shown"
    case AtomRefusal.OfQuoteEmpty               => "of-quote-empty"
    case AtomRefusal.OfQuoteNotFound            => "of-quote-not-found"
    case AtomRefusal.OfQuoteFoundSeveral(_)     => "of-quote-found-several"
    case AtomRefusal.OfQuoteSplitsSurrogate     => "of-quote-splits-surrogate"
    case AtomRefusal.ImmediateRepeatAtUnitStart => "immediate-repeat-at-unit-start"
    case AtomRefusal.DuplicateQuoteAndKind      => "duplicate-quote-and-kind"
    case AtomRefusal.Admission(r)               => "admission:" + admissionToken(r)

  /** Every token `atomReasonToken` gives. A reader admits no other. */
  val AtomReasonTokens: Set[String] = Set(
    "not-an-object",
    "missing-key",
    "extra-key",
    "not-a-string",
    "quote-empty",
    "quote-not-found",
    "quote-found-several",
    "quote-splits-surrogate",
    "unknown-kind",
    "unknown-address",
    "unknown-discourse",
    "kind-address-mismatch",
    "telling-discourse",
    "repetition-without-of",
    "of-without-repetition",
    "of-not-an-object",
    "of-missing-key",
    "of-extra-key",
    "of-unit-invalid",
    "of-quote-not-a-string",
    "of-unit-not-shown",
    "of-quote-empty",
    "of-quote-not-found",
    "of-quote-found-several",
    "of-quote-splits-surrogate",
    "immediate-repeat-at-unit-start",
    "duplicate-quote-and-kind"
  ) ++ Vector(
    "unknown-unit",
    "empty-support",
    "support-outside-unit",
    "discourse-address-on-content",
    "address-stated-for-discourse-kind",
    "discourse-kind-without-function",
    "repetition-on-discourse-kind",
    "repetition-asserted-by-id",
    "repetition-target-unknown-unit",
    "empty-repetition-target",
    "repetition-target-outside-unit",
    "repetition-of-own-support",
    "repetition-target-not-earlier",
    "foreign-atom",
    "unit-not-inventoried",
    "duplicate-atom"
  ).map("admission:" + _)

  /** The stable token of why a unit has no read answer: its level and its case. A chunk with no
    * readable try gives its first try's refusal (`DetailReply.ChunkOutcome.Refused`).
    */
  def unreadableToken(why: DetailReply.Unreadable): String = why match
    case DetailReply.Unreadable.Chunk(r) =>
      "chunk:" + (r match
        case ChunkRefusal.NotJson               => "not-json"
        case ChunkRefusal.SurroundingText       => "surrounding-text"
        case ChunkRefusal.DuplicateKey          => "duplicate-key"
        case ChunkRefusal.NotAnObject           => "not-an-object"
        case ChunkRefusal.ExtraKey(_)           => "extra-key"
        case ChunkRefusal.UnitsMissing          => "units-missing"
        case ChunkRefusal.UnitsNotArray         => "units-not-array"
        case ChunkRefusal.UnitsOutOfOrder(_, _) => "units-out-of-order")
    case DetailReply.Unreadable.Unit(r) =>
      "unit:" + (r match
        case UnitRefusal.GivenTwice(_) => "given-twice"
        case UnitRefusal.ExtraKey(_)   => "extra-key"
        case UnitRefusal.AtomsMissing  => "atoms-missing"
        case UnitRefusal.AtomsNotArray => "atoms-not-array")

  /** Every token `unreadableToken` gives. A reader admits no other. */
  val UnreadableTokens: Set[String] = Set(
    "chunk:not-json",
    "chunk:surrounding-text",
    "chunk:duplicate-key",
    "chunk:not-an-object",
    "chunk:extra-key",
    "chunk:units-missing",
    "chunk:units-not-array",
    "chunk:units-out-of-order",
    "unit:given-twice",
    "unit:extra-key",
    "unit:atoms-missing",
    "unit:atoms-not-array"
  )

  // Binding a detail export to the scene export.

  /** One session of the scene export the bundle is built from.
    *
    * Why: the binding compares the detail export with exactly what the bundle writer holds.
    */
  final case class SceneSession(
      participant: String,
      session: String,
      units: Vector[StudyReplay.RecallUnit],
      recall: RecallInventory
  ):
    /** The participant and session as two fields. Never join them to compare: participant `a_b`
      * with session `c` and participant `a` with session `b_c` join to the same name.
      */
    def key: (String, String) = (participant, session)

  /** A participant-session for a message. `/` is not in a plain name, so the label is unambiguous.
    */
  private def label(key: (String, String)): String = s"${key._1}/${key._2}"

  /** Why a detail export cannot be put in a bundle.
    *
    * Why: each way the two exports can disagree is a different finding (design contract 12).
    */
  enum Unbound:
    case Unreadable(what: String)

    /** The detail export itself was refused by `DetailReply`. */
    case Export(reason: DetailReply.ExportRefusal)

    /** The two exports list other participant-sessions, or the same in another order. Each is a
      * participant and a session, compared as two fields.
      */
    case SessionsDiffer(scene: Vector[(String, String)], detail: Vector[(String, String)])

    /** A session's units differ: their counts, and the scene numbers of the units, compared by
      * position, whose number, row key or text differ.
      */
    case UnitsDiffer(session: String, sceneUnits: Int, detailUnits: Int, differing: Vector[Int])

    /** The session's recall reads as another segmentation. */
    case RecallDiffers(session: String)

    /** A reading the block cannot express. Never expected; kept as a value so it cannot throw. */
    case Unencodable(session: String, u: Int, what: String)

    def message: String = this match
      case Unreadable(what)     => s"detail export: $what"
      case Export(reason)       => s"detail export refused: $reason"
      case SessionsDiffer(s, d) =>
        s"the detail export's sessions [${d.map(label).mkString(", ")}] are not the scene " +
          s"export's [${s.map(label).mkString(", ")}]"
      case UnitsDiffer(s, a, b, d) =>
        s"$s: the detail export's units differ from the scene export's ($a scene units, $b " +
          s"detail units, differing at ${d.mkString(", ")})"
      case RecallDiffers(s)     => s"$s: the detail export's recall is another segmentation"
      case Unencodable(s, u, w) => s"$s unit $u: $w"

  /** A detail export bound to a scene export: its provenance, and one reading per scene session in
    * the scene export's order. Built only by `bind`.
    *
    * Why: the block of session `i` may be written only from a reading checked against that session.
    */
  final class Bound private[DetailBundle] (
      val provenance: Provenance,
      val readings: Vector[SessionReading]
  ):
    /** The block of the scene export's session `i`, which is `participant` and `session` and whose
      * units are `units`. The reading at `i` must be of that participant and session.
      */
    def json(
        i: Int,
        participant: String,
        session: String,
        units: Vector[StudyReplay.RecallUnit]
    ): Either[Unbound, Json] =
      readings
        .lift(i)
        .toRight(Unbound.Unreadable(s"no reading for session $i"))
        .flatMap { r =>
          val read = (r.participant, r.session)
          Either.cond(
            read == (participant, session),
            r,
            Unbound.SessionsDiffer(Vector((participant, session)), Vector(read))
          )
        }
        .flatMap(entries(_, units))
        .flatMap(es => encode(provenance, es))

  private def unreadable(what: String): Unbound = Unbound.Unreadable(what)

  private def indexBytes(dir: Path): Either[Unbound, Array[Byte]] =
    try Right(Files.readAllBytes(dir.resolve("index.json")))
    catch case NonFatal(_) => Left(unreadable("cannot read index.json"))

  /** Bind the detail export at `exportDir` to the scene export's `scene` sessions and read its
    * replies from `recordings` as `provider` recorded them. The export's own binding to this
    * build's prompt, its sessions and each session's units are checked before any reply is read.
    * Nothing is written and no model is called.
    */
  def bind(
      exportDir: Path,
      recordings: Path,
      provider: String,
      scene: Vector[SceneSession]
  ): Either[Unbound, Bound] =
    for
      bytes <- indexBytes(exportDir)
      doc <- io.circe.jawn
        .parseByteArray(bytes)
        .left
        .map(_ => unreadable("index.json is not JSON"))
      index <- StudyExport.parseIndex(doc).left.map(unreadable)
      _ <- DetailReply
        .bound(index, doc.hcursor.get[String]("promptRecipe").toOption)
        .left
        .map(Unbound.Export(_))
      keys = index.sessions.map(e => (e.participant, e.session))
      _ <- Either.cond(keys == scene.map(_.key), (), Unbound.SessionsDiffer(scene.map(_.key), keys))
      _ <- index.sessions.zip(scene).zipWithIndex.traverse_ { case ((entry, s), position) =>
        DetailStudy
          .readSession(exportDir, doc, entry, position)
          .left
          .map(unreadable)
          .flatMap { detail =>
            val differing = s.units.zip(detail.units).collect {
              case (a, b) if a != b => a.u
            }
            Either
              .cond(
                detail.units.size == s.units.size && differing.isEmpty,
                (),
                Unbound.UnitsDiffer(label(s.key), s.units.size, detail.units.size, differing)
              )
              .flatMap { _ =>
                Either.cond(
                  detail.transcript.forall(_.inventory.digest == s.recall.digest),
                  (),
                  Unbound.RecallDiffers(label(s.key))
                )
              }
          }
      }
      readings <- DetailReply.read(exportDir, recordings, provider).left.map(Unbound.Export(_))
      read = readings.map(r => (r.participant, r.session))
      _ <- Either.cond(read == scene.map(_.key), (), Unbound.SessionsDiffer(scene.map(_.key), read))
      _ <- readings.zip(scene).traverse_ { (r, s) =>
        Either.cond(
          r.recall.digest == s.recall.digest,
          (),
          Unbound.RecallDiffers(label(s.key))
        )
      }
      again <- indexBytes(exportDir)
      _ <- Either.cond(
        again.sameElements(bytes),
        (),
        unreadable("index.json changed while it was read")
      )
    yield Bound(
      Provenance(
        index.protocolName,
        DetailStudy.PromptRecipe,
        index.model,
        Checksum.ofText(index.system).hex,
        Checksum.ofBytes(bytes).hex
      ),
      readings
    )

  /** A refused atom as the block holds it: its position and its distinct reason tokens. */
  private[agentmapping] def refusedEntry(atom: DetailReply.RefusedAtom): RefusedEntry =
    RefusedEntry(atom.index, atom.reasons.toNonEmptyVector.map(atomReasonToken).distinct)

  /** The units of one reading, in the scene export's order, with their spans and texts. */
  private def entries(
      reading: SessionReading,
      units: Vector[StudyReplay.RecallUnit]
  ): Either[Unbound, Vector[UnitEntry]] =
    val name = label((reading.participant, reading.session))
    Either
      .cond(
        reading.units.map(_.u) == units.map(_.u) && reading.recall.units.size == units.size,
        (),
        Unbound.Unencodable(name, units.headOption.fold(-1)(_.u), "units are not the session's")
      )
      .flatMap { _ =>
        reading.units.zip(reading.recall.units).zip(units).traverse { case ((r, extent), unit) =>
          val span = extent.span.minSpan
          val state = r.outcome match
            case UnitOutcome.Answered(atoms)         => State.Answered(atoms)
            case UnitOutcome.Partial(atoms, refused) =>
              State.Partial(atoms, refused.map(refusedEntry))
            case UnitOutcome.Omitted         => State.Omitted
            case UnitOutcome.Unparsable(why) => State.Unparsable(unreadableToken(why))
          Either.cond(
            extent.span.spans.length == 1 && span.length == unit.text.length &&
              extent.id == r.unit,
            UnitEntry(r.u, r.unit, span, unit.text, state),
            Unbound.Unencodable(name, r.u, "the unit is not one run of its own text")
          )
        }
      }

  // Writing.

  private def spanFields(span: TextSpan): Vector[(String, Json)] =
    Vector("start" -> Json.fromInt(span.start), "endExclusive" -> Json.fromInt(span.endExclusive))

  /** The text of the transcript at `span`, taken from the unit that holds it, when it does. */
  private def slice(entry: UnitEntry, span: TextSpan): Option[String] =
    val from = span.start - entry.span.start
    val to = span.endExclusive - entry.span.start
    Option.when(from >= 0 && to <= entry.text.length && from <= to)(entry.text.substring(from, to))

  private def oneRun(support: SpanSet): Option[TextSpan] =
    Option.when(support.spans.length == 1)(support.spans.head)

  /** One admitted atom as the block writes it. */
  private def atomJson(
      entry: UnitEntry,
      byId: Map[RecallUnitId, UnitEntry],
      atom: RecallDetailAtom
  ): Either[String, Json] =
    val discourse: Either[String, (String, Vector[(String, Json)])] = atom.discourse match
      case DetailDiscourse.Content     => Right(DiscourseToken(WireDiscourse.Content) -> Vector())
      case DetailDiscourse.Function(f) =>
        DiscourseToken
          .get(WireDiscourse.Function(f))
          .map(_ -> Vector.empty)
          .toRight("a discourse function with no wire token")
      case DetailDiscourse.Repetition(of) =>
        for
          target <- byId.get(of.unit).toRight("a repetition of no unit of the session")
          span <- oneRun(of.support).toRight("a repetition target that is not one run")
          text <- slice(target, span).toRight("a repetition target outside its unit")
        yield DiscourseToken(WireDiscourse.Repetition) -> Vector(
          DetailWire.RepetitionKey -> Json.fromFields(
            Vector("u" -> Json.fromInt(target.u)) ++ spanFields(span) :+ ("text" -> str(text))
          )
        )
    for
      span <- oneRun(atom.support).toRight("a support that is not one run")
      text <- slice(entry, span).toRight("a support outside its unit")
      kind <- KindToken.get(atom.kind).toRight("a kind with no wire token")
      address <- AddressToken.get(wireOf(atom.address)).toRight("an address with no wire token")
      (token, of) <- discourse
    yield Json.fromFields(
      Vector("id" -> str(atom.id.value)) ++ spanFields(span) ++ Vector(
        "text" -> str(text),
        "kind" -> str(kind),
        "address" -> str(address),
        "discourse" -> str(token)
      ) ++ of
    )

  private def unitJson(
      entry: UnitEntry,
      byId: Map[RecallUnitId, UnitEntry]
  ): Either[String, Json] =
    val (token, reason) = entry.state match
      case State.Answered(_)        => ("answered", Vector.empty)
      case State.Partial(_, _)      => ("partial", Vector.empty)
      case State.Omitted            => ("omitted", Vector.empty)
      case State.Unparsable(reason) => ("unparsable", Vector("reason" -> str(reason)))
    val head = Vector(
      "u" -> Json.fromInt(entry.u),
      "unit" -> str(entry.unit.value),
      "state" -> str(token)
    ) ++ reason ++ Vector(
      "span" -> Json.fromFields(spanFields(entry.span)),
      "text" -> str(entry.text)
    )
    val refused = entry.state match
      case State.Partial(_, r) => r.toVector
      case _                   => Vector.empty
    val measured: Either[String, Vector[(String, Json)]] = entry.covered match
      case None          => Right(Vector.empty)
      case Some(covered) =>
        entry.atoms.traverse(atomJson(entry, byId, _)).map { atoms =>
          Vector(
            "atoms" -> Json.fromValues(atoms),
            "refused" -> Json.fromValues(refused.map { r =>
              Json.obj(
                "index" -> Json.fromInt(r.index),
                "reasons" -> Json.fromValues(r.reasons.toVector.map(str))
              )
            }),
            "coveredCodeUnits" -> Json.fromInt(covered)
          )
        }
    measured.map(m => Json.fromFields(head ++ m :+ ("totalCodeUnits" -> Json.fromInt(entry.total))))

  /** The block for one session's units. Key order and number formatting follow the bundle writer:
    * fixed keys in a fixed order, integers as integers.
    */
  private def encode(provenance: Provenance, units: Vector[UnitEntry]): Either[Unbound, Json] =
    val byId = units.map(e => e.unit -> e).toMap
    units
      .traverse(e => unitJson(e, byId).left.map(Unbound.Unencodable("detail", e.u, _)))
      .map { rows =>
        Json.obj(
          "protocol" -> str(provenance.protocol),
          "provenance" -> provenance.json,
          "units" -> Json.fromValues(rows)
        )
      }

  // Reading.

  /** Why a detail block was refused. Any refusal refuses the whole bundle.
    *
    * Why: each way a stored block can disagree with what its atoms give is a different finding
    * (design contract 12). `u` is the study's unit number, `atom` the atom's position in `atoms`.
    */
  enum Invalid:
    case NotABlock(what: String)
    case ProvenanceDiffers(field: String)
    case UnitCount(expected: Int, found: Int)

    /** The unit at `position` does not have the keys or values its state requires. */
    case UnitMalformed(position: Int, what: String)

    /** The unit at `position` names another number, identifier, span, text or length than the
      * session's unit there.
      */
    case UnitDiffers(position: Int, field: String)
    case UnknownState(u: Int, token: String)
    case UnknownReason(u: Int, token: String)
    case AtomMalformed(u: Int, atom: Int, what: String)
    case UnknownToken(u: Int, atom: Int, field: String, token: String)

    /** The atom's span is not inside its unit's span. */
    case AtomOutsideUnit(u: Int, atom: Int)

    /** The atom's span begins or ends between the two halves of a surrogate pair. */
    case AtomSplitsSurrogate(u: Int, atom: Int)

    /** The atom's text is not the unit's text at its span. */
    case TextDoesNotSlice(u: Int, atom: Int)
    case RepetitionTargetInvalid(u: Int, atom: Int, what: String)

    /** The recall factory refused the atom as stated. */
    case AtomRefused(u: Int, atom: Int, reasons: NonEmptyChain[DetailRefusal])

    /** The factory admitted an atom that is not the atom stated: `field` is the first that differs
      * (`id` when only the identifier does).
      */
    case AtomDiffers(u: Int, atom: Int, field: String)
    case CoverageDiffers(u: Int, stated: Option[Json], derived: Option[Int])

    /** The unit's atoms, given again as the wire would give them, are refused by the reader's own
      * rules (`DetailReply.admitUnit`): `atom` is the first refused, with its reasons.
      */
    case WireRefused(u: Int, atom: Int, reasons: NonEmptyChain[AtomRefusal])

    /** The reader's own rules admit the unit's atoms as other atoms than those stated. */
    case WireDiffers(u: Int)
    case InventoryRefused(reasons: NonEmptyChain[DetailRefusal])

    /** The block, written again from what was read, is not the block stored. */
    case NotCanonical

    def message: String = this.toString

  private def strictInt(j: Option[Json]): Option[Int] =
    j.flatMap(StudyReplay.strictInteger).filter(_.isValidInt).map(_.toInt)

  /** True when offset `i` of `text` falls between the two halves of a surrogate pair. */
  private def splits(text: String, i: Int): Boolean =
    i > 0 && i < text.length && text(i - 1).isHighSurrogate && text(i).isLowSurrogate

  /** What the reader needs about one session. */
  final private class Context(
      val recall: RecallInventory,
      val target: EpisodeId,
      val entries: Vector[UnitEntry]
  ):
    val byNumber: Map[Int, UnitEntry] = entries.map(e => e.u -> e).toMap
    val byId: Map[RecallUnitId, UnitEntry] = entries.map(e => e.unit -> e).toMap

  private val AtomKeys =
    Vector("id", "start", "endExclusive", "text", "kind", "address", "discourse")
  private val OfKeys = Vector("u", "start", "endExclusive", "text")

  /** A span stated by `start` and `endExclusive` inside `entry`, with the text it must slice. */
  private def placedSpan(
      fields: JsonObject,
      entry: UnitEntry,
      malformed: String => Invalid,
      outside: Invalid,
      splitting: Invalid,
      notSlicing: Invalid
  ): Either[Invalid, TextSpan] =
    for
      start <- strictInt(fields("start")).toRight(malformed("start"))
      end <- strictInt(fields("endExclusive")).toRight(malformed("endExclusive"))
      text <- fields("text").flatMap(_.asString).toRight(malformed("text"))
      span <- TextSpan.of(start, end).left.map(_ => malformed("span"))
      _ <- Either.cond(entry.span.contains(span), (), outside)
      from = span.start - entry.span.start
      to = span.endExclusive - entry.span.start
      _ <- Either.cond(!splits(entry.text, from) && !splits(entry.text, to), (), splitting)
      _ <- Either.cond(entry.text.substring(from, to) == text, (), notSlicing)
    yield span

  private def token[A](
      table: Map[String, A],
      fields: JsonObject,
      key: String,
      u: Int,
      k: Int
  ): Either[Invalid, A] =
    fields(key).flatMap(_.asString) match
      case None    => Left(Invalid.AtomMalformed(u, k, key))
      case Some(t) => table.get(t).toRight(Invalid.UnknownToken(u, k, key, t))

  /** Admit one stated atom again and require the atom it gives to be the atom stated. */
  private def readAtom(ctx: Context, entry: UnitEntry, k: Int, stated: Json) =
    val u = entry.u
    for
      fields <- stated.asObject.toRight(Invalid.AtomMalformed(u, k, "not an object"))
      span <- placedSpan(
        fields,
        entry,
        Invalid.AtomMalformed(u, k, _),
        Invalid.AtomOutsideUnit(u, k),
        Invalid.AtomSplitsSurrogate(u, k),
        Invalid.TextDoesNotSlice(u, k)
      )
      kind <- token(DetailTokens.Kinds, fields, "kind", u, k)
      address <- token(DetailTokens.Addresses, fields, "address", u, k)
      wire <- token(DetailTokens.Discourse, fields, "discourse", u, k)
      repetition = wire == WireDiscourse.Repetition
      _ <- Either.cond(
        fields.keys.toVector == (if repetition then AtomKeys :+ DetailWire.RepetitionKey
                                 else AtomKeys),
        (),
        Invalid.AtomMalformed(u, k, "keys")
      )
      discourse <- wire match
        case WireDiscourse.Content     => Right(DetailDiscourse.Content)
        case WireDiscourse.Function(f) => Right(DetailDiscourse.Function(f))
        case WireDiscourse.Repetition  =>
          def bad(what: String) = Invalid.RepetitionTargetInvalid(u, k, what)
          for
            of <- fields(DetailWire.RepetitionKey).flatMap(_.asObject).toRight(bad("not an object"))
            _ <- Either.cond(of.keys.toVector == OfKeys, (), bad("keys"))
            n <- strictInt(of("u")).toRight(bad("u"))
            target <- ctx.byNumber.get(n).toRight(bad("no such unit"))
            at <- placedSpan(
              of,
              target,
              bad,
              bad("outside its unit"),
              bad("splits a surrogate pair"),
              bad("text does not slice")
            )
          yield DetailDiscourse.Repetition(RepetitionTarget(target.unit, SpanSet.one(at)))
      support = SpanSet.one(span)
      built = address match
        case WireAddress.Telling =>
          RecallDetailAtom.discourse(ctx.recall, entry.unit, support, discourse)
        case other =>
          val memory = other match
            case WireAddress.Episode(EpisodeScope.TargetSpecific) =>
              MemoryAddress.Episode(ctx.target, EpisodeScope.TargetSpecific)
            case WireAddress.Episode(scope) =>
              MemoryAddress.Episode(
                DetailReply.unidentifiedEpisode(ctx.recall, entry.unit, scope, span),
                scope
              )
            case WireAddress.Personal(p) => MemoryAddress.PersonalKnowledge(p)
            case WireAddress.General     => MemoryAddress.GeneralKnowledge
            case _                       => MemoryAddress.Unresolved
          RecallDetailAtom.content(ctx.recall, entry.unit, kind, support, memory, discourse)
      atom <- built.toEither.left.map(Invalid.AtomRefused(u, k, _))
      again <- atomJson(entry, ctx.byId, atom).left.map(Invalid.AtomMalformed(u, k, _))
      written <- again.asObject.toRight(Invalid.AtomMalformed(u, k, "not an object"))
      _ <- fields.keys.toVector
        .find(key => written(key) != fields(key))
        .orElse(Option.when(written.keys.toVector != fields.keys.toVector)("keys"))
        .map(Invalid.AtomDiffers(u, k, _))
        .toLeft(())
    yield atom

  private def readRefused(position: Int, u: Int, stated: Json): Either[Invalid, RefusedEntry] =
    def bad = Invalid.UnitMalformed(position, "refused")
    for
      fields <- stated.asObject.toRight(bad)
      _ <- Either.cond(fields.keys.toVector == Vector("index", "reasons"), (), bad)
      index <- strictInt(fields("index")).filter(_ >= 0).toRight(bad)
      tokens <- fields("reasons").flatMap(_.asArray).flatMap(_.traverse(_.asString)).toRight(bad)
      reasons <- NonEmptyVector.fromVector(tokens).toRight(bad)
      _ <- tokens.find(t => !AtomReasonTokens(t)).map(Invalid.UnknownReason(u, _)).toLeft(())
      _ <- Either.cond(tokens.distinct == tokens, (), bad)
    yield RefusedEntry(index, reasons)

  /** The stated atoms of one unit, given again as the wire would give them (quote, tokens and a
    * repetition's earlier words by unit and quote), and admitted by the reader's own rules. Every
    * one must be admitted, and as the atom read. The stated atoms were read by `readAtom` first, so
    * their keys and values are present.
    */
  private def readWire(
      ctx: Context,
      entry: UnitEntry,
      stated: Vector[Json],
      admitted: Vector[RecallDetailAtom]
  ): Either[Invalid, Unit] =
    val shown = ctx.entries.map(e => e.u -> DetailReply.Shown(e.u, e.unit, e.text, e.span.start))
    val wire = stated.map { atom =>
      val c = atom.hcursor
      def keep(key: String) = key -> c.downField(key).focus.getOrElse(Json.Null)
      val of = c.downField(DetailWire.RepetitionKey).focus.map { o =>
        DetailWire.RepetitionKey -> Json.obj(
          "u" -> o.hcursor.downField("u").focus.getOrElse(Json.Null),
          "q" -> o.hcursor.downField("text").focus.getOrElse(Json.Null)
        )
      }
      Json.fromFields(
        Vector("q" -> c.downField("text").focus.getOrElse(Json.Null)) ++
          Vector("kind", "address", "discourse").map(keep) ++ of
      )
    }
    val byNumber = shown.toMap
    val reader = DetailReply.Context(ctx.recall, ctx.target, byNumber)
    DetailReply.admitUnit(reader, byNumber(entry.u), wire) match
      case UnitOutcome.Answered(atoms) =>
        Either.cond(atoms == admitted, (), Invalid.WireDiffers(entry.u))
      case UnitOutcome.Partial(_, refused) =>
        Left(Invalid.WireRefused(entry.u, refused.head.index, refused.head.reasons))
      case _ => Left(Invalid.WireDiffers(entry.u))

  /** One stated unit against the session's unit at `position`. */
  private def readUnit(
      ctx: Context,
      position: Int,
      expected: UnitEntry,
      stated: Json
  ): Either[Invalid, UnitEntry] =
    val u = expected.u
    def differs(field: String) = Invalid.UnitDiffers(position, field)
    for
      fields <- stated.asObject.toRight(Invalid.UnitMalformed(position, "not an object"))
      _ <- Either.cond(strictInt(fields("u")).contains(u), (), differs("u"))
      _ <- Either.cond(fields("unit").contains(str(expected.unit.value)), (), differs("unit"))
      _ <- Either.cond(
        fields("span").contains(Json.fromFields(spanFields(expected.span))),
        (),
        differs("span")
      )
      _ <- Either.cond(fields("text").contains(str(expected.text)), (), differs("text"))
      _ <- Either.cond(
        strictInt(fields("totalCodeUnits")).contains(expected.total),
        (),
        differs("totalCodeUnits")
      )
      token <- fields("state").flatMap(_.asString).toRight(Invalid.UnitMalformed(position, "state"))
      state <- token match
        case "omitted"    => Right(State.Omitted)
        case "unparsable" =>
          fields("reason")
            .flatMap(_.asString)
            .toRight(Invalid.UnitMalformed(position, "reason"))
            .flatMap(r =>
              Either.cond(UnreadableTokens(r), State.Unparsable(r), Invalid.UnknownReason(u, r))
            )
        case "answered" | "partial" =>
          val entry = UnitEntry(u, expected.unit, expected.span, expected.text, State.Omitted)
          for
            atoms <- fields("atoms")
              .flatMap(_.asArray)
              .toRight(Invalid.UnitMalformed(position, "atoms"))
            refused <- fields("refused")
              .flatMap(_.asArray)
              .toRight(Invalid.UnitMalformed(position, "refused"))
              .flatMap(_.traverse(readRefused(position, u, _)))
            admitted <- atoms.zipWithIndex.traverse((a, k) => readAtom(ctx, entry, k, a))
            _ <- readWire(ctx, entry, atoms, admitted)
            indices = refused.map(_.index)
            _ <- Either.cond(
              indices == indices.sorted.distinct &&
                indices.forall(_ < atoms.size + refused.size),
              (),
              Invalid.UnitMalformed(position, "refused")
            )
            state <- (token, NonEmptyVector.fromVector(refused)) match
              case ("answered", None)   => Right(State.Answered(admitted))
              case ("partial", Some(r)) => Right(State.Partial(admitted, r))
              case _                    => Left(Invalid.UnitMalformed(position, "refused"))
          yield state
        case other => Left(Invalid.UnknownState(u, other))
      read = UnitEntry(u, expected.unit, expected.span, expected.text, state)
      stated = fields("coveredCodeUnits")
      _ <- Either.cond(
        strictInt(stated) == read.covered && stated.isDefined == read.covered.isDefined,
        (),
        Invalid.CoverageDiffers(u, stated, read.covered)
      )
    yield read

  /** Read a detail block against the session it claims to describe: its participant, session and
    * units as the study gives them, and its recall inventory. `provenance` is the detail export's,
    * regenerated by the caller.
    *
    * Every stated atom is admitted again through the reader's own rules and the recall factory; any
    * atom that does not give itself back, any changed offset, any atom outside its unit, any text
    * that does not slice from its span, any quote or earlier words that do not occur exactly once,
    * and any two atoms of a unit with the same quote and kind refuse the whole block. No stored
    * identifier is trusted. The block is then written again from what was read and must be the
    * block stored. This proves the block consistent, not faithful to the replies (see
    * `DetailBundle`).
    */
  def decode(
      block: Json,
      provenance: Provenance,
      participant: String,
      session: String,
      units: Vector[StudyReplay.RecallUnit],
      recall: RecallInventory
  ): Either[Invalid, Block] =
    val c = block.hcursor
    for
      _ <- Either.cond(
        block.asObject.exists(_.keys.toVector == Vector("protocol", "provenance", "units")),
        (),
        Invalid.NotABlock("keys")
      )
      _ <- Either.cond(
        c.get[String]("protocol").contains(provenance.protocol),
        (),
        Invalid.ProvenanceDiffers("protocol")
      )
      stated <- c.downField("provenance").focus.toRight(Invalid.NotABlock("provenance"))
      _ <- provenance.json.asObject.toVector
        .flatMap(_.toVector)
        .find((k, v) => stated.hcursor.downField(k).focus != Some(v))
        .map(kv => Invalid.ProvenanceDiffers(kv._1))
        .toLeft(())
      _ <- Either.cond(stated == provenance.json, (), Invalid.ProvenanceDiffers("keys"))
      rows <- c.get[Vector[Json]]("units").left.map(_ => Invalid.NotABlock("units"))
      _ <- Either.cond(
        rows.size == units.size && recall.units.size == units.size,
        (),
        Invalid.UnitCount(units.size, rows.size)
      )
      expected <- units.zip(recall.units).zipWithIndex.traverse { case ((unit, extent), i) =>
        val span = extent.span.minSpan
        Either.cond(
          extent.span.spans.length == 1 && span.length == unit.text.length,
          UnitEntry(unit.u, extent.id, span, unit.text, State.Omitted),
          Invalid.UnitDiffers(i, "span")
        )
      }
      target = DetailReply.targetEpisode(
        participant,
        session,
        StudyExport.unitsChecksum(units).hex
      )
      ctx = Context(recall, target, expected)
      read <- rows.zip(expected).zipWithIndex.traverse { case ((row, e), i) =>
        readUnit(ctx, i, e, row)
      }
      answered = read.collect { case UnitEntry(_, id, _, _, State.Answered(atoms)) =>
        id -> atoms
      }
      inventory <- DetailInventory
        .of(recall, answered.map(_._1).toSet, answered.flatMap(_._2))
        .toEither
        .left
        .map(Invalid.InventoryRefused(_))
      measured = read.filter(_.covered.isDefined)
      admitted <- DetailInventory
        .of(recall, measured.map(_.unit).toSet, measured.flatMap(_.atoms))
        .toEither
        .left
        .map(Invalid.InventoryRefused(_))
      again <- encode(provenance, read).left.map(_ => Invalid.NotCanonical)
      _ <- Either.cond(again.noSpaces == block.noSpaces, (), Invalid.NotCanonical)
    yield Block(provenance, read, inventory, admitted, target)
