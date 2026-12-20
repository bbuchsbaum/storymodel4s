"""Offline DL1-DL3 replies for the admitted examples/agent-study fixture.

Run in three phases against a fresh directory as described in the detail guide.
No client is opened. Never use these synthetic, deliberately mixed decisions as gold.
"""
import argparse
import csv
import hashlib
import importlib.util
import shutil
import json
from pathlib import Path

import subscription_cli as client

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "agent-study"
MODEL = "stub-model-no-calls"


def write(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")


def prepare(out):
    """A new v1 pre-segmented synthetic study from the admitted unit strings and source.

    v2 transcript segmentation has different coordinates. Never reinterpret a v2 recording as v1.
    Render new prompts, then replay the fixture's hand-stated scene decisions against their keys.
    """
    export = out / "scene"
    export.mkdir()
    base = EXAMPLE / "export"
    for file in ("source.csv", "parts.json"):
        shutil.copyfile(base / file, export / file)
    original = json.loads((base / "index.json").read_bytes())
    index = {k: original[k] for k in ("model", "system", "systemSha256", "replyProtocol",
                                      "attempts", "retrySuffix", "extras", "unitLine", "chunkLine")}
    index.update(schema="storymodel4s.agentmapping.study-export/v1", condition="ferry-detail",
                 manifestSha256=hashlib.sha256((base / "index.json").read_bytes()).hexdigest(),
                 sessions=[])
    for entry in original["sessions"]:
        doc = json.loads((base / entry["file"]).read_bytes())
        units = doc["units"]
        lo, hi = units[0]["u"], units[-1]["u"]
        shown = [index["unitLine"].format(**u) for u in units]
        asks = index["chunkLine"].format(lo=lo, hi=hi)
        prompt = "\n".join([(base / "source.csv").read_text(), *shown, asks])
        write(export / entry["file"], dict(
            participant=entry["participant"], session=entry["session"], units=units,
            chunks=[dict(lo=lo, hi=hi, prompt=prompt)],
        ))
        index["sessions"].append({**entry, "promptSha256": [client.sha(prompt)]})
    write(export / "index.json", index)
    spec = importlib.util.spec_from_file_location("scene_stub", EXAMPLE / "write_stub_replies.py")
    scene_stub = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scene_stub)
    cache = out / "scene-cache"
    cache.mkdir()
    for name, record in scene_stub.records(str(export)).items():
        write(cache / name, record)


def source(out):
    with (EXAMPLE / "export/source.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    names = [rows[0]["text"].split()[4], rows[3]["text"].split()[3]]
    with (out / "annotation.tsv").open("x", encoding="utf-8") as f:
        f.write("Segment Number\tStart Time (s)\tEnd Time (s)\tScene Details - A Level"
                "\tName - All\tName - Speaking\n")
        for n, r in enumerate(rows, 1):
            who = {1: names[0], 4: names[1], 6: names[0]}.get(n, "")
            f.write("\t".join([r["ordinal"], r["onset"], r["end"], r["text"], who, ""]) + "\n")
    write(out / "labels.json", dict(
        schemaVersion="source-cast-labels/v1", film="demo-ferry",
        characters=names, designations={}, aliases={}, emptyMarkers=[], roleLabels=[],
    ))
    inputs = [
        dict(role=role, path=name, sha256=hashlib.sha256((out / name).read_bytes()).hexdigest())
        for role, name in (("annotation", "annotation.tsv"), ("labels", "labels.json"))
    ]
    write(out / "inputs.json", dict(schemaVersion="source-cast-inputs/v1", inputs=inputs,
                                    parts=[{"part": 1, "firstRow": 1}]))


def extraction(who, unit):
    n, text = unit["u"], unit["text"]
    kind, address, discourse = "event", "target", "content"
    if (who, n) == ("demo02", 4):
        kind, address, discourse = "discourse", "telling", "metacognitive"
    if (who, n) == ("demo03", 5):
        kind, address = "knowledge", "autobiographical-fact"
    atoms = [dict(q=text, kind=kind, address=address, discourse=discourse)]
    if who == "demo01" and n in (1, 4):
        atoms.append(dict(q=text.split()[int(n == 1)], kind="participant",
                          address="target", discourse="content"))
    if who == "demo03" and n == 2:
        atoms.append(dict(q=" ".join(text.split()[6:8]), kind="attribute",
                          address="target", discourse="content"))
    return dict(u=n, atoms=atoms)


def member(kind, *rows, grade="supported", severity=None, status="completed", actor="none"):
    return dict(kind=kind, rows=list(rows), context="NarratedWorld", actor=actor,
                status=status, grade=grade, severity=severity, reason="synthetic control")


def decisions(who, evidence):
    """Assertions by question index. The expected readout is specified separately."""
    def person(row):
        chosen = next(r for r in evidence["rows"] if r["row"] == row)
        return dict(role="participant", row=row, id=chosen["participants"][0])

    if who == "demo01":
        return [
            [member("single", 1)],
            [member("single", 1, actor=person(1))],
            [member("single", 2)],
            [member("broad", 3, 4)],
            [member("single", 4)],
            [member("single", 4, actor=person(4))],
            [member("single", 5), member("single", 6, grade="gist-detail-error", severity="minor")],
        ]
    if who == "demo02":
        return [
            [member("broad", 1, 2)],
            [member("single", 4, grade="contradicted")],
            [member("joint", 5, 6)],
            [member("unresolved", grade=None, status="pending")],
        ]
    if who == "demo03":
        return [
            [member("single", 1, grade="unverifiable")],
            [member("single", 2, grade="gist-detail-error", severity="major")],
            [member("single", 2, grade="recaller-inference")],
            [member("single", 6, grade=None, status="unavailable")],
            [member("single", 6, grade="misread")],
            [member("external-association", grade="external")],
        ]
    raise ValueError("only the admitted example sessions are supported")


def record(out, phase):
    export = out / (phase + "-export")
    index = json.loads((export / "index.json").read_bytes())
    if index["model"] != MODEL or len(index["sessions"]) != 3:
        raise ValueError("not the synthetic export")
    cache = out / (phase + "-cache")
    cache.mkdir()
    for entry in index["sessions"]:
        doc = json.loads((export / entry["file"]).read_bytes())
        who = doc["participant"]
        chunk, = doc["chunks"]
        prompt = chunk["prompt"]
        if phase == "detail":
            reply = dict(units=[extraction(who, u) for u in doc["units"]])
        else:
            payload = json.loads(prompt)
            proposals = decisions(who, payload["evidence"])
            if len(proposals) != len(payload["details"]):
                raise ValueError("synthetic inventory changed")
            reply = dict(bindings=[dict(i=i, members=ms) for i, ms in enumerate(proposals, 1)])
        system = index["system"]
        name = client.cache_key(MODEL, system, prompt) + ".json"
        write(cache / name, dict(
            model=MODEL, cliVersion="hand-written stub", systemSha=client.sha(system),
            promptSha=client.sha(prompt), seconds=0.0, usage=dict(input_tokens=0, output_tokens=0),
            modelUsage=[MODEL], note="Synthetic control. No provider invoked.",
            result=json.dumps(reply, ensure_ascii=False, separators=(",", ":")),
        ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "detail", "binding"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.phase == "prepare":
        args.directory.mkdir(exist_ok=True)
        prepare(args.directory)
        return
    if args.phase == "detail":
        source(args.directory)
    record(args.directory, args.phase)


if __name__ == "__main__":
    main()
