"""Independent Sherlock clock and word join, plus categorical onset projection.

The release job is the authority for the scan grid. The older unit map supplies only the two
boundary times and the exact text. Its scene assignments and scores are never consulted.
No memory onset, interpolated duration, HRF or additive word measurement is inferred.
"""
from collections import defaultdict
import csv
from decimal import Decimal
from fractions import Fraction
import io
import json
from pathlib import Path
import re

from detail_account import require, sha, unique
from detail_views import encoded


REPO = Path(__file__).resolve().parents[2]
TIMING = REPO / "docs/refactor/evidence/recall-volumes-20261013"
JOB_SHA = "2e8204bf48382c181f90031b41342709a15e4f9d25a3b81c5b0d1f4aeea4e0bd"
MAP_SHA = "528ceb1b1e84ddca9f0ef3395b1047929d60cc1bccac22fb0dcc3c67273aafc7"
RECORDING = "51b5020393cb1bfeaa50c5700d465754ebcecc05f2f8295d333c15718bb7587a"
PERIOD = Fraction(3, 2)
CLOCK = "openneuro-word-onset-seconds"


def validate_job(raw):
    require(sha(raw) == JOB_SHA, "unestablished clock")
    j = json.loads(raw, object_pairs_hook=unique)
    rec, grid = j["recording"], j["run"]
    require(rec["basis"] == "published-release-definition"
            and j["columns"]["clock"] == rec["clock"] == CLOCK
            and j["participant"] == rec["participant"] and j["session"] == rec["session"]
            and rec["csv_sha256"] == j["csv"]["sha256"] and rec["run_key"] == grid["key"]
            and grid["origin"] == {"status": "first-stored-sample"}
            and grid["sample_count"] == len(grid["sample_seconds"]) == 716
            and j["period"] == {"numerator": "3", "denominator": "2"},
            "release declaration mismatch")
    for i, t in enumerate(grid["sample_seconds"]):
        require(Fraction(int(t["numerator"]), int(t["denominator"])) == i * PERIOD,
                "nonregular clock")
    return j


def inputs(data, who):
    """Only call for the already selected tuning session. Check the pinned release as well."""
    job_raw = (TIMING / "job.json").read_bytes()
    job = validate_job(job_raw)
    match = re.match(r"NN(\d+)", who)
    released = re.search(r"(\d+)$", job["participant"])
    require(match and released and int(match[1]) == int(released[1])
            and Path(who).name == who and "\\" not in who, "wrong released recording")
    root = data / "sherlock/recall/Word-timestamped-transcripts/Sherlock Timestamps"
    candidates = [p for p in root.glob("*.csv") if who in p.stem]
    require(len(candidates) == 1, "missing or ambiguous word recording")
    files = {"job.json": job_raw}
    docs = REPO / "docs/data/sherlock"
    for pin in job["recording"]["evidence"]:
        name = pin["path"]
        sub = docs if name == "recall-lineage.json" else docs / "openneuro-resume-20261013"
        files[name] = (sub / name).read_bytes()
        require(sha(files[name]) == pin["sha256"], "recording evidence changed")
    files[job["csv"]["path"]] = raw = candidates[0].read_bytes()
    require(sha(raw) == job["csv"]["sha256"], "foreign word recording")
    old = data / "study/recall-to-video/development-20260923/A"
    rows = (old / ("recall-map-" + who + ".tsv")).read_bytes()
    require(sha(rows) == MAP_SHA, "different boundary table")
    return files, rows


def width(text):
    return len(text.encode("utf-16-le")) // 2


def join(words, rows, units):
    """Locate each unit by its *exact* words and both legacy boundary onsets, in order.

    Word order and time order need not agree. The release includes repeated times and backwards
    steps. Emit one observation per original word, including unassigned words.
    """
    require(len(rows) == len(units), "wrong number of units")
    starts = defaultdict(list)
    for i, w in enumerate(words):
        starts[Decimal(w[1])].append(i)
    positions = [None] * len(words)
    next_index = 0
    for row, unit in zip(rows, units):
        require(int(row["unit"]) == unit["u"] and row["recallText"] == unit["text"],
                "wrong unit order or text")
        parts = row["recallText"].split(" ")
        first, last = Decimal(row["recallOnsetSeconds"]), Decimal(row["recallLastWordOnsetSeconds"])
        candidates = [i for i in starts[first]
                      if [w[0] for w in words[i:i + len(parts)]] == parts
                      and Decimal(words[i + len(parts) - 1][1]) == last]
        require(len(candidates) == 1 and candidates[0] >= next_index,
                "ambiguous, overlapping or nonmatching unit")
        start = candidates[0]
        next_index = start + len(parts)
        offset = unit["span"]["start"]
        for i, part in enumerate(parts, start):
            end = offset + width(part)
            positions[i] = (unit["u"], offset, end)
            offset = end + 1
        require(offset - 1 == unit["span"]["endExclusive"], "incorrect UTF-16 extent")
    return [(Fraction(w[4]) if w[4] else None, pos) for w, pos in zip(words, positions)]


