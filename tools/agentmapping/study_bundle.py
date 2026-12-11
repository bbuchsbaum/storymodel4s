#!/usr/bin/env python3
"""Read study mapping bundles (storymodel4s.agentmapping.bundle/v2) without Scala.

A v2 bundle is one participant-session under one condition and model. For every recall unit it
holds two judgements (narrative: the scene being narrated; referent: the scene the mentioned
content belongs to), each as the reply `stated` it and as it was decided against the source
(`judgement`), beside the two checked records and a source dictionary of films, scenes and rows.

What the values mean:
- `stated` is the answer in the form a scorer reads. `judgement.kind` is one of scene, film (a
  film with no particular scene), time-outside, none, invalid-scene (a real scene that is not a target; it
  still names its film), unknown-scene, unknown-film, invalid, omitted, unparsable-chunk.
- Only scene, film, time-outside and none are answers a record holds as decisions. Every other kind is a
  failed outcome in the record and is never a no-assignment.
- A condition that answers with a time keeps the raw film and time in `stated`, beside the scene
  that contains the time and the scenes near it. `source.clock` holds each film's scene
  intervals as exact fractions. `time-outside` is a time outside the film's clip: it names the
  film and selects no scene, and the record holds it as a choice of the film.
- `extras` are self-reported fields kept verbatim. They are not scores.
- A unit is identified by participant, session and its number `u` (or the study's `row`). The
  `unit` id is derived from the text and can repeat across sessions.

Usage:
    study_bundle.py summary BUNDLE
    study_bundle.py unit BUNDLE U
    study_bundle.py replies BUNDLE_DIR OUT_DIR    reply files, one per bundle, for a scorer
"""

import hashlib
import json
import os
import re
import sys
from fractions import Fraction

SCHEMA = "storymodel4s.agentmapping.bundle/v2"
FIELDS = ("narrative", "referent")


class BundleError(ValueError):
    pass


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


RESERVED = ("u", "row", "unit", "processing") + FIELDS


def record_outcomes(bundle, field):
    """Each unit's outcome in the checked record: (unit id, kind, target key or None)."""
    out = []
    for outcome in bundle["interpretations"][field]["record"]["outcomes"]:
        if outcome["processing_status"]["status"] != "complete":
            out.append((outcome["unit"], "failed", None))
            continue
        decision = outcome["decision"]["value"]
        if decision["support"]["status"] != "categorical":
            raise BundleError("bundle record holds a non-categorical decision")
        target = decision["decoded_target_id"]
        if target["status"] == "present":
            out.append((outcome["unit"], "choice", target["value"]))
        else:
            out.append((outcome["unit"], "none", None))
    return out


TIME = re.compile(r"([0-9]{1,2}):([0-5][0-9](?:\.[0-9]{1,3})?)")
TIME_PROTOCOLS = ("strict-chunked-time/v1",)


def clock_table(source):
    """{film: (duration, [(scene, start, end)])} from a bundle's `source.clock`, exact."""
    table = {}
    for film in source["clock"]["films"]:
        table[film["collection"]] = (
            Fraction(film["durationSeconds"]),
            [
                (s["scene"], Fraction(s["start"]), Fraction(s["end"]))
                for s in film["scenes"]
            ],
        )
    return Fraction(source["clock"]["toleranceSeconds"]), table


def time_prediction(clock, film, time):
    """A raw film and time as the prediction a time condition stores (the rule of the
    library's `StudyReplay.timeStated` and `SceneIntervals.locate`)."""
    tolerance, table = clock
    if time is None:
        if is_int(film):
            return {"status": "answered", "kind": "film", "film": film}
        if film is None:
            return {"status": "answered", "kind": "none"}
        return {"status": "failed", "reason": "invalid-film"}
    raw = {"film_stated": film, "time": time}
    match = TIME.fullmatch(time) if isinstance(time, str) else None
    if not match:
        return {"status": "failed", "reason": "invalid-time", **raw}
    if film is None:
        return {"status": "failed", "reason": "time-without-film", **raw}
    if not is_int(film):
        return {"status": "failed", "reason": "invalid-film", **raw}
    if film not in table:
        return {"status": "failed", "reason": "unknown-film", **raw}
    seconds = int(match.group(1)) * 60 + Fraction(match.group(2))
    duration, scenes = table[film]
    near = [
        s
        for s, start, end in scenes
        if max(start - seconds, seconds - end, 0) <= tolerance
    ]
    rest = {"near": near, **raw, "seconds": float(seconds)}
    if seconds < 0 or seconds > duration:
        return {"status": "answered", "kind": "time_outside", "film": film, **rest}
    inside = [s for s, start, end in scenes if start <= seconds < end]
    scene = inside[0] if inside else scenes[-1][0]
    return {"status": "answered", "kind": "scene", "scene": scene, **rest}


