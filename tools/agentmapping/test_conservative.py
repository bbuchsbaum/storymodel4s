"""Synthetic checks for the two kinds of contrast. No participant records."""
from dataclasses import replace
import json
import unittest

import conservative as r

SCENES = {
    12: dict(scene=12, rows=[dict(row=1, text="X MOVE_A", dialogue="speech_A")]),
    3: dict(scene=3, rows=[dict(row=5, text="X MOVE_B"), dict(row=6, text="other_B")]),
    7: dict(scene=7, rows=[dict(row=8, text="MOVE_C")]),
}
UNIT = dict(u=1, row="key", text="DO_A then DO_B")


def prediction(scene):
    return dict(status="answered", kind="scene", scene=scene)


def row(scene):
    return dict(
        u=1,
        row="key",
        narrative=prediction(scene),
        referent=prediction(scene),
        alts=[[scene, 0.8]],
        conf=0.8,
    )


def sample(*, old=None, new=None, binding="b"):
    return next(r.cases([UNIT], binding, [old or row(3)], [new or row(12)], SCENES))


def response():
    return dict(
        u=1,
        narrative=dict(
            opening=dict(row=1, quote="DO_A", action="DO_A", source="MOVE_A"),
            later=dict(row=5, quote="DO_B", action="DO_B", source="MOVE_B"),
            move="advance",
        ),
        referent=dict(
            quote="DO_A",
            match=dict(row=1, source="MOVE_A", value="MOVE_A"),
            excluded=dict(row=5, source="MOVE_B", value="MOVE_B"),
            feature="action",
            also_fits=False,
        ),
    )


