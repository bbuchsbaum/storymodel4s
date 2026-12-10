#!/usr/bin/env python3
r"""Every assignment of a study in one table: one row per recall unit of every session.

Usage:
    bundle_table.py BUNDLE_DIR --export EXPORT OUT.tsv [--format json] [--allow-unresolved]

BUNDLE_DIR holds one v2 bundle per participant-session, named PARTICIPANT_SESSION.bundle.json:
the output directory of `agentStudyBundle`, or of `agentStudyExecute` (its `bundles/` is found).
EXPORT is the study export the bundles were built from: `index.json` and its session files.

Where each value is read:
- From the bundle: both judgements (narrative: the scene being narrated; referent: the scene the
  mentioned content belongs to), as stated and as judged against the source; what the replies
  established for the unit; the self-reported fields `alts`, `rows` and `conf`, verbatim; and
  the source dictionary that resolves a scene, a film or a cited row. A source row's time is
  ticks on its part's own clock. A bundle holds no timebase, so the table gives no seconds.
- From the export: which sessions and units the study has; which self-reported fields the
  condition asked for, so "not requested" differs from "left out of the reply"; and the unit's
  text when the study supplied the units. A bundle whose units came from our segmenter holds
  its own text. Export text is shown beside a judgement only when it is the transcript that
  both of the bundle's records name (same checksum, same unit spans); otherwise the text is
  left empty.

What the values mean, and what they do not:
- A judgement of kind `none` is the producer's answer that the unit has no source. A failure
  (omitted, unparsable-chunk, invalid, invalid-scene, unknown-scene, unknown-film) is never a
  `none`: it has a failure reason, and no scene or film.
- Alternatives and confidence are self-reports, as the reply wrote them. Alternatives are for
  the narrative scene only and are not a distribution. Confidence is not calibrated.
- A self-reported field has a status beside it: `value`; `null` (the reply said null);
  `absent` (asked for, and left out of the reply); `malformed` (not the form asked for, kept
  as replied); `no-reply` (the unit has no reply); `not-requested` (the condition did not ask).
- The reply does not say which judgement a cited row supports. A row that resolves is a valid
  reference, not evidence that it supports the claim. Each cited row is one JSON object: `row`,
  `status` (resolved or not-in-source) and, when resolved, `scene`, `scene_label`, `film`,
  `film_label`, `part`, `start_tick`, `end_tick`, `is_target` and `text`, where null means the
  source row has none.
- `status` is about this table, not the producer: `unresolved` means the command could not
  find, read or resolve something, and `problems` lists what. No unit is dropped, and a value
  that is unavailable is an empty cell (null in JSON), never a default. The problems are:
  bundle-missing, bundle-unreadable, bundle-not-from-export (its model, condition, protocol,
  instruction or manifest is not the export's), session-not-in-export,
  export-session-unreadable, unit-not-in-bundle, unit-not-in-export, row-key-differs,
  text-unverified (the export's units are not the bundle's transcript, so no text is shown),
  text-differs-from-export, cited-row-not-in-source and cited-rows-malformed. A session with
  neither a readable bundle nor readable units has one row, with no unit number.

Exit status: 0; 1 when any row is unresolved, unless --allow-unresolved (the table is written
either way); 2 for a refusal, which writes nothing.

Format: tab-separated, one header line, then one line per unit, ordered by participant,
session and unit number. No cell holds a raw tab or line break. A text cell escapes backslash,
tab, line feed and carriage return as \\, \t, \n and \r, and any other control or
line-separator character as \uXXXX. A JSON cell holds one compact JSON value. Cells are not
quoted, and text and JSON hold quote characters, so read the file with quoting turned off
(Python `csv.QUOTE_NONE`, pandas `quoting=3`, R `quote = ""`). `read_table` reads a table back
into the values it was written from. `--format json` writes the same rows as a JSON array of
objects.
"""

import argparse
import hashlib
import json
import os
import re
import sys

import study_bundle

FIELDS = study_bundle.FIELDS
is_int = study_bundle.is_int

