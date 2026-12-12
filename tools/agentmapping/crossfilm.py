"""Reconcile and score a matched development trial. No model calls or checking mode.

The only selector is crossfilm_score.transfer. Its input contains exactly one
paired observation per eligible primary row. Follow-up sessions, controls and
ablations have separate reports and are never candidates.
"""
from collections import Counter, defaultdict
from itertools import groupby
import csv
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "filmfestival")]
import accuracy as ac  # noqa: E402
import crossfilm_run as driver  # noqa: E402
import crossfilm_score as score  # noqa: E402
import crossfilm_studies as inputs  # noqa: E402
import ff_gold  # noqa: E402
import ff_map  # noqa: E402
import ff_score as ff  # noqa: E402
import ff_tuning_bounds as bounds  # noqa: E402
import study_bundle  # noqa: E402
import tuning_analysis as sherlock  # noqa: E402

POLICIES = (score.BASE, *score.VARIANTS)
FIELDS = ("narrative", "referent")
RANK = ac.RANKINGS[0]


def require(ok, msg):
    if not ok:
        raise ac.AccuracyError(msg)


def row_key(r):
    return (r["participant"], r["session"], r["position"])


def identity(session):
    return (session["participant"], session["session"])


def checked(keys, observed, what):
    ac.require_complete(ac.reconcile(keys, observed), what)


def live_elapsed(root, stage, replay):
    """Recover wall time only from the matching live driver receipt.

    An interrupted invocation has no terminal receipt. A later resume still
    reports the cost of all recordings, but measures only its own elapsed time.
    """
    completed = []
    for path in sorted(root.glob(f"{stage}*.log")):
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines:
            continue
        try:
            final = driver.parse(lines[-1])
        except ValueError:
            continue  # e.g. the initial interrupted queue
        if not isinstance(final, dict) or final.get("mode") != "live":
            continue
        require(
            all(
                final.get(k) == v
                for k, v in replay.items()
                if k not in ("mode", "elapsed_seconds")
            ),
            "live timing report and replay disagree",
        )
        duration = final.get("elapsed_seconds")
        require(ac.is_number(duration) and duration >= 0, "invalid live elapsed time")
        # Legacy logs do not say whether the invocation resumed. A filename
        # cannot establish that its timer covered the entire run.
        resumed = final.get("resumed")
        require(resumed is None or isinstance(resumed, bool), "invalid resume marker")
        completed.append(dict(invocation_seconds=duration, resumed=resumed))
    require(len(completed) <= 1, "multiple live timing receipts")
    return completed[0] if completed else dict(invocation_seconds=None, resumed=None)


def recorded(root, stage):
    path = root / f"{stage}.json"
    cache = root / "cache" / stage
    # Reuse exactly the live driver's retry, identity and completeness checks.
    summary = driver.run(path, cache)
    doc = driver.read(path)
    require(doc["model"] == inputs.MODEL, "model drift")
    results = {}
    for job in doc["requests"]:
        body, records = driver.request(doc, job, cache)
        results[job["key"]] = (body, records)
    recordings = sorted(
        (key, driver.client.sha(record["result"]))
        for _, rs in results.values()
        for key, record in rs
    )
    receipt = dict(
        request_list=summary["requestsSha256"],
        system=driver.client.sha(doc["system"]),
        results=driver.client.sha(json.dumps(recordings, separators=(",", ":"))),
        **live_elapsed(root, stage, summary),
        **{
            k: v
            for k, v in summary.items()
            if k not in ("requestsSha256", "mode", "elapsed_seconds")
        },
    )
    return doc, results, receipt


def check_receipts(receipts, jobs, responses):
    require(len(receipts) == len(jobs), "different number of replayed requests")
    records = []
    for receipt, job in zip(receipts, jobs):
        _, rs = responses[job["key"]]
        require(
            [(k, driver.client.sha(r["result"])) for k, r in rs]
            == [(entry["key"], entry["resultSha256"]) for entry in receipt["keys"]],
            "Scala replay did not use these recordings",
        )
        records.extend(r for _, r in rs)
    return records


