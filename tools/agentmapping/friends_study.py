#!/usr/bin/env python3
"""Adapt one guarded Friends development sheet to agentStudyPrepare and DL2 inputs.

Workbooks live under data/friends in ignored storage. Only the transcript and clock columns participate in the recall projection. The event
crosswalk is a check on the storyboard, never a source of participant answers.
"""
import argparse
import csv
import io
import json
import math
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

from detail_account import require, sha
from detail_views import ERRORS, encoded, publish

TOOLS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOLS / "recall-study"), str(TOOLS / "corpus")]
import friends_guard  # noqa: E402
from xlsx_rows import sheet_rows  # noqa: E402


BOARD = "friendsStoryBoard.xlsx"
COARSE, FINE = "FriendsNarrComb", "FriendsMoreEMs"
REMOVED = {19: 722, 37: 1571, 39: 1639, 48: 2149}
SHIFTED = {4: (146, 147), 21: (763, 766), 44: (2005, 2007)}
# One attestation per personal name, by (EventModelNum, Character slot) on the pinned
# coarse sheet. Other labels do not establish an identity across events.
NAMES = ((1, 1), (1, 2), (1, 3), (2, 1), (2, 2), (2, 3), (2, 4),
         (5, 2), (5, 3), (6, 2), (8, 6), (19, 6))
CSV_HEADER = "ordinal,text,part,onset,end,group,group_label,locations,characters"
CAST_HEADER = ("Segment Number", "Start Time (s)", "End Time (s)", "Scene Details - A Level",
               "Name - All", "Name - Speaking")
MODEL = "claude-opus-5-5"


def document(value):
    return encoded(value) + b"\n"


def rows_of(table, columns):
    require(table and table[0][0] == 1, "missing worksheet header")
    header = table[0][1]
    require(all(header.count(k) == 1 for k in columns), "missing or repeated column")
    indices = [header.index(k) for k in columns]
    return [(n, {k: cells[i] for k, i in zip(columns, indices)}) for n, cells in table[1:]]


def integral(value):
    return (type(value) in (int, float) and math.isfinite(value)
            and value >= 0 and value == int(value))


def second(serial):
    require(type(serial) in (int, float) and 1 <= serial < 2, "bad storyboard clock")
    value = (serial - 1) * 86400
    require(abs(value - round(value)) < 1e-6, "fractional storyboard second")
    return round(value)


def axis(table, count):
    rows = rows_of(table, ("Episode", "EventModelNum", "Time", "TimeOrig", "SceneNum"))
    require(len(rows) == count + 1 and rows[-1][1]["EventModelNum"] is None,
            "expected events and a terminal sentinel")
    times = [second(row["Time"]) for _, row in rows]
    require(times[0] == 0 and all(a < b for a, b in zip(times, times[1:])),
            "presentation clock must start at zero and increase")
    events = []
    for i, (row, item) in enumerate(rows[:-1], 1):
        episode, number, scene = (item[k] for k in ("Episode", "EventModelNum", "SceneNum"))
        require(all(integral(x) for x in (episode, number, scene)) and number == i
                and episode in (1, 2) and 1 <= scene <= 30, "bad storyboard key")
        events.append(dict(event=i, excelRow=row, episode=int(episode), scene=int(scene),
                           broadcast=second(item["TimeOrig"]), onset=times[i - 1], end=times[i]))
    return events


def crosswalk(fine, coarse):
    """Find a unique nearest onset, then check it against the independent edit list."""
    require(len(fine) == 56 and len(coarse) == 52, "wrong event scales")
    require([e["event"] for e in coarse] == list(range(1, 53)), "wrong canonical order")
    links, shifted, survivors = [], {}, []
    for i, src in enumerate(fine, 1):
        require(i == src["event"], "wrong raw order")
        onset = src["onset"]
        nearest = sorted((abs(e["onset"] - onset), e["event"]) for e in coarse)
        gap, target = nearest[0]
        require(gap > 5 or gap < nearest[1][0], "ambiguous nearest event")
        if i in REMOVED:
            require(gap > 5 and onset == REMOVED[i], "unexpected removed event")
            target = None
        else:
            require(gap <= 5 and target == i - sum(n < i for n in REMOVED),
                    "unexpected event correspondence")
            dst = coarse[target - 1]
            require(src["episode"] == dst["episode"] and src["scene"] == dst["scene"]
                    and src["broadcast"] - dst["broadcast"] == onset - dst["onset"],
                    "inconsistent episode, scene or broadcast clock")
            if gap:
                shifted[i] = (onset, dst["onset"])
            survivors.append(target)
        links.append(dict(rawEvent=i, canonicalEvent=target))
    require(survivors == list(range(1, 53)) and shifted == SHIFTED,
            "unexpected survivors or shifted onsets")
    return links


def utf16(text):
    return len(text.encode("utf-16-le")) // 2


def transcript(table):
    """Collapse only identical, contiguous seconds. Preserve physical row runs in raw offsets."""
    runs, pieces, cursor = [], [], 0
    previous = None
    for number, item in rows_of(table, ("SecondsOfRecall", "Transcript")):
        tick, text = item["SecondsOfRecall"], item["Transcript"]
        if tick is None and text is None:
            continue
        require(integral(tick) and (previous is None or tick > previous), "invalid recall clock")
        previous = tick = int(tick)
        if text is None:
            continue
        require(isinstance(text, str) and "\0" not in text, "invalid transcript cell")
        if not text.strip():
            continue
        if (runs and number == runs[-1]["lastRow"] + 1
                and tick == runs[-1]["lastSecond"] + 1 and text == pieces[-1]):
            runs[-1].update(lastRow=number, lastSecond=tick)
        else:
            if pieces:
                cursor += 1
            end = cursor + utf16(text)
            runs.append(dict(firstRow=number, lastRow=number, firstSecond=tick, lastSecond=tick,
                             start=cursor, endExclusive=end))
            pieces.append(text)
            cursor = end
    require(runs, "empty development transcript")
    return " ".join(pieces).encode("utf-8"), runs


