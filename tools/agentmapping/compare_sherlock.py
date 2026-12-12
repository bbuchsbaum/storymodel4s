#!/usr/bin/env python3
"""Compare legacy Sherlock v1 bundles with generic v2 recall bundles.

Usage:
    compare_sherlock.py LEGACY_DIR V2_DIR --receipt RECEIPT.json

The comparison is offline.  It validates every input with the repository's
bundle readers, pairs participants in the ``recall`` session, and joins rows
only when legacy ``index == v2 u == v2 row``.  It intentionally does not join
content-derived unit, source, or record identities: those legitimately changed
between formats.  A receipt is always written after a completed comparison;
differences make the command exit 1.  Refusals exit 2.

Accuracy against the Sherlock scene gold (docs/plans/2026-12-11-mapping-accuracy-plan.md,
step 1).  The measures, the exactly-once rule, coverage and its tie rule, and the comparison
are defined in ``accuracy.py``; the cohort and its tuning/checking split are in
``cohorts/sherlock-development.json``.  A run directory may hold legacy v1 bundles, v2 recall
bundles, or the research harness's map_llm outputs (``NNxx_*.json``).  Units join the frozen
evaluation support by position (legacy ``index``, v2 ``u == row``, the support id's ``:uN``).
Gold is the scene at each unit's onset; the span targets are every gold scene whose interval
overlaps [recall onset, last word onset] in the frozen recall-map table, which must include that scene.
The reserved participants are refused in a cohort, and their files are never opened.

    compare_sherlock.py score --cohort COHORT [--side tuning|checking|all] [--acknowledge-checking]
        [--field narrative] [--rank-by alternative-probability|confidence]
        --support SUPPORT.json --gold ONSETS.csv --spans RECALL_MAP_DIR
        --output NEW.json RUN_DIR
    compare_sherlock.py compare-runs [same options] --output NEW.json INCUMBENT CHALLENGER

For example, the v2 Opus development run (tuning subset), with D the data root and
R=$D/study/recall-to-video:

    python3 tools/agentmapping/compare_sherlock.py score \
        --cohort tools/agentmapping/cohorts/sherlock-development.json \
        --support $R/development-20260923/support.json \
        --gold $D/sherlock/Sherlock_Recall_Scene_n50_Onsets.csv \
        --spans $R/development-20260923/A --output report.json $R/llm-mapper/a1v2-opus

Default side is tuning. Both checking and all require --acknowledge-checking.
The report (JSON, ids and numbers only) is written to a new path; refusals exit 2.
"""

import argparse
import collections
import csv
import hashlib
import json
import math
import os
import re
import sys

import accuracy
import read_bundle
import study_bundle
from accuracy import is_int
from compare_bundles import sha256_file


FIELDS = ("narrative", "referent")
EXTRAS = (("alternatives", "alts"), ("rows", "rows"), ("confidence", "conf"))
MAX_DIAGNOSTICS = 20


def load_legacy_directory(directory):
    """Checked v1 bundles by participant, with their file hashes."""
    names = sorted(
        name for name in os.listdir(directory) if name.endswith(".bundle.json")
    )
    if not names:
        raise read_bundle.BundleError("no legacy JSON bundles in the directory")
    bundles, hashes = {}, {}
    for name in names:
        path = os.path.join(directory, name)
        bundle = read_bundle.load(path)
        if bundle["schema"] != read_bundle.SCHEMA:
            raise read_bundle.BundleError(f"{name} is not a legacy v1 bundle")
        indexes = [unit["index"] for unit in bundle["units"]]
        if not all(
            isinstance(index, int) and not isinstance(index, bool) for index in indexes
        ):
            raise read_bundle.BundleError(f"{name} has a non-integer legacy index")
        if len(set(indexes)) != len(indexes):
            raise read_bundle.BundleError(f"{name} has a repeated legacy index")
        for unit in bundle["units"]:
            read_bundle.check_unit(bundle, unit)
        participant = bundle["provenance"]["participant"]
        if participant in bundles:
            raise read_bundle.BundleError(
                f"two legacy bundles for participant {participant!r}"
            )
        bundles[participant] = bundle
        hashes[name] = sha256_file(path)
    return bundles, hashes