EXPORT_SCHEMAS = (
    "storymodel4s.agentmapping.study-export/v1",
    "storymodel4s.agentmapping.study-export/v2",
)
# The kinds a record holds as decisions. Every other kind is a failed outcome (study_bundle).
ANSWERS = ("scene", "film", "time-outside", "none")
# The reply contract's names for the self-reported fields (the library's AgentAnswers).
ALTERNATIVES, CITED, CONFIDENCE = "alts", "rows", "conf"
# What a bundle's provenance and the export's index must agree on: (bundle key, index key).
SHARED = (
    ("model", "model"),
    ("condition", "condition"),
    ("protocol", "replyProtocol"),
    ("systemSha256", "systemSha256"),
    ("manifestSha256", "manifestSha256"),
)
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")

TEXT, JSON = "text", "json"
SELF_REPORT = "value, null, absent, malformed, no-reply or not-requested"


def judgement_columns(field):
    return (
        (
            f"{field}_kind",
            TEXT,
            f"{field}: scene, film, time-outside or none, else a failure's kind",
        ),
        (
            f"{field}_scene",
            JSON,
            "the chosen scene's number; empty unless the kind is scene",
        ),
        (f"{field}_scene_label", TEXT, "that scene's label in the source"),
        (
            f"{field}_film",
            JSON,
            "the film's number, when the kind is scene, film or time-outside",
        ),
        (f"{field}_film_label", TEXT, "that film's label in the source"),
        (
            f"{field}_failure",
            TEXT,
            "why there is no answer; empty for an answer, `none` included",
        ),
    )


# (name, how the cell is encoded, one line of help), in the table's column order.
COLUMNS = (
    ("participant", TEXT, "the participant, as the export's index names it"),
    ("session", TEXT, "the session, as the export's index names it"),
    ("u", JSON, "the study's number for the unit"),
    ("row", JSON, "JSON: the study's own row key for the unit"),
    (
        "status",
        TEXT,
        "ok, or unresolved: this command could not resolve something for the row",
    ),
    (
        "problems",
        JSON,
        "JSON array of what was not resolved, `code` or `code: detail`; [] if ok",
    ),
    (
        "processing",
        TEXT,
        "answered, omitted or unparsable-chunk: what the replies established",
    ),
    ("text", TEXT, "the recall unit's text"),
    *judgement_columns("narrative"),
    *judgement_columns("referent"),
    ("alternatives_status", TEXT, SELF_REPORT),
    (
        "alternatives",
        JSON,
        "JSON as replied: [[scene, p], ...], self-reported, narrative only",
    ),
    ("confidence_status", TEXT, SELF_REPORT),
    ("confidence", JSON, "JSON as replied: self-reported confidence, not calibrated"),
    ("cited_rows_status", TEXT, SELF_REPORT),
    (
        "cited_rows",
        JSON,
        "JSON array: each cited source row with its scene, ticks and text",
    ),
    ("narrative_stated", JSON, "JSON: the narrative answer as the reply stated it"),
    ("referent_stated", JSON, "JSON: the referent answer as the reply stated it"),
    ("extras_other", JSON, "JSON object: any other self-reported fields, verbatim"),
    ("text_source", TEXT, "bundle or export: where the text was read"),
    (
        "unit_id",
        TEXT,
        "the bundle's unit id, derived from the text; it can repeat across sessions",
    ),
    (
        "condition",
        TEXT,
        "the condition: the bundle's, or the export's when no bundle was read",
    ),
    ("model", TEXT, "the model: the bundle's, or the export's when no bundle was read"),
)


class TableError(ValueError):
    """A refusal: the command cannot say what the study is, or cannot write the table."""


def read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def read_index(export):
    """The export's index: the study's sessions, and what all of them share."""
    try:
        index = read_json(os.path.join(export, "index.json"))
    except (OSError, ValueError) as error:
        raise TableError(
            f"cannot read the export's index.json ({type(error).__name__})"
        ) from error
    try:
        sessions = index["sessions"]
        usable = (
            index["schema"] in EXPORT_SCHEMAS
            and all(isinstance(index[key], str) for _, key in SHARED)
            and isinstance(index["extras"], list)
            and all(isinstance(key, str) for key in index["extras"])
            and isinstance(sessions, list)
            and all(isinstance(entry["file"], str) for entry in sessions)
            and all(
                isinstance(entry[key], str) and NAME.fullmatch(entry[key])
                for entry in sessions
                for key in ("participant", "session")
            )
        )
    except (KeyError, TypeError):
        usable = False
    if not usable:
        raise TableError("the export's index.json is not a study export's index")
    names = [f'{entry["participant"]}_{entry["session"]}' for entry in sessions]
    if len(set(names)) != len(names):
        raise TableError("the export lists a participant-session twice")
    return index