def judge(stated, scenes, films, clock=None, timed=False):
    """The judgement a stated answer gives against the bundle's source dictionary, and the
    record outcome it requires. The same rule as the library's `StudyRecord.judge`. A time
    answer is first converted again from its raw film and time and must be what is stored.
    """
    failed = ("failed", None)
    if not isinstance(stated, dict):
        raise BundleError("a stated answer is not an object")
    if "time" in stated:
        if clock is None or not timed:
            raise BundleError("a time answer in a bundle with no clip clock")
        if time_prediction(clock, stated.get("film_stated"), stated["time"]) != stated:
            raise BundleError("a time answer is not what its film and time give")
        if stated.get("kind") == "time_outside" and stated.get("status") == "answered":
            film = films.get(stated["film"])
            if film is None or not film["isTarget"]:
                raise BundleError("a time is placed in a film that is not a target")
            return (
                {"kind": "time-outside", "collection": stated["film"]},
                ("choice", film["target"]),
            )
    elif timed and stated.get("status") == "answered" and stated.get("kind") == "scene":
        raise BundleError(
            "a scene without a time in a condition that answers with a time"
        )
    if stated.get("status") == "failed":
        reason = stated.get("reason")
        if not isinstance(reason, str):
            raise BundleError("a failure has no reason")
        if reason in ("omitted", "unparsable-chunk"):
            return {"kind": reason}, failed
        return {"kind": "invalid", "reason": reason}, failed
    if stated.get("status") != "answered":
        raise BundleError("a stated answer is neither answered nor failed")
    kind = stated.get("kind")
    if kind == "scene":
        number = stated.get("scene")
        if not is_int(number):
            raise BundleError("a stated scene is not an integer")
        scene = scenes.get(number)
        if scene is None:
            return {"kind": "unknown-scene", "stated": str(number)}, failed
        judgement = {"scene": number}
        if "collection" in scene:
            judgement["collection"] = scene["collection"]
        if scene["isTarget"]:
            return {"kind": "scene", **judgement}, ("choice", scene["target"])
        return {"kind": "invalid-scene", **judgement}, failed
    if kind == "film":
        number = stated.get("film")
        if not is_int(number):
            raise BundleError("a stated film is not an integer")
        film = films.get(number)
        if film is None or not film["isTarget"]:
            return {"kind": "unknown-film", "stated": str(number)}, failed
        return {"kind": "film", "collection": number}, ("choice", film["target"])
    if kind == "none":
        return {"kind": "none"}, ("none", None)
    raise BundleError("a stated answer has an unknown kind")


def answers_digest(units, field):
    """The digest a record names for the answers it was made from (the library's
    `StudyBundle.answersDigest`): per unit its number, the kind of answer or the failure and its
    reason, and the scene, film and time the answer holds where it holds them."""

    def token(stated, key):
        if key not in stated:
            return "-"
        value = stated[key]
        if value is None:
            return "null"
        if is_int(value):
            return str(value)
        if isinstance(value, str):
            return "s:" + hashlib.sha256(value.encode("utf-8")).hexdigest()
        return "x"

    lines = []
    for unit in units:
        stated = unit[field]["stated"]
        if stated.get("status") == "answered":
            kind = stated.get("kind", "?")
        else:
            kind = "failed:" + stated.get("reason", "?")
        if not isinstance(kind, str):
            raise BundleError("a stated kind or reason is not text")
        held = "\t".join(
            token(stated, key) for key in ("scene", "film", "film_stated", "time")
        )
        lines.append(f'{unit["u"]}\t{kind}\t{held}\n')
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def decision_receipt(record):
    for receipt in record["stage_assumption_receipts"]:
        if receipt["stage"] == "Decision":
            return receipt["provenance"]["asserted"]["value"]
    raise BundleError("a record has no decision receipt")


