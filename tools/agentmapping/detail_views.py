#!/usr/bin/env python3
"""Independently reconstruct all three analysis views from frozen detail accounts.

No provider, timing assumptions or confidence thresholds. Every input and output directory
may contain restricted data. A verified parent directory additionally binds the cohort and
the exact offline replay. A digest alone cannot establish agreement with a recording.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import tempfile

import detail_account
from detail_account import require, sha


SCHEMA = "storymodel4s.detail-bundle/v1"
READOUT = "detail-readout/v1"
POLICY = "supported-definite-row/v1"
NOVEL = "target-episode-novel-content/v1"
EVENT = "target-event-only/v1"
BUCKETS = ("internal", "external", "unresolved", "excluded")
NEGATIVE = "not-evidenced-as-recalled"
UNCLEAR = "not-assessable"
PREFIX = '{"schema":"' + SCHEMA + '","account":'
ERRORS = (ValueError, TypeError, IndexError, AttributeError, KeyError, OSError,
          RecursionError, OverflowError, UnicodeError)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def bucket(a, policy):
    require(policy in (NOVEL, EVENT), "unknown counting policy")
    if (a["discourse"] == "repetition" or a["address"] == "telling"
            or policy == EVENT and a["kind"] != "event"):
        return "excluded"
    if a["address"] == "target":
        return "internal"
    if a["address"] in {"extended", "repeated", "unresolved"}:
        return "unresolved"
    require(a["address"] in {"general", "other", "autobiographical-fact", "self-knowledge",
                             "relationship-knowledge", "life-period-knowledge",
                             "habit-or-routine"}, "unknown placement")
    return "external"


def recall_table(doc):
    units = []
    counts = {p: dict.fromkeys(BUCKETS, 0) for p in (NOVEL, EVENT)}
    for u in doc["study"]["detail"]["units"]:
        atoms = []
        for a in u.get("atoms", ()):
            buckets = {p: bucket(a, p) for p in counts}
            for p, name in buckets.items():
                counts[p][name] += 1
            atoms.append(dict(target=["detail-atom", a["id"]], kind=a["kind"],
                              start=a["start"], endExclusive=a["endExclusive"],
                              discourse=a["discourse"], address=a["address"], buckets=buckets))
        units.append(dict(u=u["u"], target=["recall-unit", u["unit"]], state=u["state"],
                          span=u["span"], coveredCodeUnits=u.get("coveredCodeUnits"),
                          admitted=len(atoms) if "atoms" in u else None, atoms=atoms,
                          refusals=u.get("refused"), reason=u.get("reason")))
    policies = {}
    for p, c in counts.items():
        n = c["internal"] + c["external"]
        policies[p] = dict(counts=c, denominator=n,
                           fractionInternal=c["internal"] / n if n else None)
    return dict(aggregation="one-per-admitted-atom/v1", units=units, policies=policies,
                unitStates=dict(Counter(u["state"] for u in units)))


def links(doc):
    for i, b in enumerate(doc["bindings"]):
        for j, m in enumerate(b["members"]):
            # Binding and member are zero-based positions of the complete evidence and reason.
            yield dict(atom=b["atom"], binding=i, member=j, alternative=len(b["members"]) > 1,
                       referenceStatus=b["referenceStatus"], kind=m["kind"], rows=m["rows"],
                       actor=m["actor"], context=m["context"], status=m["status"],
                       grade=m["grade"], severity=m["severity"])


def decision(row, members, attempted):
    if not row["eligible"]:
        return "excluded"
    if not row["available"] or not attempted:
        return UNCLEAR
    possible = set()
    for m in members:
        if m["status"] != "completed" or m["grade"] in {"misread", "unverifiable"}:
            possible.add(UNCLEAR)
        elif m["alternative"] or m["kind"] == "broad":
            possible.add("uncertain")
        elif m["grade"] == "supported" and m["kind"] in {"single", "joint"}:
            possible.add("present")
    return next((s for s in ("present", UNCLEAR, "uncertain") if s in possible), NEGATIVE)


def row_table(doc, records):
    reverse = defaultdict(list)
    for link in records:
        for ordinal in link["rows"]:
            reverse[ordinal].append(link)
    refs = Counter(b["referenceStatus"] for b in doc["bindings"])
    rows = []
    for item in doc["packet"]["rows"]:
        matches = reverse[item["row"]]
        keys = sorted((m["atom"], m["member"]) for m in matches)
        rows.append(dict(row=item["row"], target=["source-row", item["id"]],
                         eligible=item["eligible"], available=item["available"],
                         state=decision(item, matches, refs["attempted"]),
                         citations=[dict(atom=a, member=j) for a, j in keys]))
    return dict(policy=POLICY, eligible=sum(r["eligible"] for r in rows),
                assessable=sum(r["state"] not in {UNCLEAR, "excluded"} for r in rows),
                states=dict(Counter(r["state"] for r in rows)), rows=rows,
                referenceStatus=dict(refs),
                assessmentStatus=dict(Counter(m["status"] for m in records)))


def derive(doc, digest):
    """Read only the admitted parent account. Never consult the stored projections."""
    prov = doc["study"]["provenance"]
    records = list(links(doc))
    return dict(schema=READOUT, accountSha256=digest,
                identity={k: prov[k] for k in ("participant", "session")},
                source=doc["packetSha256"], interpretation="referent", grain="annotation-row",
                selection="all-recorded/no-threshold", weights=None, recall=recall_table(doc),
                correspondence=records, coverage=row_table(doc, records))


def decode(raw, parent=None):
    text = raw.decode("utf-8")
    require(text.startswith(PREFIX), "wrong bundle schema")
    decoder = json.JSONDecoder(object_pairs_hook=detail_account.unique,
                               parse_constant=detail_account.invalid_constant)
    # Recover the exact bytes, including the parent's original line terminator.
    _, end = decoder.raw_decode(text, len(PREFIX))
    payload = (text[len(PREFIX):end] + "\n").encode()
    require(parent is None or parent == payload, "different saved account")
    doc = detail_account.check(detail_account.unpack(payload))
    marker = ',"views":'
    require(text.startswith(marker, end), "missing readout")
    stored, stop = decoder.raw_decode(text, end + len(marker))
    require(text[stop:] == "}\n", "unexpected bundle content")
    views = derive(doc, sha(payload))
    # A Boolean must not pass as an integer. Never round a reported proportion to pass.
    require(encoded(stored) == encoded(views), "derived projections disagree")
    return doc, views


def producer(doc):
    """One rendering and estimation method. Recording keys and input texts vary by session."""
    def pick(obj, *fields):
        require(all(isinstance(obj[k], str) and obj[k].strip() for k in fields),
                "missing producer identity")
        return {k: obj[k] for k in fields}

    study = doc["study"]
    base = study["provenance"]
    detail = study["detail"]
    return dict(scene=pick(base, "condition", "model", "provider", "protocol",
                           "manifestSha256", "systemSha256"),
                segmentation=pick(base["segmentation"], "kind", "recipe"),
                inventory=dict(protocol=detail["protocol"], **pick(
                    detail["provenance"], "promptRecipe", "model", "systemSha256")),
                binding=pick(doc["provenance"], "protocol", "model", "provider", "search",
                             "systemSha256", "interpretation", "grain"))


def common_producer(pairs):
    """ADR 0031 §4. Refuse incompatible series even if the annotation packet is identical."""
    require(pairs, "empty set")
    people = set()
    expected = producer(pairs[0][0])
    for doc, v in pairs:
        source = doc["packetSha256"]
        require(source == v["source"] == pairs[0][1]["source"], "different source packets")
        person = doc["study"]["provenance"]
        identity = (person["participant"], person["session"])
        require(identity == (v["identity"]["participant"], v["identity"]["session"]),
                "account identity mismatch")
        require(identity not in people, "repeated participant and session")
        people.add(identity)
        require(producer(doc) == expected, "incompatible producer conditions")
    return expected


def load_set(root, originals=None):
    paths = sorted(root.iterdir())
    require(paths and all(p.is_file() and not p.is_symlink() and p.name.endswith(".detail.json")
                          for p in paths), "expected only detail bundles")
    names = [p.name[:-len(".detail.json")] + ".account.json" for p in paths]
    if originals is not None:
        require({p.name for p in originals.iterdir()} == set(names), "account set mismatch")
    loaded = []
    for path, name in zip(paths, names):
        prior = None if originals is None else (originals / name).read_bytes()
        loaded.append(decode(path.read_bytes(), prior))
    common_producer(loaded)
    return sorted(loaded, key=lambda pair: (pair[1]["identity"]["participant"],
                                           pair[1]["identity"]["session"]))


def grade_key(link):
    if link["grade"] is None:
        return "not-assessed/" + link["status"]
    return link["grade"] + ("/" + link["severity"] if link["severity"] else "")


def _by_source(views):
    """Retain session-specific states. Across visits count a participant at most once per row
    and grade. Presence means at least one qualifying visit. A citation alone grants no credit.
    """
    indexed = [{(m["atom"], m["member"]): m for m in v["correspondence"]} for v in views]
    for i, item in enumerate(views[0]["coverage"]["rows"]):
        sessions = []
        cited, supported, assessable = defaultdict(set), set(), set()
        for v, index in zip(views, indexed):
            row = v["coverage"]["rows"][i]
            who = v["identity"]["participant"]
            ms = [index[c["atom"], c["member"]] for c in row["citations"]]
            for m in ms:
                cited[grade_key(m)].add(who)
            if row["state"] == "present":
                supported.add(who)
            if row["state"] not in {UNCLEAR, "excluded"}:
                assessable.add(who)
            sessions.append(dict(**v["identity"], accountSha256=v["accountSha256"],
                                 state=row["state"], citations=row["citations"],
                                 broadOnly=bool(ms) and all(m["kind"] == "broad" for m in ms),
                                 alternativeOnly=bool(ms) and all(m["alternative"] for m in ms),
                                 unbound=not ms,
                                 citationCounts=dict(Counter(grade_key(m) for m in ms))))
        yield dict(row=item["row"], target=item["target"], eligible=item["eligible"],
                   available=item["available"], sessions=sessions, present=sorted(supported),
                   assessableParticipants=len(assessable),
                   citedByGrade={g: sorted(ids) for g, ids in cited.items()})


def publish(out, files):
    """Only publish a complete new directory. The stage is private and on the same filesystem."""
    require(not out.exists() and not out.is_symlink(), "output exists")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".detail-", dir=out.parent) as tmp:
        stage = Path(tmp)
        for name, payload in files.items():
            (stage / name).write_bytes(payload)
        require(not out.exists() and not out.is_symlink(), "output exists")
        stage.rename(out)


def tables(pairs):
    """Keep the verified parent accounts attached until the series has been checked."""
    method = common_producer(pairs)
    views = [v for _, v in pairs]
    inputs = [v["accountSha256"] for v in views]
    group = sha(encoded(inputs))
    shared = dict(schema=READOUT, policy=POLICY, inputSetSha256=group, source=views[0]["source"],
                  producerSha256=sha(encoded(method)))

    def stream(name):
        for v in views:
            rows = v["recall"]["units"] if name == "recall" else v["correspondence"]
            for row in rows:
                yield dict(**shared, **v["identity"], accountSha256=v["accountSha256"], **row)

    def lines(rows):
        return b"".join(encoded(r) + b"\n" for r in rows)

    files = {"recall.jsonl": lines(stream("recall")),
             "correspondence.jsonl": lines(stream("correspondence")),
             "source.jsonl": lines(dict(**shared, **r) for r in _by_source(views))}
    sessions = [dict(**v["identity"], accountSha256=v["accountSha256"],
                     inventory={k: x for k, x in v["recall"].items() if k != "units"},
                     coverage={k: x for k, x in v["coverage"].items() if k != "rows"})
                for v in views]
    n = sum(s["coverage"]["eligible"] for s in sessions)
    assessed = sum(s["coverage"]["assessable"] for s in sessions)
    credited = sum(s["coverage"]["states"].get("present", 0) for s in sessions)
    report = dict(**shared, sessions=sessions, participants=len({s["participant"] for s in sessions}),
                  interpretation="referent", grain="annotation-row", modelCalls=0,
                  producer=method, selection="all-recorded/no-threshold",
                  participantAggregation="distinct-person-any-visit/v1",
                  rateAggregation="present-per-assessable-row-session/v1",
                  eligibleRowSessions=n, assessableRowSessions=assessed, presentRowSessions=credited,
                  presentPerAssessable=credited / assessed if assessed else None,
                  timing="separate-onset-input-required", durationAllocation=None,
                  files={name: sha(data) for name, data in files.items()})
    files["receipt.json"] = encoded(report) + b"\n"
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundles", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--accounts", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        pairs = load_set(args.bundles, args.accounts)
        files = tables(pairs)
        publish(args.out, files)
    except ERRORS:
        parser.error("inconsistent accounts, derived views or destination")
    print("verified sessions=%d rows=%d modelCalls=0" %
          (len(pairs), len(pairs[0][1]["coverage"]["rows"])))


if __name__ == "__main__":
    main()