def read_session(export, entry):
    """(a session's units as the export lists them, None), or (None, why they cannot be read)."""
    name = entry["file"]
    try:
        document = read_json(os.path.join(export, name))
    except (OSError, ValueError) as error:
        return None, f"{name} cannot be read ({type(error).__name__})"
    try:
        units = document["units"]
        named = (document["participant"], document["session"]) == (
            entry["participant"],
            entry["session"],
        )
        usable = (
            isinstance(units, list)
            and len(units) > 0
            and all(
                is_int(unit["u"])
                and "row" in unit
                and isinstance(unit["text"], str)
                and unit["text"]
                for unit in units
            )
            and len({unit["u"] for unit in units}) == len(units)
        )
    except (KeyError, TypeError):
        return None, f"{name} is malformed"
    if not named:
        return None, f"{name} is not the session the index names"
    if not usable:
        return None, f"{name} is malformed"
    return units, None


def bundle_files(directory):
    """(the directory that holds the bundles, their file names): BUNDLE_DIR or its `bundles/`."""

    def names(path):
        return sorted(
            name for name in os.listdir(path) if name.endswith(".bundle.json")
        )

    try:
        found = names(directory)
        nested = os.path.join(directory, "bundles")
        if not found and os.path.isdir(nested):
            directory, found = nested, names(nested)
    except OSError as error:
        raise TableError(
            f"cannot read the bundle directory ({type(error).__name__})"
        ) from error
    if not found:
        raise TableError("no bundles in the bundle directory")
    return directory, found


def is_text(value):
    return isinstance(value, str)


def is_missing_or(form, value):
    return value is None or form(value)


def read_bundle(path, name):
    """((a checked bundle, its lookups), None), or (None, why the bundle cannot be read)."""
    try:
        bundle = study_bundle.load(path)
        provenance, source = bundle["provenance"], bundle["source"]
        if name != f'{provenance["participant"]}_{provenance["session"]}.bundle.json':
            return None, "not named for its participant and session"
        lookups = {
            "scenes": {scene["scene"]: scene for scene in source["scenes"]},
            "films": {film["collection"]: film for film in source["collections"]},
            "rows": {row["row"]: row for row in source["rows"]},
            # Only a bundle whose units came from our segmenter holds their text.
            "text": {unit["u"]: unit["text"] for unit in bundle["recall"]["units"]}
            if "recall" in bundle
            else None,
        }
        # The reader checks the unit rows against the records and reads the source dictionary
        # as written. The table looks rows, scenes and films up by number and writes labels
        # and names as text, so those must have that form.
        well_formed = (
            all(isinstance(provenance[key], str) for key in ("condition", "model"))
            and all(isinstance(unit["unit"], str) for unit in bundle["units"])
            and all(
                is_int(number)
                and is_missing_or(is_int, scene.get("collection"))
                and is_missing_or(is_text, scene.get("label"))
                for number, scene in lookups["scenes"].items()
            )
            and all(
                is_int(number) and is_missing_or(is_text, film.get("label"))
                for number, film in lookups["films"].items()
            )
            and all(
                is_int(number) and is_missing_or(is_int, row.get("scene"))
                for number, row in lookups["rows"].items()
            )
        )
        if not well_formed:
            return None, "the source dictionary or a name is malformed"
    except study_bundle.BundleError as error:
        return None, str(error)
    except (
        OSError,
        ValueError,
        LookupError,
        ArithmeticError,
        TypeError,
        AttributeError,
    ) as error:
        return None, f"{type(error).__name__}: {error}"
    return (bundle, lookups), None