class Contrast(unittest.TestCase):
    def setUp(self):
        self.case = sample()
        self.item = response()

    def reason(self, field="narrative", case=None):
        return r.interpret(case or self.case, field, self.item[field])["reason"]

    def test_separate_cited_actions_and_conflict_can_win(self):
        first = r.judge(self.case, r.FIELDS, [self.item])
        self.assertEqual(r.supported(first), r.FIELDS)
        self.assertEqual(
            first["narrative"]["evidence"],
            dict(
                opening=[0, 4], later=[10, 14], move="advance", actions=["DO_A", "DO_B"]
            ),
        )
        self.assertEqual(first["referent"]["rival"]["scene"], 3)
        self.assertEqual(
            r.apply(row(3), row(12), r.resolve(self.case, first, first)), row(12)
        )

    def test_context_or_later_phrase_cannot_stand_in_for_the_opening(self):
        self.item["narrative"]["opening"]["quote"] = "O_A"
        self.assertEqual(self.reason(), "unverified-order")

    def test_a_prefix_cannot_borrow_the_second_action(self):
        self.item["narrative"]["opening"]["quote"] = self.case.text
        self.assertEqual(self.reason(), "unverified-order")

    def test_ambiguous_later_occurrence_is_not_evidence(self):
        self.assertEqual(
            self.reason(case=replace(self.case, text="DO_A DO_B DO_B")),
            "unverified-order",
        )

    def test_no_later_action_or_an_aside_keeps_the_opening(self):
        self.item["narrative"]["move"] = "mention"
        self.assertEqual(self.reason(), "no-move")
        del self.item["narrative"]["later"]
        self.assertEqual(self.reason(), "unverified-source")

    def test_matching_both_source_actions_to_one_scene_is_refused(self):
        self.item["narrative"]["opening"].update(row=6, source="other_B")
        self.assertEqual(self.reason(), "wrong-rival")

    def test_later_must_match_the_actual_rival(self):
        case = sample(new=dict(row(12), referent=prediction(7)))
        self.item["narrative"]["later"].update(row=8, source="MOVE_C")
        self.assertEqual(self.reason(case=case), "unverified-source")

    def test_referent_requires_two_verified_rows_and_a_positive_conflict(self):
        for key in ("also_fits", "feature", "excluded", "match", "quote"):
            self.item = response()
            del self.item["referent"][key]
            self.assertEqual(
                self.reason("referent"),
                {
                    "also_fits": "no-conflict",
                    "feature": "no-conflict",
                    "excluded": "unverified-source",
                    "match": "unverified-source",
                    "quote": "unverified-detail",
                }[key],
            )
        self.item = response()
        self.item["referent"]["feature"] = "missing"
        self.assertEqual(self.reason("referent"), "no-conflict")

    def test_source_words_swapped_between_rows_are_refused(self):
        self.item["referent"]["match"]["source"] = "MOVE_B"
        self.assertEqual(self.reason("referent"), "unverified-source")

    def test_excluded_source_must_be_the_other_scene(self):
        self.item["referent"]["excluded"] = dict(row=1, source="speech_A")
        self.assertEqual(self.reason("referent"), "wrong-rival")

    def test_a_phrase_repeated_in_the_other_scene_is_not_a_distinction(self):
        self.item["referent"]["match"]["source"] = "X"
        self.assertEqual(self.reason("referent"), "shared-source-words")

    def test_aligned_speech_is_citable_and_returning_to_an_earlier_scene_is_allowed(
        self,
    ):
        self.item["narrative"]["opening"]["source"] = "speech_A"
        self.item["narrative"]["move"] = "revisit"
        answer = r.interpret(self.case, "narrative", self.item["narrative"])
        self.assertEqual(
            (answer["reason"], answer["winner"]["part"]),
            ("supports-change", "dialogue"),
        )

    def test_an_invalid_key_abstains_even_for_integer_like_values(self):
        for items in (
            None,
            [],
            [self.item, self.item],
            [dict(self.item, u=2)],
            [dict(self.item, u=True)],
            [dict(self.item, u=1.0)],
        ):
            self.assertEqual(
                {a["reason"] for a in r.judge(self.case, r.FIELDS, items).values()},
                {"invalid-unit"},
            )
        self.item["referent"]["match"]["row"] = True
        self.assertEqual(self.reason("referent"), "unverified-source")

    def test_a_skeptical_reader_can_veto_each_field_independently(self):
        first = r.judge(self.case, r.FIELDS, [self.item])
        for veto in r.FIELDS:
            check = r.judge(self.case, r.FIELDS, [dict(self.item, **{veto: None})])
            result = r.apply(row(3), row(12), r.resolve(self.case, first, check))
            self.assertEqual(result[veto], prediction(3))
            other = next(f for f in r.FIELDS if f != veto)
            self.assertEqual(result[other], prediction(12))
            self.assertEqual(
                result["alts"], row(3 if veto == "narrative" else 12)["alts"]
            )
        with self.assertRaisesRegex(r.ac.AccuracyError, "incomplete"):
            r.resolve(self.case, first, {})

    def test_verdict_for_original_rival_never_moves_a_field(self):
        rev = sample(old=row(12), new=row(3))
        first = r.judge(rev, r.FIELDS, [self.item])
        self.assertEqual(
            [first[f]["reason"] for f in r.FIELDS], ["supports-current"] * 2
        )
        self.assertEqual(r.apply(row(12), row(3), r.resolve(rev, first, {})), row(12))

    def test_title_only_none_and_unknown_scenes_are_protected(self):
        for p in [
            dict(status="answered", kind="film", film=2),
            dict(status="answered", kind="none"),
            dict(status="failed"),
            prediction(999),
            prediction(12),
        ]:
            case = sample(old=dict(row(3), referent=p))
            self.assertEqual(case.pairs, {"narrative": (3, 12)})

    def test_blind_to_direction_and_reverses_display_for_second_reading(self):
        job = self.case.job("propose", r.FIELDS, "model")
        rev = sample(old=row(12), new=row(3)).job("propose", r.FIELDS, "model")
        self.assertEqual(job["prompt"], rev["prompt"])
        self.assertNotEqual(job["key"], rev["key"])
        a = json.loads(job["prompt"])
        b = json.loads(self.case.job("challenge", ("referent",), "model")["prompt"])
        self.assertEqual(a["scenes"][::-1], b["scenes"])
        self.assertEqual(b["pairs"], {"referent": a["pairs"]["referent"][::-1]})
        self.assertEqual(set(a), {"before", "target", "after", "pairs", "scenes"})

    def test_different_session_binding_and_wrong_row(self):
        a = self.case.job("propose", r.FIELDS, "model")
        b = sample(binding="b2").job("propose", r.FIELDS, "model")
        self.assertEqual(a["prompt"], b["prompt"])
        self.assertNotEqual(a["key"], b["key"])
        with self.assertRaisesRegex(r.ac.AccuracyError, "unit identity"):
            sample(new=dict(row(3), row="other"))

    def test_echo_and_punctuation_do_not_make_a_new_action(self):
        case = replace(self.case, text="DO_A. do_a")
        self.item["narrative"]["opening"]["quote"] = "DO_A."
        self.item["narrative"]["later"]["quote"] = "do_a"
        self.assertEqual(self.reason(case=case), "repeated-phrase")

    def test_editing_the_audit_cannot_change_the_original_assignments_or_ranking(self):
        old, full = row(3), row(12)
        first = r.judge(self.case, r.FIELDS, [self.item])
        result = r.apply(old, full, r.resolve(self.case, first, first))
        result["referent"]["scene"] = 99
        result["alts"][0][0] = 99
        self.assertEqual(full, row(12))
        self.assertEqual(old, row(3))

    def test_filler_alone_does_not_introduce_a_second_action(self):
        case = replace(self.case, text="Well DO_B")
        self.item["narrative"]["opening"].update(quote="Well", action="Well")
        self.assertEqual(self.reason(case=case), "no-distinct-actions")

    def test_a_model_cannot_supply_a_verb_from_outside_its_quote(self):
        self.item["narrative"]["opening"]["action"] = "OTHER"
        self.assertEqual(self.reason(), "no-distinct-actions")

    def test_an_ambiguous_referent_or_uncited_feature_is_refused(self):
        for value in (True, 0, None, "false"):
            self.item["referent"]["also_fits"] = value
            self.assertEqual(self.reason("referent"), "no-conflict")
        self.item = response()
        self.item["referent"]["excluded"]["value"] = "NOT_CITED"
        self.assertEqual(self.reason("referent"), "no-conflict")

    def test_an_unstructured_explanation_cannot_substitute_for_contradictory_values(
        self,
    ):
        self.item["referent"]["why"] = "Both"
        self.assertEqual(self.reason("referent"), "no-conflict")