def check_transcript(bundle):
    """Check canonical UTF-16 spans against the text and both record inventories.

    Raw bytes and the segmenter itself require the export and Scala readback. This is an
    internal-consistency check, not independent proof that the heuristic boundaries are right.
    """
    segmentation = bundle["provenance"]["segmentation"]
    if segmentation["kind"] == "supplied":
        if segmentation["recipe"] != "supplied-units/v1" or "recall" in bundle:
            raise BundleError("supplied segmentation has incompatible provenance")
        return
    if (
        segmentation["kind"] != "segmenter"
        or segmentation["recipe"] != "recall-segmenter/v1"
    ):
        raise BundleError("unknown segmentation recipe")
    recall = bundle["recall"]
    if (
        recall["recipe"] != segmentation["recipe"]
        or recall["rawSha256"] != segmentation["artifactSha256"]
        or recall["canonicalization"] != "story-source/v1"
        or recall["offsetUnit"] != "utf-16-code-units"
    ):
        raise BundleError("transcript provenance differs")
    text = recall["canonicalText"]
    try:
        canonical_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        encoded = text.encode("utf-16-le")
    except UnicodeError as error:
        raise BundleError("canonical transcript has malformed Unicode") from error
    if canonical_hash != recall["canonicalSha256"]:
        raise BundleError("canonical transcript checksum differs")
    described = recall["units"]
    rows = bundle["units"]
    if (
        not all(is_int(u["u"]) for u in described)
        or not all(is_int(u["row"]) for u in rows)
        or [u["u"] for u in described] != list(range(1, len(rows) + 1))
        or [u["u"] for u in rows] != [u["u"] for u in described]
        or [u["row"] for u in rows] != [u["u"] for u in described]
        or [u["unit"] for u in described] != [u["unit"] for u in rows]
    ):
        raise BundleError("transcript unit keys differ")
    previous_end = 0
    for unit in described:
        pieces = []
        if not unit["spans"]:
            raise BundleError("transcript unit has no spans")
        for span in unit["spans"]:
            start, end = span["start"], span["endExclusive"]
            if (
                not is_int(start)
                or not is_int(end)
                or not 0 <= previous_end <= start < end <= len(encoded) // 2
            ):
                raise BundleError("invalid canonical transcript span")
            try:
                pieces.append(encoded[start * 2 : end * 2].decode("utf-16-le"))
            except UnicodeDecodeError as error:
                raise BundleError("transcript span splits a surrogate pair") from error
            previous_end = end
        if "".join(pieces) != unit["text"]:
            raise BundleError("transcript unit text differs from its spans")
    for field in FIELDS:
        inventory = bundle["interpretations"][field]["record"]["inventory"]
        if (
            inventory["transcript_checksum"] != recall["canonicalSha256"]
            or inventory["word_id_policy"]["input_artifact"] != recall["rawSha256"]
        ):
            raise BundleError("transcript differs from record inventory")
        expected = [
            (u["unit"], [(s["start"], s["endExclusive"]) for s in u["spans"]])
            for u in described
        ]
        actual = [
            (u["id"], [(s["start"], s["end_exclusive"]) for s in u["spans"]])
            for u in inventory["units"]
        ]
        if actual != expected:
            raise BundleError("transcript spans differ from record inventory")


DETAIL_PROTOCOL = "detail-inventory/v1"
DETAIL_PROVENANCE = ("promptRecipe", "model", "systemSha256", "indexSha256")
DETAIL_STATES = ("answered", "partial", "omitted", "unparsable")
DETAIL_ATOM_KEYS = (
    "id",
    "start",
    "endExclusive",
    "text",
    "kind",
    "address",
    "discourse",
)
DETAIL_OF_KEYS = ("u", "start", "endExclusive", "text")
DETAIL_REPETITION = "repetition"