def export_text_is_the_bundles(bundle, units):
    """Whether the export's unit texts are the transcript that both of the bundle's records name.

    For units the study supplied, the transcript is the unit texts joined by line breaks (the
    library's `PreparedRecall.supplied`). Each record's inventory holds that transcript's
    checksum and every unit's span in UTF-16 code units, so text from another export, or the
    same text cut into other units, is not shown beside this bundle's judgements.
    """
    try:
        if [unit["u"] for unit in units] != [unit["u"] for unit in bundle["units"]]:
            return False
        texts = [unit["text"] for unit in units]
        checksum = hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()
        expected, at = [], 0
        for unit, text in zip(bundle["units"], texts):
            length = len(text.encode("utf-16-le")) // 2
            expected.append((unit["unit"], [(at, at + length)]))
            at += length + 1
        for field in FIELDS:
            inventory = bundle["interpretations"][field]["record"]["inventory"]
            held = [
                (
                    unit["id"],
                    [(span["start"], span["end_exclusive"]) for span in unit["spans"]],
                )
                for unit in inventory["units"]
            ]
            if inventory["transcript_checksum"] != checksum or held != expected:
                return False
        return True
    except (KeyError, TypeError, UnicodeError):
        return False


def label(table, number):
    """A scene's or film's label in the source dictionary; None when the source gives none."""
    return (table.get(number) or {}).get("label") or None


def judgement_cells(field, unit, lookups):
    """One judgement's cells. A scene or a film is given only for an answer the record holds as
    a decision; what a failed answer stated stays in the `stated` cell and the failure reason."""
    judgement = unit[field]["judgement"]
    kind = judgement["kind"]
    scene = judgement.get("scene") if kind == "scene" else None
    film = (
        judgement.get("collection")
        if kind in ("scene", "film", "time-outside")
        else None
    )
    failure = None
    if kind not in ANSWERS:
        if kind == "invalid-scene":
            detail = judgement.get("scene")
        else:
            detail = judgement.get("stated") or judgement.get("reason")
        failure = kind if detail is None else f"{kind}: {detail}"
    return {
        f"{field}_kind": kind,
        f"{field}_scene": scene,
        f"{field}_scene_label": label(lookups["scenes"], scene),
        f"{field}_film": film,
        f"{field}_film_label": label(lookups["films"], film),
        f"{field}_failure": failure,
        f"{field}_stated": unit[field]["stated"],
    }


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_alternatives(value):
    return isinstance(value, list) and all(
        isinstance(pair, list)
        and len(pair) == 2
        and is_int(pair[0])
        and is_number(pair[1])
        for pair in value
    )


def is_rows(value):
    return isinstance(value, list) and all(is_int(number) for number in value)


def self_report(unit, key, requested, well_formed):
    """(status, value as the reply wrote it) of one self-reported field of a unit."""
    extras = unit["extras"]
    if key in extras:
        value = extras[key]
        if value is None:
            return "null", None
        return ("value" if well_formed(value) else "malformed"), value
    if key not in requested:
        return "not-requested", None
    return ("absent" if unit["processing"] == "answered" else "no-reply"), None


def resolve_row(number, lookups):
    """A cited row as the source dictionary resolves it: its scene, film, ticks and text."""
    row = lookups["rows"].get(number)
    if row is None:
        return {"row": number, "status": "not-in-source"}
    scene = row.get("scene")
    film = (lookups["scenes"].get(scene) or {}).get("collection")
    return {
        "row": number,
        "status": "resolved",
        "scene": scene,
        "scene_label": label(lookups["scenes"], scene),
        "film": film,
        "film_label": label(lookups["films"], film),
        "part": row.get("part"),
        "start_tick": row.get("startTick"),
        "end_tick": row.get("endTick"),
        "is_target": row.get("isTarget"),
        "text": row.get("text"),
    }


def unit_cells(unit, lookups, requested):
    """(the cells a bundle's unit row gives, what could not be resolved in them)."""
    cells = {"unit_id": unit["unit"], "processing": unit["processing"]}
    problems = []
    for field in FIELDS:
        cells.update(judgement_cells(field, unit, lookups))
    cells["alternatives_status"], cells["alternatives"] = self_report(
        unit, ALTERNATIVES, requested, is_alternatives
    )
    cells["confidence_status"], cells["confidence"] = self_report(
        unit, CONFIDENCE, requested, is_number
    )
    status, cited = self_report(unit, CITED, requested, is_rows)
    if status == "value":
        cited = [resolve_row(number, lookups) for number in cited]
        problems += [
            f'cited-row-not-in-source: {row["row"]}'
            for row in cited
            if row["status"] != "resolved"
        ]
    elif status == "malformed":
        problems.append("cited-rows-malformed")
    cells["cited_rows_status"], cells["cited_rows"] = status, cited
    cells["extras_other"] = {
        key: value
        for key, value in unit["extras"].items()
        if key not in (ALTERNATIVES, CITED, CONFIDENCE)
    }
    return cells, problems


