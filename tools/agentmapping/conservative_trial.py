"""Run and replay one conservative comparison against the pinned PR 40 tuning recordings.

No cohort or request-list argument. Create a fresh list with --prepare and verify it
against the study before every live invocation. All outputs belong in private storage.
"""
import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conservative as rule  # noqa: E402
import crossfilm as prior  # noqa: E402
import crossfilm_run as driver  # noqa: E402
from crossfilm import inputs, require  # noqa: E402


ROOT = inputs.ROOT.parent / "conservative-20261212"
# Full replay receipts bind each source session, the two common-reader passes,
# both fields' decisions and the complete bundles. Incumbent uses raw answers.
PINS = {
    "sherlock": {
        "input/manifest.json": "53d8c37830f2354a373b6dfec8920d5018f1631492476cf7d36abd18cb2d93f8",
        "full/receipt.json": "0661bab8b22330b7b784bcbf28480779f62e62cb49d8fc01e3ab4849311f5f2c",
        "incumbent.json": "cf22ea238011ed9e45d505f27ccf44d66c0d08531d9c92ea101dba2fb02e1716",
        "first.json": "126fa9d6b548bbd844e6bf53ffb3f182bbb144e1b26b6e7adc7c3cf507695dbe",
        "second.json": "aebbd49eb99d27c34a6927776186d255779343cddd8f4cc3e27aa478a1d0e75a",
    },
    "filmfestival": {
        "input/manifest.json": "c83ad631718fb0165554a77b19fac02f40621c6b829eb204d687490abc9d2a62",
        "full/receipt.json": "485c221770251ebf09bd83af34aa6633f696b8907498c4d558ecca93b17df5b3",
        "incumbent.json": "c7bafb6b7770b4f609d5d8712aec16a025849b763ce9f64fbe75da159df5a8e1",
        "first.json": "5cf11d51987b426cd1d0e876beab29b8db539a6eb5d20472716f72f35f302cc3",
        "second.json": "063278ebfb970a52dd6db4c6a67a712db12a6b90e4dea1d2ac2d5db18dd39f46",
    },
}
INCUMBENT = {
    "sherlock": "f322547797e8df11c3e98a46ded8a2c8b1725828335045bde5b814535fbae34a",
    "filmfestival": "657118e2b9d16bdd3b5becdd5177ba1caa7540ca31ca693688444009f0c5ef74",
}


def inventory(rows, supplement):
    """Project only eligible source rows. A scene summary cannot be a citation."""
    scenes = {}
    seen = set()
    for r in rows:
        if r.get("target") == "no":
            continue
        n, rid = int(r["group"]), int(r["ordinal"])
        film = r.get("collection_label")
        require(rid not in seen, "repeated source row")
        seen.add(rid)
        block = scenes.setdefault(
            n, dict(scene=n, title=r["group_label"], film=film, rows=[])
        )
        require(
            (block["title"], block["film"]) == (r["group_label"], film),
            "inconsistent scene",
        )
        entry = dict(row=rid, text=r["text"])
        # The pinned supplement stores location, people and then any aligned dialogue.
        aligned = supplement.get("rows", {}).get(str(rid), "").partition("dialogue ")[2]
        if aligned:
            entry["dialogue"] = aligned
        block["rows"].append(entry)
    require(scenes, "empty eligible scene inventory")
    return scenes


@dataclass
class Trial:
    sessions: dict
    cases: dict
    passes: dict


def load():
    sessions, cases, passes = {}, {}, {}
    for study in prior.score.STUDIES:
        root = inputs.ROOT / study
        for name, digest in PINS[study].items():
            inputs.pinned(root / name, digest)
        # Rebuild the fixed tuning manifest and check the Scala receipts and recording
        # keys before decoding any possible new request. No scoring in this step.
        sessions[study], passes[study] = prior.unpack(study, root)
        require(
            passes[study]["incumbent"]["results"] == INCUMBENT[study],
            "different incumbent",
        )
        manifest = driver.read(root / "input/manifest.json")
        with (root / "input/source.csv").open(encoding="utf-8", newline="") as src:
            scenes = inventory(csv.DictReader(src), manifest["supplement"])
        bindings = prior.groups(driver.read(root / "first.json"))
        for session, (binding, _) in zip(manifest["sessions"], bindings, strict=True):
            ident = prior.identity(session)
            arms = sessions[study][ident]
            stream = rule.cases(
                session["units"],
                binding,
                arms["incumbent"]["rows"],
                arms["full"]["rows"],
                scenes,
            )
            for unit, case in zip(session["units"], stream, strict=True):
                key = (study, *ident, unit["row"])
                require(key not in cases, "duplicate trial unit")
                cases[key] = case
    require(
        len({c.binding for c in cases.values()}) == len(cases),
        "ambiguous recording binding",
    )
    return Trial(sessions, cases, passes)


def requests(cases, stage, previous=None):
    require((stage == "propose") == (previous is None), "incorrect pass dependency")
    selected = {}
    jobs = []
    for k, c in cases.items():
        fields = tuple(c.pairs) if previous is None else rule.supported(previous[k])
        if fields:
            selected[k] = fields
            jobs.append(c.job(stage, fields, inputs.MODEL))
    doc = dict(
        schema=driver.SCHEMA,
        recipe=driver.CONSERVATIVE,
        attempts=driver.client.ATTEMPTS,
        model=inputs.MODEL,
        system=rule.SYSTEM[stage],
        requests=jobs,
    )
    return selected, driver.check_requests(doc)


