#!/usr/bin/env python3
"""Run the nesting test on the Sherlock human coding of the tuning side.

Ticket bd-01MA5GM131DV0MX7XCFXJ8XBVF. The measures, references, controls and rule are in
nesting.py and were fixed before this script was first run on the records.

    python3 tools/case-studies/recall-granularity/run_nesting.py \\
        --data "$(bash tools/data-root.sh)" --out NEW_DIRECTORY

Two files are read: the segment annotation, and the utterance coding of Musz and Chen (2022)
for the tuning participants only. No model is called and nothing outside NEW_DIRECTORY is
written. results.json holds ids, counts and statistics only: no recall, utterance or annotation
text. The run refuses an existing output directory. Refusals exit 2.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import loaders  # noqa: E402
import nesting  # noqa: E402
from run import commit  # noqa: E402

SCHEMA = "storymodel4s.case-study.recall-nesting/v1"
TICKET = "bd-01MA5GM131DV0MX7XCFXJ8XBVF"
RECALL_TYPES = ("precise", "summary")
ALL_TYPES = ("precise", "summary", "commentary", "confabulation")
"""The coders' types that enter: the first is the ticket's main analysis, the second its repeat."""
OTHER_SEEDS = 10
"""How many other seeds the rule is run with, a check added after the review."""


def records(data: str, cohorts: str):
    """The two movie parts, the tuning participants' coded units, and what was read."""
    participants = loaders.tuning_side(os.path.join(cohorts, "sherlock-development.json"))
    segments_path = os.path.join(data, "sherlock", "Sherlock_Segments_1000_NN_2017.tsv")
    musz_path = os.path.join(
        data,
        "sherlock",
        "musz-chen-2022",
        "raw",
        "sherlock_subject_utterance_labels.xlsx",
    )
    inputs = {
        os.path.relpath(path, data): loaders.sha256_file(path)
        for path in (segments_path, musz_path)
    }
    annotation = loaders.sherlock_composition(
        loaders.musz_reading.read_segments(segments_path),
        loaders.read_segment_ends(segments_path),
    )
    subject_of = {loaders.musz_reading.musz_subject(p): p for p in participants}
    utterances = loaders.musz_reading.read_xlsx_rows(musz_path, set(subject_of))
    units, notes = loaders.musz_units(utterances, subject_of, annotation)
    return annotation.fine, units, {
        "tuning": participants,
        "inputs": inputs,
        "coding": {k: notes[k] for k in ("utterances", "types", "typesWithStoryReference")},
    }


def parts_from(films, units, participants, labels) -> dict:
    """part -> (rows, participant -> spans of the units with one of the given labels).

    Every participant has an entry in every part, empty when they have no such unit there.
    """
    wanted = set(labels)
    out = {name: (film.rows, {p: [] for p in participants}) for name, film in films.items()}
    for unit in units:
        if unit.film is None or unit.label not in wanted:
            continue
        if unit.participant not in out[unit.film][1]:
            raise loaders.LoadError(f"{unit.participant} is not a tuning participant")
        out[unit.film][1][unit.participant].append(unit.span)
    return out


def analysis(films, parts: dict, args, with_controls: bool) -> dict:
    scenes = {name: film.scene_boundaries() for name, film in films.items()}
    seed = str(args.seed)
    result = nesting.judge(parts, scenes, nesting.RULES, args.reps, seed)
    out = {"description": nesting.description(parts), "result": result}
    if not result["measured"]:
        out["reading"] = nesting.reading(result, None)
        return out
    control_results = None
    if with_controls:
        control_results = nesting.controls(
            parts, args.control_datasets, args.control_reps, seed
        )
        out["controls"] = control_results
    out["reading"] = nesting.reading(result, control_results)
    data = nesting.prepared(parts)
    out["withoutVerdict"] = {
        "sceneSeparation": {
            name: nesting.separation(
                nesting.strength([s for spans in by.values() for s in spans], rows),
                scenes[name],
            )
            for name, (rows, by) in sorted(data.items())
        },
        "splitHalf": nesting.split_half(parts),
        "splitHalfFree": nesting.split_half_free(
            parts, args.reps, random.Random(f"{seed}:split-half")
        ),
    }
    if with_controls:
        # Added after the review of the first results. Neither enters the rule.
        out["afterReview"] = {
            "noiseSweep": nesting.noise_sweep(
                parts,
                nesting.NOISE_SWEEP,
                args.control_datasets,
                args.control_reps,
                seed,
            ),
            "edgesMoved": nesting.edges_moved(
                parts,
                (nesting.NOISE, *nesting.NOISE_SWEEP),
                args.control_datasets,
                seed,
            ),
            "otherSeeds": nesting.other_seeds(
                parts,
                scenes,
                ("flat", "flat-scene"),
                args.reps,
                [f"{seed}:again:{i}" for i in range(1, OTHER_SEEDS + 1)],
            ),
        }
    return out