def finish(row, problems):
    row["status"] = "unresolved" if problems else "ok"
    row["problems"] = problems
    return row


def session_rows(index, participant, session, units, loaded, shared):
    """Every row of one participant-session: each unit the export lists or the bundle holds.

    `units` is the export's (None when it has none to give), `loaded` the bundle and its lookups
    (None when there is none to read), and `shared` what is wrong with the session as a whole.
    A session with neither still gets one row, with no unit number.
    """
    shared = list(shared)
    blank = dict.fromkeys(name for name, _, _ in COLUMNS)
    blank.update(
        participant=participant,
        session=session,
        condition=index["condition"],
        model=index["model"],
    )
    bundle, lookups = loaded or (None, None)
    listed = {unit["u"]: unit for unit in units or ()}
    held, bound = {}, False
    if bundle is not None:
        provenance = bundle["provenance"]
        blank.update(condition=provenance["condition"], model=provenance["model"])
        held = {unit["u"]: unit for unit in bundle["units"]}
        if units is not None and lookups["text"] is None:
            bound = export_text_is_the_bundles(bundle, units)
    if not listed and not held:
        return [finish(blank, shared)]
    rows = []
    for number in sorted(set(listed) | set(held)):
        row, problems = dict(blank, u=number), list(shared)
        theirs, ours = listed.get(number), held.get(number)
        if ours is None and bundle is not None:
            problems.append("unit-not-in-bundle")
        if theirs is None and units is not None:
            problems.append("unit-not-in-export")
        row["row"] = (ours or theirs)["row"]
        if ours is not None and theirs is not None and ours["row"] != theirs["row"]:
            problems.append("row-key-differs: export has " + to_json(theirs["row"]))
        if ours is not None:
            cells, unresolved = unit_cells(ours, lookups, index["extras"])
            row.update(cells)
            problems += unresolved
        if ours is not None and lookups["text"] is not None:
            row.update(text=lookups["text"][number], text_source="bundle")
            if theirs is not None and theirs["text"] != row["text"]:
                problems.append("text-differs-from-export")
        elif theirs is not None and (ours is None or bound):
            # With no judgement in the row there is nothing for the export's text to be wrong about.
            row.update(text=theirs["text"], text_source="export")
        elif theirs is not None:
            problems.append("text-unverified")
        rows.append(finish(row, problems))
    return rows


def build(bundle_dir, export):
    """Every row of the study's table, in order, as {column: value} with None for unavailable."""
    index = read_index(export)
    directory, names = bundle_files(bundle_dir)
    rows, expected = [], set()
    for entry in index["sessions"]:
        name = f'{entry["participant"]}_{entry["session"]}.bundle.json'
        expected.add(name)
        shared = []
        loaded = None
        if name in names:
            loaded, why = read_bundle(os.path.join(directory, name), name)
            if loaded is None:
                shared.append(f"bundle-unreadable: {why}")
            else:
                made = loaded[0]["provenance"]
                differ = [b for b, i in SHARED if made.get(b) != index[i]]
                if differ:
                    shared.append("bundle-not-from-export: " + ", ".join(differ))
        else:
            shared.append("bundle-missing")
        units, why = read_session(export, entry)
        if units is None:
            shared.append(f"export-session-unreadable: {why}")
        rows += session_rows(
            index, entry["participant"], entry["session"], units, loaded, shared
        )
    for name in names:
        if name in expected:
            continue
        loaded, why = read_bundle(os.path.join(directory, name), name)
        if loaded is None:
            shared = [f"bundle-unreadable: {name}: {why}", "session-not-in-export"]
            rows += session_rows(index, None, None, None, None, shared)
        else:
            provenance = loaded[0]["provenance"]
            rows += session_rows(
                index,
                provenance["participant"],
                provenance["session"],
                None,
                loaded,
                ["session-not-in-export"],
            )
    rows.sort(
        key=lambda row: (
            row["participant"] or "",
            row["session"] or "",
            row["u"] is not None,
            row["u"] or 0,
        )
    )
    return rows


