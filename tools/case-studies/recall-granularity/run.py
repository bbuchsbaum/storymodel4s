#!/usr/bin/env python3
"""Run the recall granularity pass on the tuning side and write its results to a new directory.

Ticket bd-01MA56ZDX1GZCMGZ3HFSGZCRDJ.

    python3 tools/case-studies/recall-granularity/run.py \\
        --data "$(bash tools/data-root.sh)" --out NEW_DIRECTORY

No model is called and nothing outside NEW_DIRECTORY is written. results.json holds ids, counts
and statistics only: no recall, utterance or annotation text. The run refuses an existing
output directory. Refusals exit 2.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import granularity  # noqa: E402
import loaders  # noqa: E402
import measures  # noqa: E402

SCHEMA = "storymodel4s.case-study.recall-granularity/v1"
TICKET = "bd-01MA56ZDX1GZCMGZ3HFSGZCRDJ"
STOP_RULE = (
    "The ticket: if most extents sit at the annotation grain, report granularity as not "
    "measurable from these records and stop. 'Most' was fixed as more than half before any "
    "count of extents from these records had been seen. Applying it cell by cell, and still "
    "reporting measure 1, was decided while the loaders were written and before the first run; "
    "stopRuleOtherReadings gives the rule's outcome when the records are grouped differently."
)

RECALL_TYPES = ("precise", "summary")
"""The coders' types that are recall of the film, for the ceiling count without the rest."""


def commit() -> dict:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=HERE, check=True, capture_output=True, text=True
        ).stdout.strip()

    imported = os.path.join(HERE, "..", "..", "agentmapping")
    return {
        "head": git("rev-parse", "HEAD"),
        "codeIsCommitted": git("status", "--porcelain", "--", HERE, imported) == "",
    }


def multi_scene_agreement(human: loaders.Cell, mapper: loaders.Cell) -> dict:
    """Do the human coding and the mapper agree on which units refer to more than one scene?

    Units are joined on participant, session and row. A unit enters when both sources place it
    in the same film. The mapper's scenes are the scenes of the rows it cited.
    """
    by_key = {(u.participant, u.session, u.ordinal): u for u in mapper.units}
    table = {"both": 0, "humanOnly": 0, "mapperOnly": 0, "neither": 0}
    counted = {
        "joined": 0,
        "oneHasNoReference": 0,
        "differentFilm": 0,
        "notInMapper": 0,
    }
    for unit in human.units:
        other = by_key.get((unit.participant, unit.session, unit.ordinal))
        if other is None:
            counted["notInMapper"] += 1
            continue
        if unit.film is None or other.film is None:
            counted["oneHasNoReference"] += 1
            continue
        if unit.film != other.film:
            counted["differentFilm"] += 1
            continue
        counted["joined"] += 1
        scenes = mapper.films[other.film].scene_of_row
        human_multi = unit.support >= 2
        mapper_multi = len({scenes[r] for r in other.rows}) >= 2
        key = (
            "both"
            if human_multi and mapper_multi
            else "humanOnly"
            if human_multi
            else "mapperOnly"
            if mapper_multi
            else "neither"
        )
        table[key] += 1
    return {
        **counted,
        **table,
        "kappa": granularity.kappa_2x2(
            table["both"], table["humanOnly"], table["mapperOnly"], table["neither"]
        ),
    }


def stop_rule_readings(cells: list[dict]) -> dict:
    """The stop rule when the same extents are grouped differently.

    The groups are every record, each study, each source, and the cells whose grain is finer
    than the scene. "All records" counts a recall once for each source that covers it.
    """
    groups: dict[str, list[int]] = {}
    for cell in cells:
        rule = cell["results"]["stopRule"]
        source = "human" if cell["source"].startswith("human") else "mapper"
        keys = ["all records", f"study {cell['study']}", f"source {source}"]
        if cell["grain"] != "scene":
            keys.append("cells finer than the scene")
        for key in keys:
            total = groups.setdefault(key, [0, 0])
            total[0] += rule["oneRow"]
            total[1] += rule["unitsWithStoryReference"]
    return {
        key: {
            "oneRow": one,
            "unitsWithStoryReference": units,
            "shareOneRow": one / units if units else None,
            "trips": one / units > 0.5 if units else None,
        }
        for key, (one, units) in sorted(groups.items())
    }


