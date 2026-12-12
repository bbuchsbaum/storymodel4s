"""Local, exploratory English evidence tests on pinned PR 40 recordings.

No downloads or model calls. Run with an unused private output directory.
Optional NLTK assets belong only to this analysis. See README.md.
"""
from functools import lru_cache
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "tools/agentmapping"))
import conservative as rule  # noqa: E402
import conservative_score as score  # noqa: E402
import conservative_trial as trial_io  # noqa: E402
from crossfilm import inputs, require  # noqa: E402

PROTOCOL = "storymodel4s.agentmapping.conservative-recorded/v1"
MODEL = "averaged_perceptron_tagger_eng"
PINS = {
    "classes": "d152ffa69d45b8357276341a3d592c6c025911d52ec0d9068d4f382560dd48b6",
    "tagdict": "4c713731cb06727736962bc8cd94ad919217a040e76691059af99bc0c2c9c246",
    "weights": "789e8e35f6fac656d9b7eccea29ba4e8a137cbb5b525dd31f39e4291a9e80832",
}
# Common English auxiliaries, hesitation, recall management and generic labels.
IGNORE = frozenset(
    """am is are was were be being been have has had having do does did
doing done can cannot could would should may might must shall will just then so well
now oh yeah okay ok ah er uh um like remember recall forget think know guess mean
suppose believe seem imagine probably maybe sure thing something anything one two
scene film movie video unit row detail event person people man woman someone somebody
first second other same different part point bit stuff""".split()
)
CONTRAST = re.compile(
    r"\b(not|no|never|cannot|unlike|whereas|but|instead|rather than|"
    r"as opposed to|in contrast|versus|vs|incompatible|contradicts|"
    r"excludes|rules out|[a-z]+n['’]t)\b",
    re.I,
)
TOKEN = re.compile(r"\w+(?:['’]\w+)?|[^\w\s]")


def utf16(text):
    return len(text.encode("utf-16-le")) // 2


class English:
    """Tag the complete string once, retaining offsets in Scala's UTF-16 units."""

    def __init__(self, tag, stem):
        self.tag, self.stem = tag, stem
        self.stop = {stem(w) for w in IGNORE}

    @lru_cache(maxsize=2048)
    def tokens(self, text):
        offsets = [0]
        for c in text:
            offsets.append(offsets[-1] + utf16(c))
        matches = list(TOKEN.finditer(text))
        tagged = self.tag([m.group() for m in matches])
        result = []
        for m, (word, pos) in zip(matches, tagged, strict=True):
            require(word == m.group(), "token mismatch")
            word = word.casefold().replace("’", "'")
            if not word.isalpha() or len(word) < 2:
                continue
            stem = self.stem(word)
            if stem not in self.stop:
                result.append((offsets[m.start()], offsets[m.end()], stem, pos))
        return result

    def terms(self, text, span=None, tags=("NN", "JJ", "VB")):
        start, end = (
            (0, utf16(text)) if span is None else (span["start"], span["endExclusive"])
        )
        require(0 <= start < end <= utf16(text), "invalid evidence span")
        return {
            stem
            for a, b, stem, pos in self.tokens(text)
            if start <= a and b <= end and pos.startswith(tags)
        }

    def source(self, scene, row=None, tags=("",)):
        # With no row specified even a different POS counts against uniqueness.
        return {
            term
            for r in scene["rows"]
            if row is None or r["row"] == row
            for k in ("text", "dialogue")
            if r.get(k)
            for term in self.terms(r[k], tags=tags)
        }


def english():
    import nltk
    from nltk.stem import SnowballStemmer
    from nltk.tag import PerceptronTagger

    require(nltk.__version__ == "3.9.2", "different tagger version")
    root = Path.home() / "nltk_data"
    for name, digest in PINS.items():
        inputs.pinned(root / "taggers" / MODEL / f"{MODEL}.{name}.json", digest)
    nltk.data.path = [str(root)]
    return English(PerceptronTagger().tag, SnowballStemmer("english").stem)