def load_v2_directory(directory):
    """Checked v2 recall bundles by participant, with their file hashes."""
    named = study_bundle.load_directory(directory)
    bundles, hashes = {}, {}
    for name, bundle in named.items():
        provenance = bundle["provenance"]
        if provenance["session"] != "recall":
            raise study_bundle.BundleError(f"{name} is not a v2 recall-session bundle")
        participant = provenance["participant"]
        if participant in bundles:
            raise study_bundle.BundleError(
                f"two v2 recall bundles for participant {participant!r}"
            )
        bundles[participant] = bundle
        hashes[name] = sha256_file(os.path.join(directory, name))
    if not bundles:
        raise study_bundle.BundleError("no v2 bundles for session 'recall'")
    return bundles, hashes


def legacy_prediction(unit, field):
    """A v1 answer without pretending absent, null, and invalid are equal."""
    processing = unit["processing"]
    if processing["status"] != "answered":
        # The v1 processing label ``unparsable`` became v2's more explicit
        # reply failure ``unparsable-chunk``; other processing labels are
        # already the v2 failure reasons.
        reason = (
            "unparsable-chunk"
            if processing["status"] == "unparsable"
            else processing["status"]
        )
        return {"status": "failed", "reason": reason}
    value = unit[field]
    if value["status"] == "value":
        return {"status": "choice", "scene": value["value"]}
    if value["status"] == "null":
        return {"status": "null"}
    if value["status"] == "absent":
        # v1 represented an answered reply with no field as ``absent``.  v2
        # preserves the same event as the explicit parse failure missing-field.
        return {"status": "failed", "reason": "missing-field"}
    # Raw invalid replies can contain private text.  A digest distinguishes them
    # without placing it in diagnostics or receipts.
    return {
        "status": "invalid",
        "raw_sha256": hashlib.sha256(
            json.dumps(value.get("raw"), sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest(),
    }


def v2_prediction(unit, field):
    stated = unit[field]["stated"]
    if stated["status"] == "failed":
        return {"status": "failed", "reason": stated["reason"]}
    if stated["kind"] == "scene":
        return {"status": "choice", "scene": stated["scene"]}
    if stated["kind"] == "none":
        return {"status": "null"}
    # v2's validator only admits scene, film, or none as answered non-time
    # replies.  Film answers are intentionally not equated with a scene choice.
    return {"status": "invalid", "kind": stated["kind"]}


def legacy_extra(unit, key):
    value = unit[key]
    if value["status"] == "value":
        return {"status": "value", "value": value["value"]}
    if value["status"] == "null":
        return {"status": "null"}
    if value["status"] == "absent":
        return {"status": "absent"}
    return {"status": "invalid"}


def v2_extra(unit, key):
    if key not in unit["extras"]:
        return {"status": "absent"}
    value = unit["extras"][key]
    return {"status": "null"} if value is None else {"status": "value", "value": value}


def record_digests(bundle):
    return {field: bundle["interpretations"][field]["recordDigest"] for field in FIELDS}


def add_difference(differences, participant, unit, field):
    differences.append({"participant": participant, "u": unit, "field": field})


def compare(legacy, v2, legacy_hashes=None, v2_hashes=None):
    """Return a machine-readable receipt; callers decide the exit status.

    Inputs are expected to have been checked by ``read_bundle.load`` and
    ``study_bundle.load``.  Keeping this pure makes the semantic join reusable
    in tests and in other offline tooling.
    """
    legacy_hashes = legacy_hashes or {}
    v2_hashes = v2_hashes or {}
    differences = []
    old_people, new_people = set(legacy), set(v2)
    if old_people != new_people:
        for participant in sorted(old_people ^ new_people):
            add_difference(differences, participant, None, "participant-set")
    counts = collections.Counter(participants=len(old_people), units=0)
    digest_receipts = {}
    for participant in sorted(old_people & new_people):
        old, new = legacy[participant], v2[participant]
        digest_receipts[participant] = {
            "old": record_digests(old),
            "new": record_digests(new),
        }
        old_units = {unit["index"]: unit for unit in old["units"]}
        new_units = {unit["u"]: unit for unit in new["units"]}
        if any(unit["row"] != unit["u"] for unit in new["units"]):
            add_difference(differences, participant, None, "v2-u-row-join")
        if set(old_units) != set(new_units):
            for number in sorted(set(old_units) ^ set(new_units)):
                add_difference(differences, participant, number, "unit-set")
        for number in sorted(set(old_units) & set(new_units)):
            old_unit, new_unit = old_units[number], new_units[number]
            if new_unit["row"] != number:
                add_difference(differences, participant, number, "v2-u-row-join")
                continue
            counts["units"] += 1
            for field in FIELDS:
                before, after = (
                    legacy_prediction(old_unit, field),
                    v2_prediction(new_unit, field),
                )
                counts[f"old:{field}:{before['status']}"] += 1
                counts[f"new:{field}:{after['status']}"] += 1
                if before != after:
                    add_difference(differences, participant, number, field)
            for old_key, new_key in EXTRAS:
                if legacy_extra(old_unit, old_key) != v2_extra(new_unit, new_key):
                    add_difference(differences, participant, number, f"extra:{new_key}")
    return {
        "schema": "storymodel4s.agentmapping.sherlock-comparison/v1",
        "participants": sorted(old_people),
        "counts": dict(sorted(counts.items())),
        "file_sha256": {
            "legacy": dict(sorted(legacy_hashes.items())),
            "v2": dict(sorted(v2_hashes.items())),
        },
        "record_digests": digest_receipts,
        "differences": {
            "count": len(differences),
            "diagnostics": differences[:MAX_DIAGNOSTICS],
        },
    }


# --- accuracy against the scene gold (score, compare-runs) ------------------------------------

SHORT_NAME = re.compile(r"^(NN[0-9]{2})(?=[_.]|\Z)")
UNIT_ID = re.compile(r"^story:[0-9a-f]+:u([0-9]+)$")
SCENES = range(1, 51)
RULE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "embed-bench/src/main/resources/storymodel4s/bench/sherlock/scene-coding-rule.json",
)


def short_name(text):
    match = SHORT_NAME.match(text) if isinstance(text, str) else None
    return match.group(1) if match else None


def refuse_reserved(short):
    if short in accuracy.RESERVED_SHERLOCK:
        raise accuracy.AccuracyError("a reserved Sherlock participant was reached")


def load_rule(path, participants):
    """{short name: (gold subject, TR seconds)} for the cohort participants only."""
    with open(path, encoding="utf-8") as handle:
        rule = json.load(handle)
    tr = rule["trSeconds"]
    out = {}
    for entry in rule["participants"]:
        short = f"NN{entry['participant']:02d}"
        if short in participants:
            out[short] = entry["goldSubject"]
    missing = sorted(set(participants) - set(out))
    if missing:
        raise accuracy.AccuracyError(f"the coding rule has no entry for {missing[0]}")
    return out, tr


def load_support(path, participants):
    """The frozen evaluation support, cohort participants only.

    Returns {short: {"name": full name, "rows": {position: (gold scene or None, exclusion)}}}.
    Rows of any other participant are skipped before they are parsed further.
    """
    with open(path, encoding="utf-8") as handle:
        support = json.load(handle)
    if support.get("partition") != "development":
        raise accuracy.AccuracyError("the support is not the development partition's")
    out = {}
    for row in support["rows"]:
        short = short_name(row.get("participant"))
        if short not in participants:
            continue
        entry = out.setdefault(
            short, {"name": row["participant"], "rows": {}, "ids": {}}
        )
        if entry["name"] != row["participant"]:
            raise accuracy.AccuracyError(f"two support names for {short}")
        match = UNIT_ID.match(row["id"]) if isinstance(row.get("id"), str) else None
        if not match:
            raise accuracy.AccuracyError(
                f"a support row of {short} has no unit position"
            )
        position = int(match.group(1))
        if position in entry["rows"]:
            raise accuracy.AccuracyError(f"support repeats {short} unit {position}")
        gold, exclusion = row["goldScene"], row["exclusion"]
        if exclusion is None and (not is_int(gold) or gold not in SCENES):
            raise accuracy.AccuracyError(
                f"support row {short} {position} has no valid gold"
            )
        entry["ids"][position] = row["id"]
        entry["rows"][position] = (gold if exclusion is None else None, exclusion)
    missing = sorted(set(participants) - set(out))
    if missing:
        raise accuracy.AccuracyError(f"the support has no rows for {missing[0]}")
    return out


def load_gold_intervals(path, subjects, tr):
    """{gold subject: sorted [(start s, end s, scene)]} for the named subjects only."""
    wanted = {s for s in subjects if s is not None}
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["Subject", "Scene", "Onset", "Offset"]:
            raise accuracy.AccuracyError(
                "the gold table does not have the expected header"
            )
        for row in reader:
            subject = int(row["Subject"])
            if subject not in wanted:
                continue
            scene, lo, hi = int(row["Scene"]), float(row["Onset"]), float(row["Offset"])
            if (
                scene not in SCENES
                or not (math.isfinite(lo) and math.isfinite(hi))
                or hi < lo
            ):
                raise accuracy.AccuracyError(
                    f"a gold interval of subject {subject} is invalid"
                )
            out.setdefault(subject, []).append((lo * tr, hi * tr, scene))
    missing = sorted(wanted - set(out))
    if missing:
        raise accuracy.AccuracyError(
            f"the gold table has no intervals for subject {missing[0]}"
        )
    return {s: sorted(v) for s, v in out.items()}


def load_spans(directory, name, expected_ids=None, *, hashes=None):
    """{position: (onset s, last word onset s)} from a frozen recall-map table; timing only."""
    path = os.path.join(directory, f"recall-map-{name}.tsv")
    out, ids = {}, {}
    with open(path, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE):
            position = int(row["unit"])
            lo = float(row["recallOnsetSeconds"])
            last = row["recallLastWordOnsetSeconds"]
            hi = float(last) if last not in ("", None) else lo
            if (
                position in out
                or not (math.isfinite(lo) and math.isfinite(hi))
                or hi < lo
            ):
                raise accuracy.AccuracyError(
                    f"the span table of {short_name(name)} is invalid "
                    f"at unit {position}"
                )
            out[position] = (lo, hi)
            if "unitId" in row:
                ids[position] = row["unitId"]
    if hashes is not None:
        hashes["table"] = sha256_file(path)
    if expected_ids is not None:
        # Original frozen reports have no unitId column. Their stage trace binds
        # the complete TSV bytes to an explicit position -> unitId mapping.
        if not ids:
            with open(path + ".stages.json", encoding="utf-8") as handle:
                trace = json.load(handle)
            if hashes is not None:
                hashes["trace"] = sha256_file(path + ".stages.json")
            if trace["reportSha256"] != sha256_file(path):
                raise accuracy.AccuracyError(
                    "span table digest differs from stage trace"
                )
            for unit in trace["units"]:
                pos = unit["unit"]
                if not is_int(pos) or pos in ids:
                    raise accuracy.AccuracyError("invalid stage trace unit position")
                ids[pos] = unit["unitId"]
        if set(out) != set(expected_ids) or ids != expected_ids:
            raise accuracy.AccuracyError(
                f"span identity mismatch for {short_name(name)}"
            )
    return out


def raw_prediction(unit, field, missing):
    """A map_llm output answer (the run directory format the research harness writes)."""
    if unit["index"] in missing:
        return {"status": "failed", "reason": "missing-reply"}
    value = unit.get(field)
    if value is None:
        return {"status": "null"}
    if is_int(value):
        return {"status": "choice", "scene": value}
    return {"status": "invalid"}


def raw_scenes(unit, field, prediction):
    """Paths retain revisits on disk. Count each scene once, in first-mention order."""
    if field != "narrative" or "path" not in unit or prediction["status"] == "failed":
        return prediction
    path = unit["path"]
    if path == [] and prediction["status"] == "null":
        return prediction
    if (
        not isinstance(path, list)
        or not path
        or not all(is_int(s) and s in SCENES for s in path)
        or prediction["status"] != "choice"
        or path[0] != prediction["scene"]
    ):
        raise accuracy.AccuracyError("invalid narrative scene path")
    return dict(prediction, scenes=tuple(dict.fromkeys(path)))


def run_units(document, field):
    """[(position, prediction, alternatives, confidence)] of one run document, any format."""
    schema = document.get("schema")
    if schema == read_bundle.SCHEMA:
        out = []
        for unit in document["units"]:
            read_bundle.check_unit(document, unit)
            alts, conf = (
                legacy_extra(unit, "alternatives"),
                legacy_extra(unit, "confidence"),
            )
            out.append(
                (
                    unit["index"],
                    legacy_prediction(unit, field),
                    alts.get("value"),
                    conf.get("value"),
                )
            )
        return out
    if schema == study_bundle.SCHEMA:
        if document["provenance"]["session"] != "recall":
            raise accuracy.AccuracyError("a v2 bundle is not from the recall session")
        out = []
        for unit in document["units"]:
            if not is_int(unit["row"]) or unit["row"] != unit["u"]:
                raise accuracy.AccuracyError(
                    f"v2 unit {unit['u']} has row {unit['row']}"
                )
            prediction = v2_prediction(unit, field)
            # The cross-film recipe records ordered mentions separately from
            # alternatives. A later mention never fills a missing opening.
            if (
                document["provenance"].get("protocol") == "cross-film/v1"
                and prediction["status"] == "choice"
            ):
                prediction = raw_scenes(unit["extras"], field, prediction)
            out.append(
                (
                    unit["u"],
                    prediction,
                    unit["extras"].get("alts"),
                    unit["extras"].get("conf"),
                )
            )
        return out
    if schema is None and isinstance(document.get("units"), list):
        missing = set(document.get("missing") or [])
        return [
            (
                u["index"],
                raw_scenes(u, field, raw_prediction(u, field, missing)),
                u.get("alts"),
                u.get("conf"),
            )
            for u in document["units"]
        ]
    raise accuracy.AccuracyError(f"unknown run document schema {schema!r}")


def load_run(directory, participants):
    """Run documents of the cohort participants, by short name, and a file report.

    Each file's participant is read from its name first. A file of a reserved participant is
    never opened and only counted; a file of another participant is listed and not opened.
    """
    report = {"read": [], "outside_cohort": [], "reserved_not_opened": 0, "ignored": []}
    documents, names = {}, {}
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".json"):
            continue
        short = short_name(name)
        if short is None:
            report["ignored"].append(name)
            continue
        if short in accuracy.RESERVED_SHERLOCK:
            report["reserved_not_opened"] += 1
            continue
        if short not in participants:
            report["outside_cohort"].append(short)
            continue
        path = os.path.join(directory, name)
        with open(path, encoding="utf-8") as handle:
            head = json.load(handle)
        document = (
            read_bundle.load(path)
            if head.get("schema") in (read_bundle.SCHEMA, study_bundle.SCHEMA)
            else head
        )
        provenance = document.get("provenance", document)
        if short_name(provenance.get("participant")) != short:
            raise accuracy.AccuracyError(f"{name} does not hold participant {short}")
        names.setdefault(short, []).append(name)
        documents.setdefault(short, []).append(document)
        report["read"].append({"file": name, "sha256": sha256_file(path)})
    report["outside_cohort"] = sorted(set(report["outside_cohort"]))
    report["files_per_participant"] = {p: len(v) for p, v in sorted(names.items())}
    return documents, report