def baseline(study, session, jobs, answers):
    """Read each old-system response once. Fail wrong keys and duplicates as in the other arm."""
    by_unit = {}
    records = []
    issues = Counter()
    for job in jobs:
        items, rs = answers[job["key"]]
        records.extend(r for _, r in rs)
        issues["unparsable_requests"] += int(items is None)
        group = defaultdict(list)
        for item in items or []:
            if (
                isinstance(item, dict)
                and ac.is_int(item.get("u"))
                and item["u"] in job["units"]
            ):
                group[item["u"]].append(item)
            else:
                issues["outside"] += 1
        for u in job["units"]:
            if len(group[u]) == 1:
                by_unit[u] = group[u][0]
            else:
                issues["repeated"] += max(0, len(group[u]) - 1)
                issues["missing"] += 1
    rows = []
    for row in session["units"]:
        u = row["u"]
        item = by_unit.get(u, {})
        if study == "sherlock":
            item = dict(item, narrative_film=None, referent_film=None)
        rows.append(
            {
                "u": u,
                "row": row["row"],
                "alts": item.get("alts"),
                "conf": item.get("conf"),
                **{f: ff_map.to_prediction(item, f) for f in FIELDS},
            }
        )
    return rows, records, dict(issues)


def verified_bundles(root, policy, manifest):
    folder = root / policy
    names = {
        f'{s["participant"]}_{s["session"]}.bundle.json' for s in manifest["sessions"]
    }
    require(
        {p.name for p in (folder / "bundles").glob("*.json")} == names,
        "unexpected or missing bundles",
    )
    docs = study_bundle.load_directory(folder / "bundles", allowed_names=names)
    receipt = driver.read(folder / "receipt.json")
    expected_hash = inputs.sha(root / "input/manifest.json")
    require(
        receipt["model"] == inputs.MODEL
        and receipt["recipe"] == driver.RECIPE
        and receipt["policy"] == policy
        and receipt["manifestSha256"] == expected_hash
        and receipt["modelCalls"] == 0,
        "wrong replay recipe or input",
    )
    require(
        list(map(identity, manifest["sessions"]))
        == list(map(identity, receipt["sessions"])),
        "different session inventory",
    )
    results = {}
    for session, entry in zip(manifest["sessions"], receipt["sessions"]):
        name = "{}_{}.bundle.json".format(*identity(session))
        require(
            inputs.sha(folder / "bundles" / name) == entry["bundleSha256"],
            "bundle checksum mismatch",
        )
        bundle = docs[name]
        meta = bundle["provenance"]
        require(
            identity(meta) == identity(session)
            and meta["protocol"] == driver.RECIPE
            and meta["model"] == inputs.MODEL
            and meta["manifestSha256"] == expected_hash
            and meta["condition"] == "cross-film-" + policy,
            "unexpected bundle condition",
        )
        units = study_bundle.reply_document(bundle)["units"]
        keys = [(x["u"], x["row"]) for x in session["units"]]
        for group in (units, entry["units"]):
            require(
                [(x["u"], x["row"]) for x in group] == keys,
                "reordered or missing study rows",
            )
        for u, a in zip(units, entry["units"]):
            if "crossFilm" in u:
                require(u["crossFilm"] == a, "bundle and replay audit disagree")
            else:
                require(
                    all(u[f]["status"] == "failed" for f in FIELDS),
                    "decision without review audit",
                )
        results[identity(session)] = (units, entry)
    return results


def validate_decisions(arms):
    """One first response and one comparison per unit across all three policies."""
    first = arms["first"]["review"]
    full = arms["full"]["review"]
    for policy in score.VARIANTS:
        audit = arms[policy]["review"]
        require(len(audit) == len(first), "different decision inventory")
        for original, item, union in zip(first, audit, full, strict=True):
            # Neither a scoring field nor a policy can alter the initial reading.
            shared = (
                "u",
                "row",
                "opening",
                "initialFilmNumbers",
                "mentions",
                "initialEvidenceIncomplete",
                "uncertain",
                "shift",
                "different",
                "candidates",
            )
            require(
                all(item[k] == original[k] for k in shared)
                and all(
                    item["fields"][f]["initial"] == original["fields"][f]["initial"]
                    for f in FIELDS
                ),
                "different first reading",
            )
            eligible = policy != "first" and (
                item["uncertain"]
                or (policy == "full" and (item["different"] or item["shift"]))
            )
            second = eligible and len(item["candidates"]) >= 2
            require(item["second"] is second, "inconsistent second-pass trigger")
            if second:
                require(
                    item["fields"] == union["fields"], "different shared comparison"
                )
            for f in FIELDS:
                result = item["fields"][f]
                if result["initial"] is None:
                    require(
                        result["reason"] == "invalid-first", "unsupported first choice"
                    )
                elif not second:
                    require(
                        result["reason"]
                        == ("no-rival" if eligible else "not-requested"),
                        "unrequested second decision",
                    )


