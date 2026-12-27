"""Independent structural reader for a recorded DL3 account.

The checked study and packet are included unchanged. Validate their exact serialized hashes,
the row universe and local-to-study join, citation roles, question scope and claim grammar.
Only Scala replay against the original inputs can establish agreement with the recordings.
"""
import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import study_bundle

SCHEMA = "storymodel4s.detail-account/v1"
CLOSED_RECIPE = "detail-binding-prompt/v2"
CLOSED_SYSTEM = "de12d87d05ab00d29105cc3ad692a973c47a63a926f0ad7511a5dd9d47431e3d"
SEARCH = "referent-scene-or-small-film/v1"
ROLES = {"participant": "participants", "speaker": "speakers"}
EXTERNAL = {"external-commentary", "external-association", "external-inference"}
LOCATED = {"single", "joint", "broad"}
COMPLETED = {
    "supported", "gist-detail-error", "contradicted", "recaller-inference",
    "external", "misread", "unverifiable",
}
CONTEXTS = {
    "NarratedWorld", "Belief", "Speech", "Desire", "Intention", "Hypothetical",
    "Counterfactual", "Memory", "Imagination",
}
HEADER = ("schema", "studySha256", "study", "packetSha256", "packet", "provenance", "bindings")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def is_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def invalid_constant(_):
    raise ValueError("non-finite JSON number")


def unpack(raw):
    """Hash the actual two JSON values without changing decimal spellings or Unicode escapes."""
    text = raw.decode("utf-8")
    decoder = json.JSONDecoder(object_pairs_hook=unique, parse_constant=invalid_constant)
    pos = 0
    result = {}
    for field in HEADER:
        marker = ("{" if not pos else ",") + json.dumps(field) + ":"
        require(text.startswith(marker, pos), "noncanonical or unknown account field")
        start = pos + len(marker)
        result[field], pos = decoder.raw_decode(text, start)
        if field in ("study", "packet"):
            block = text[start:pos] + ("\n" if field == "study" else "")
            require(sha(block.encode()) == result[field + "Sha256"], "changed " + field)
    require(text[pos:] == "}\n" and result["schema"] == SCHEMA, "invalid detail account")
    return result


def address(kind, *parts):
    key = "\0".join([kind, *map(str, parts)]).encode()
    return kind + ":" + sha(key)[:12]


def source_table(packet, source):
    """The ordinal positions in one film define the DL2 row numbers, including exclusions."""
    require(packet["schema"] == "annotation-packet/v1"
            and packet["access"] == "local-pinned-annotation-only"
            and packet["actionComparison"] == "trim-ascii-control-and-space/v1"
            and packet["context"] == "NarratedWorld", "unknown packet")
    for key in ("artifact", "representation"):
        require(packet[key] == source[key], "foreign source")
    film = packet["collection"]
    require(film is None or type(film) is int and film > 0, "invalid film")
    scenes = {s["scene"]: s.get("collection") for s in source["scenes"]}
    require(len(scenes) == len(source["scenes"]), "repeated scene")
    selected = [r for r in source["rows"] if scenes.get(r.get("scene")) == film]
    require(selected and len(selected) == len(packet["rows"]), "wrong film universe")
    rec = packet["record"]
    require(rec["schemaVersion"] == "source-cast-record/v1"
            and is_digest(rec["annotationSha256"]) and is_digest(rec["labelsSha256"]),
            "invalid cast record")
    cast = {m["id"] for m in rec["cast"]}
    require(len(cast) == len(rec["cast"]), "duplicate cast member")
    for m in rec["cast"]:
        require(m["kind"] in {"character", "designation"}, "role given an identity")
        folded = " ".join(m["label"].strip().split()).lower()
        require(address("cast", rec["film"], folded) == m["id"], "foreign cast identifier")
    good = {r["row"]: r for r in rec["rows"]}
    bad = {r["row"] for r in rec["refusals"]}
    require(len(good) == len(rec["rows"]) and not bad.intersection(good)
            and bad.union(good) == set(range(1, len(selected) + 1)), "incomplete DL2 rows")
    joined, available = {}, defaultdict(list)
    for n, (row, item) in enumerate(zip(selected, packet["rows"]), 1):
        number = row["row"]
        require(type(number) is int and number > 0 and number not in joined
                and type(item["row"]) is int and number == item["row"], "study row mismatch")
        require(item["id"] == address("source-row", rec["annotationSha256"], n)
                and type(item["eligible"]) is bool and item["eligible"] is row["isTarget"]
                and item["available"] is (n in good), "invalid packet row")
        record = good.get(n)
        joined[number] = record
        if record is None:
            continue
        require(record["id"] == item["id"] and record["action"] == {
            "column": rec["columns"]["action"], "row": n}, "wrong row evidence")
        for role in ROLES.values():
            for tag in record[role]:
                require((set(tag) == {"role"} and bool(tag["role"])) or
                        (set(tag) in ({"cast"}, {"cast", "alias"}) and tag["cast"] in cast),
                        "invalid cast role")
        if item["eligible"]:
            available[row.get("scene")].append(number)
    return joined, available


