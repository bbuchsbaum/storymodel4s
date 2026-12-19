"""Known-answer tests for filmmap.py on invented maps and studies. No data root needed.

Run: bash tools/ci/python-tool-tests.sh tools/case-studies/recall-trees
"""

import math
import random
import statistics
import unittest

import filmmap as fm
import nodes as nd

EPS = ["A1", "A2", "B1"]


class ParseMap(unittest.TestCase):
    def test_ranges_none_and_confidence(self):
        m, conf = fm.parse_map(
            ["A1\t1-10\thigh\tx", "A2\t20-21,30\tlow\ty", "", "B1\tNONE\tmedium\tz"],
            EPS,
        )
        self.assertEqual(m, {"A1": [(1, 10)], "A2": [(20, 21), (30, 30)], "B1": None})
        self.assertEqual(conf, {"A1": "high", "A2": "low", "B1": "medium"})

    def test_rejects_bad_lines(self):
        ok = ["A1\t1-10\thigh\tx", "A2\t20-21\thigh\ty", "B1\t5-6\thigh\tz"]
        bad = {
            "unknown": ok[:2] + ["C1\t5-6\thigh\tz"],
            "repeat": ok + ["A1\t1-2\thigh\tx"],
            "missing": ok[:2],
            "reversed": ok[:2] + ["B1\t6-5\thigh\tz"],
            "past end": ok[:2] + ["B1\t999-1001\thigh\tz"],
            "zero": ok[:2] + ["B1\t0-3\thigh\tz"],
            "confidence": ok[:2] + ["B1\t5-6\tsure\tz"],
            "short": ok[:2] + ["B1\t5-6"],
            "triple": ok[:2] + ["B1\t5-6-7\thigh\tz"],
        }
        fm.parse_map(ok, EPS)
        for name, lines in bad.items():
            with self.subTest(name), self.assertRaises(ValueError):
                fm.parse_map(lines, EPS)


class Extent(unittest.TestCase):
    SECONDS = {
        k: float(k) for k in range(1, 11)
    }  # segment k lasts k seconds; film 55 s

    def test_union_is_not_double_counted(self):
        self.assertAlmostEqual(fm.extent([(1, 3), (2, 4)], self.SECONDS, 55), 10 / 55)
        self.assertIsNone(fm.extent(None, self.SECONDS, 55))

    def test_overlap_is_segment_jaccard(self):
        self.assertAlmostEqual(fm.overlap([(1, 4)], [(3, 6)]), 2 / 6)
        self.assertIsNone(fm.overlap(None, [(1, 2)]))

    def test_tau_from_log_disagreement(self):
        d = [0.2, -0.4, 0.1, 0.5, -0.3]
        a = {f"E{i}": 0.01 * (i + 1) for i in range(5)}
        b = {f"E{i}": a[f"E{i}"] * math.exp(-d[i]) for i in range(5)}
        b["E9"], a["E9"] = 0.5, None  # unmapped by one side: ignored
        self.assertAlmostEqual(fm.mapping_tau(a, b), statistics.stdev(d) / math.sqrt(2))


class Helpers(unittest.TestCase):
    def test_log_diff_sd_ignores_a_constant_factor(self):
        e1 = {"a": 0.1, "b": 0.2, "c": 0.4, "d": None}
        e2 = {"a": 0.2, "b": 0.4, "c": 0.8 * math.e, "d": 0.3}
        d = [math.log(0.5), math.log(0.5), math.log(0.5) - 1]
        self.assertAlmostEqual(fm.log_diff_sd(e1, e2), statistics.pstdev(d))
        self.assertAlmostEqual(fm.log_diff_sd(e1, {k: v and 3 * v for k, v in e1.items()}), 0)

    def test_break_even_is_the_smallest_tau_that_fails(self):
        null = {"0.500": {"p": 0.3}, "0.100": {"p": 0.001}, "0.300": {"p": 0.06}, "0.400": {"p": 0.01}}
        self.assertEqual(fm.break_even(null), 0.3)
        self.assertIsNone(fm.break_even({"0.100": {"p": 0.01}}))

    def test_drop_one_refits_without_the_episode(self):
        table, _ = study(random.Random(3), 0.8)
        people = list(table)
        d = fm.drop_one(table, people, sorted(table[people[0]]))
        c = d["min_without"]
        sub = {s: {k: dict(r) for k, r in table[s].items() if k != c} for s in people}
        nd.add_residuals(sub, people)
        self.assertAlmostEqual(d["min"], nd.mean_pairwise(fm.residual_values(sub, people), people))
        self.assertLessEqual(d["min"], d["max"])