# The detail wire's tokens: the one place this reader holds them. They are the tables of
# `DetailBundle.scala` (`UnreadableTokens`, `AtomReasonTokens`) and `DetailReply.scala`
# (`DetailTokens`); test_study_bundle.py parses those sources and requires the same sets.
DETAIL_KINDS = frozenset(
    (
        "event",
        "participant",
        "attribute",
        "temporal",
        "spatial",
        "perceptual",
        "dialogue",
        "mental",
        "relation",
        "knowledge",
        "discourse",
    )
)
DETAIL_ADDRESSES = frozenset(
    (
        "target",
        "other",
        "extended",
        "repeated",
        "general",
        "autobiographical-fact",
        "self-knowledge",
        "relationship-knowledge",
        "life-period-knowledge",
        "habit-or-routine",
        "telling",
        "unresolved",
    )
)
DETAIL_DISCOURSE = frozenset(
    (
        "content",
        "metacognitive",
        "editorial",
        "evaluation",
        "repair",
        "task-commentary",
        "association",
        "inference",
        DETAIL_REPETITION,
    )
)
UNREADABLE_TOKENS = frozenset(
    (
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
        "unit:atoms-not-array",
    )
)
ADMISSION_TOKENS = frozenset(
    (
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
        "duplicate-atom",
    )
)
ATOM_REASON_TOKENS = frozenset(
    (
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
        "duplicate-quote-and-kind",
    )
) | frozenset("admission:" + t for t in ADMISSION_TOKENS)


class DetailError(BundleError):
    """A detail block refused: the session, the study's unit number (None for the block as a
    whole), the atom's position when one is at fault, and the check by name. The message never
    holds recall text, a quote or a stated token."""

    def __init__(self, session, unit, check, atom=None):
        self.session, self.unit, self.check, self.atom = session, unit, check, atom
        where = "detail" if unit is None else f"detail unit {unit}"
        if atom is not None:
            where += f" atom {atom}"
        super().__init__(f"{session} {where}: {check}")


class Utf16:
    """A text as UTF-16 code units, the offsets the library's spans count."""

    def __init__(self, text):
        try:
            self.encoded = text.encode("utf-16-le")
        except UnicodeError:
            raise ValueError("malformed Unicode") from None
        self.units = [
            int.from_bytes(self.encoded[i : i + 2], "little")
            for i in range(0, len(self.encoded), 2)
        ]

    def __len__(self):
        return len(self.units)

    def splits(self, i):
        """True when offset `i` falls between the two halves of a surrogate pair."""
        return (
            0 < i < len(self.units)
            and 0xD800 <= self.units[i - 1] <= 0xDBFF
            and 0xDC00 <= self.units[i] <= 0xDFFF
        )

    def slice(self, start, end):
        return self.encoded[start * 2 : end * 2].decode("utf-16-le")


def _keys(value):
    return tuple(value) if isinstance(value, dict) else None


def _token(value, known):
    return isinstance(value, str) and value in known