def check_member(m, allowed, joined, atom, competing, reference):
    require(set(m) == {"kind", "rows", "context", "actor", "status", "grade", "severity",
                       "reason"}, "unrecognized member field")
    kind, rows = m["kind"], m["rows"]
    require(isinstance(m["reason"], str) and m["reason"].strip(), "missing decision reason")
    require(kind in LOCATED | EXTERNAL | {"unresolved", "no-outcome"}
            and (not competing or kind in LOCATED | EXTERNAL), "invalid meaning")
    require((kind == "no-outcome") == (reference != "attempted"), "status and outcome disagree")
    require(isinstance(rows, list) and all(type(n) is int and n in allowed for n in rows)
            and rows == sorted(set(rows)), "invalid row citation")
    require(bool(rows) == (kind in LOCATED) and (kind != "single" or len(rows) == 1)
            and (kind != "joint" or len(rows) >= 2)
            and (kind != "broad" or rows[-1] - rows[0] == len(rows) - 1), "invalid composition")
    require(m["context"] in CONTEXTS and (not rows or m["context"] == "NarratedWorld"),
            "cross-context citation")
    actor = m["actor"]
    if isinstance(actor, dict):
        require(set(actor) == {"role", "row", "id"} and actor["role"] in ROLES
                and type(actor["row"]) is int and actor["row"] in rows, "invalid actor")
        tags = joined[actor["row"]][ROLES[actor["role"]]]
        require(isinstance(actor["id"], str) and any(t.get("cast") == actor["id"] for t in tags),
                "uncited actor")
    else:
        require(actor == "unresolved" or (actor == "none" and atom["kind"] != "participant"),
                "missing participant decision")
    status, grade, severity = m["status"], m["grade"], m["severity"]
    if status == "completed":
        require(reference == "attempted" and grade in COMPLETED, "unlicensed grade")
        if grade == "external":
            require(kind in EXTERNAL, "missing external destination")
        elif grade not in ("misread", "unverifiable"):
            require(bool(rows), "source assessment has no rows")
    else:
        require(status in {"pending", "unavailable", "refused"} and grade is None
                and (reference != "failed" or status == "refused")
                and (reference != "not-attempted" or status == "unavailable"),
                "invalid unassessed state")
    if grade == "gist-detail-error":
        require(severity in {"minor", "major"}, "grade needs severity")
    else:
        require(severity is None, "stray severity")


