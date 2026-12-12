"""Synthetic checks of the saved-evidence proxy, without any private data or NLTK."""
import unittest

import recorded as r


def span(a, b):
    return {"start": a, "endExclusive": b}


def fixture():
    text = "🌱 plant and harvest"
    scenes = {
        1: dict(rows=[dict(row=1, text="harvest rye")]),
        2: dict(rows=[dict(row=2, text="soil", dialogue="plant seed")]),
    }
    case = r.rule.Case(
        "binding", 1, text, (), (), dict.fromkeys(r.rule.FIELDS, (1, 2)), scenes
    )
    ev = dict(
        scene=2,
        rival=1,
        row=2,
        rivalRow=1,
        span=span(0, 8),
        contrast="plant not harvest",
    )
    field = dict(initial=dict(scene=2, row=2), reason="confirmed", evidence=ev)
    audit = dict(
        fields=dict.fromkeys(r.rule.FIELDS, field),
        opening=span(0, 8),
        mentions=[dict(role="move", scene=1, span=span(13, 20))],
    )
    return case, audit


class Recorded(unittest.TestCase):
    def setUp(self):
        self.case, self.audit = fixture()
        self.ev = self.audit["fields"]["referent"]["evidence"]

        def tag(words):
            return [
                (
                    w,
                    "VB"
                    if w in {"plant", "planted", "harvest", "think", "is"}
                    else "NN",
                )
                for w in words
            ]

        self.language = r.English(tag, lambda w: "plant" if w == "planted" else w)

    def decisions(self):
        return r.decide(self.language, self.case, self.audit)

    def test_both_changes_need_real_rows_and_aligned_quotes(self):
        d = self.decisions()
        self.assertTrue(d["narrative"]["changed"])
        self.assertTrue(d["referent"]["changed"])
        self.ev["row"] = 1
        with self.assertRaisesRegex(r.rule.ac.AccuracyError, "invalid cited row"):
            self.decisions()

    def test_overlapping_or_aside_only_moves_do_not_count(self):
        for move in (dict(role="aside"), dict(scene=2), dict(span=span(7, 20))):
            c, a = fixture()
            a["mentions"][0].update(move)
            self.assertEqual(
                r.structural(c, a, "narrative")["reason"], "no-ordered-move"
            )

    def test_direct_rival_and_first_row_are_both_required(self):
        self.ev["rival"] = 3
        self.assertEqual(
            self.decisions()["referent"]["proposal"]["reason"], "no-current-contrast"
        )
        self.ev["rival"] = 1
        self.audit["fields"]["referent"]["initial"]["row"] = None
        self.assertEqual(
            self.decisions()["referent"]["proposal"]["reason"], "no-first-row"
        )

    def test_a_partial_verb_after_a_surrogate_pair_is_not_a_match(self):
        self.ev["span"] = span(0, 7)
        self.assertEqual(
            self.decisions()["narrative"]["challenge"]["reason"], "missing-action"
        )

    def test_same_stem_or_discourse_verb_does_not_count_as_an_action(self):
        for word, reason in (
            ("planted", "repeated-action"),
            ("think", "missing-action"),
            ("is", "missing-action"),
        ):
            self.assertEqual(
                r.actions(
                    self.language,
                    word + " plant",
                    span(0, len(word)),
                    span(len(word) + 1, len(word) + 6),
                )["reason"],
                reason,
            )

    def test_mentioning_both_verbs_does_not_supply_an_exclusion(self):
        self.ev["contrast"] = "plant and harvest"
        self.assertEqual(
            self.decisions()["referent"]["challenge"]["reason"], "no-explicit-contrast"
        )

    def test_a_rival_feature_elsewhere_in_the_proposal_vetoes_the_change(self):
        self.case.scenes[2]["rows"].append(dict(row=3, text="harvest"))
        self.assertEqual(
            self.decisions()["referent"]["challenge"]["reason"], "no-distinct-rival"
        )

    def test_a_target_feature_elsewhere_in_the_rival_vetoes_the_change(self):
        self.case.scenes[1]["rows"].append(dict(row=3, text="planted"))
        self.assertEqual(
            self.decisions()["referent"]["challenge"]["reason"], "no-distinct-match"
        )

    def test_two_nouns_do_not_supply_an_action_anchor(self):
        self.language = r.English(lambda words: [(w, "NN") for w in words], str.lower)
        self.assertEqual(
            self.decisions()["referent"]["challenge"]["reason"], "no-verb-anchor"
        )

    def test_a_marker_and_target_without_a_rival_anchor_are_insufficient(self):
        self.ev["contrast"] = "plant not trim"
        self.assertEqual(
            self.decisions()["referent"]["challenge"]["reason"], "no-distinct-rival"
        )


if __name__ == "__main__":
    unittest.main()
