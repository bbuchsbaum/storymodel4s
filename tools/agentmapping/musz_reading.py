#!/usr/bin/env python3
"""A second reading of the Sherlock recalls: Musz and Chen (2022) against gold and the mapper.

Step 2 of docs/plans/2026-12-11-mapping-accuracy-plan.md. Musz E, Chen J (2022), Communications
Biology, doi:10.1038/s42003-022-03418-5 (data: https://osf.io/8gmes/) coded each recall
utterance with a start and an end movie segment of the 1000-segment Sherlock annotation. This
tool joins their utterances to the project's recall units by time, turns each utterance's
segments into scenes, and tallies, unit by unit, the gold scene, the mapper's narrative scene
and the Musz reading.

    python3 -I tools/agentmapping/musz_reading.py \\
        --cohort tools/agentmapping/cohorts/sherlock-development.json \\
        --musz $D/sherlock/musz-chen-2022/raw/sherlock_subject_utterance_labels.xlsx \\
        --segments $D/sherlock/Sherlock_Segments_1000_NN_2017.tsv \\
        --watch $D/sherlock/Sherlock_Watch_Scene_N50_Onsets.csv \\
        --support $R/development-20260923/support.json \\
        --gold $D/sherlock/Sherlock_Recall_Scene_n50_Onsets.csv \\
        --spans $R/development-20260923/A --output NEW.json $R/llm-mapper/a1v2-opus

with D the data root and R=$D/study/recall-to-video. Only the cohort's tuning side is read.
Rows of every other Musz subject are skipped after the subject cell and parsed no further.
The report (ids and numbers only; no utterance, recall or annotation text) goes to a new path.
Refusals exit 2.

Rules, all explicit in the report:

* Segment to scene: the annotation's "Scene Segments" column carries a leading scene number on
  the first segment of each of the 50 scenes; a segment belongs to the last scene that started
  at or before it. The rule must cover 1..1000 with scenes 1..50 in order, and each scene's first
  segment must start in the same run as, and within WATCH_TOLERANCE seconds of, that scene's
  watch onset ((onset TR - 1) * 1.5 s, scenes numbered on through Part1 and Part2).
* Join: utterance [rstart, rend) overlaps unit [onset, last word onset] when
  rstart <= last word onset and rend > onset. The onset utterance holds the unit onset. An
  onset within TOLERANCE seconds of an utterance boundary (Musz times are whole seconds) is
  "onset-ambiguous", and the neighbouring utterance's start scene is kept as an alternative.
  Units overlapping several utterances, and utterances overlapping several units, are counted,
  never resolved silently.
* Musz opening scene: the start scene of the onset utterance when it is coded (has segments);
  otherwise of the first coded overlapping utterance (source "later-utterance"). The Musz set is
  the union of every coded overlapping utterance's scenes.
* Gold is the frozen support's goldScene (the scene at the unit onset); the boundary distance is
  the onset's distance to the nearest gold interval edge, in the scorer's seconds convention.
"""

import argparse
import collections
import csv
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import accuracy  # noqa: E402
import compare_sherlock  # noqa: E402
from compare_bundles import sha256_file  # noqa: E402

SCHEMA = "storymodel4s.agentmapping.musz-second-reading/v1"
TOLERANCE = 1.0
WATCH_TOLERANCE = 3.0
TR = 1.5
CLUSTER = frozenset((30, 31, 33))
NEAR, FAR = 1.5, 20.0
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
COLUMNS = {
    "subject": "subject",
    "order": "subject order",
    "seg_start": "movie start segment",
    "seg_end": "movie end segment",
    "type": "recall type",
    "rstart": "rstart",
    "rend": "rend",
}


class MuszError(Exception):
    pass


# --- inputs -----------------------------------------------------------------------------------


def musz_subject(short):
    """NN03 -> S3 (the participant mapping Musz S<n> = NN<n>)."""
    return f"S{int(short[2:])}"