def build(args) -> dict:
    films, units, context = records(args.data, args.cohorts)
    participants = context["tuning"]
    out = {
        "schema": SCHEMA,
        "ticket": TICKET,
        "commit": commit(),
        "draws": {
            "reps": args.reps,
            "controlDatasets": args.control_datasets,
            "controlReps": args.control_reps,
            "seed": args.seed,
        },
        "thresholds": {
            "minSpans": nesting.MIN_SPANS,
            "minParticipants": nesting.MIN_PARTICIPANTS,
            "minPairs": nesting.MIN_PAIRS,
            "minStarts": nesting.MIN_STARTS,
            "passesForShown": nesting.PASSES_FOR_SHOWN,
            "passesForNotShown": nesting.PASSES_FOR_NOT_SHOWN,
            "treeShownShare": nesting.TREE_SHOWN_SHARE,
            "falseAlarmShare": nesting.FALSE_ALARM_SHARE,
            "noise": nesting.NOISE,
        },
        **context,
        "analyses": {},
    }
    for name, labels, with_controls in (
        ("recallTypes", RECALL_TYPES, True),
        ("allTypes", ALL_TYPES, False),
    ):
        parts = parts_from(films, units, participants, labels)
        out["analyses"][name] = {
            "labels": list(labels),
            **analysis(films, parts, args, with_controls),
        }
    return out


def _fmt(value, digits=2) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def headline(results: dict) -> str:
    lines = []
    for name, entry in results["analyses"].items():
        d = entry["description"]
        lines.append(
            f"{name}: {d['total']} entering spans, mean length {_fmt(d['meanLength'])}, "
            f"longest {d['longest']}; lengths {d['lengths']}"
        )
        result = entry["result"]
        if not result["measured"]:
            lines.append(f"  not measurable: {result['reason']}")
            continue
        seen = result["observed"]
        lines.append(
            f"  N1 {_fmt(seen['n1']['ratio'])} over {seen['n1']['pairs']} overlapping pairs "
            f"({seen['n1']['crossing']} crossing); N2 {_fmt(seen['n2']['mean'])}; "
            f"node share {_fmt(seen['nodeShare']['share'])} "
            f"of {seen['nodeShare']['fullyMeasured']}"
        )
        for rule, ref in result["references"].items():
            verdict = result["rule"][rule]
            mean = ref["pooledMean"]
            lines.append(
                f"  {rule}: mean N1 {_fmt(mean['n1'])}, N2 {_fmt(mean['n2'])}, node share "
                f"{_fmt(mean['nodeShare'])}; starts median {_fmt(ref['starts']['median'], 1)}; "
                f"participants passing N1 {verdict['n1Passes']}, N2 {verdict['n2Passes']}; "
                f"outcome {verdict['outcome']}"
            )
        for kind, control in entry.get("controls", {}).items():
            lines.append(
                f"  control {kind}: {control['outcomes']}; mean N1 {_fmt(control['meanN1'])}, "
                f"N2 {_fmt(control['meanN2'])}"
            )
        lines.append(f"  reading: {entry['reading']}")
        extra = entry["withoutVerdict"]
        lines.append(
            "  scene separation "
            + ", ".join(f"{k} {_fmt(v['auc'])}" for k, v in extra["sceneSeparation"].items())
            + f"; split-half {_fmt((extra['splitHalf'] or {}).get('meanRho'))}"
            + f" against free {_fmt((extra['splitHalfFree'] or {}).get('mean'))}"
        )
        later = entry.get("afterReview", {})
        for level, swept in later.get("noiseSweep", {}).items():
            lines.append(
                f"  shared tree at noise {level}: {swept['outcomes']}; mean N1 "
                f"{_fmt(swept['meanN1'])}, N2 {_fmt(swept['meanN2'])}"
            )
        for level, count in later.get("edgesMoved", {}).items():
            lines.append(
                f"  noise {level} moves {_fmt(count['share'], 3)} of {count['edges']} edges"
            )
        for seed, verdicts in later.get("otherSeeds", {}).items():
            lines.append(
                f"  seed {seed}: "
                + "; ".join(
                    f"{rule} N1 {v['n1Passes']}, N2 {v['n2Passes']}, {v['outcome']}"
                    for rule, v in (verdicts or {}).items()
                )
            )
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.allow_abbrev = False
    parser.add_argument("--data", required=True, help="the data root (tools/data-root.sh)")
    parser.add_argument("--out", required=True, help="a directory that does not exist yet")
    parser.add_argument(
        "--cohorts", default=os.path.join(HERE, "..", "..", "agentmapping", "cohorts")
    )
    parser.add_argument("--reps", type=int, default=200)
    parser.add_argument("--control-datasets", type=int, default=20)
    parser.add_argument("--control-reps", type=int, default=100)
    parser.add_argument("--seed", type=int, default=20261218)
    args = parser.parse_args(argv)
    if os.path.exists(args.out):
        print(f"refused: {args.out} exists", file=sys.stderr)
        return 2
    try:
        results = build(args)
    except (
        loaders.LoadError,
        loaders.musz_reading.MuszError,
        loaders.accuracy.AccuracyError,
    ) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    os.makedirs(args.out)
    with open(os.path.join(args.out, "results.json"), "x", encoding="utf-8") as handle:
        json.dump(results, handle, indent=1, sort_keys=True)
        handle.write("\n")
    print(headline(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
