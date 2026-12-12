"""Create the two pinned, tuning-only studies. Reference labels never enter a study.

SM_DATA must name the private data directory. Session selection is fixed before
opening any individual recall or prediction file. All live calls are separate.
"""
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import os
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "filmfestival")]
import crossfilm_run as transport  # noqa: E402
import onset_experiment as sherlock  # noqa: E402
import accuracy as ac  # noqa: E402
import ff_packet  # noqa: E402
import ff_score  # noqa: E402

SCHEMA = "storymodel4s.agentmapping.cross-film-study/v1"
MODEL = "claude-opus-5-5"
CHUNK = 30
ROOT = sherlock.c.DATA / "study/cross-film-20261212"
SOURCES = {
    "sherlock": (
        "sherlock",
        "953f1470c2236fcfa2b7b2de7fff0d5e78ed4e2c65ee29ce69164a030399f317",
        "8e81f7bc6966fdbf5f37ac330ad994becd0267b6b26a426c7ad05b0a8159be42",
    ),
    "filmfestival": (
        "filmfestival-annotation-opus",
        "d49588906274de8c11b963c2de27f8e2f0a0088a156faa8095da4c17a7ff29ab",
        "f1e0a0b9ad598c61c6590a751f4235f821c85a4bf503c27cc590099eeff89789",
    ),
}
COHORT_SHAS = {
    "sherlock": "237a0b607a3ad60f9fbf1d297e38fb2317d434db4e3c5e2c8e97c05ba212bff3",
    "filmfestival": "0803a004042d0f28614158fa8ca06588bd4cfd8dda4e434c15e718eac10169d1",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned(path, expected):
    if sha(path) != expected:
        raise ac.AccuracyError(f"changed benchmark input: {path.name}")
    return path


def tuning(study):
    path = pinned(HERE / f"cohorts/{study}-development.json", COHORT_SHAS[study])
    return ac.expected_sessions(ac.load_cohort(path), "tuning")


def source(study):
    name, csv_sha, parts_sha = SOURCES[study]
    original = sherlock.c.DATA / "preview/20261210/packs" / name / "export"
    return (
        pinned(original / "source.csv", csv_sha),
        pinned(original / "parts.json", parts_sha),
    )


def unit(u, row, text):
    return dict(u=u, row=row, text=text)


def sherlock_inputs():
    c = sherlock.c
    pinned(
        c.RUN / "support.json",
        "f65ac58eb0cf63149536d067970275abab30159caecdf0f164114fe076e331fa",
    )
    pinned(
        c.SEGMENTS, "8c205826dcea8c58db24d7a17c71a3f99a9054e9379435e60b1dd0b987c2b296"
    )
    pinned(
        c.CAPTIONS, "5f9595cdcb6f4fe0fb7d841c6f210673a020661812ec59c072cdaafcd3ee3834"
    )
    sessions = [
        dict(
            participant=name[:4],
            session="recall",
            units=[unit(u.index, u.index, u.text) for u in units],
        )
        for name, units in sherlock.sessions().items()
    ]
    rows = c.film_rows()
    with source("sherlock")[0].open(encoding="utf-8", newline="") as fp:
        checked = list(csv.DictReader(fp))
    if len(rows) != len(checked) or any(
        (int(x["ordinal"]), int(x["group"])) != (r.id, r.scene)
        or r.desc not in x["text"]
        for x, r in zip(checked, rows)
    ):
        raise ac.AccuracyError("different source rows")
    # Speech in a gap is retained at film level, never silently moved to a nearby row.
    unaligned = []
    for part in "ab":
        own = [r for r in rows if r.part == part]
        for start, end, text in c.asr_segments(part):
            match = next(
                (r for r in own if r.start <= (start + end) / 2 <= r.end), None
            )
            if match is None:
                unaligned.append(text)
            else:
                match.speech.append(text)
    context = {
        str(r.id): "; ".join(
            x
            for x in (
                r.location,
                "people " + r.names if r.names else "",
                "dialogue " + " ".join(r.speech) if r.speech else "",
            )
            if x
        )
        for r in rows
    }
    return sessions, dict(
        rows=context,
        scenes={str(k): v for k, v in c.scene_captions().items()},
        unaligned={"0": " ".join(unaligned)} if unaligned else {},
    )


def festival_files():
    base = sherlock.c.DATA
    arm = base / "study/filmfestival/llm-transfer-arms-20261109/opus"
    root = base / "filmfestival/derived"
    path = pinned(
        arm / "manifest.json",
        "2a8d61166a9e414b4d5474f758cc0c4babb2de07544de66a3aa4e6e0df77c047",
    )
    gold, codes, anno = (
        root / "gold-scenematched.tsv",
        arm / "scene-codes.tsv",
        root / "annotation-JL.tsv",
    )
    ff_score.check_inputs(path, gold, codes, anno)
    return gold, codes, anno


def festival_inputs():
    expected = tuning("filmfestival")
    gold, _, annotation = festival_files()
    films, valid = ff_score.ff_gold.load_dictionary(annotation)
    with source("filmfestival")[0].open(newline="", encoding="utf-8") as fp:
        eligible = {
            int(x["group"]): int(x["collection"])
            for x in csv.DictReader(fp)
            if x["target"] != "no"
        }
    if eligible != {x: films[x] for x in valid}:
        raise ac.AccuracyError(
            "scene and film eligibility differ from scoring dictionary"
        )
    sessions = []
    for p, runs in expected.items():
        for run in runs:
            # The existing adapter projects exactly (unit number, source row key, text).
            rows = ff_packet.units(gold, p, run)
            sessions.append(
                dict(participant=p, session=run, units=[unit(*r) for r in rows])
            )
    speech = sherlock.c.DATA / "transcription/unified-v1/full/whisper_mlx/filmfestival"
    unaligned = {}
    for n, clip in ff_packet.CLIPS.items():
        segments = ff_packet.speech(speech / clip / "transcript.json")
        unaligned[str(n)] = (
            " ".join(f"{ff_packet.clock(t)} {s}" for t, s in segments)
            if segments
            else "[no speech]"
        )
    return sessions, dict(unaligned=unaligned)


def manifest(study):
    sessions, supplement = {
        "sherlock": sherlock_inputs,
        "filmfestival": festival_inputs,
    }[study]()
    expected = {(p, s) for p, group in tuning(study).items() for s in group}
    observed = [(s["participant"], s["session"]) for s in sessions]
    ac.require_complete(ac.reconcile(expected, observed), "tuning sessions")
    return dict(
        schema=SCHEMA,
        model=MODEL,
        chunkSize=CHUNK,
        sessions=sessions,
        supplement=supplement,
    )


def prepare(study, dest):
    doc = manifest(study)
    src, parts = source(study)
    dest.mkdir(parents=True, exist_ok=False, mode=0o700)
    shutil.copyfile(src, dest / "source.csv")
    shutil.copyfile(parts, dest / "parts.json")
    transport.write(dest / "manifest.json", doc)
    return {
        "study": study,
        "side": "tuning",
        "sessions": len(doc["sessions"]),
        "units": sum(len(s["units"]) for s in doc["sessions"]),
        "manifest": sha(dest / "manifest.json"),
    }


def incumbent(study, requests):
    """Use the identical packet, context, units and batches with the old instructions."""
    system = {"sherlock": sherlock.map_llm.SYSTEM_V2, "filmfestival": ff_packet.SYSTEM}[
        study
    ]
    doc = transport.check_requests(requests)
    if doc["recipe"] != transport.RECIPE or doc["model"] != MODEL:
        raise ac.AccuracyError("not a pinned common pass")
    jobs = [
        dict(r, key=transport.key(MODEL, system, r["prompt"], r["binding"]))
        for r in doc["requests"]
    ]
    return transport.check_requests(
        dict(doc, recipe=transport.BASE, system=system, requests=jobs)
    )


def paired_requests(study, root):
    path = root / "input"
    if transport.read(path / "manifest.json") != manifest(study) or any(
        sha(path / p.name) != sha(p) for p in source(study)
    ):
        raise ac.AccuracyError("study differs from tuning inventory")
    jobs = transport.read(root / "first.json")
    assigned = defaultdict(list)
    for job in jobs["requests"]:
        assigned[job["binding"]].extend(job["units"])
    actual = list(assigned.values())
    desired = [
        [x["u"] for x in s["units"]]
        for s in transport.read(path / "manifest.json")["sessions"]
    ]
    if actual != desired:
        raise ac.AccuracyError("requests do not cover selected sessions in order")
    transport.write(root / "incumbent.json", incumbent(study, jobs))
    return {
        "side": "tuning",
        "study": study,
        "requests_per_arm": len(jobs["requests"]),
        "max_prompt_chars": max(len(job["prompt"]) for job in jobs["requests"]),
    }


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) != 2 or sys.argv[1] not in ("prepare", "pair"):
        sys.exit("usage: crossfilm_studies.py prepare|pair")
    for name in SOURCES:
        root = ROOT / name
        summary = (
            prepare(name, root / "input")
            if sys.argv[1] == "prepare"
            else paired_requests(name, root)
        )
        print(json.dumps(summary))