def structural(case, audit, field):
    old, new = case.pairs[field]
    record = audit["fields"][field]
    ev = record["evidence"] or {}
    if ev.get("scene") != new or ev.get("rival") != old:
        return dict(reason="no-current-contrast")
    first = record["initial"] or {}
    if (
        first.get("scene") != new
        or first.get("row") is None
        or record["reason"] != "confirmed"
    ):
        return dict(reason="no-first-row")
    for scene, row in ((new, first["row"]), (new, ev["row"]), (old, ev["rivalRow"])):
        require(
            any(r["row"] == row for r in case.scenes[scene]["rows"]),
            "invalid cited row",
        )
    evidence = dict(
        row=ev["row"], rival=ev["rivalRow"], span=ev["span"], first=first["row"]
    )
    if field == "narrative":
        opening = audit["opening"]
        move = next((m for m in audit["mentions"] if m["role"] == "move"), None)
        if (
            not opening
            or not move
            or move["scene"] != old
            or opening["start"] != 0
            or ev["span"]["start"] != 0
            or move["span"]["start"]
            < max(opening["endExclusive"], ev["span"]["endExclusive"])
        ):
            return dict(reason="no-ordered-move")
        evidence["later"] = move["span"]
    return dict(reason="supports-change", **evidence)


def actions(language, text, prefix, later):
    a, b = (language.terms(text, span, ("VB",)) for span in (prefix, later))
    if not a or not b:
        return dict(reason="missing-action")
    if not (a - b and b - a):
        return dict(reason="repeated-action")
    return dict(reason="supports-change", opening=len(a - b), later=len(b - a))


def exclusion(language, case, ev):
    old, new = (case.scenes[n] for n in case.pairs["referent"])
    contrast = ev["contrast"]
    if not CONTRAST.search(contrast):
        return dict(reason="no-explicit-contrast")
    words = language.terms(contrast)
    favoured = (
        language.terms(case.text, ev["span"])
        & words
        & language.source(new, ev["row"], ("NN", "JJ", "VB"))
    ) - language.source(old)
    if not favoured:
        return dict(reason="no-distinct-match")
    rival = (
        words & language.source(old, ev["rivalRow"], ("NN", "JJ", "VB"))
    ) - language.source(new)
    if not rival:
        return dict(reason="no-distinct-rival")
    verbs = (language.source(new, ev["row"], ("VB",)) & favoured) | (
        language.source(old, ev["rivalRow"], ("VB",)) & rival
    )
    if not verbs:
        return dict(reason="no-verb-anchor")
    return dict(
        reason="supports-change",
        match=len(favoured),
        rival=len(rival),
        verbs=len(verbs),
    )


def decide(language, case, audit):
    proposal = {f: structural(case, audit, f) for f in case.pairs}
    evidence = {}
    for f in rule.supported(proposal):
        if f == "narrative":
            p = proposal[f]
            evidence[f] = actions(language, case.text, p["span"], p["later"])
        else:
            evidence[f] = exclusion(language, case, audit["fields"][f]["evidence"])
    return rule.resolve(case, proposal, evidence)


def run(out):
    require(
        out.resolve().is_relative_to(inputs.ROOT.parent.resolve()),
        "output must be under the private study directory",
    )
    require(not out.exists(), "output exists")
    language = english()
    trial = trial_io.load()
    decisions = {}
    for study, sessions in trial.sessions.items():
        for (person, session), arms in sessions.items():
            for audit in arms["full"]["review"]:
                key = study, person, session, audit["row"]
                require(key not in decisions, "repeated unit")
                decisions[key] = decide(language, trial.cases[key], audit)
    rows = [
        dict(binding=case.binding, fields=decisions[k])
        for k, case in trial.cases.items()
    ]
    audit = dict(
        protocol=PROTOCOL, side="tuning", matched=trial_io.PINS, tagger=PINS, units=rows
    )
    report = score.evaluate(trial, decisions)
    score.save(
        out,
        dict(
            report,
            protocol=PROTOCOL,
            decisions_sha256=trial_io.driver.client.sha(rule.compact(audit) + "\n"),
        ),
    )
    trial_io.driver.write(out / "decisions.json", audit)


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) != 2:
        sys.exit("usage: recorded.py NEW_PRIVATE_STUDY_DIRECTORY")
    run(Path(sys.argv[1]))