def read_xlsx_rows(path, keep):
    """Musz utterances of the kept subjects: {Musz subject: [utterance]}, in subject order.

    The subject cell is read first; a row of any other subject is skipped before its other cells
    are looked at. Utterance text is never read into the result.
    """
    with zipfile.ZipFile(path) as archive:
        strings = [
            "".join(t.text or "" for t in si.iter(NS + "t"))
            for si in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall(
                NS + "si"
            )
        ]
        sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    header, out = None, {}
    for row in sheet.iter(NS + "row"):
        cells = {}
        for cell in row.findall(NS + "c"):
            column = re.match(r"[A-Z]+", cell.get("r")).group()
            cells[column] = cell
        if header is None:
            header = {_value(c, strings): col for col, c in cells.items()}
            missing = [name for name in COLUMNS.values() if name not in header]
            if missing:
                raise MuszError(f"the Musz sheet has no column {missing[0]!r}")
            continue
        subject_cell = cells.get(header[COLUMNS["subject"]])
        subject = _value(subject_cell, strings) if subject_cell is not None else None
        if subject not in keep:
            continue
        fields = {}
        for key in ("order", "seg_start", "seg_end", "type", "rstart", "rend"):
            cell = cells.get(header[COLUMNS[key]])
            fields[key] = _value(cell, strings) if cell is not None else None
        out.setdefault(subject, []).append(_utterance(subject, fields))
    for subject, rows in out.items():
        rows.sort(key=lambda u: u["order"])
    return out


def _value(cell, strings):
    v = cell.find(NS + "v")
    if v is None:
        return None
    return strings[int(v.text)] if cell.get("t") == "s" else v.text


def _number(text, what, subject):
    try:
        return float(text)
    except (TypeError, ValueError):
        raise MuszError(f"{subject} has a non-numeric {what}") from None


def _utterance(subject, fields):
    order = int(_number(fields["order"], "subject order", subject))
    rstart = round(_number(fields["rstart"], "rstart", subject), 6)
    rend = round(_number(fields["rend"], "rend", subject), 6)
    if rend < rstart:
        raise MuszError(f"{subject} utterance {order} ends before it starts")
    a, b = fields["seg_start"], fields["seg_end"]
    if (a is None) != (b is None):
        raise MuszError(f"{subject} utterance {order} has only one segment")
    segments = None
    if a is not None:
        segments = (
            int(_number(a, "start segment", subject)),
            int(_number(b, "end segment", subject)),
        )
    kind = (fields["type"] or "").strip().lower() or "missing"
    return {
        "order": order,
        "rstart": rstart,
        "rend": rend,
        "segments": segments,
        "type": kind,
    }


def scene_of_segment(segment_rows, watch=None, tolerance=WATCH_TOLERANCE):
    """The segment-to-scene table and its check against the watch onsets.

    `segment_rows` are (segment number, leading scene number or None, start seconds); the start
    time restarts at zero at the second run. `watch`, when given, is [(scene, run, onset s)]; each
    scene's first segment must lie in the same run and start within `tolerance` seconds of it.
    Returns ([None, scene of segment 1, ..., scene of segment N], check).
    """
    numbers = [row[0] for row in segment_rows]
    if numbers != list(range(1, len(numbers) + 1)):
        raise MuszError("the segments are not numbered 1..N in order")
    starts, run, previous = {}, 1, None
    for segment, scene, seconds in segment_rows:
        if previous is not None and seconds < previous:
            run += 1
        previous = seconds
        if scene is not None:
            if scene in starts:
                raise MuszError(f"scene {scene} starts twice")
            starts[scene] = (segment, run, seconds)
    if not starts or sorted(starts) != list(range(1, len(starts) + 1)):
        raise MuszError("the scene labels are not 1..K")
    order = [starts[s][0] for s in sorted(starts)]
    if order[0] != 1 or order != sorted(order):
        raise MuszError("the scenes do not start at segment 1 and run in order")
    check = None
    if watch is not None:
        if sorted(scene for scene, _, _ in watch) != sorted(starts):
            raise MuszError("the watch onsets do not name the same scenes")
        differences = []
        for scene, watch_run, onset in watch:
            _, annotated_run, seconds = starts[scene]
            if watch_run != annotated_run or abs(seconds - onset) > tolerance:
                raise MuszError(f"scene {scene} does not start near its watch onset")
            differences.append(seconds - onset)
        check = {
            "scenes": len(differences),
            "exact": sum(1 for d in differences if d == 0),
            "max_abs_seconds": max(abs(d) for d in differences),
            "tolerance_seconds": tolerance,
        }
    table, current = [None], None
    first = {segment: scene for scene, (segment, _, _) in starts.items()}
    for segment in numbers:
        current = first.get(segment, current)
        table.append(current)
    return table, check