def score_run(
    directory,
    cohort,
    side,
    field,
    ranking,
    support_path,
    gold_path,
    spans_dir,
    rule_path=RULE_PATH,
):
    """Scored unit records and the run's row report. Refuses unless every row is there once."""
    if field not in FIELDS:
        raise accuracy.AccuracyError(f"field must be one of {FIELDS}")
    sessions = accuracy.expected_sessions(cohort, side)
    participants = set(sessions)
    for short in participants:
        refuse_reserved(short)
        if short_name(short + "_") != short or sessions[short] != ["recall"]:
            raise accuracy.AccuracyError(
                f"{short} is not a Sherlock recall participant"
            )
    subjects, tr = load_rule(rule_path, participants)
    support = load_support(support_path, participants)
    intervals = load_gold_intervals(gold_path, subjects.values(), tr)
    documents, files = load_run(directory, participants)

    # Exactly once: one document per participant, one row per support unit.
    doc_check = accuracy.reconcile(
        participants, [p for p, docs in documents.items() for _ in docs]
    )
    accuracy.require_complete(doc_check, "participant files")
    expected, observed, answers = set(), [], {}
    for short in sorted(participants):
        for position in support[short]["rows"]:
            expected.add((short, position))
        for position, prediction, alts, conf in run_units(documents[short][0], field):
            if not is_int(position):
                raise accuracy.AccuracyError("invalid run unit position")
            observed.append((short, position))
            answers[(short, position)] = (prediction, alts, conf)
    rows = accuracy.reconcile(expected, observed)
    accuracy.require_complete(rows, "unit rows")

    records, exclusions, span_hashes = [], {}, {}
    for short in sorted(participants):
        subject = subjects[short]
        entry = support[short]
        span_hashes[short] = {}
        spans = load_spans(
            spans_dir, entry["name"], entry["ids"], hashes=span_hashes[short]
        )
        doc = documents[short][0]
        if doc.get("schema") is None:
            for u in doc["units"]:
                if u.get("id") != entry["ids"][u["index"]]:
                    raise accuracy.AccuracyError(
                        f"run unit identity mismatch for {short}"
                    )
        for position, (gold, exclusion) in sorted(support[short]["rows"].items()):
            if exclusion is not None:
                exclusions.setdefault(short, {}).setdefault(exclusion, 0)
                exclusions[short][exclusion] += 1
                continue
            if subject is None:
                raise accuracy.AccuracyError(
                    f"{short} has eligible rows but no gold subject"
                )
            if position not in spans:
                raise accuracy.AccuracyError(f"no span for {short} unit {position}")
            lo, hi = spans[position]
            span = {scene for a, b, scene in intervals[subject] if a <= hi and b >= lo}
            if gold not in span:
                raise accuracy.AccuracyError(
                    f"onset gold outside span for {short} unit {position}"
                )
            prediction, alts, conf = answers[(short, position)]
            status = prediction["status"]
            scene = prediction.get("scene") if status == "choice" else None
            if status == "choice" and (not is_int(scene) or scene not in SCENES):
                scene, status = None, "invalid"
            kind = {"choice": "scene", "null": "none"}.get(status, status)
            neighbours = () if scene is None else (scene - 1, scene + 1)
            records.append(
                accuracy.unit(
                    short,
                    "recall",
                    position,
                    () if scene is None else prediction.get("scenes", (scene,)),
                    {gold},
                    span,
                    kind,
                    accuracy.ranking_score(ranking, scene, alts, conf),
                    reason=prediction.get("reason"),
                    neighbours=neighbours,
                )
            )
    row_report = {
        "files": files,
        "rows": {k: v for k, v in rows.items() if k != "complete"},
        "exclusions": {
            p: dict(sorted(v.items())) for p, v in sorted(exclusions.items())
        },
        "eligible_units": len(records),
        "spans_sha256": span_hashes,
        "fully_excluded": sorted(participants - set(accuracy.by_participant(records))),
    }
    return records, row_report


