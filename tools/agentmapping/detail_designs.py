"""Three worked synthetic design tables from the admitted ferry accounts.

The external inputs are explicit, invented clocks and encoding memberships. These examples
never synthesize measurements for a real session. A reference remains one row per hypothesis.
"""
from collections import defaultdict
from fractions import Fraction as F
import json

from check_detail_fixture import verify
from detail_account import require, sha
from detail_onsets import PERIOD, project, width
from detail_views import NEGATIVE, encoded, tables


# The examples use only the three admitted parent accounts identified in the DL3 receipt.
PARENTS = [
    "dd142bc4971da493747e0d118cf33e7c5591762fbb8d0ebbdab74ff2ccbe551a",
    "b44763a22569711cb3063f1df8de7714042f2daf23b7c041500380968b8bf11d",
    "b655cd5ba0970eea11ce7f143452ff3e1cb3ea78b95660c0e8f331100e3c533b",
]


def single_vector(hypotheses):
    """A unit basis vector only represents a definite single. No weights have been observed."""
    require(len(hypotheses) == 1, "unweighted alternatives")
    m = hypotheses[0]
    require(m["kind"] == "single" and len(m["rows"]) == 1 and not m["alternative"],
            "no vector representation")
    return {m["rows"][0]: 1}


def reduce_links(links, rule, *, measured="atom", requested="atom"):
    """Only link IDs, never a word-level estimate or amount."""
    require(measured == requested and measured in {"atom", "unit"}, "cannot change measurement grain")
    require(rule == "distinct-reference-ids", "nonadditive reference")
    return sorted(set(links))


def example_intervals(intervals, bins):
    """Exact synthetic contrast between conserved amount and held level (ADR 0031 §3).

    An interval carries one amount and one constant level. Each overlap contributes to
    held time. Only the union contributes to covered time. Missing intervals are refused.
    """
    require(bins and all(a < b for a, b in bins) and
            all(x[1] <= y[0] for x, y in zip(bins, bins[1:])), "invalid bins")
    for start, end, _, _ in intervals:
        require(end is not None and start is not None and start < end, "need measured intervals")
    result = []
    for lo, hi in bins:
        held = covered = weighted = amount = F(0)
        overlaps = []
        for start, end, value, level in intervals:
            a, b = max(lo, start), min(hi, end)
            if a < b:
                overlaps.append((a, b))
                held += b - a
                amount += F(value) * (b - a) / (end - start)
                weighted += F(level) * (b - a)
        cursor = lo
        for a, b in sorted(overlaps):
            covered += max(0, b - max(cursor, a))
            cursor = max(cursor, b)
        result.append(dict(amount=amount if held else None,
                           heldLevel=weighted / held if held else None,
                           heldSeconds=held, coverage=covered / (hi - lo)))
    return result


def example_inputs(pairs):
    """A one-to-one playback declaration and a separate half-second speech fixture."""
    require([v["accountSha256"] for _, v in pairs] == PARENTS, "synthetic accounts only")
    source = pairs[0][0]["study"]["source"]["rows"]
    require([(r["row"], r["part"], int(r["startTick"]), int(r["endTick"])) for r in source]
            == [(n, "story", 10 * n - 10, 10 * n) for n in range(1, 7)], "fixture changed")
    encoding = [dict(row=n, startSeconds=10 * n - 10, endSeconds=10 * n,
                     volumes=list(range(5 * n - 5, 5 * n))) for n in range(1, 7)]
    speech = {}
    for doc, v in pairs:
        words = []
        for unit in doc["study"]["detail"]["units"]:
            cursor = unit["span"]["start"]
            for word in unit["text"].split(" "):
                stop = cursor + width(word)
                words.append(dict(onsetSeconds=str(F(len(words), 2)), u=unit["u"],
                                  start=cursor, endExclusive=stop))
                cursor = stop + 1
            require(cursor - 1 == unit["span"]["endExclusive"], "wrong synthetic word extent")
        speech[v["accountSha256"]] = words
    return dict(schema="synthetic-design-inputs/v1", source=pairs[0][1]["source"],
                playbackToEncoding="synthetic-identity", encodingPeriodSeconds=2,
                encoding=encoding, recallToAcquisition="synthetic-identity",
                speech=speech, recallPeriodSeconds=str(PERIOD), intervalExample=dict(
                    start=0, end=5, amount=1, level=4, binWidth=1))


def design(pairs, files, external):
    """Join only after all three tables and the supplied clock declarations agree."""
    require(encoded(external) == encoded(example_inputs(pairs)), "different or unestablished clock link")
    require(files == tables(pairs), "different source, inventory or binding table")
    verify(files)
    receipt = json.loads(files["receipt.json"])
    meta = dict(schema="synthetic-detail-design/v1", inputSetSha256=receipt["inputSetSha256"],
                externalSha256=sha(encoded(external) + b"\n"), policy=receipt["policy"],
                producerSha256=receipt["producerSha256"],
                selection=receipt["selection"], interpretation="referent", lagSeconds=0,
                hemodynamicModel=None)
    encoding = {r["row"]: r for r in external["encoding"]}
    units = defaultdict(list)
    for row in files["recall.jsonl"].splitlines():
        unit = json.loads(row)
        units[unit["accountSha256"]].append(unit)

    def subsequent():
        for line in files["source.jsonl"].splitlines():
            r = json.loads(line)
            for s in r["sessions"]:
                evidence = {"present": 1, NEGATIVE: 0}.get(s["state"])
                yield dict(**meta, **s, source=encoding[r["row"]], target=r["target"],
                           definiteSupport=evidence)

    by_atom, period = {}, []
    for key, observations in external["speech"].items():
        points = [(F(w["onsetSeconds"]), (w["u"], w["start"], w["endExclusive"]))
                  for w in observations]
        # Include one bin beyond the last sample to demonstrate an unavailable observation.
        size = points[-1][0] // PERIOD + 2
        a = project(points, units[key], size, "atoms")
        u = project(points, units[key], size, "units")
        for atoms, bases in zip(a["bins"], u["bins"]):
            links = reduce_links(atoms["links"], "distinct-reference-ids")
            for link in links:
                by_atom.setdefault((key, link), []).append(atoms["bin"])
            period.append(dict(**meta, accountSha256=key, bin=atoms["bin"],
                               units=bases["links"], atoms=links, sampledKinds=atoms["labels"],
                               absence=atoms["absence"], sampledSupports=atoms["sampledSupports"],
                               allocation=None, additive=False, grain="atom"))

    def reinstatement():
        for line in files["correspondence.jsonl"].splitlines():
            m = json.loads(line)
            # Keep each joint or broad member intact, even when it links to multiple volumes.
            yield dict(**m, design=meta, encoding=[encoding[n] for n in m["rows"]] or None,
                       recallBins=by_atom.get((m["accountSha256"], m["atom"])), weights=None)

    def lines(records):
        return b"".join(encoded(r) + b"\n" for r in records)

    t = external["intervalExample"]
    bins = [(i, i + t["binWidth"]) for i in range(t["start"], t["end"], t["binWidth"])]
    levels = example_intervals([(t["start"], t["end"], t["amount"], t["level"])], bins)
    return {"inputs.json": encoded(external) + b"\n",
            "reinstatement.jsonl": lines(reinstatement()),
            "subsequent-memory.jsonl": lines(subsequent()),
            "recall-encoding.jsonl": lines(period),
            "interval-control.json": encoded(dict(**meta, bins=[
                {k: str(v) if v is not None else None for k, v in item.items()}
                for item in levels])) + b"\n"}