def groups(doc):
    return [
        (b, list(g)) for b, g in groupby(doc["requests"], key=lambda r: r["binding"])
    ]


def unpack(study, root):
    """Bind private recordings to exact input sessions and original row identities."""
    manifest = inputs.manifest(study)
    require(
        driver.read(root / "input/manifest.json") == manifest
        and all(
            inputs.sha(root / "input" / p.name) == inputs.sha(p)
            for p in inputs.source(study)
        ),
        "inputs changed",
    )
    first, first_answers, fh = recorded(root, "first")
    old, old_answers, oh = recorded(root, score.BASE)
    second, second_answers, sh = recorded(root, "second")
    require(
        inputs.incumbent(study, first) == old and second["recipe"] == driver.RECIPE,
        "unmatched first passes",
    )
    batches = groups(first)
    old_batches = groups(old)
    require(len(batches) == len(manifest["sessions"]), "wrong number of sessions")
    union = {
        (job["binding"], job["units"][0]): job
        for job in second["requests"]
        if len(job["units"]) == 1
    }
    require(len(union) == len(second["requests"]), "second readings must be isolated")
    bundles = {
        policy: verified_bundles(root, policy, manifest) for policy in score.VARIANTS
    }
    used = set()
    sessions = {}
    for session, (binding, jobs), (old_binding, old_jobs) in zip(
        manifest["sessions"], batches, old_batches
    ):
        ids = [u["u"] for u in session["units"]]
        require(
            binding == old_binding and [u for j in jobs for u in j["units"]] == ids,
            "first pass changed unit inventory",
        )
        rows, records, issues = baseline(study, session, old_jobs, old_answers)
        arms = {score.BASE: dict(rows=rows, records=records, issues=issues, review=[])}
        for policy in score.VARIANTS:
            units, entry = bundles[policy][identity(session)]
            require(
                entry["binding"] == binding,
                "study session differs from the one replayed",
            )
            first_records = check_receipts(entry["first"], jobs, first_answers)
            targets = [(binding, u["u"]) for u in entry["units"] if u["second"]]
            require(not (set(targets) - union.keys()), "missing isolated comparison")
            if policy == "full":
                used.update(targets)
            second_records = check_receipts(
                entry["second"], [union[k] for k in targets], second_answers
            )
            combined = entry["first"] + entry["second"]
            issues = {
                k: sum(int(r[k]) for r in combined)
                for k in ("missing", "outside", "repeated", "failed")
            }
            arms[policy] = dict(
                rows=units,
                review=entry["units"],
                records=first_records + second_records,
                issues=issues,
            )
        validate_decisions(arms)
        sessions[identity(session)] = arms
    require(used == union.keys(), "second pass differs from the trigger union")
    return sessions, dict(first=fh, incumbent=oh, second=sh)


def legacy_sherlock(sessions, directory):
    """The old scorer additionally checks the original support IDs on the raw format."""
    for name, us in inputs.sherlock.sessions().items():
        answers = sessions[name[:4], "recall"][score.BASE]["rows"]
        require(
            [(u["u"], u["row"]) for u in answers] == [(u.index, u.index) for u in us],
            "baseline ordering",
        )
        units = []
        missing = []
        for original, row in zip(us, answers):
            stated = row["narrative"]
            if stated["status"] == "failed":
                missing.append(original.index)
            units.append(
                dict(
                    index=original.index,
                    id=original.id,
                    narrative=stated.get("scene"),
                    alts=row["alts"],
                    conf=row["conf"],
                )
            )
        driver.write(
            directory / f"{name}.json",
            dict(participant=name, units=units, missing=missing),
        )


def sherlock_records(sessions, root):
    inputs.pinned(
        inputs.sherlock.c.DATA / "sherlock/Sherlock_Recall_Scene_n50_Onsets.csv",
        "68cc307c19cfd429a3bd0eda84ee18d0152c87444d33a79246a7cd64d3763753",
    )
    records = {}
    with tempfile.TemporaryDirectory(dir=root) as temp:
        legacy_sherlock(sessions, Path(temp))
        for policy in POLICIES:
            path = Path(temp) if policy == score.BASE else root / policy / "bundles"
            found, report = sherlock.score(path)
            records[policy] = list(found.values())
    return records, report["exclusions"]