def read_segments(path):
    """(segment, leading scene number or None, start seconds) rows; no annotation text kept."""
    out = []
    with open(path, encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t")
        header = [h.strip() for h in next(reader)]
        seg, scene, start = (
            header.index("Segment Number"),
            header.index("Scene Segments"),
            header.index("Start Time (s)"),
        )
        for row in reader:
            label = re.match(r"\s*([0-9]+)\.", row[scene]) if len(row) > scene else None
            out.append(
                (
                    int(row[seg]),
                    int(label.group(1)) if label else None,
                    float(row[start]),
                )
            )
    return out


def read_watch(path, tr=TR):
    """[(scene, run, onset s)]: scenes numbered on through both runs, TR 1 at zero seconds."""
    out, runs = [], {}
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            run = runs.setdefault(row["Scan"], len(runs) + 1)
            out.append((len(out) + 1, run, (int(row["Onset"]) - 1) * tr))
    return out


def segments_to_scenes(segments, table):
    """(start scene, sorted scene list) of an inclusive segment range; a reversed range is read
    low to high and flagged by the caller."""
    a, b = segments
    lo, hi = min(a, b), max(a, b)
    if lo < 1 or hi >= len(table):
        raise MuszError(f"segment range {a}..{b} is outside 1..{len(table) - 1}")
    return table[a], sorted({table[k] for k in range(lo, hi + 1)})


# --- join and reading -------------------------------------------------------------------------


def join(units, utterances, tolerance=TOLERANCE):
    """Join units [(position, onset, last word onset)] to utterances, keeping ambiguity.

    Returns ({position: unit join}, {utterance order: [positions]}).
    """
    by_unit, by_utterance = {}, collections.defaultdict(list)
    for position, lo, hi in units:
        overlap = [u for u in utterances if u["rstart"] <= hi and u["rend"] > lo]
        onset = [u for u in utterances if u["rstart"] <= lo < u["rend"]]
        # Another utterance with an edge within the tolerance of the onset could hold it once
        # whole-second rounding is undone.
        neighbours = [
            u
            for u in utterances
            if u not in onset
            and (abs(u["rstart"] - lo) < tolerance or abs(u["rend"] - lo) < tolerance)
        ]
        for u in overlap:
            by_utterance[u["order"]].append(position)
        by_unit[position] = {
            "overlap": overlap,
            "onset": onset[0] if onset else None,
            "onset_ambiguous": bool(neighbours),
            "neighbours": neighbours,
        }
    return by_unit, dict(by_utterance)


def reading(joined, table):
    """The Musz reading of one unit: opening scene, its source, alternatives and the scene set."""
    coded = [u for u in joined["overlap"] if u["segments"] is not None]
    onset = joined["onset"]
    if onset is not None and onset["segments"] is not None:
        opening, source = (
            segments_to_scenes(onset["segments"], table)[0],
            "onset-utterance",
        )
    elif coded:
        opening, source = (
            segments_to_scenes(coded[0]["segments"], table)[0],
            "later-utterance",
        )
    else:
        opening, source = None, None
    scenes = set()
    for u in coded:
        scenes.update(segments_to_scenes(u["segments"], table)[1])
    alternatives = {opening} if opening is not None else set()
    if joined["onset_ambiguous"]:
        for u in joined["neighbours"]:
            if u["segments"] is not None:
                alternatives.add(segments_to_scenes(u["segments"], table)[0])
    return {
        "opening": opening,
        "source": source,
        "alternatives": sorted(alternatives),
        "scenes": sorted(scenes),
    }


def side_with(gold, mapper, musz):
    """Where the Musz opening scene stands on one unit the mapper got wrong."""
    if musz is None:
        return "no-reading"
    if mapper is not None and musz == mapper:
        return "mapper"
    if musz == gold:
        return "gold"
    return "neither"


def side_with_set(gold, mapper, scenes):
    """The same question asked of the Musz scene set (lenient)."""
    if not scenes:
        return "no-reading"
    m, g = mapper is not None and mapper in scenes, gold in scenes
    return {(True, True): "both", (True, False): "mapper", (False, True): "gold"}.get(
        (m, g), "neither"
    )


def tally(records):
    """Counts for one subset of unit records."""
    t = collections.Counter(units=len(records))
    for r in records:
        g, m, z, zs = r["gold"], r["mapper"], r["musz_opening"], set(r["musz_scenes"])
        t["mapper_correct"] += m == g
        if z is not None:
            t["musz_reading"] += 1
            t["musz_eq_gold"] += z == g
            t["musz_eq_mapper"] += m is not None and z == m
            t["gold_in_musz_alternatives"] += g in r["musz_alternatives"]
        if zs:
            t["gold_in_musz_set"] += g in zs
            t["mapper_in_musz_set"] += m is not None and m in zs
        if m == g and z is not None:
            t["correct_musz_reading"] += 1
            t["correct_musz_eq_gold"] += z == g
        if m != g:
            t["mapper_errors"] += 1
            t["error_musz_" + side_with(g, m, z)] += 1
            t["error_set_" + side_with_set(g, m, zs)] += 1
    return dict(sorted(t.items()))


SUBSETS = (
    ("all", lambda r: True),
    ("cluster_30_31_33", lambda r: r["gold"] in CLUSTER or r["mapper"] in CLUSTER),
    ("boundary_near_le_1.5s", lambda r: r["boundary_distance"] <= NEAR),
    ("boundary_far_gt_20s", lambda r: r["boundary_distance"] > FAR),
    ("multi_scene_gold_span", lambda r: len(r["gold_span"]) > 1),
    ("clean_join", lambda r: r["join"] == "clean"),
    (
        "opening_unambiguous",
        lambda r: r["musz_source"] == "onset-utterance" and not r["onset_ambiguous"],
    ),
)


def error_triples(records):
    """Counts of (gold, mapper, Musz opening) over the mapper's errors, most frequent first."""
    counts = collections.Counter(
        (r["gold"], r["mapper"], r["musz_opening"]) for r in records if r["mapper"] != r["gold"]
    )
    return [
        {"gold": g, "mapper": m, "musz": z, "units": n}
        for (g, m, z), n in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))
    ]