def check_detail(bundle):
    """Refuse a detail block (DL1-5) that is not consistent with itself and with the bundle.

    The checks a reader can make without the recorded replies, as the library's
    `DetailBundle.decode` makes them: the protocol and the provenance keys; one block unit per
    bundle unit, with the same number and unit identifier in the same order (and, when the
    bundle holds its transcript, the same span and text); a known state; an unparsable unit's
    reason from the known tokens; no atoms, refusals or coverage on an omitted or unparsable
    unit; each atom's keys and tokens, its span inside its unit, on no surrogate boundary and
    slicing to its text; a repetition's earlier words likewise inside the unit it names;
    refusal positions and reason tokens; and the covered code units, the union of the atom
    spans counted once.

    What this does not check: that an atom's identifier is the one its content gives; the
    recall factory's rules (kind against address, a repetition of earlier words); the reply
    reader's unit rules (`DetailReply.admitUnit`: each quote, and each repetition's earlier
    words, occurs exactly once in its unit; no two atoms of a unit share quote and kind; no
    immediate repeat at a unit's start; the telling's discourse values); and anything only the
    replies show. The library's `DetailBundle.decode` checks all but the last.
    """
    provenance = bundle["provenance"]
    session = f'{provenance["participant"]}_{provenance["session"]}'
    block = bundle["detail"]

    def refuse(check, unit=None, atom=None):
        raise DetailError(session, unit, check, atom)

    if _keys(block) != ("protocol", "provenance", "units"):
        refuse("block-keys")
    if block["protocol"] != DETAIL_PROTOCOL:
        refuse("protocol")
    stated = block["provenance"]
    if _keys(stated) != DETAIL_PROVENANCE or not all(
        isinstance(v, str) for v in stated.values()
    ):
        refuse("provenance")
    rows = block["units"]
    if not isinstance(rows, list) or len(rows) != len(bundle["units"]):
        refuse("unit-count")
    transcript = (
        {u["u"]: u for u in bundle["recall"]["units"]} if "recall" in bundle else {}
    )
    texts = {}
    for row, scene in zip(rows, bundle["units"]):
        if (
            not isinstance(row, dict)
            or not is_int(row.get("u"))
            or row["u"] != scene["u"]
            or row.get("unit") != scene["unit"]
        ):
            refuse("unit-unaligned", scene["u"])
        u = row["u"]
        span, text = row.get("span"), row.get("text")
        if (
            _keys(span) != ("start", "endExclusive")
            or not isinstance(text, str)
            or not is_int(span["start"])
            or not is_int(span["endExclusive"])
        ):
            refuse("unit-malformed", u)
        try:
            coded = Utf16(text)
        except ValueError:
            refuse("unit-malformed", u)
        start, end = span["start"], span["endExclusive"]
        if not 0 <= start <= end or end - start != len(coded):
            refuse("unit-span", u)
        if not is_int(row.get("totalCodeUnits")) or row["totalCodeUnits"] != len(coded):
            refuse("total-code-units", u)
        if u in transcript:
            spans = transcript[u]["spans"]
            if (
                transcript[u]["text"] != text
                or len(spans) != 1
                or (spans[0]["start"], spans[0]["endExclusive"]) != (start, end)
            ):
                refuse("unit-unaligned", u)
        texts[u] = (start, coded)

    def placed(fields, owner, unit, atom, prefix=""):
        """The span of `fields` inside unit `owner`, refused unless it slices to its text."""
        start, end, text = (
            fields.get("start"),
            fields.get("endExclusive"),
            fields.get("text"),
        )
        if not (is_int(start) and is_int(end) and isinstance(text, str)) or start > end:
            refuse(prefix + "atom-malformed", unit, atom)
        origin, coded = texts[owner]
        if not origin <= start <= end <= origin + len(coded):
            refuse(prefix + "atom-outside-unit", unit, atom)
        if coded.splits(start - origin) or coded.splits(end - origin):
            refuse(prefix + "atom-splits-surrogate", unit, atom)
        if coded.slice(start - origin, end - origin) != text:
            refuse(prefix + "text-does-not-slice", unit, atom)
        return start, end

    for row in rows:
        u = row["u"]
        state = row.get("state")
        if state not in DETAIL_STATES:
            refuse("unknown-state", u)
        head = ("u", "unit", "state") + (("reason",) if state == "unparsable" else ())
        measured = (
            ("atoms", "refused", "coveredCodeUnits")
            if state in DETAIL_STATES[:2]
            else ()
        )
        if _keys(row) != head + ("span", "text") + measured + ("totalCodeUnits",):
            refuse("unit-keys" if measured else "unmeasured-unit-has-measures", u)
        if state == "unparsable" and not _token(row["reason"], UNREADABLE_TOKENS):
            refuse("unknown-reason", u)
        if not measured:
            continue
        atoms, refused = row["atoms"], row["refused"]
        if not isinstance(atoms, list) or not isinstance(refused, list):
            refuse("unit-keys", u)
        covered = set()
        for k, atom in enumerate(atoms):
            if not isinstance(atom, dict):
                refuse("atom-malformed", u, k)
            repetition = atom.get("discourse") == DETAIL_REPETITION
            if _keys(atom) != DETAIL_ATOM_KEYS + (("of",) if repetition else ()):
                refuse("atom-keys", u, k)
            if not isinstance(atom["id"], str):
                refuse("atom-malformed", u, k)
            start, end = placed(atom, u, u, k)
            if start == end:
                refuse("atom-empty", u, k)
            for key, known in (
                ("kind", DETAIL_KINDS),
                ("address", DETAIL_ADDRESSES),
                ("discourse", DETAIL_DISCOURSE),
            ):
                if not _token(atom[key], known):
                    refuse(f"unknown-{key}", u, k)
            if repetition:
                of = atom["of"]
                if (
                    _keys(of) != DETAIL_OF_KEYS
                    or not is_int(of["u"])
                    or of["u"] not in texts
                ):
                    refuse("repetition-target-invalid", u, k)
                placed(of, of["u"], u, k, "repetition-")
            covered.update(range(start, end))
        positions = []
        for entry in refused:
            if (
                _keys(entry) != ("index", "reasons")
                or not is_int(entry["index"])
                or entry["index"] < 0
                or not isinstance(entry["reasons"], list)
                or not entry["reasons"]
            ):
                refuse("refused-malformed", u)
            if not all(_token(t, ATOM_REASON_TOKENS) for t in entry["reasons"]):
                refuse("unknown-reason", u)
            if len(set(entry["reasons"])) != len(entry["reasons"]):
                refuse("refused-malformed", u)
            positions.append(entry["index"])
        if (
            positions != sorted(set(positions))
            or any(p >= len(atoms) + len(refused) for p in positions)
            or (state == "answered") != (not refused)
        ):
            refuse("refused-malformed", u)
        if not is_int(row["coveredCodeUnits"]) or row["coveredCodeUnits"] != len(
            covered
        ):
            refuse("coverage-differs", u)