def accuracy_parser(command):
    parser = argparse.ArgumentParser(prog=f"compare_sherlock.py {command}")
    parser.add_argument("--cohort", required=True)
    accuracy.side_arguments(parser)
    parser.add_argument("--field", choices=FIELDS, default="narrative")
    parser.add_argument(
        "--rank-by", choices=accuracy.RANKINGS, default=accuracy.RANKINGS[0]
    )
    parser.add_argument(
        "--support", required=True, help="frozen evaluation support JSON"
    )
    parser.add_argument(
        "--gold", required=True, help="Sherlock_Recall_Scene_n50_Onsets.csv"
    )
    parser.add_argument(
        "--spans", required=True, help="directory of frozen recall-map TSVs"
    )
    parser.add_argument("--rule", default=RULE_PATH, help="scene coding rule JSON")
    parser.add_argument("--output", required=True, help="new JSON report path")
    if command == "score":
        parser.add_argument("run")
    else:
        parser.add_argument("incumbent")
        parser.add_argument("challenger")
    return parser


def accuracy_main(command, argv):
    args = accuracy_parser(command).parse_args(argv)
    try:
        accuracy.check_side(args)
        cohort = accuracy.load_cohort(args.cohort)
        if cohort.get("dataset") != "sherlock":
            raise accuracy.AccuracyError("the cohort is not a Sherlock cohort")
        if os.path.exists(args.output):
            raise accuracy.AccuracyError("output exists")

        def one(directory):
            return score_run(
                directory,
                cohort,
                args.side,
                args.field,
                args.rank_by,
                args.support,
                args.gold,
                args.spans,
                args.rule,
            )

        receipt = {
            "cohort": accuracy.cohort_receipt(
                cohort, args.side, "recall", sha256_file(args.cohort)
            ),
            "field": args.field,
            "inputs_sha256": {
                "support": sha256_file(args.support),
                "gold": sha256_file(args.gold),
                "rule": sha256_file(args.rule),
            },
            "span_aware_rule": "span targets: gold scenes whose interval overlaps "
            "[recall onset, last word onset], including the onset gold scene",
        }
        if command == "score":
            records, rows = one(args.run)
            summary = accuracy.summarise(records, args.rank_by)
            report = {
                "schema": accuracy.REPORT_SCHEMA,
                "dataset": "sherlock",
                **receipt,
                "run": rows,
                **summary,
            }
            lines = accuracy.headline(summary)
        else:
            inc_records, inc_rows = one(args.incumbent)
            chal_records, chal_rows = one(args.challenger)
            comparison = accuracy.compare(inc_records, chal_records, args.rank_by)
            report = {
                "schema": accuracy.COMPARISON_SCHEMA,
                "dataset": "sherlock",
                **receipt,
                "runs": {"incumbent": inc_rows, "challenger": chal_rows},
                **comparison,
            }
            lines = accuracy.comparison_headline(comparison)
        lines.insert(0, f"side: {args.side}")
        accuracy.write_new(args.output, report)
    except (
        accuracy.AccuracyError,
        read_bundle.BundleError,
        study_bundle.BundleError,
        OSError,
        KeyError,
        TypeError,
        ValueError,
    ) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("score", "compare-runs"):
        return accuracy_main(argv[0], argv[1:])
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("legacy_dir")
    parser.add_argument("v2_dir")
    parser.add_argument("--receipt", required=True)
    args = parser.parse_args(argv)
    try:
        legacy, old_hashes = load_legacy_directory(args.legacy_dir)
        v2, new_hashes = load_v2_directory(args.v2_dir)
        receipt = compare(legacy, v2, old_hashes, new_hashes)
        with open(args.receipt, "x", encoding="utf-8") as handle:
            json.dump(receipt, handle, indent=2, sort_keys=True)
            handle.write("\n")
    except (
        read_bundle.BundleError,
        study_bundle.BundleError,
        OSError,
        json.JSONDecodeError,
    ) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "units": receipt["counts"]["units"],
                "differences": receipt["differences"]["count"],
            }
        )
    )
    return 1 if receipt["differences"]["count"] else 0


if __name__ == "__main__":
    sys.exit(main())