def clock_check(onsets, utterances):
    """Whether the two clocks agree: end offsets, and the median distance from a unit onset to
    the nearest utterance edge in the first and second half of the recall."""
    onsets = sorted(onsets)
    edges = sorted({u["rstart"] for u in utterances} | {u["rend"] for u in utterances})

    def median(values):
        values = sorted(values)
        n = len(values)
        if not n:
            return None
        return values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2

    distances = [min(abs(t - e) for e in edges) for t in onsets]
    half = len(onsets) // 2
    return {
        "first_onset_minus_first_rstart": round(onsets[0] - utterances[0]["rstart"], 3),
        "last_onset_minus_last_rend": round(onsets[-1] - utterances[-1]["rend"], 3),
        "median_onset_to_edge_first_half": round(median(distances[:half]), 3),
        "median_onset_to_edge_second_half": round(median(distances[half:]), 3),
    }


def tables(records):
    people = sorted({r["participant"] for r in records})
    out = {}
    for name, keep in SUBSETS:
        chosen = [r for r in records if keep(r)]
        out[name] = {"pooled": tally(chosen)}
        for p in people:
            out[name][p] = tally([r for r in chosen if r["participant"] == p])
    return out


# --- the run ----------------------------------------------------------------------------------


def build(args):
    cohort = accuracy.load_cohort(args.cohort)
    if cohort.get("dataset") != "sherlock":
        raise MuszError("the cohort is not a Sherlock cohort")
    sessions = accuracy.expected_sessions(cohort, "tuning", "recall")
    participants = sorted(sessions)
    for short in participants:
        compare_sherlock.refuse_reserved(short)
        if short in cohort["split"]["checking"]:
            raise MuszError(f"{short} is on the checking side")
    table, watch_check = scene_of_segment(
        read_segments(args.segments), read_watch(args.watch)
    )
    subjects, tr = compare_sherlock.load_rule(args.rule, set(participants))
    support = compare_sherlock.load_support(args.support, set(participants))
    intervals = compare_sherlock.load_gold_intervals(args.gold, subjects.values(), tr)
    documents, files = compare_sherlock.load_run(args.run, set(participants))
    keep = {musz_subject(p): p for p in participants}
    musz = read_xlsx_rows(args.musz, set(keep))

    records, coverage, clocks, utterance_report, span_hashes = [], {}, {}, {}, {}
    for short in participants:
        utterances = musz.get(musz_subject(short))
        if not utterances:
            raise MuszError(f"no Musz utterances for {short}")
        if len(documents.get(short, [])) != 1:
            raise MuszError(f"{short} needs exactly one run document")
        answers = {
            position: prediction
            for position, prediction, _, _ in compare_sherlock.run_units(
                documents[short][0], "narrative"
            )
        }
        spans = compare_sherlock.load_spans(args.spans, support[short]["name"])
        span_hashes[short] = sha256_file(
            os.path.join(args.spans, f"recall-map-{support[short]['name']}.tsv")
        )
        eligible = [
            (pos, gold)
            for pos, (gold, excl) in sorted(support[short]["rows"].items())
            if excl is None
        ]
        units = [(pos, *spans[pos]) for pos, _ in eligible]
        by_unit, by_utt = join(units, utterances)
        edges = [x for a, b, _ in intervals[subjects[short]] for x in (a, b)]
        clocks[short] = clock_check([lo for lo, _ in spans.values()], utterances)
        cov = collections.Counter(units=len(units))
        for (pos, gold), (_, lo, hi) in zip(eligible, units):
            j = by_unit[pos]
            shared = any(len(by_utt[u["order"]]) > 1 for u in j["overlap"])
            r = reading(j, table)
            kind = "clean"
            if not j["overlap"]:
                kind = "none"
            elif (
                len(j["overlap"]) > 1
                or shared
                or j["onset_ambiguous"]
                or j["onset"] is None
            ):
                kind = "ambiguous"
            cov["join_" + kind] += 1
            cov["several_utterances"] += len(j["overlap"]) > 1
            cov["shares_an_utterance"] += shared
            cov["onset_ambiguous"] += j["onset_ambiguous"]
            cov["no_onset_utterance"] += j["onset"] is None
            cov["musz_reading"] += r["opening"] is not None
            cov["opening_from_" + (r["source"] or "none")] += 1
            prediction = answers.get(pos, {"status": "failed"})
            mapper = (
                prediction.get("scene") if prediction["status"] == "choice" else None
            )
            span = sorted(
                {s for a, b, s in intervals[subjects[short]] if a <= hi and b >= lo}
                | {gold}
            )
            records.append(
                {
                    "participant": short,
                    "position": pos,
                    "gold": gold,
                    "gold_span": span,
                    "mapper": mapper,
                    "mapper_status": prediction["status"],
                    "musz_opening": r["opening"],
                    "musz_source": r["source"],
                    "musz_alternatives": r["alternatives"],
                    "musz_scenes": r["scenes"],
                    "boundary_distance": round(min(abs(lo - e) for e in edges), 3),
                    "join": kind,
                    "onset_ambiguous": j["onset_ambiguous"],
                    "n_utterances": len(j["overlap"]),
                }
            )
        coverage[short] = dict(sorted(cov.items()))
        kinds = collections.Counter(u["type"] for u in utterances)
        coded = [u for u in utterances if u["segments"] is not None]
        utterance_report[short] = {
            "utterances": len(utterances),
            "coded": len(coded),
            "coded_joined_to_a_unit": sum(1 for u in coded if u["order"] in by_utt),
            "coded_joined_to_several_units": sum(
                1 for u in coded if len(by_utt.get(u["order"], [])) > 1
            ),
            "reversed_segment_ranges": sum(
                1 for u in coded if u["segments"][0] > u["segments"][1]
            ),
            "types": dict(sorted(kinds.items())),
            "max_segment": max((max(u["segments"]) for u in coded), default=None),
        }
    pooled = collections.Counter()
    for c in coverage.values():
        pooled.update(c)
    return {
        "schema": SCHEMA,
        "side": "tuning",
        "participants": participants,
        "inputs_sha256": {
            name: sha256_file(getattr(args, name))
            for name in (
                "cohort",
                "musz",
                "segments",
                "watch",
                "support",
                "gold",
                "rule",
            )
        },
        "spans_sha256": span_hashes,
        "run": files,
        "rules": {
            "tolerance_seconds": TOLERANCE,
            "boundary_near_seconds": NEAR,
            "boundary_far_seconds": FAR,
            "cluster": sorted(CLUSTER),
            "segments": len(table) - 1,
            "watch_check": watch_check,
            "scene_first_segments": [
                table.index(s) for s in range(1, max(t for t in table[1:]) + 1)
            ],
        },
        "clocks": clocks,
        "coverage": {"pooled": dict(sorted(pooled.items())), **coverage},
        "utterances": utterance_report,
        "tables": tables(records),
        "error_triples": error_triples(records),
        "units": records,
    }