def check(bundle):
    """Refuse a bundle that is not consistent with itself.

    Every judgement is derived again from its stated answer and the source dictionary and must
    be what the row holds; each record must then hold that outcome for the unit. Each record
    must be its slot's, under the bundle's condition and protocol, and must name the bundle's
    model, provider, instruction and units, and the digest of the answers as stated.

    What this cannot check: that the unit numbers and row keys are the study's, and that the
    records are intact. Both need the study export; the library's `StudyBundle.decode` checks
    them. A scorer's join against its reference catches a row key the study does not have.
    """
    for key in ("provenance", "interpretations", "units", "source"):
        if key not in bundle:
            raise BundleError(f"bundle has no {key}")
    check_transcript(bundle)
    provenance = bundle["provenance"]
    units = bundle["units"]
    numbers = [unit["u"] for unit in units]
    if (
        not numbers
        or not all(is_int(n) for n in numbers)
        or len(set(numbers)) != len(numbers)
    ):
        raise BundleError("unit numbers must be distinct integers")
    scenes = {s["scene"]: s for s in bundle["source"]["scenes"]}
    films = {c["collection"]: c for c in bundle["source"]["collections"]}
    timed = provenance["protocol"] in TIME_PROTOCOLS
    if timed != ("clock" in bundle["source"]):
        raise BundleError("a time condition needs a clip clock, and no other has one")
    clock = clock_table(bundle["source"]) if timed else None
    for unit in units:
        extras = unit["extras"]
        if not isinstance(extras, dict) or any(key in RESERVED for key in extras):
            raise BundleError(f'unit {unit["u"]}: an extra uses a row\'s own key')
    for field in FIELDS:
        slot = bundle["interpretations"][field]
        policy = f'agent-localization:{provenance["condition"]}:{provenance["protocol"]}:{field}'
        receipt = decision_receipt(slot["record"])
        declared = slot["record"]["policies"]["decision_policy_id"]
        if not (slot["policy"] == declared.get("id") == receipt["policy"] == policy):
            raise BundleError(f"the {field} slot does not hold the {field} record")
        producer = receipt["provider"]
        if (
            producer.get("model") != provenance["model"]
            or producer.get("provider") != provenance["provider"]
            or receipt["config"] != provenance["systemSha256"]
            or provenance["segmentation"]["artifactSha256"] not in receipt["inputs"]
            or bundle["source"]["artifact"] not in receipt["inputs"]
        ):
            raise BundleError(
                f"the {field} record is not from the run the bundle names"
            )
        outcomes = record_outcomes(bundle, field)
        if [o[0] for o in outcomes] != [unit["unit"] for unit in units]:
            raise BundleError(f"unit rows do not match the {field} record's units")
        for unit, (_, kind, target) in zip(units, outcomes):
            where = f'unit {unit["u"]} {field}'
            judgement, expected = judge(
                unit[field]["stated"], scenes, films, clock, timed
            )
            if unit[field]["judgement"] != judgement:
                raise BundleError(
                    f"{where}: the judgement does not follow from the stated answer"
                )
            if expected != (kind, target):
                raise BundleError(
                    f'{where}: row says {judgement["kind"]}, record says {kind}'
                )
    for field in FIELDS:
        receipt = decision_receipt(bundle["interpretations"][field]["record"])
        if answers_digest(units, field) not in receipt["inputs"]:
            raise BundleError(
                f"the {field} answers are not the ones the record was made from"
            )
    for unit in units:
        kinds = {unit[f]["judgement"]["kind"] for f in FIELDS}
        whole = kinds & {"omitted", "unparsable-chunk"}
        processing = (
            "answered" if not whole else (kinds.pop() if len(kinds) == 1 else None)
        )
        if unit["processing"] != processing:
            raise BundleError("a unit's processing does not match its judgements")
    if "detail" in bundle:
        check_detail(bundle)
    return bundle