class FixedExtent(unittest.TestCase):
    def test_fixed_extent_replaces_the_recall_extent_for_everyone(self):
        leaves = {
            "p": [
                {"i": 1, "ms": 0, "me": 99, "text": "a b"},
                {"i": 2, "ms": 100, "me": 199, "text": "c"},
            ],
            "q": [
                {"i": 1, "ms": 0, "me": 99, "text": "a"},
                {"i": 2, "ms": 100, "me": 199, "text": "c d"},
            ],
        }
        runs = {"p": [(1, 1, "A1"), (2, 2, "A2")], "q": [(1, 1, "A1"), (2, 2, "A2")]}
        t = nd.node_table(
            runs,
            leaves,
            ["A1", "A2"],
            ["p", "q"],
            fixed_extent={"A1": 0.25, "A2": None},
        )
        for s in "pq":
            self.assertEqual(t[s]["A1"]["extent"], 0.25)
            self.assertIsNone(t[s]["A2"]["extent"])
        self.assertAlmostEqual(t["p"]["A1"]["ratio"], math.log((2 / 3) / 0.25))


def study(rng, u_sd, tau=0.4, n_eps=25, people=6):
    """An invented study: true extents, two independent mappers with log error SD tau, and
    log shares a + b log(true extent) + u (shared, SD u_sd) + noise. Returns (table, tau_hat)."""
    eps = [f"E{k}" for k in range(n_eps)]
    true = {c: math.exp(rng.gauss(math.log(0.03), 0.8)) for c in eps}
    a_map = {c: true[c] * math.exp(rng.gauss(0, tau)) for c in eps}
    b_map = {c: true[c] * math.exp(rng.gauss(0, tau)) for c in eps}
    mapped = {c: math.sqrt(a_map[c] * b_map[c]) for c in eps}
    u = {c: rng.gauss(0, u_sd) for c in eps}
    table = {}
    for p in range(people):
        b = rng.uniform(0.3, 0.7)
        rec = set(rng.sample(eps, int(0.8 * n_eps)))
        table[f"s{p}"] = {
            c: {
                "recalled": c in rec,
                "share": math.exp(b * math.log(true[c]) + u[c] + rng.gauss(0, 0.6))
                if c in rec
                else None,
                "extent": mapped[c],
            }
            for c in eps
        }
    return table, fm.mapping_tau(a_map, b_map)


class MappingNull(unittest.TestCase):
    """The shuffle null ignores shared mapping error; the mapping-error null must not."""

    def rates(self, u_sd, tau, n=30):
        rng = random.Random(2026)
        cal = shuf = 0
        for k in range(n):
            table, tau_hat = study(rng, u_sd, tau)
            people = list(table)
            r = fm.analyse(
                table, people, (tau_hat,), seed=k, sims=200, shuffles=200
            )
            cal += r["mapping_null"][f"{tau_hat:.3f}"]["p"] < 0.05
            shuf += r["shuffle"]["p"] < 0.05
        return cal / n, shuf / n

    def test_null_study_false_positives(self):
        cal, shuf = self.rates(u_sd=0.0, tau=1.0)
        self.assertLessEqual(cal, 0.10)
        self.assertGreaterEqual(shuf, 0.40)

    def test_real_shared_residual_is_detected(self):
        cal, _ = self.rates(u_sd=0.8, tau=0.4)
        self.assertGreaterEqual(cal, 0.70)


if __name__ == "__main__":
    unittest.main()
