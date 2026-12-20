"""Replay the source-only DL2 pilot for FilmFestival film 3 (JL segments 117–220).

The frozen Codex proposals contain only positions in the published annotation. No text,
cast IDs, confidence or authority can be supplied by a proposal. The resolver below checks
the referring forms and speech cues and records its refusals. The derived table is input
to the existing Scala sourceCast build. The report verifies that output against the source
again, then measures word overlap on the project's established clip clock.
"""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from fractions import Fraction

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "filmfestival"))
import ff_time  # noqa: E402

FILM = "the_boyfriend"
SEGMENTS = range(117, 221)
ANNOTATION = "filmfestival/derived/annotation-JL.tsv"
TRANSCRIPT = "transcription/unified-v1/full/whisper_mlx/filmfestival/the_boyfriend/transcript.json"
JL_SHA = "f8b164c1cc81fa4627fb1237f37a4fe85ee9183752bcfc527349b8f9bc7485bc"
ASR_SHA = "e4cb16ebe983e7cf5041bab3c1fd87bea2c5926551e74593007eeef404dc7299"
CLIP_SHA = "fa6b21a5f8dac72908cecfe6badc913964637eed7dcc1fc5c91c24db4313d0cc"
PROPOSALS = Path(__file__).with_name("the_boyfriend.proposals.tsv")
PROPOSALS_SHA = "6a1e1e19449702514a371c1d8165f923882be607ca3bc1ce29e2025978cb7ca3"