def load(path):
    with open(path, encoding="utf-8") as handle:
        bundle = json.load(handle)
    if not isinstance(bundle, dict) or bundle.get("schema") != SCHEMA:
        raise BundleError(f"not a {SCHEMA} document")
    try:
        return check(bundle)
    except (KeyError, TypeError, AttributeError) as error:
        raise BundleError(f"malformed bundle: {error!r}")


def reply_document(bundle):
    """The bundle as the reply file a scorer reads: one row per unit, keyed by the study's row."""
    provenance = bundle["provenance"]
    units = []
    for unit in bundle["units"]:
        row = {"u": unit["u"], "row": unit["row"]}
        for field in ("referent", "narrative"):
            row[field] = unit[field]["stated"]
        row.update(unit["extras"])
        units.append(row)
    return {
        "participant": provenance["participant"],
        "session": provenance["session"],
        "model": provenance["model"],
        "condition": provenance["condition"],
        "manifestSha256": provenance["manifestSha256"],
        "units": units,
    }


def load_directory(directory):
    """Every bundle in a directory, checked, by file name. Refuses a directory with none."""
    names = sorted(n for n in os.listdir(directory) if n.endswith(".bundle.json"))
    if not names:
        raise BundleError("no bundles in the directory")
    bundles = {name: load(os.path.join(directory, name)) for name in names}
    for name, b in bundles.items():
        if (
            name
            != f'{b["provenance"]["participant"]}_{b["provenance"]["session"]}.bundle.json'
        ):
            raise BundleError(f"{name} is not named for its participant and session")
    keys = {
        (b["provenance"]["participant"], b["provenance"]["session"])
        for b in bundles.values()
    }
    if len(keys) != len(bundles):
        raise BundleError("two bundles for one participant-session")
    for key in ("condition", "model", "protocol", "manifestSha256"):
        if len({b["provenance"][key] for b in bundles.values()}) != 1:
            raise BundleError(f"the bundles do not share one {key}")
    return bundles


def describe(judgement, bundle):
    kind = judgement["kind"]
    films = {c["collection"]: c["label"] for c in bundle["source"]["collections"]}
    if kind in ("scene", "invalid-scene"):
        film = judgement.get("collection")
        where = f' in film {film} "{films[film]}"' if film in films else ""
        note = " (not a target)" if kind == "invalid-scene" else ""
        return f'scene {judgement["scene"]}{where}{note}'
    if kind == "film":
        film = judgement["collection"]
        return f'film {film} "{films[film]}", no particular scene'
    if kind == "time-outside":
        film = judgement["collection"]
        return f'film {film} "{films[film]}", at a time outside its clip'
    if kind == "none":
        return "no assignment"
    detail = judgement.get("stated") or judgement.get("reason")
    return f"failed: {kind}" + (f" ({detail})" if detail else "")


def summary(bundle):
    provenance = bundle["provenance"]
    lines = [
        f'{provenance["participant"]} {provenance["session"]}: {len(bundle["units"])} units',
        f'condition {provenance["condition"]}; model {provenance["model"]} via '
        f'{provenance["provider"]}; protocol {provenance["protocol"]}; '
        f'model calls {provenance["modelCalls"]}',
        f'units {provenance["segmentation"]["kind"]} ({provenance["segmentation"]["recipe"]})',
    ]
    for field in FIELDS:
        counts = {}
        for unit in bundle["units"]:
            kind = unit[field]["judgement"]["kind"]
            counts[kind] = counts.get(kind, 0) + 1
        lines.append(
            f"{field}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
        )
    source = bundle["source"]
    lines.append(
        f'source: {len(source["collections"])} films, {len(source["scenes"])} scenes, '
        f'{len(source["rows"])} rows'
    )
    if "detail" in bundle:
        lines.append(detail_summary(bundle))
    return lines