def check(doc):
    study = study_bundle.check(doc["study"])
    packet = doc["packet"]
    joined, scenes = source_table(packet, study["source"])
    known = sorted(n for ns in scenes.values() for n in ns)
    prov = doc["provenance"]
    # Earlier accounts have no promptRecipe. The named recipe and its actual system
    # instructions must travel together, even when a reader sees only the saved account.
    if "promptRecipe" in prov or prov.get("systemSha256") == CLOSED_SYSTEM:
        require(prov.get("promptRecipe") == CLOSED_RECIPE and prov.get("systemSha256") == CLOSED_SYSTEM,
                "binding prompt recipe and system differ")
    require(prov["protocol"] == "detail-binding/v1" and prov["interpretation"] == "referent"
            and prov["grain"] == "annotation-row" and prov["search"] == SEARCH
            and is_digest(prov["systemSha256"]) and is_digest(prov["indexSha256"])
            and prov["provider"] == study["provenance"]["provider"] and bool(prov["model"])
            and type(prov["modelCalls"]) is int and prov["modelCalls"] == 0, "unknown protocol")
    ordered = []
    asked = 0
    for unit, base in zip(study["detail"]["units"], study["units"]):
        judgement = base["referent"]["judgement"]
        inside = judgement.get("collection") == packet["collection"]
        if not inside:
            allowed = []
        elif "scene" in judgement:
            allowed = scenes.get(judgement["scene"], [])
        else:
            allowed = known if len(known) <= 120 else []
        for atom in unit.get("atoms", []):
            asked += int(inside)
            ordered.append((atom, asked if inside else None, allowed))
    require(len(ordered) == len(doc["bindings"])
            and len({a["id"] for a, _, _ in ordered}) == len(ordered), "atom inventory mismatch")
    end = 0
    for c in prov["chunks"]:
        require(type(c["lo"]) is int and type(c["hi"]) is int and c["lo"] == end + 1
                and c["hi"] == min(asked, end + 12) and c["hi"] >= c["lo"]
                and all(is_digest(c[k]) for k in ("key", "promptSha256", "replySha256")),
                "invalid question receipt")
        end = c["hi"]
    require(asked == end, "missing recording receipt")
    for (atom, i, allowed), binding in zip(ordered, doc["bindings"]):
        require(set(binding) == {"atom", "i", "allowed", "referenceStatus", "members"}
                and binding["atom"] == atom["id"] and type(binding["i"]) is type(i)
                and binding["i"] == i, "foreign binding")
        require(binding["allowed"] == allowed and all(type(n) is int for n in binding["allowed"]),
                "wrong search scope")
        reference, ms = binding["referenceStatus"], binding["members"]
        require(reference in {"attempted", "not-attempted", "failed", "search-limited"}
                and (i is None) == (reference == "not-attempted"), "incorrect reference status")
        require(isinstance(ms, list) and ms, "no assessment state")
        for m in ms:
            check_member(m, set(allowed), joined, atom, len(ms) > 1, reference)
        require(len({(m["kind"], tuple(m["rows"])) for m in ms}) == len(ms),
                "repeated alternative")
    return doc


def load(path):
    """Read an account from disk. Error messages contain neither text nor participant names."""
    try:
        return check(unpack(Path(path).read_bytes()))
    except (ValueError, TypeError, IndexError, AttributeError, KeyError, OSError,
            RecursionError, OverflowError) as error:
        raise ValueError("unreadable or inconsistent detail account") from error


def summary(doc):
    bindings = doc["bindings"]
    members = [m for b in bindings for m in b["members"]]
    return {
        "units": len(doc["study"]["units"]),
        "atoms": len(bindings),
        "references": dict(Counter(b["referenceStatus"] for b in bindings)),
        "alternatives": sum(len(b["members"]) > 1 for b in bindings),
        "members": len(members),
        "meanings": dict(Counter(m["kind"] for m in members)),
        "statuses": dict(Counter(m["status"] for m in members)),
        "grades": dict(Counter(m["grade"] for m in members if m["grade"] is not None)),
        "casts": sum(isinstance(m["actor"], dict) for m in members),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    paths = sorted(args.directory.glob("*.account.json"))
    if not paths:
        parser.error("no accounts found")
    try:
        for path in paths:
            print(json.dumps(summary(load(path)), sort_keys=True))
    except ValueError as exc:
        parser.error(str(exc))