def festival_records(sessions, root):
    path, codes, anno = inputs.festival_files()
    films, valid = ff_gold.load_dictionary(anno)
    gold = ff_gold.load_gold(path, codes, sessions=set(sessions))
    ff_gold.check_join(gold, films)
    expected = defaultdict(list)
    for p, s in sessions:
        expected[p].append(s)
    records = {}
    for policy in POLICIES:
        if policy != score.BASE:
            ff.check_bundle_judgements(
                root / policy / "bundles",
                films,
                valid,
                allowed_names={f"{p}_{s}.bundle.json" for p, s in sessions},
            )
        docs = {
            f"{p}_{s}": dict(participant=p, session=s, units=arms[policy]["rows"])
            for (p, s), arms in sessions.items()
        }
        records[policy], report = ff.accuracy_records(
            gold, films, valid, docs, "referent", expected, RANK
        )
        for r in records[policy]:
            if r["kind"] == "film":
                p, s, i = row_key(r)
                r["film_only"] = next(
                    x["referent"]["film"]
                    for x in docs[f"{p}_{s}"]["units"]
                    if x["row"] == i
                )
    return records, report["exclusions"], gold, films, valid


def index_rows(sessions, policy, field):
    return {
        (p, s, r["row"]): r
        for (p, s), arms in sessions.items()
        for r in arms[policy][field]
    }


def selection_rows(study, records, audits, target_films):
    """The explicit reference inventory guards against a dropped regression in all arms."""
    for policy in POLICIES:
        checked(
            target_films,
            [row_key(r) for r in records[policy]],
            f"{policy} eligible rows",
        )
    indexed = {p: {row_key(r): r for r in rows} for p, rows in records.items()}
    result = []
    for k, film in target_films.items():
        require(
            all(
                indexed[p][k]["exact_targets"]
                == indexed[score.BASE][k]["exact_targets"]
                and indexed[p][k]["span_targets"]
                == indexed[score.BASE][k]["span_targets"]
                for p in score.VARIANTS
            ),
            "different endpoints",
        )
        hits = {p: indexed[p][k]["flags"]["exact"] for p in POLICIES}
        reads = frozenset(p for p in score.VARIANTS if audits[p][k]["second"])
        result.append(score.Paired(study, *k, film, hits, reads))
    return result