# These are within-annotation designations, never proper names or cross-modal links.
# Two different men are contrasted in segment 188. An unqualified man stays unnamed.
DESIGNATIONS = ("the woman", "the original man", "the new man")
ROLES = ("man", "delivery girl", "delivery woman", "delivery women", "customer service", "woman")
MENTION = re.compile(
    r"(?<!\w)(the original man|the new man|the woman|the man|a man|delivery (?:girl|woman|women)"
    r"|customer (?:service|support)(?: representative| rep)?|woman(?=:))\b",
    re.I,
)
SPEECH = re.compile(r"(?<!\w)(?:says|asks|replies|saying|continues|talking)\b|:", re.I)
TIMING_GAPS = {219: "missing-end", 220: "start-regresses"}
HEADER = (
    "Segment Number",
    "Start Time (s)",
    "End Time (s)",
    "Scene Details - A Level",
    "Name - All",
    "Name - Speaking",
    "JL segment",
    "JL sha256",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(path, expected):
    raw = path.read_bytes()
    require(digest(raw) == expected, f"input hash mismatch: {path.name}")
    return raw


def encoded(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def tsv(raw):
    return list(
        csv.DictReader(io.StringIO(raw.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE)
    )


def proposals(raw):
    result = {}
    for row in tsv(raw):
        require(set(row) == {"segment", "participants", "speakers"}, "bad proposal columns")
        n = int(row["segment"])
        require(n not in result, "repeated proposal row")
        result[n] = []
        for role in ("participants", "speakers"):
            value = row[role]
            if value == "-":
                continue
            for item in value.split(" "):
                pattern = r"[0-9]+" if role == "participants" else r"[0-9]+:[0-9]+"
                require(re.fullmatch(pattern, item), f"bad {role} citation at {n}")
                parts = list(map(int, item.split(":")))
                result[n].append((role, parts[0], parts[1] if len(parts) == 2 else None))
    require(list(result) == list(SEGMENTS), "one proposal row per segment in order required")
    return result


def speech_support(text, mention, cue):
    """Check a proposed local attribution, without treating arbitrary quoted text as speech."""
    if cue < mention.end() or cue >= len(text) or text[:cue].count('"') % 2:
        return None
    verb = SPEECH.match(text, cue)
    if not verb:
        return None
    between = text[mention.end() : cue].lower()
    # A colon must follow the actual dialogue heading. Screen text, a speaking box
    # and a different grammatical subject cannot license a nearby person's speech.
    if verb[0] == ":":
        return verb if not between and text[verb.end() :].lstrip().startswith('"') else None
    if re.search(r'\b(screen|box|sound|voice|says|asks|replies|saying)\b|"', between):
        return None
    # Only accept a clause subject or a camera introduction. In particular, the object
    # of "looks at" is not the subject of a following speech verb. Cross a sentence
    # boundary only for the corresponding explicit subject pronoun in these annotations.
    lead = text[: mention.start()].lower().rstrip()
    if mention[0].lower().startswith("customer ") and lead.endswith("the"):
        lead = lead[:-3].rstrip()
    if lead and not lead.endswith((".", '"', ",", "back to", "view of", "close up of")):
        return None
    pronoun = {"the woman": "she", "the man": "he"}.get(mention[0].lower())
    for clause in re.split(r"[.!?]", between)[1:]:
        if not pronoun or not clause.lstrip().startswith(pronoun + " "):
            return None
    if re.search(r"\b(?:and|but|while) (?:the |a )?(?:man|woman|he|she)\b", between):
        return None
    if verb[0].lower() == "talking":
        return verb if between.endswith("stops ") else None
    if verb[0].lower() == "continues" and not re.match(r'\s*,?\s*"', text[verb.end() :]):
        return None
    if '"' not in text[verb.end() : verb.end() + 25]:
        return None
    return verb


def resolve(text, candidates):
    """Retain every decision. Positions are half-open offsets in the JL description cell."""
    accepted = {"participants": [], "speakers": []}
    decisions = []
    for role, start, cue in candidates:
        decision = {"role": role, "start": start, "cue": cue}
        decisions.append(decision)
        m = MENTION.match(text, start) if 0 <= start < len(text) else None
        if not m or text[:start].count('"') % 2:
            decision["refused"] = "unsupported-mention"
            continue
        decision["end"] = m.end()
        name = m[0].lower()
        if name in ("the man", "a man"):
            name = "man"
        if name.startswith("customer "):
            name = "customer service"
        if role == "speakers":
            verb = speech_support(text, m, cue)
            if not verb:
                decision["refused"] = "unsupported-speaker"
                continue
            decision["cueEnd"] = verb.end()
        elif name in ("customer service", "woman"):
            decision["refused"] = "speech-only"
            continue
        if name in accepted[role]:
            decision["refused"] = "repeated-label"
            continue
        accepted[role].append(name)
        decision["label"] = name
    return accepted, decisions


def source_rows(raw):
    rows = [r for r in tsv(raw) if r["film"] == "4. The Boyfriend"]
    require([int(r["segment"]) for r in rows] == list(SEGMENTS), "wrong film segment inventory")
    prior = None
    for r in rows:
        n = int(r["segment"])
        require(r["part_id"] == "run-01" and r["description"].strip(), f"invalid source row {n}")
        start = int(r["start_s"])
        end = int(r["end_s"]) if r["end_s"] else None
        require(end is None or end > start, f"invalid interval at {n}")
        gap = None
        if prior is not None and start < prior:
            gap = "start-regresses"
        elif end is None:
            gap = "missing-end"
        require(TIMING_GAPS.get(n) == gap, f"unexpected clock at {n}")
        prior = start
    return rows


def projection(root):
    rows = source_rows(checked(root / ANNOTATION, JL_SHA))
    proposed = proposals(checked(PROPOSALS, PROPOSALS_SHA))
    table = ["\t".join(HEADER)]
    ledger = []
    for local, row in enumerate(rows, 1):
        n = int(row["segment"])
        text = row["description"]
        tags, decisions = resolve(text, proposed[n])
        gap = TIMING_GAPS.get(n)
        # Preserve both original cells in the ledger. Do not invent an interval,
        # start a spurious part or pass a false clock to the timed Scala reader.
        times = ("", "") if gap else (row["start_s"], row["end_s"])
        table.append(
            "\t".join(
                (
                    str(local),
                    *times,
                    text,
                    ", ".join(tags["participants"]),
                    ", ".join(tags["speakers"]),
                    str(n),
                    JL_SHA,
                )
            )
        )
        ledger.append(
            {
                "row": local,
                "segment": n,
                "scene": int(row["scene_number"]),
                "start_s": row["start_s"],
                "end_s": row["end_s"],
                "timingGap": gap,
                "proposals": decisions,
                **tags,
            }
        )
    labels = {
        "schemaVersion": "source-cast-labels/v1",
        "film": FILM,
        "characters": [],
        "designations": dict.fromkeys(DESIGNATIONS, "JL nominal"),
        "roleLabels": ROLES,
        "emptyMarkers": [],
        "aliases": {},
    }
    files = {"annotation.tsv": ("\n".join(table) + "\n").encode(), "labels.json": encoded(labels)}
    files["inputs.json"] = encoded(
        {
            "schemaVersion": "source-cast-inputs/v1",
            "parts": [{"part": 1, "firstRow": 1}],
            "inputs": [
                {"role": name.split(".")[0], "path": name, "sha256": digest(data)}
                for name, data in files.items()
            ],
        }
    )
    files["evidence.json"] = encoded(
        {
            "film": FILM,
            "annotationSha256": JL_SHA,
            "proposalsSha256": PROPOSALS_SHA,
            "column": "description",
            "offsets": "zero-based Unicode code points, end exclusive",
            "projectedSha256": digest(files["annotation.tsv"]),
            "rows": ledger,
        }
    )
    return files, ledger


def address(kind, *parts):
    """Independent readback of core.ContentAddress for this ASCII-only vocabulary."""
    return kind + ":" + digest("\0".join((kind, *parts)).encode())[:12]


def audit_record(files, ledger, record):
    """Every counted row and citation must survive the Scala build, with no substitutions."""
    annotation = digest(files["annotation.tsv"])
    require(
        record["schemaVersion"] == "source-cast-record/v1"
        and record["film"] == FILM
        and record["annotationSha256"] == annotation
        and record["labelsSha256"] == digest(files["labels.json"]),
        "foreign record",
    )
    require(
        record["columns"] == dict(participants=HEADER[4], speaking=HEADER[5], action=HEADER[3])
        and record["parts"] == [{"part": 1, "firstRow": 1, "lastRow": len(ledger)}],
        "wrong columns or parts",
    )
    ids = {label: address("cast", FILM, label) for label in DESIGNATIONS}

    def tags(labels):
        return [{"cast": ids[k]} if k in ids else {"role": k} for k in labels]

    cited = {label: [] for label in DESIGNATIONS}
    timed, refused = [], []
    for row in ledger:
        n = row["row"]
        if row["timingGap"]:
            refused.append(dict(row=n, reason="invalid-time", column=HEADER[1], entry=""))
            continue
        for k in row["participants"] + row["speakers"]:
            if k in cited:
                cited[k].append(n)
        timed.append(
            dict(
                row=n,
                id=address("source-row", annotation, str(n)),
                part=1,
                startSeconds=int(row["start_s"]),
                endSeconds=int(row["end_s"]),
                participants=tags(row["participants"]),
                speakers=tags(row["speakers"]),
                speakersOutsideParticipants=len(set(row["speakers"]) - set(row["participants"])),
                empty=False,
                action=dict(row=n, column=HEADER[3]),
            )
        )
    require(
        encoded(timed) == encoded(record["rows"])
        and encoded(refused) == encoded(record["refusals"]),
        "row or refusal mismatch",
    )
    cast = [
        dict(
            id=ids[k],
            label=k,
            kind="designation",
            citations=len(ns),
            firstRow=min(ns),
            lastRow=max(ns),
        )
        for k, ns in cited.items()
        if ns
    ]
    require(sorted(cast, key=lambda m: m["id"]) == record["cast"], "cast citation mismatch")
    return timed


def intervals(raw):
    t = json.loads(raw)
    require(
        t["dataset"] == "filmfestival"
        and t["specimen"] == FILM
        and t["source"]["sha256"] == CLIP_SHA
        and t["outcome"] == "complete"
        and t["clock"]["origin"] == "source_media"
        and t["clock"]["unit"] == "seconds"
        and t["clock"]["input_start_seconds"] == 0,
        "wrong transcript or clock",
    )
    result = []
    for w in t["words"]:
        start, end = Fraction(str(w["start_seconds"])), Fraction(str(w["end_seconds"]))
        require(
            0 <= start <= end <= Fraction(str(t["clock"]["input_duration_seconds"])),
            "bad word interval",
        )
        if start < end:
            result.append((start, end))
    return result


def dialogue(timed, words, shift):
    """Use half-open overlap. Do not optimize the offset on the speaker tags."""
    hits = []
    for row in timed:
        start = ff_time.to_clip(3, row["startSeconds"]) + shift
        end = ff_time.to_clip(3, row["endSeconds"]) + shift
        if any(s < end and e > start for s, e in words):
            hits.append(row)
    tagged = sum(bool(r["speakers"]) for r in hits)
    return {
        "shiftSeconds": float(shift),
        "dialogueRows": len(hits),
        "dialogueRowsWithSpeaker": tagged,
        "dialogueRowsWithCastSpeaker": sum(any("cast" in t for t in r["speakers"]) for r in hits),
        "shareOfDialogueRowsWithSpeaker": round(tagged / len(hits), 4) if hits else None,
    }


def report(root, out, files, ledger):
    for name, raw in files.items():
        require((out / name).read_bytes() == raw, f"projection mismatch: {name}")
    raw = (out / "record.json").read_bytes()
    timed = audit_record(files, ledger, json.loads(raw))
    words = intervals(checked(root / TRANSCRIPT, ASR_SHA))
    sensitivity = [dialogue(timed, words, Fraction(i, 2)) for i in range(-3, 4)]
    participants = sum(any("cast" in t for t in r["participants"]) for r in timed)
    decisions = [p for r in ledger for p in r["proposals"]]
    return {
        "film": FILM,
        "sourceRows": len(ledger),
        "recordedRows": len(timed),
        "inputs": {
            "annotationSha256": JL_SHA,
            "proposalsSha256": PROPOSALS_SHA,
            "transcriptSha256": ASR_SHA,
            "clipSha256": CLIP_SHA,
            "recordSha256": digest(raw),
            "evidenceSha256": digest(files["evidence.json"]),
        },
        "refusedSegments": TIMING_GAPS,
        "proposals": len(decisions),
        "refusedProposals": sum("refused" in p for p in decisions),
        "rowsWithCastParticipant": participants,
        "shareOfSourceRowsWithCastParticipant": round(participants / len(ledger), 4),
        "shareOfRecordedRowsWithCastParticipant": round(participants / len(timed), 4),
        "recordedRowsWithAnyParticipant": sum(bool(r["participants"]) for r in timed),
        "recordedRowsWithSpeaker": sum(bool(r["speakers"]) for r in timed),
        "clock": ff_time.CLOCK[3],
        "atEstablishedClock": sensitivity[3],
        "sensitivity": sensitivity,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "report"))
    parser.add_argument("data_root", type=Path)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    files, ledger = projection(args.data_root)
    if args.command == "prepare":
        args.run.mkdir(mode=0o700)
        for name, raw in files.items():
            with (args.run / name).open("xb") as f:
                f.write(raw)
    else:
        body = encoded(report(args.data_root, args.run, files, ledger))
        with (args.run / "coverage.json").open("xb") as f:
            f.write(body)


if __name__ == "__main__":
    main()