def match(path, obj):
    """Refuse even semantically similar JSON that changes a type or request binding."""
    require(
        not path.is_symlink()
        and path.read_bytes() == (rule.compact(obj) + "\n").encode("utf-8"),
        f"{path.name} differs from reconstruction",
    )


def prepare(root, stage, selected, doc):
    if stage == "propose":
        root.mkdir(mode=0o700, exist_ok=False)
    path = root / (stage + ".json")
    driver.write(path, doc)
    return dict(
        side="tuning",
        stage=stage,
        requests=len(selected),
        fields=dict(Counter(f for fs in selected.values() for f in fs)),
        requests_sha256=inputs.sha(path),
        system_sha256=driver.client.sha(doc["system"]),
    )


def run(root, stage, doc, *, live=False, jobs=1, resume=False):
    path = root / (stage + ".json")
    cache = root / "cache" / stage
    match(path, doc)
    if live:
        receipt = root / (stage + "-live.json")
        require(not receipt.exists(), "already completed live pass")
        summary = driver.run(path, cache, live=True, jobs=jobs, resume=resume)
        driver.write(receipt, summary)
        return summary
    return driver.run(path, cache)


def replay_pass(root, cases, stage, previous=None):
    selected, doc = requests(cases, stage, previous)
    summary = run(root, stage, doc)
    summary.pop("elapsed_seconds")
    summary.pop("mode")
    receipt = driver.read(root / (stage + "-live.json"))
    require(
        receipt["mode"] == "live"
        and all(receipt[k] == v for k, v in summary.items())
        and isinstance(receipt["resumed"], bool)
        and prior.ac.is_number(receipt["elapsed_seconds"])
        and receipt["elapsed_seconds"] >= 0,
        "different live and replay receipts",
    )
    answers = {k: {} for k in cases}
    hashes = []
    for (k, fields), job in zip(selected.items(), doc["requests"], strict=True):
        items, records = driver.request(doc, job, root / "cache" / stage)
        hashes.extend(
            (key, driver.client.sha(record["result"])) for key, record in records
        )
        answers[k] = rule.judge(cases[k], fields, items)
    summary.update(
        responses_sha256=driver.client.sha(rule.compact(hashes)),
        system_sha256=driver.client.sha(doc["system"]),
        invocation_seconds=receipt["elapsed_seconds"],
        resumed=receipt["resumed"],
        fields=dict(Counter(f for fs in selected.values() for f in fs)),
    )
    return answers, summary


def replay(root, trial):
    proposal, first = replay_pass(root, trial.cases, "propose")
    challenge, second = replay_pass(root, trial.cases, "challenge", proposal)
    decisions = {
        k: rule.resolve(c, proposal[k], challenge[k]) for k, c in trial.cases.items()
    }
    audit = []
    for study, sessions in trial.sessions.items():
        for (p, s), arms in sessions.items():
            for old, full in zip(
                arms["incumbent"]["rows"], arms["full"]["rows"], strict=True
            ):
                k = (study, p, s, old["row"])
                audit.append(
                    dict(
                        binding=trial.cases[k].binding,
                        u=old["u"],
                        row=old["row"],
                        fields=decisions[k],
                        result=rule.apply(old, full, decisions[k]),
                    )
                )
    require(len(audit) == len(decisions), "missing conservative unit")
    return decisions, dict(
        recipe=driver.CONSERVATIVE,
        model=inputs.MODEL,
        side="tuning",
        cohorts=inputs.COHORT_SHAS,
        matched=PINS,
        incumbent=INCUMBENT,
        passes=dict(propose=first, challenge=second),
        units=audit,
    )


def verified(root, trial):
    decisions, doc = replay(root, trial)
    match(root / "decisions.json", doc)
    return decisions, doc["passes"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("propose", "challenge", "replay", "verify"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--live", action="store_true")
    group.add_argument("--prepare", action="store_true")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    stage = args.action
    if args.resume and not args.live:
        parser.error("--resume requires --live")
    if stage not in rule.SYSTEM and (args.live or args.prepare):
        parser.error("replay and verification are offline only")
    trial = load()
    if stage in rule.SYSTEM:
        previous = None
        if stage == "challenge":
            previous, _ = replay_pass(ROOT, trial.cases, "propose")
        selected, doc = requests(trial.cases, stage, previous)
        if args.prepare:
            return prepare(ROOT, stage, selected, doc)
        return run(ROOT, stage, doc, live=args.live, jobs=args.jobs, resume=args.resume)
    if stage == "replay":
        _, doc = replay(ROOT, trial)
        driver.write(ROOT / "decisions.json", doc)
    else:
        verified(ROOT, trial)
    return dict(
        side="tuning",
        action=stage,
        units=len(trial.cases),
        sha256=inputs.sha(ROOT / "decisions.json"),
    )


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(json.dumps(main(), sort_keys=True))
    except Exception as exc:
        # A process error can contain raw inputs. Print only known safe diagnostics.
        print(
            "refused:",
            str(exc)
            if isinstance(exc, (driver.ERROR, prior.ac.AccuracyError))
            else type(exc).__name__,
            file=sys.stderr,
        )
        sys.exit(2)