def build(args) -> dict:
    cells, context = loaders.load_cells(args.data, args.cohorts)
    out = {
        "schema": SCHEMA,
        "ticket": TICKET,
        "commit": commit(),
        "stopRule": STOP_RULE,
        "treeReference": {
            "branching": measures.TREE_BRANCHING,
            "depth": measures.TREE_DEPTH,
            "source": "Zhong et al., arXiv 2412.01806v3; the paper's values, not fitted here",
        },
        "resampling": {"reps": args.reps, "seed": args.seed},
        **context,
        "cells": [],
    }
    for cell in cells:
        results = measures.measure_all(cell.films, cell.units, args.reps, args.seed)
        record = {
            "study": cell.study,
            "source": cell.source,
            "grain": cell.grain,
            "notes": cell.notes,
            "results": results,
        }
        if "types" in cell.notes:
            record["ceilingOnRecallTypes"] = measures.above_ceiling(
                results["length"]["unitsPerParticipantFilm"], RECALL_TYPES
            )
        out["cells"].append(record)
    human = next(
        c for c in cells if (c.study, c.source) == ("filmfestival", "human-scene")
    )
    mapper = next(
        c for c in cells if (c.study, c.source) == ("filmfestival", "mapper-fine")
    )
    out["filmfestivalMultiSceneAgreement"] = multi_scene_agreement(human, mapper)
    out["stopRuleOtherReadings"] = stop_rule_readings(out["cells"])
    return out