def project(observations, units, size, layer):
    """Presence over distinct supports. Retain all same-support claims as links."""
    require(layer in {"units", "atoms"} and type(size) is int and size > 0, "invalid grid")
    references = defaultdict(dict)
    for u in units:
        for ref in ([u] if layer == "units" else u["atoms"]):
            span = ref["span"] if layer == "units" else ref
            key = (u["u"], span["start"], span["endExclusive"])
            references[u["u"]].setdefault(key, []).append(
                (ref["target"][1], ref["state"] if layer == "units" else ref["kind"]))
    all_refs = {k: refs for by_unit in references.values() for k, refs in by_unit.items()}

    def ids(keys):
        return sorted(i for k in keys for i, _ in all_refs[k])

    ledger = [dict(covered=0, uncoveredMember=0, unassigned=0) for _ in range(size)]
    sampled = [set() for _ in range(size)]
    touched, in_range = set(), set()
    missing = outside = 0
    for onset, pos in observations:
        hit = set()
        if pos is not None:
            u, left, right = pos
            hit = {k for k in references[u] if left < k[2] and right > k[1]}
            touched.update(hit)
        if onset is None:
            missing += 1
            continue
        require(isinstance(onset, Fraction), "use exact onset seconds")
        b = onset // PERIOD
        if not 0 <= b < size:
            outside += 1
            continue
        ledger[b]["covered" if hit else "uncoveredMember" if pos else "unassigned"] += 1
        sampled[b].update(hit)
        in_range.update(hit)
    bins = []
    for i, (cells, counts) in enumerate(zip(sampled, ledger)):
        labels = sorted({label for k in cells for _, label in all_refs[k]})
        reason = "UncoveredOnly" if sum(counts.values()) else "NoSample"
        bins.append(dict(bin=i, links=ids(cells), labels=labels or None,
                         absence=None if cells else reason, sampledSupports=len(cells), **counts))
    return dict(bins=bins, outside=outside, missing=missing,
                wordless=ids(set(all_refs) - touched), unsampled=ids(touched - in_range))


def check_session(account):
    p = account["study"]["provenance"]
    pair = [JOB_SHA, p["participant"], p["session"], p["segmentation"]["artifactSha256"]]
    require(sha(encoded(pair)) == RECORDING, "unverified recording and session")


def reconstruct(files, mapping, account, views):
    check_session(account)
    job = validate_job(files["job.json"])
    raw = files[job["csv"]["path"]]
    require(sha(raw) == job["csv"]["sha256"] and sha(mapping) == MAP_SHA, "clock input mismatch")
    for pin in job["recording"]["evidence"]:
        require(sha(files[pin["path"]]) == pin["sha256"], "recording evidence mismatch")
    source = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    require(next(source) == job["columns"]["header"], "different word schema")
    words = list(source)
    rows = list(csv.DictReader(io.StringIO(mapping.decode("utf-8"), newline=""), delimiter="\t"))
    obs = join(words, rows, account["study"]["detail"]["units"])
    size = job["run"]["sample_count"]
    layers = {k: project(obs, views["recall"]["units"], size, k) for k in ("units", "atoms")}
    readback = json.loads((TIMING / "actual-readback.json").read_bytes())
    manifest = (TIMING / "output-manifest.json").read_bytes()
    require(sha(manifest) == readback["manifestSha256"] and readback["jobSha256"] == JOB_SHA,
            "unknown scanner manifest")
    pins = {r["path"]: r["sha256"] for r in json.loads(manifest)["files"]}
    expected = readback["summary"]
    u = layers["units"]
    require(len(obs) == expected["canonicalWords"]
            and sum(pos is None for _, pos in obs) == expected["unassignedWords"]
            and sum(bool(b["links"]) for b in u["bins"]) == expected["attachedVolumes"]
            and sum(len(b["links"]) for b in u["bins"]) == expected["volumeUnitLinks"]
            and sum(b["absence"] != "NoSample" for b in u["bins"]) == expected["occupiedVolumes"]
            and u["outside"] == expected["timingDispositions"]["outside-stored-coverage"],
            "original attachment counts disagree")
    return dict(schema="detail-onsets/v1", projection="onset-level-projection/v1",
                accountSha256=views["accountSha256"], jobSha256=JOB_SHA, csvSha256=sha(raw),
                bindingSha256=pins["scanner-binding.json"], clock=CLOCK,
                authority="declared-not-independently-verified", secondsPerBin="3/2",
                origin="first-stored-sample", interpretation="referent", nesting="all",
                reducer="category-presence", additive=False, durationAllocation=None, **layers)


def verify(folder, files, mapping, account, views):
    observed = json.loads((folder / "onsets.json").read_bytes(), object_pairs_hook=unique)
    expected = reconstruct(files, mapping, account, views)
    require(encoded(observed) == encoded(expected), "independent onset projection disagrees")
    return expected