def detail_summary(bundle):
    """One line on the detail block: its protocol and model, the states and the atom counts."""
    detail = bundle["detail"]
    counts = {}
    for row in detail["units"]:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    atoms = sum(len(row.get("atoms", ())) for row in detail["units"])
    refused = sum(len(row.get("refused", ())) for row in detail["units"])
    states = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
    return (
        f'detail ({detail["protocol"]}, model {detail["provenance"]["model"]}): {states}; '
        f"{atoms} atoms, {refused} refused"
    )


def describe_detail(bundle, number):
    """One unit of the detail block: its state, its covered and total code units, one line per
    atom as `[start, end) kind address discourse "text"`, then the refused atoms by position.

    This prints recall text (each atom's quoted words). It is for a person reading their own
    bundle on request; nothing else in this reader prints an atom's text.
    """
    if "detail" not in bundle:
        raise BundleError("the bundle has no detail block")
    for row in bundle["detail"]["units"]:
        if str(row["u"]) != str(number):
            continue
        state = row["state"]
        head = f'detail unit {row["u"]} ({row["unit"]}): {state}'
        if state == "unparsable":
            head += f' ({row["reason"]})'
        total = row["totalCodeUnits"]
        if "coveredCodeUnits" not in row:
            return [head, f"covered: not measured ({state}); {total} code units"]
        lines = [
            head + f': {len(row["atoms"])} atoms, {len(row["refused"])} refused',
            f'covered {row["coveredCodeUnits"]} of {total} code units',
        ]
        for atom in row["atoms"]:
            line = (
                f'[{atom["start"]}, {atom["endExclusive"]}) {atom["kind"]} '
                f'{atom["address"]} {atom["discourse"]} '
                + json.dumps(atom["text"], ensure_ascii=False)
            )
            if "of" in atom:
                of = atom["of"]
                line += (
                    f' (repeats unit {of["u"]} [{of["start"]}, {of["endExclusive"]}) '
                    + json.dumps(of["text"], ensure_ascii=False)
                    + ")"
                )
            lines.append(line)
        for entry in row["refused"]:
            reasons = ", ".join(entry["reasons"])
            lines.append(f'refused: reply atom {entry["index"]}: {reasons}')
        return lines
    raise BundleError(f"no detail unit {number}")


def describe_unit(bundle, number):
    for unit in bundle["units"]:
        if str(unit["u"]) == str(number):
            lines = [
                f'unit {unit["u"]} (row {json.dumps(unit["row"])}): {unit["processing"]}'
            ]
            if "recall" in bundle:
                detail = next(
                    u for u in bundle["recall"]["units"] if u["u"] == unit["u"]
                )
                spans = ", ".join(
                    f'[{s["start"]}, {s["endExclusive"]})' for s in detail["spans"]
                )
                lines.append(f"canonical UTF-16 spans: {spans}")
                lines.append("text: " + json.dumps(detail["text"], ensure_ascii=False))
            for field in FIELDS:
                lines.append(f"{field}: " + describe(unit[field]["judgement"], bundle))
            for key, value in unit["extras"].items():
                lines.append(f"{key} (self-reported): {json.dumps(value)}")
            return lines
    raise BundleError(f"no unit {number}")


def write_replies(directory, output):
    if os.path.exists(output):
        raise BundleError("output exists")
    bundles = load_directory(directory)
    os.makedirs(output)
    for bundle in bundles.values():
        doc = reply_document(bundle)
        name = f'{doc["participant"]}_{doc["session"]}.json'
        with open(os.path.join(output, name), "w", encoding="utf-8") as handle:
            json.dump(doc, handle, indent=1)
            handle.write("\n")
    return len(bundles)


def main(argv):
    try:
        if len(argv) == 2 and argv[0] == "summary":
            print("\n".join(summary(load(argv[1]))))
            return 0
        if len(argv) == 3 and argv[0] == "unit":
            print("\n".join(describe_unit(load(argv[1]), argv[2])))
            return 0
        if len(argv) == 3 and argv[0] == "replies":
            print(f"bundles={write_replies(argv[1], argv[2])}")
            return 0
    except (BundleError, OSError, KeyError, json.JSONDecodeError) as error:
        print(f"refused: {error!r}", file=sys.stderr)
        return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