def source(table, events):
    slots = [f"Character{i}" for i in range(1, 8)]
    rows = rows_of(table, ["Explanation", "Place", *slots])[:-1]
    require(len(events) == len(rows) and sorted(set(e["scene"] for e in events)) == list(range(1, 31))
            and all(a["scene"] <= b["scene"] for a, b in zip(events, events[1:])),
            "expected 30 ordered scenes")
    names = [rows[i - 1][1][slots[j - 1]] for i, j in NAMES]
    require(all(names) and len(set(names)) == len(names), "ambiguous cast attestation")
    labels = set()
    csv_text = io.StringIO(newline="")
    writer = csv.writer(csv_text, lineterminator="\n")
    writer.writerow(CSV_HEADER.split(","))
    tsv = ["\t".join(CAST_HEADER)]
    for event, (n, cells) in zip(events, rows):
        require(n == event["excelRow"], "wrong source row")
        desc, place = cells["Explanation"], cells["Place"]
        require(isinstance(desc, str) and desc.strip() and not any(c in desc for c in "\t\r\n")
                and isinstance(place, str) and "|" not in place, "invalid description or location")
        people = [cells[k] for k in slots if cells[k] is not None]
        require(all(isinstance(v, str) and v.strip() == v and v
                    and not any(c in v for c in ",|\t\r\n") for v in people)
                and len(set(people)) == len(people), "invalid character slots")
        labels.update(people)
        i, start, end, scene = (event[k] for k in ("event", "onset", "end", "scene"))
        writer.writerow((i, desc.strip(), "clip", start, end, scene, f"Scene {scene}",
                         place, "|".join(people)))
        tsv.append("\t".join((str(i), str(start), str(end), desc.strip(), ", ".join(people), "")))
    files = {
        "annotation.tsv": ("\n".join(tsv) + "\n").encode(),
        "labels.json": document(dict(schemaVersion="source-cast-labels/v1", film="friends",
                                     characters=sorted(names), roleLabels=sorted(labels - set(names)),
                                     designations={}, aliases={}, emptyMarkers=[])),
    }
    inputs = [dict(role=Path(name).stem, path=name, sha256=sha(raw)) for name, raw in files.items()]
    files["inputs.json"] = document(dict(schemaVersion="source-cast-inputs/v1", inputs=inputs,
                                         parts=[dict(part=1, firstRow=1)]))
    files["source.csv"] = csv_text.getvalue().encode()
    files["parts.json"] = document([dict(part="clip", start="0", end=str(events[-1]["end"]),
                                         numerator="1", denominator="1")])
    return files


def selected(participant=None):
    split = friends_guard.load_split()
    dev = split["development"]["participants"]
    who = min(dev) if participant is None else participant
    friends_guard.require_readable([who])
    require(who in dev, "development only")
    return who


def admitted(data, filename, manifest):
    """Parse exactly the bytes verified against the committed local-only inventory."""
    path = data / "friends" / filename
    require(path.resolve() == data.resolve() / "friends" / filename, "redirected workbook")
    raw = path.read_bytes()
    expected = [a["sha256"] for a in manifest["artifacts"] if a["path"] == filename]
    require(expected == [sha(raw)], "workbook digest mismatch")
    return raw


def adapt(data, participant=None):
    who = selected(participant)
    manifest = json.loads(friends_guard.ss._committed(friends_guard.SOURCE_MANIFEST).read_bytes())
    story = admitted(data, BOARD, manifest)
    coarse_table = sheet_rows(io.BytesIO(story), COARSE, indexed=True)
    fine_table = sheet_rows(io.BytesIO(story), FINE, indexed=True)
    coarse, fine = axis(coarse_table, 52), axis(fine_table, 56)
    links = crosswalk(fine, coarse)
    files = source(coarse_table, coarse)
    recall = admitted(data, friends_guard.WORKBOOK, manifest)
    text, runs = transcript(sheet_rows(io.BytesIO(recall), who, indexed=True))
    files["recall.txt"] = text
    files["manifest.json"] = document(dict(
        schema="storymodel4s.agentmapping.transcript-study/v1",
        model=MODEL, condition="transcript-baseline", chunkSize=50,
        sessions=[dict(participant=who, session="recall", transcript="recall.txt")]))
    files["evidence.json"] = document(dict(
        storyboardSha256=sha(story), recallWorkbookSha256=sha(recall), sheet=who,
        seconds="SecondsOfRecall", column="Transcript", offsets="raw-utf16-half-open",
        runs=runs, events={COARSE: coarse, FINE: fine}, links=links,
        nameCells=NAMES, files={name: sha(raw) for name, raw in files.items()}))
    return files


def prepare(data, out, participant=None):
    require(not out.exists() and not out.is_symlink(), "output exists")
    data, out = data.resolve(), out.resolve()
    require(data.name == "data" and data in out.parents, "output must stay under private data")
    files = adapt(data, participant)
    publish(out, files)
    return len(json.loads(files["evidence.json"])["runs"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--data", type=Path, default=TOOLS.parent / "data")
    parser.add_argument("--participant", help="development sheet, default first in lexical order")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        count = prepare(args.data, args.out, args.participant)
    except ERRORS + (friends_guard.GuardRefusal, BadZipFile):
        parser.error("refused split, workbook, worksheet or private destination")
    print(f"events=52 removed=4 sessions=1 transcriptRuns={count} modelCalls=0")


if __name__ == "__main__":
    main()
