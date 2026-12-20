#!/usr/bin/env python3
"""Hand calculation for the three already admitted synthetic ferry sessions.

This is a test oracle, deliberately written without looping over the input hypotheses to
determine what a row should mean. Only the public artificial example belongs here.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

import detail_views
from detail_account import require


PEOPLE = ["demo01", "demo02", "demo03"]
P, U, N, X = "present", "uncertain", "not-evidenced-as-recalled", "not-assessable"
STATES = [[P, P, U, P, U, U], [U, U, N, N, P, P], [X, N, N, N, N, X]]
S = "supported"
GRADES = [
    [[S, S], [S], [S], [S, S, S], [S], ["gist-detail-error/minor"]],
    [[S], [S], [], ["contradicted"], [S], [S]],
    [["unverifiable"], ["gist-detail-error/major", "recaller-inference"], [], [], [],
     ["not-assessed/unavailable", "misread"]],
]
PRESENT = [["demo01"], ["demo01"], [], ["demo01"], ["demo02"], ["demo02"]]
BROAD_ONLY = {(0, 3), (1, 1), (1, 2)}
ALTERNATIVE_ONLY = {(0, 5), (0, 6)}


def verify(files):
    summary = json.loads(files["receipt.json"])
    require((summary["participants"], summary["eligibleRowSessions"],
             summary["assessableRowSessions"], summary["presentRowSessions"],
             summary["presentPerAssessable"]) == (3, 18, 16, 5, 5 / 16), "row denominator")
    rows = [json.loads(line) for line in files["source.jsonl"].splitlines()]
    require([r["row"] for r in rows] == [1, 2, 3, 4, 5, 6], "six ordered source rows")
    for i, r in enumerate(rows):
        require(r["present"] == PRESENT[i], "definite supported participant list")
        require(r["assessableParticipants"] == [2, 3, 3, 3, 3, 2][i], "assessable people")
        require([s["participant"] for s in r["sessions"]] == PEOPLE, "participant identity")
        cited = {}
        for j, sess in enumerate(r["sessions"]):
            require(sess["state"] == STATES[j][i], "row state")
            require(sess["citationCounts"] == dict(Counter(GRADES[j][i])), "grade counts")
            require(sess["unbound"] == (not GRADES[j][i]), "unbound rows")
            require(sess["broadOnly"] == ((j, i + 1) in BROAD_ONLY), "broad-only rows")
            require(sess["alternativeOnly"] == ((j, i + 1) in ALTERNATIVE_ONLY),
                    "alternative-only rows")
            for g in set(GRADES[j][i]):
                cited.setdefault(g, []).append(PEOPLE[j])
        require(r["citedByGrade"] == cited, "distinct people per grade")
    links = [json.loads(line) for line in files["correspondence.jsonl"].splitlines()]
    require(len(links) == 18, "hypotheses")
    require([(m["rows"], m["alternative"]) for m in links if m["kind"] == "joint"]
            == [([5, 6], False)], "a single joint reference")
    require([(m["rows"], m["grade"]) for m in links if m["alternative"]]
            == [([5], "supported"), ([6], "gist-detail-error")], "conditional grades")
    require([(m["kind"], m["status"]) for m in links if not m["rows"]] ==
            [("unresolved", "pending"), ("external-association", "completed")],
            "external versus unresolved")
    units = [json.loads(line) for line in files["recall.jsonl"].splitlines()]
    require(len(units) == 14 and sum(u["admitted"] for u in units) == 17, "atom support")
    for j, s in enumerate(summary["sessions"]):
        policies = s["inventory"]["policies"]
        require(policies[detail_views.NOVEL]["denominator"] == [7, 3, 6][j], "novel denominator")
        require(policies[detail_views.EVENT]["denominator"] == [5, 3, 4][j], "event denominator")
    return dict(rows=6, participants=3, units=14, atoms=17, members=18, eligible=18,
                assessable=16, present=5, uncertain=5, notEvidenced=6, notAssessable=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tables", type=Path)
    args = parser.parse_args()
    result = verify({k: (args.tables / k).read_bytes() for k in
                     ("receipt.json", "recall.jsonl", "correspondence.jsonl", "source.jsonl")})
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