def _fmt(value, digits=2) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def headline(results: dict) -> str:
    lines = []
    for cell in results["cells"]:
        r = cell["results"]
        rule = r["stopRule"]
        lines.append(
            f"{cell['study']} / {cell['source']} ({cell['grain']}): "
            f"{rule['unitsWithStoryReference']} units with a story reference, "
            f"{_fmt(rule['shareOneRow'])} one row; stop rule trips: {rule['trips']}"
        )
        length = r["length"]
        totals = [s["unitsWithStoryReference"] for s in length["sessions"].values()]
        ci = (length["participantBootstrap"] or {}).get("slope")
        gap = (length["participantBootstrap"] or {}).get("slopeMinusTree")
        lines.append(
            f"  sessions {len(totals)}, units per session {min(totals)} to {max(totals)}; "
            f"participant-films above the tree ceiling of {length['treeCeiling']}: "
            f"{length['participantFilmsAboveTreeCeiling']} of {length['participantFilms']}"
        )
        lines.append(
            f"  slope of units on rows covered {_fmt(length['slopeUnitsOnRowsCovered'])}"
            + (f" [{_fmt(ci['lo'])}, {_fmt(ci['hi'])}]" if ci else "")
            + f", tree {_fmt(length['treeSlopeUnitsOnRowsCovered'])}"
            + (f", difference [{_fmt(gap['lo'])}, {_fmt(gap['hi'])}]" if gap else "")
            + f", over {length['filmsWithData']} films"
        )
        lines.append(
            f"  slope of units on film rows {_fmt(length['slopeUnitsOnFilmRows'])}, "
            f"on film seconds {_fmt(length['slopeUnitsOnDuration'])}"
        )
        only = cell.get("ceilingOnRecallTypes")
        if only and only["measured"]:
            lines.append(
                f"  counting only {' and '.join(only['labels'])} units: "
                f"{only['aboveTreeCeiling']} of {only['participantFilms']} above the ceiling, "
                f"{only['fewestUnits']} to {only['mostUnits']} units"
            )
        for key in ("extent", "boundaries", "tree"):
            if not r[key]["measured"]:
                lines.append(f"  {key}: not measured ({r[key]['reason']})")
        if r["extent"]["measured"]:
            e = r["extent"]
            lines.append(
                f"  extent: mean hull {_fmt(e['meanHull'])}, over 10 rows "
                f"{_fmt(e['hull']['over10'], 3)}, with gaps {_fmt(e['shareWithGaps'])}; slope "
                f"of support on rows covered {_fmt(e['slopeSupportOnRowsCovered'])} "
                f"(tree {_fmt(e['treeSlopeSizeOnRowsCovered'])})"
            )
            for label, row in (e["byLabel"] or {}).items():
                lines.append(
                    f"    {label}: {row['units']} units, mean hull {_fmt(row['meanHull'])}, "
                    f"median {_fmt(row['medianHull'], 1)}"
                )
        if r["boundaries"]["measured"]:
            b = r["boundaries"]
            ci = b["participantBootstrap"]
            either = b["informativeObservedOverExpected"]
            lines.append(
                f"  boundaries: {b['observed']} crossings against {_fmt(b['expected'], 1)} "
                f"expected, ratio {_fmt(b['observedOverExpected'])}"
                + (f" [{_fmt(ci['lo'])}, {_fmt(ci['hi'])}]" if ci else "")
                + f"; spans that could go either way {_fmt(either)}"
            )
        if r["tree"]["measured"]:
            t = r["tree"]
            if t["crossing"]["measured"]:
                c = t["crossing"]
                loo = c["leaveOneParticipantOut"]
                lines.append(
                    f"  tree: {t['pairs']} overlapping pairs, crossing share "
                    f"{_fmt(c['shareCrossing'])}, ratio to placement {_fmt(c['observedOverExpected'])}"
                    + (
                        f" (leave one out {_fmt(loo['min'])} to {_fmt(loo['max'])})"
                        if loo
                        else ""
                    )
                    + (
                        f"; the same ratio under free placement "
                        f"{_fmt(c['placementNull']['mean'])} "
                        f"[{_fmt(c['placementNull']['p025'])}, "
                        f"{_fmt(c['placementNull']['p975'])}]"
                        if c["placementNull"]
                        else ""
                    )
                )
            if t["boundaryProfile"]["measured"]:
                p = t["boundaryProfile"]
                null = p["placementNull"]
                lines.append(
                    f"  boundary profile: split-half rho {_fmt(p['meanRho'])} over "
                    f"{p['splits']} splits, stepped {_fmt(p['stepped'])}; placement null "
                    + (
                        f"mean {_fmt(null['mean'])}, 97.5% {_fmt(null['p975'])}"
                        if null
                        else "n/a"
                    )
                )
        ref = r["treeReference"]
        if ref["measured"]:
            parts = []
            for label, key in (
                ("units per participant-film", "unitsPerParticipantFilm"),
                ("boundary ratio", "boundaryObservedOverExpected"),
                ("crossing ratio", "crossingOverExpected"),
                ("split-half rho", "splitHalfRho"),
            ):
                s = ref[key]
                parts.append(
                    f"{label} {_fmt(s['mean'])} [{_fmt(s['p025'])}, {_fmt(s['p975'])}]"
                    if s
                    else f"{label} n/a"
                )
            lines.append(
                f"  random tree on the same films ({ref['sims']} draws): "
                + ", ".join(parts)
            )
    for key, reading in results["stopRuleOtherReadings"].items():
        lines.append(
            f"stop rule over {key}: {reading['oneRow']} of "
            f"{reading['unitsWithStoryReference']} one row "
            f"({_fmt(reading['shareOneRow'])}); trips: {reading['trips']}"
        )
    a = results["filmfestivalMultiSceneAgreement"]
    lines.append(
        f"filmfestival multi-scene agreement: {a['joined']} units joined, both {a['both']}, "
        f"human only {a['humanOnly']}, mapper only {a['mapperOnly']}, neither {a['neither']}, "
        f"kappa {_fmt(a['kappa'])}"
    )
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.allow_abbrev = False
    parser.add_argument(
        "--data", required=True, help="the data root (tools/data-root.sh)"
    )
    parser.add_argument(
        "--out", required=True, help="a directory that does not exist yet"
    )
    parser.add_argument(
        "--cohorts", default=os.path.join(HERE, "..", "..", "agentmapping", "cohorts")
    )
    parser.add_argument("--reps", type=int, default=200)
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