# Characters a line reader may break a line at, and lone surrogates, which UTF-8 cannot write.
BREAKS = r"\x85\N{LINE SEPARATOR}\N{PARAGRAPH SEPARATOR}\ud800-\udfff"
BREAKS_JSON = re.compile("[" + BREAKS + "]")
BREAKS_TEXT = re.compile(r"[\\\x00-\x1f" + BREAKS + "]")
NAMED = {"\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r"}
UNNAMED = {escaped[1]: raw for raw, escaped in NAMED.items()}


def code_point(match):
    return f"\\u{ord(match.group()):04x}"


def to_json(value, **options):
    """A JSON value as text with no character a line reader would break a line at."""
    options.setdefault("separators", (",", ":"))
    return BREAKS_JSON.sub(code_point, json.dumps(value, ensure_ascii=False, **options))


def escape(text):
    """A text cell: backslash, tab and line breaks by name, other controls as \\uXXXX."""
    return BREAKS_TEXT.sub(
        lambda match: NAMED.get(match.group()) or code_point(match), text
    )


def unescape(cell):
    """The text a text cell was written from. Refuses an escape `escape` does not write."""

    def raw(match):
        code = match.group(1)
        if code in UNNAMED:
            return UNNAMED[code]
        if len(code) == 5:
            return chr(int(code[1:], 16))
        raise TableError("a text cell holds an unknown escape")

    return re.sub(r"\\(u[0-9a-f]{4}|.|$)", raw, cell)


def to_tsv(rows):
    def cell(kind, value):
        if value is None:
            return ""
        return escape(value) if kind == TEXT else to_json(value)

    lines = ["\t".join(name for name, _, _ in COLUMNS)]
    for row in rows:
        lines.append("\t".join(cell(kind, row[name]) for name, kind, _ in COLUMNS))
    return "\n".join(lines) + "\n"


def read_table(path):
    """The rows of a tab-separated table this command wrote, as `build` gave them."""
    with open(path, encoding="utf-8", newline="") as handle:
        lines = handle.read().split("\n")
    if lines[-1] != "" or lines[0].split("\t") != [name for name, _, _ in COLUMNS]:
        raise TableError("not a table this command wrote")
    rows = []
    for line in lines[1:-1]:
        cells = line.split("\t")
        if len(cells) != len(COLUMNS):
            raise TableError("a line does not hold every column")
        rows.append(
            {
                name: None
                if cell == ""
                else unescape(cell)
                if kind == TEXT
                else json.loads(cell)
                for (name, kind, _), cell in zip(COLUMNS, cells)
            }
        )
    return rows


def column_help():
    width = max(len(name) for name, _, _ in COLUMNS)
    lines = [f"  {name.ljust(width)}  {about}" for name, _, about in COLUMNS]
    return "columns, in order:\n" + "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=column_help(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "bundle_dir", metavar="BUNDLE_DIR", help="one bundle per session"
    )
    parser.add_argument(
        "output", metavar="OUT", help="the table to write; refused if it exists"
    )
    parser.add_argument(
        "--export", required=True, help="the study export the bundles came from"
    )
    parser.add_argument(
        "--format", choices=("tsv", "json"), default="tsv", help="tsv unless given"
    )
    parser.add_argument(
        "--allow-unresolved",
        action="store_true",
        help="exit 0 even if a row is unresolved",
    )
    args = parser.parse_args(argv)
    try:
        rows = build(args.bundle_dir, args.export)
        text = (
            to_tsv(rows)
            if args.format == "tsv"
            else to_json(rows, indent=1, separators=None)
        )
        with open(args.output, "x", encoding="utf-8", newline="") as handle:
            handle.write(text if text.endswith("\n") else text + "\n")
    except FileExistsError:
        print("refused: the output exists", file=sys.stderr)
        return 2
    except (TableError, OSError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    sessions = {(row["participant"], row["session"]) for row in rows}
    counts = {}
    for row in rows:
        for code in {problem.split(": ")[0] for problem in row["problems"]}:
            counts[code] = counts.get(code, 0) + 1
    unresolved = sum(1 for row in rows if row["problems"])
    print(f"sessions={len(sessions)} rows={len(rows)} unresolved={unresolved}")
    if unresolved:
        summary = ", ".join(f"{code}={count}" for code, count in sorted(counts.items()))
        print(f"unresolved rows by problem: {summary}", file=sys.stderr)
    return 1 if unresolved and not args.allow_unresolved else 0


if __name__ == "__main__":
    sys.exit(main())