def headline(report):
    """Two fixed-width tables: agreement, then where the Musz reading stands on mapper errors."""
    agreement = [
        f"{'subset':<22}{'who':<7}{'units':>6}{'map=gold':>9}{'read':>6}{'mz=gold':>8}"
        f"{'mz=map':>8}{'mz=gold|map ok':>16}"
    ]
    errors = [
        f"{'subset':<22}{'who':<7}{'errors':>7}  opening: {'map':>4}{'gold':>5}{'neith':>6}"
        f"{'none':>5}  set: {'map':>4}{'gold':>5}{'both':>5}{'neith':>6}{'none':>5}"
    ]
    for name, by in report["tables"].items():
        for who, t in by.items():
            c = collections.Counter(t)
            agreement.append(
                f"{name:<22}{who:<7}{c['units']:>6}{c['mapper_correct']:>9}{c['musz_reading']:>6}"
                f"{c['musz_eq_gold']:>8}{c['musz_eq_mapper']:>8}"
                f"{c['correct_musz_eq_gold']:>9}/{c['correct_musz_reading']:<6}"
            )
            errors.append(
                f"{name:<22}{who:<7}{c['mapper_errors']:>7}           {c['error_musz_mapper']:>4}"
                f"{c['error_musz_gold']:>5}{c['error_musz_neither']:>6}"
                f"{c['error_musz_no-reading']:>5}       {c['error_set_mapper']:>4}"
                f"{c['error_set_gold']:>5}{c['error_set_both']:>5}{c['error_set_neither']:>6}"
                f"{c['error_set_no-reading']:>5}"
            )
    return agreement + [""] + errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for name in (
        "cohort",
        "musz",
        "segments",
        "watch",
        "support",
        "gold",
        "spans",
        "output",
    ):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--rule", default=compare_sherlock.RULE_PATH)
    parser.add_argument("run")
    args = parser.parse_args(argv)
    try:
        if os.path.exists(args.output):
            raise MuszError("output exists")
        report = build(args)
        accuracy.write_new(args.output, report)
    except (
        MuszError,
        accuracy.AccuracyError,
        OSError,
        KeyError,
        ValueError,
        zipfile.BadZipFile,
    ) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print("\n".join(headline(report)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