def cost(sessions, policy):
    arms = [x[policy] for x in sessions.values()]
    rows = [u for d in arms for u in d["review"]]
    usage = driver.accounting([r for d in arms for r in d["records"]])
    issues = sum((Counter(x["issues"]) for x in arms), Counter())
    n = sum(len(x["rows"]) for x in arms)
    first = sum((len(x["rows"]) + inputs.CHUNK - 1) // inputs.CHUNK for x in arms)
    sent = sum(r["second"] for r in rows)
    details = {}
    if rows:
        details = dict(
            incomplete_first_evidence=sum(r["initialEvidenceIncomplete"] for r in rows),
            inspection=ac.rate(r["review"] for r in rows),
            no_distinct_rival=sum(
                policy != "first"
                and len(r["candidates"]) < 2
                and (
                    r["uncertain"]
                    or (policy == "full" and (r["different"] or r["shift"]))
                )
                for r in rows
            ),
            extra_over_uncertain=sum(r["second"] and not r["uncertain"] for r in rows),
            uncertain=sum(r["uncertain"] for r in rows),
            moves=sum(r["shift"] for r in rows),
            different=sum(r["different"] for r in rows),
            field_decisions={
                f: dict(Counter(r["fields"][f]["reason"] for r in rows)) for f in FIELDS
            },
        )
    return dict(
        units=n,
        first_requests=first,
        second_requests=sent,
        second_share=sent / n,
        json_retries=usage["recorded"] - first - sent,
        issues=dict(issues),
        **usage,
        **details,
    )


def groups_by_target(study, base, rows, reading):
    """Descriptive only. Group every policy by the same first-pass move reports."""
    a, b = ({row_key(r): r for r in seq} for seq in (base, rows))
    sets = {
        k: []
        for k in (
            "single",
            "multi",
            "single_move",
            "multi_move",
            "single_no_move",
            "multi_no_move",
            "different",
            "same_or_unknown",
        )
    }
    if study == "sherlock":
        sets.update(cluster=[], outside=[])
    for k, r in a.items():
        pair = (r, b[k])
        size = "multi" if r["span_scenes"] > 1 else "single"
        sets[size].append(pair)
        sets[size + ("_move" if reading[k]["shift"] else "_no_move")].append(pair)
        sets["different" if reading[k]["different"] else "same_or_unknown"].append(pair)
        if study == "sherlock":
            cluster = {30, 31, 33}.intersection(r["predicted"][:1] + r["exact_targets"])
            sets["cluster" if cluster else "outside"].append(pair)
    return {key: ac.paired_changes(pairs) for key, pairs in sets.items()}


def controls(gold, films, valid, docs):
    """Only true film-only and nonfilm labels adjudicate exact control corrections."""
    output = {}
    for kind in ("film_only", "nonfilm", "film_search", "cartoon"):
        subset = [u for u in gold if u["cls"] == kind]
        group = {}
        for policy in POLICIES:
            values = []
            for u in subset:
                key = (*identity(u), u["row"])
                preds = [
                    ff.normalise(docs[arm][key]["referent"], films, valid)
                    for arm in (score.BASE, policy)
                ]

                def good(x):
                    if kind == "film_only":
                        return x["kind"] == "film" and x["film"] == u["film"]
                    return x["kind"] == "none"

                values.append((preds[1]["kind"], good(preds[0]), good(preds[1])))
            results = dict(n=len(values), kinds=dict(Counter(x[0] for x in values)))
            if kind in ("film_only", "nonfilm"):
                results.update(
                    correct=sum(c for _, _, c in values),
                    corrections=sum(not b and c for _, b, c in values),
                    regressions=sum(b and not c for _, b, c in values),
                    false_scenes=sum(k == "scene" for k, _, _ in values),
                )
            group[policy] = results
        output[kind] = group
    return output


def coverage(rows):
    return {
        "coverage": ac.coverage(rows),
        "missing": sum(r["score"] is None for r in rows),
    }


def ablate(arm, first, docs, policy, disabled, endpoint):
    """Recombine the same two passes. Standard coverage always uses narrative weights."""
    raw = {row_key(x): x for x in first}
    values = []
    for r in arm:
        k = row_key(r)
        keep = raw[k] if disabled == endpoint else r
        weights = docs["first" if disabled == "narrative" else policy][k].get("alts")
        scene = next(iter(keep["predicted"]), None)
        values.append(dict(keep, score=ac.chosen_probability(scene, weights)))
    exact = ac.measure(values, "exact")
    avg = exact["participant_average"]
    return dict(
        exact=exact["pooled"],
        participant_average=avg,
        change_from_first=avg - ac.measure(first, "exact")["participant_average"],
        **coverage(values),
    )


def measure(study, sessions, root):
    filmfestival = study == "filmfestival"
    endpoint = "referent" if filmfestival else "narrative"
    docs = {p: index_rows(sessions, p, "rows") for p in POLICIES}
    audits = {p: index_rows(sessions, p, "review") for p in score.VARIANTS}
    if filmfestival:
        records, excluded, gold, films, valid = festival_records(sessions, root)
        targets = {
            (*identity(r), r["row"]): r["film"]
            for r in gold
            if r["cls"] in ff_gold.SCENE_CLASSES
        }
        control = controls(gold, films, valid, docs)
    else:
        records, excluded = sherlock_records(sessions, root)
        support = inputs.sherlock.cs.load_support(
            inputs.sherlock.c.RUN / "support.json", inputs.tuning(study)
        )
        targets = {
            (p, "recall", i): 1
            for p, x in support.items()
            for i, (_, ex) in x["rows"].items()
            if ex is None
        }
        control = None
        films = {n: 1 for n in inputs.sherlock.cs.SCENES}
    paired = selection_rows(study, records, audits, targets)
    base = records[score.BASE]
    first = records["first"]
    results = {}
    for policy in score.VARIANTS:
        rows = records[policy]
        affected = {
            k: r for k, r in audits[policy].items() if k in targets and r["second"]
        }
        assessment = ac.compare(base, rows, RANK)
        alternate = "referent_alts" if filmfestival else "alts"
        specific = [
            dict(
                r,
                score=ac.chosen_probability(
                    next(iter(r["predicted"]), None),
                    docs[policy][row_key(r)].get(alternate),
                ),
            )
            for r in rows
        ]
        # Explicitly mentioned scenes are a set diagnostic only. No alternative gets credit.
        mentions = [
            set(m["scene"] for m in audits[policy][row_key(r)]["mentions"])
            | set(r["predicted"])
            for r in rows
        ]
        results[policy] = dict(
            comparison=assessment,
            slices=groups_by_target(study, base, rows, audits["first"]),
            stages=score.stages(
                first,
                rows,
                {k: x["candidates"] for k, x in affected.items()},
                {k: x["fields"][endpoint]["reason"] for k, x in affected.items()},
            ),
            ablations={
                f: ablate(rows, first, docs, policy, f, endpoint) for f in FIELDS
            },
            field_specific=coverage(specific),
            mention_set=dict(
                mean_size=ac.mean(len(m) for m in mentions),
                excess=sum(
                    len(m - set(r["span_targets"])) for m, r in zip(mentions, rows)
                ),
                overlap=ac.rate(
                    bool(m.intersection(r["span_targets"]))
                    for m, r in zip(mentions, rows)
                ),
            ),
        )
    return dict(
        endpoint=endpoint,
        eligible=len(targets),
        exclusions=excluded,
        controls=control,
        labels_for_other_field=False,
        # As in the historical profile, below_08 uses the reported narrative
        # confidence. This is not the two-field trigger.
        error_profile={
            p: bounds.error_profile(
                records[p],
                films,
                {
                    k
                    for k, v in docs[p].items()
                    if ac.is_number(v.get("conf")) and 0 <= v["conf"] < 0.8
                },
            )
            for p in POLICIES
        },
        usage={p: cost(sessions, p) for p in POLICIES},
        policies=results,
    ), paired


def formatting_retries(root):
    """Historical formatting retries remain chargeable, never selectable."""
    prior = root / "cache/formatting-retries"
    if not prior.exists():
        return driver.accounting([])
    doc = driver.read(root / "first.json")
    possible = {}
    for job in doc["requests"]:
        for i in range(1, driver.client.ATTEMPTS):
            prompt = job["prompt"] + driver.client.suffix(i)
            possible[
                driver.key(doc["model"], doc["system"], prompt, job["binding"])
            ] = (job, prompt)
    records = []
    for path in sorted(prior.glob("*.json")):
        job, prompt = possible[path.stem]
        first = driver.read(root / "cache/first" / (job["key"] + ".json"))
        require(
            first["result"].strip().startswith(chr(96) * 3)
            and driver.items(first["result"]) is not None,
            "not a valid first fenced reply",
        )
        record = driver.read(path)
        driver.check_record(record, doc["model"], doc["system"], prompt, job["binding"])
        records.append(record)
    return driver.accounting(records)


def evaluate(root):
    rows = []
    report = {
        "schema": "storymodel4s.cross-film.tuning/v1",
        "side": "tuning",
        "model": inputs.MODEL,
        "standard_ranking": "chosen scene weight in narrative alternatives in both studies",
        "historical_sherlock_20s": {"exact": 621, "n": 728, "selectable": False},
        "cohorts": inputs.COHORT_SHAS,
        "studies": {},
    }
    for study in score.STUDIES:
        path = root / study
        sessions, passes = unpack(study, path)
        primary = {k: x for k, x in sessions.items() if k[1] != "run-02"}
        repeat = {k: x for k, x in sessions.items() if k[1] == "run-02"}
        result, observations = measure(study, primary, path)
        rows.extend(observations)
        report["studies"][study] = dict(
            result,
            passes=passes,
            manifest=inputs.sha(path / "input/manifest.json"),
            unused_formatting_retries=formatting_retries(path),
        )
        if repeat:
            report["repeat_filmfestival"], _ = measure(study, repeat, path)
    people = {s: sorted(inputs.tuning(s)) for s in score.STUDIES}
    report["transfer"] = score.transfer(rows, people, list(ff_gold.FILMS))
    report["counts"] = score.count_rows(rows)
    return report


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: crossfilm.py NEW_REPORT.json [NEW_COUNTS.csv]")
    os.umask(0o077)
    result = evaluate(inputs.ROOT)
    ac.write_new(Path(sys.argv[1]), result)
    if len(sys.argv) == 3:
        with Path(sys.argv[2]).open("x", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(
                out, fieldnames=list(result["counts"][0]), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(result["counts"])
    print(
        json.dumps(
            dict(
                side="tuning",
                screen=result["transfer"]["screen_passed"],
                for_review=result["transfer"]["candidate_for_review"],
            )
        )
    )
