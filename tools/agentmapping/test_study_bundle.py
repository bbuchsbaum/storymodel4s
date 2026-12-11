"""Tests for study_bundle.py on the synthetic v2 bundle the Scala writer is pinned to.

Run from the repository root: python3 tools/agentmapping/test_study_bundle.py
"""

import copy
import json
import os
import pathlib
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import study_bundle  # noqa: E402

FIXTURE = (
    pathlib.Path(__file__).resolve().parents[2]
    / "pipeline/src/test/resources/agentmapping/synthetic-study.bundle.json"
)


class StudyBundle(unittest.TestCase):
    def setUp(self):
        self.bundle = study_bundle.load(FIXTURE)

    def refused(self, change, message):
        bundle = copy.deepcopy(self.bundle)
        change(bundle)
        with self.assertRaises(study_bundle.BundleError) as caught:
            study_bundle.check(bundle)
        self.assertIn(message, str(caught.exception))

    def test_summary_counts_every_kind(self):
        lines = study_bundle.summary(self.bundle)
        self.assertEqual(lines[0], "p1 s1: 6 units")
        self.assertIn("model calls 0", lines[1])
        self.assertIn(
            "referent: film=1, invalid-scene=1, none=1, omitted=1, scene=1, unknown-scene=1",
            lines,
        )
        self.assertIn(
            "narrative: invalid=1, none=1, omitted=1, scene=2, unknown-film=1", lines
        )
        self.assertEqual(lines[-1], "source: 3 films, 4 scenes, 4 rows")

    def test_a_unit_reads_in_plain_words(self):
        self.assertEqual(
            study_bundle.describe_unit(self.bundle, 2),
            [
                "unit 2 (row 11): answered",
                'narrative: scene 1 in film 1 "Harbour film"',
                'referent: scene 2 in film 1 "Harbour film" (not a target)',
                "conf (self-reported): 0.5",
            ],
        )
        self.assertEqual(
            study_bundle.describe_unit(self.bundle, 3)[1:3],
            [
                "narrative: failed: unknown-film (2)",
                'referent: film 3 "Station film", no particular scene',
            ],
        )
        self.assertEqual(
            study_bundle.describe_unit(self.bundle, 5),
            ["unit 5 (row 14): omitted", "narrative: failed: omitted", "referent: failed: omitted"],
        )

    def test_the_reply_document_is_what_a_scorer_reads(self):
        doc = study_bundle.reply_document(self.bundle)
        self.assertEqual(
            {k: v for k, v in doc.items() if k != "units"},
            {
                "participant": "p1",
                "session": "s1",
                "model": "m",
                "condition": "annotation",
                "manifestSha256": "0" * 64,
            },
        )
        self.assertEqual(
            doc["units"][0],
            {
                "u": 1,
                "row": 10,
                "referent": {"status": "answered", "kind": "scene", "scene": 1, "film_stated": 1},
                "narrative": {"status": "answered", "kind": "scene", "scene": 1, "film_stated": 1},
                "conf": 0.8,
            },
        )
        self.assertEqual(
            doc["units"][2]["referent"], {"status": "answered", "kind": "film", "film": 3}
        )
        self.assertEqual(doc["units"][3]["referent"], {"status": "answered", "kind": "none"})
        self.assertEqual(
            doc["units"][4],
            {
                "u": 5,
                "row": 14,
                "referent": {"status": "failed", "reason": "omitted"},
                "narrative": {"status": "failed", "reason": "omitted"},
            },
        )

    def test_a_judgement_changed_alone_is_refused(self):
        def change(b):
            b["units"][0]["referent"]["judgement"] = {"kind": "none"}

        self.refused(change, "does not follow from the stated answer")

    def test_a_row_changed_consistently_is_refused_by_the_record(self):
        def change(b):
            b["units"][0]["referent"]["stated"]["scene"] = 4
            b["units"][0]["referent"]["judgement"] = {"kind": "scene", "scene": 4, "collection": 3}

        self.refused(change, "row says scene, record says choice")

        def promote(b):
            b["units"][1]["referent"]["stated"] = {"status": "answered", "kind": "none"}
            b["units"][1]["referent"]["judgement"] = {"kind": "none"}

        self.refused(promote, "row says none, record says failed")

    def test_an_extra_cannot_overwrite_a_prediction(self):
        def change(b):
            b["units"][3]["extras"] = {
                "referent": {"status": "answered", "kind": "scene", "scene": 1},
                "row": 99,
            }

        self.refused(change, "an extra uses a row's own key")

    def test_an_unknown_scene_or_film_restated_as_a_known_one_is_refused(self):
        def scene(b):
            b["units"][5]["referent"]["stated"]["scene"] = 1

        self.refused(scene, "does not follow from the stated answer")

        def film(b):
            b["units"][2]["narrative"]["stated"]["film"] = 3

        self.refused(film, "does not follow from the stated answer")

    def test_a_number_must_be_an_integer(self):
        def boolean(b):
            b["units"][0]["referent"]["stated"]["scene"] = True

        self.refused(boolean, "not an integer")
        self.refused(lambda b: b["units"][0].__setitem__("u", "1"), "distinct integers")
        self.refused(lambda b: b["units"][0].__setitem__("u", True), "distinct integers")

    def test_study_numbers_can_start_at_zero_and_have_gaps(self):
        for numbers in (range(6), (0, 7, 12, 20, 30, 99)):
            bundle = copy.deepcopy(self.bundle)
            for unit, number in zip(bundle["units"], numbers):
                unit["u"] = number
            # This reader checks the stated-answer receipt, not the canonical Scala record digest.
            # The Scala CLI court separately produces a real bundle with zero-based, gapped keys.
            for field in study_bundle.FIELDS:
                receipt = study_bundle.decision_receipt(bundle["interpretations"][field]["record"])
                old = study_bundle.answers_digest(self.bundle["units"], field)
                receipt["inputs"] = [
                    study_bundle.answers_digest(bundle["units"], field) if item == old else item
                    for item in receipt["inputs"]
                ]
            self.assertEqual(study_bundle.check(bundle), bundle)
            bundle["units"][0]["u"] = -1
            with self.assertRaisesRegex(study_bundle.BundleError, "not the ones the record"):
                study_bundle.check(bundle)

    def test_swapped_slots_are_refused(self):
        def change(b):
            i = b["interpretations"]
            i["narrative"], i["referent"] = i["referent"], i["narrative"]
            for unit in b["units"]:
                unit["narrative"], unit["referent"] = unit["referent"], unit["narrative"]

        self.refused(change, "slot does not hold")

    def test_a_relabelled_run_is_refused(self):
        self.refused(
            lambda b: b["provenance"].__setitem__("model", "another"),
            "not from the run the bundle names",
        )
        self.refused(
            lambda b: b["provenance"].__setitem__("condition", "automatic"),
            "slot does not hold",
        )

    def test_a_failure_keeps_its_own_kind(self):
        def change(b):
            b["units"][4]["referent"]["judgement"] = {"kind": "invalid", "reason": "x"}

        self.refused(change, "does not follow from the stated answer")

    def test_a_malformed_bundle_is_refused_not_crashed(self):
        with tempfile.TemporaryDirectory() as tmp:
            broken = copy.deepcopy(self.bundle)
            broken["units"][0]["referent"]["stated"] = None
            del broken["units"][1]["extras"]
            for i, doc in enumerate((broken, {"schema": study_bundle.SCHEMA, "units": 3})):
                path = os.path.join(tmp, f"{i}.bundle.json")
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(doc, handle)
                with self.assertRaises(study_bundle.BundleError):
                    study_bundle.load(path)

    def test_a_failed_scene_answer_cannot_be_renumbered(self):
        # A scene that is not a target is a failure in the record, which holds no number.
        for scene, judgement in (
            (3, {"kind": "invalid-scene", "scene": 3, "collection": 2}),
            (99999, {"kind": "unknown-scene", "stated": "99999"}),
        ):

            def change(b, scene=scene, judgement=judgement):
                b["units"][1]["referent"]["stated"]["scene"] = scene
                b["units"][1]["referent"]["judgement"] = judgement

            self.refused(change, "not the ones the record was made from")

    def test_a_non_target_cannot_be_called_a_scene_choice(self):
        def change(b):
            b["units"][1]["referent"]["judgement"]["kind"] = "scene"

        self.refused(change, "does not follow from the stated answer")

    def test_a_failure_cannot_be_called_an_answer(self):
        def change(b):
            b["units"][4]["referent"]["judgement"] = {"kind": "none"}

        self.refused(change, "does not follow from the stated answer")

    def test_processing_must_match_the_judgements(self):
        self.refused(
            lambda b: b["units"][4].__setitem__("processing", "answered"),
            "processing does not match",
        )
        self.refused(
            lambda b: b["units"][0].__setitem__("processing", "omitted"),
            "processing does not match",
        )

    def test_a_dropped_or_repeated_unit_is_refused(self):
        self.refused(lambda b: b["units"].pop(), "do not match")
        self.refused(lambda b: b["units"][1].__setitem__("u", 1), "distinct integers")

    def test_another_version_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.bundle.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"schema": "storymodel4s.agentmapping.bundle/v1"}, handle)
            with self.assertRaises(study_bundle.BundleError):
                study_bundle.load(path)

    def test_a_directory_writes_one_reply_file_per_bundle_and_refuses_mixed_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = os.path.join(tmp, "run")
            os.makedirs(run)
            other = copy.deepcopy(self.bundle)
            other["provenance"]["session"] = "s2"
            wrong = os.path.join(tmp, "wrong")
            os.makedirs(wrong)
            with open(os.path.join(wrong, "p9_s1.bundle.json"), "w", encoding="utf-8") as h:
                json.dump(self.bundle, h)
            with self.assertRaises(study_bundle.BundleError) as caught:
                study_bundle.load_directory(wrong)
            self.assertIn("not named for", str(caught.exception))
            for name, bundle in (("p1_s1", self.bundle), ("p1_s2", other)):
                with open(os.path.join(run, name + ".bundle.json"), "w", encoding="utf-8") as h:
                    json.dump(bundle, h)
            out = os.path.join(tmp, "replies")
            self.assertEqual(study_bundle.write_replies(run, out), 2)
            self.assertEqual(sorted(os.listdir(out)), ["p1_s1.json", "p1_s2.json"])
            with self.assertRaises(study_bundle.BundleError):
                study_bundle.write_replies(run, out)
            other["provenance"]["manifestSha256"] = "1" * 64
            with open(os.path.join(run, "p1_s2.bundle.json"), "w", encoding="utf-8") as h:
                json.dump(other, h)
            with self.assertRaises(study_bundle.BundleError) as caught:
                study_bundle.load_directory(run)
            self.assertIn("one manifestSha256", str(caught.exception))
            other["provenance"].update(manifestSha256="0" * 64, session="s1")
            with open(os.path.join(run, "p1_s2.bundle.json"), "w", encoding="utf-8") as h:
                json.dump(other, h)
            with self.assertRaises(study_bundle.BundleError):
                study_bundle.load_directory(run)
            self.assertEqual(study_bundle.main(["replies", os.path.join(tmp, "none"), out]), 2)


TIME_FIXTURE = FIXTURE.with_name("synthetic-study-time.bundle.json")


class TimeBundle(unittest.TestCase):
    """A condition that answers with a film and a time."""

    def setUp(self):
        self.bundle = study_bundle.load(TIME_FIXTURE)

    def refused(self, change, message):
        bundle = copy.deepcopy(self.bundle)
        change(bundle)
        with self.assertRaises(study_bundle.BundleError) as caught:
            study_bundle.check(bundle)
        self.assertIn(message, str(caught.exception))

    def test_kinds_and_plain_words(self):
        lines = study_bundle.summary(self.bundle)
        self.assertIn("referent: invalid=2, none=1, omitted=1, scene=1, time-outside=1", lines)
        self.assertIn("narrative: film=1, invalid=2, omitted=1, scene=2", lines)
        self.assertEqual(
            study_bundle.describe_unit(self.bundle, 2)[1:3],
            [
                'narrative: scene 6 in film 3 "Station film"',
                'referent: film 3 "Station film", at a time outside its clip',
            ],
        )

    def test_the_reply_document_keeps_the_raw_time_beside_the_scene(self):
        units = study_bundle.reply_document(self.bundle)["units"]
        self.assertEqual(
            units[0]["narrative"],
            {
                "status": "answered",
                "kind": "scene",
                "scene": 3,
                "near": [2, 3],
                "film_stated": 1,
                "time": "0:20.5",
                "seconds": 20.5,
            },
        )
        self.assertEqual(units[1]["referent"]["kind"], "time_outside")
        self.assertEqual(
            units[3]["referent"],
            {"status": "failed", "reason": "unknown-film", "film_stated": 2, "time": "0:05"},
        )

    def test_every_time_answer_is_what_its_film_and_time_give(self):
        clock = study_bundle.clock_table(self.bundle["source"])
        cases = {
            (1, "0:20.499"): ("scene", 2, [2, 3]),
            (1, "0:20.5"): ("scene", 3, [2, 3]),
            (3, "0:20"): ("scene", 6, [6]),
            (3, "0:20.001"): ("time_outside", None, [6]),
            (3, "0:22.001"): ("time_outside", None, []),
        }
        for (film, time), (kind, scene, near) in cases.items():
            made = study_bundle.time_prediction(clock, film, time)
            self.assertEqual((made["kind"], made.get("scene"), made["near"]), (kind, scene, near))
        for film, time, reason in (
            (2, "0:05", "unknown-film"),
            (1, "5", "invalid-time"),
            (1, 5, "invalid-time"),
            (None, "0:05", "time-without-film"),
            (True, "0:05", "invalid-film"),
            (None, "x", "invalid-time"),
        ):
            self.assertEqual(study_bundle.time_prediction(clock, film, time)["reason"], reason)
        self.assertEqual(study_bundle.time_prediction(clock, 3, None)["kind"], "film")
        self.assertEqual(study_bundle.time_prediction(clock, None, None)["kind"], "none")

    def test_a_scene_near_list_or_time_changed_alone_is_refused(self):
        for key, value in (("scene", 3), ("near", [2, 3]), ("seconds", 11.0), ("time", "0:30")):

            def change(b, key=key, value=value):
                b["units"][0]["referent"]["stated"][key] = value

            self.refused(change, "not what its film and time give")

    def test_a_time_and_scene_changed_together_are_refused_by_the_record(self):
        def change(b):
            b["units"][0]["referent"]["stated"].update(scene=3, near=[3], time="0:30", seconds=30.0)
            b["units"][0]["referent"]["judgement"] = {"kind": "scene", "scene": 3, "collection": 1}

        self.refused(change, "row says scene, record says choice")

    def test_a_time_moved_inside_its_scene_is_refused(self):
        def change(b):
            b["units"][0]["referent"]["stated"].update(near=[2, 3], time="0:19", seconds=19.0)

        self.refused(change, "not the ones the record was made from")

    def test_a_film_alone_and_a_time_outside_cannot_be_swapped(self):
        def alone(b):
            b["units"][1]["referent"]["stated"] = {"status": "answered", "kind": "film", "film": 3}
            b["units"][1]["referent"]["judgement"] = {"kind": "film", "collection": 3}

        self.refused(alone, "not the ones the record was made from")

        def outside(b):
            b["units"][2]["narrative"]["stated"] = {
                "status": "answered",
                "kind": "time_outside",
                "film": 3,
                "near": [],
                "film_stated": 3,
                "time": "9:59",
                "seconds": 599.0,
            }
            b["units"][2]["narrative"]["judgement"] = {"kind": "time-outside", "collection": 3}

        self.refused(outside, "not the ones the record was made from")

    def test_a_scene_without_a_time_is_refused(self):
        def change(b):
            b["units"][0]["referent"]["stated"] = {
                "status": "answered",
                "kind": "scene",
                "scene": 2,
                "film_stated": 1,
            }

        self.refused(change, "a scene without a time")

    def test_time_outside_cannot_be_relabelled_a_film_alone(self):
        def change(b):
            b["units"][1]["referent"]["judgement"]["kind"] = "film"

        self.refused(change, "does not follow from the stated answer")

    def test_the_clock_and_the_protocol_go_together(self):
        self.refused(lambda b: b["source"].pop("clock"), "needs a clip clock")
        plain = study_bundle.load(FIXTURE)
        plain["source"]["clock"] = self.bundle["source"]["clock"]
        with self.assertRaises(study_bundle.BundleError):
            study_bundle.check(plain)

    def test_a_widened_tolerance_changes_the_near_scenes_and_is_refused(self):
        self.refused(
            lambda b: b["source"]["clock"].__setitem__("toleranceSeconds", "11/1"),
            "not what its film and time give",
        )


class TranscriptDescriptor(unittest.TestCase):
    """Character diagnostics only; UTF-16 positions are explicit independent expectations."""

    def setUp(self):
        import hashlib
        text = "😀\na\nb"
        checksum = hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.bundle = {
            "provenance": {"segmentation": {"kind": "segmenter", "recipe": "recall-segmenter/v1",
                                            "artifactSha256": "0" * 64}},
            "recall": {"recipe": "recall-segmenter/v1", "rawSha256": "0" * 64,
                       "canonicalSha256": checksum, "canonicalization": "story-source/v1",
                       "offsetUnit": "utf-16-code-units", "canonicalText": text, "units": []},
            "units": [], "interpretations": {},
        }
        for n, value, start, end in [(1, "😀", 0, 2), (2, "a", 3, 4), (3, "b", 5, 6)]:
            self.bundle["units"].append({"u": n, "row": n, "unit": f"u{n}"})
            self.bundle["recall"]["units"].append({"u": n, "unit": f"u{n}", "text": value,
                "spans": [{"start": start, "endExclusive": end}]})
        inventory = {"transcript_checksum": checksum, "word_id_policy": {"input_artifact": "0" * 64},
                     "units": [{"id": "u1", "spans": [{"start": 0, "end_exclusive": 2}]},
                               {"id": "u2", "spans": [{"start": 3, "end_exclusive": 4}]},
                               {"id": "u3", "spans": [{"start": 5, "end_exclusive": 6}]}]}
        for field in study_bundle.FIELDS:
            self.bundle["interpretations"][field] = {"record": {"inventory": copy.deepcopy(inventory)}}

    def test_canonical_utf16_slices_accept_non_bmp_character(self):
        study_bundle.check_transcript(self.bundle)

    def test_split_surrogate_refuses(self):
        self.bundle["recall"]["units"][0]["spans"][0]["endExclusive"] = 1
        with self.assertRaisesRegex(study_bundle.BundleError, "surrogate pair"):
            study_bundle.check_transcript(self.bundle)

    def test_unpaired_surrogate_refuses_as_bundle_error(self):
        self.bundle["recall"]["canonicalText"] = "\ud800"
        with self.assertRaisesRegex(study_bundle.BundleError, "malformed Unicode"):
            study_bundle.check_transcript(self.bundle)

    def test_text_hash_refuses(self):
        self.bundle["recall"]["canonicalText"] += "c"
        with self.assertRaisesRegex(study_bundle.BundleError, "checksum differs"):
            study_bundle.check_transcript(self.bundle)

    def test_units_cannot_move_to_another_occurrence(self):
        self.bundle["recall"]["units"][1]["spans"][0].update(start=5, endExclusive=6)
        with self.assertRaisesRegex(study_bundle.BundleError, "text differs"):
            study_bundle.check_transcript(self.bundle)

    def test_record_inventory_must_hold_the_same_spans(self):
        self.bundle["interpretations"]["referent"]["record"]["inventory"]["units"][1]["spans"][0]["start"] = 2
        with self.assertRaisesRegex(study_bundle.BundleError, "record inventory"):
            study_bundle.check_transcript(self.bundle)

    def test_unknown_recipe_refuses(self):
        self.bundle["provenance"]["segmentation"]["recipe"] = "recall-segmenter/v999"
        with self.assertRaisesRegex(study_bundle.BundleError, "unknown segmentation recipe"):
            study_bundle.check_transcript(self.bundle)


DETAIL_FIXTURE = FIXTURE.with_name("detail-bundle") / "synthetic.bundle.json"
SCALA = FIXTURE.parents[3] / "main/scala/storymodel4s/pipeline/agentmapping"


def scala_body(source, start):
    """The text of `source` from the line holding `start` to the next Scaladoc or member."""
    at = source.index(start)
    end = min(i for i in (source.find("\n  /**", at), source.find("\n  // ", at)) if i > 0)
    return source[at:end]


def quoted(text):
    return set(re.findall(r'"([^"]*)"', text))


class DetailTokenTables(unittest.TestCase):
    """The reader's token sets are the Scala source's, parsed from it, so drift fails here."""

    def setUp(self):
        self.bundle = (SCALA / "DetailBundle.scala").read_text(encoding="utf-8")
        self.reply = (SCALA / "DetailReply.scala").read_text(encoding="utf-8")

    def test_unreadable_tokens_are_the_scala_set_and_its_function(self):
        stated = quoted(scala_body(self.bundle, "val UnreadableTokens"))
        body = scala_body(self.bundle, "def unreadableToken")
        chunk, unit = body.split("DetailReply.Unreadable.Unit")
        given = {"chunk:" + t for t in re.findall(r'=> "([^"]+)"', chunk)}
        given |= {"unit:" + t for t in re.findall(r'=> "([^"]+)"', unit)}
        self.assertEqual(len(stated), 12)
        self.assertEqual(stated, given)
        self.assertEqual(study_bundle.UNREADABLE_TOKENS, stated)

    def test_atom_reason_tokens_are_the_scala_set_and_its_functions(self):
        body = scala_body(self.bundle, "val AtomReasonTokens")
        plain, admission = body.split("++ Vector(")
        admission, mapping = admission.split(").map(")
        self.assertIn('"admission:" + _', mapping)
        stated = quoted(plain) | {"admission:" + t for t in quoted(admission)}
        arms = scala_body(self.bundle, "def atomReasonToken")
        self.assertIn('=> "admission:" + admissionToken(r)', arms)
        given = set(re.findall(r'=> "([^"]+)"$', arms, re.M))
        given |= {"admission:" + t for t in
                  re.findall(r'=> "([^"]+)"$', scala_body(self.bundle, "def admissionToken"), re.M)}
        self.assertEqual(len(stated), 43)
        self.assertEqual(stated, given)
        self.assertEqual(study_bundle.ATOM_REASON_TOKENS, stated)

    def test_kind_address_and_discourse_tokens_are_the_scala_maps(self):
        for name, ours in (("Kinds", study_bundle.DETAIL_KINDS),
                           ("Addresses", study_bundle.DETAIL_ADDRESSES),
                           ("Discourse", study_bundle.DETAIL_DISCOURSE)):
            with self.subTest(name=name):
                body = scala_body(self.reply, f"  val {name}: Map[String")
                body = body[:body.index("\n  )") + 4]
                tokens = set(re.findall(r'"([^"]+)" ->', body))
                self.assertGreater(len(tokens), 8)
                self.assertEqual(ours, tokens)


class DetailBlock(unittest.TestCase):
    """The detail block (DL1-5) on the committed, admitted synthetic fixture (invented text)."""

    def setUp(self):
        self.bundle = study_bundle.load(DETAIL_FIXTURE)

    def row(self, bundle, u):
        return next(r for r in bundle["detail"]["units"] if r["u"] == u)

    def refused(self, change, check, unit, atom=None):
        bundle = copy.deepcopy(self.bundle)
        change(bundle)
        with self.assertRaises(study_bundle.DetailError) as caught:
            study_bundle.check(bundle)
        error = caught.exception
        self.assertEqual((error.check, error.unit, error.atom), (check, unit, atom))
        self.assertEqual(error.session, "p_trial")
        for row in bundle["detail"]["units"]:
            self.assertNotIn(row["text"], str(error))
        for row in self.bundle["detail"]["units"]:
            self.assertNotIn(row["text"], str(error))

    def test_the_fixture_reads_and_its_summary_counts_the_block(self):
        self.assertEqual(
            study_bundle.summary(self.bundle)[-1],
            "detail (detail-inventory/v1, model detail-model): answered=4, omitted=1, "
            "partial=1, unparsable=2; 10 atoms, 1 refused",
        )

    def test_a_partial_unit_prints_state_counts_atoms_and_refusals(self):
        self.assertEqual(
            study_bundle.describe_detail(self.bundle, 12),
            [
                "detail unit 12 (story:a47ce87356da:u1): partial: 3 atoms, 1 refused",
                "covered 30 of 35 code units",
                '[32, 39) discourse telling metacognitive "I think"',
                '[43, 53) event target repetition "rose again" '
                '(repeats unit 11 [13, 17) "rose")',
                '[54, 67) spatial target content "over the hill"',
                "refused: reply atom 3: quote-not-found",
            ],
        )

    def test_unmeasured_units_print_no_coverage_number(self):
        self.assertEqual(
            study_bundle.describe_detail(self.bundle, 14),
            ["detail unit 14 (story:a47ce87356da:u3): omitted",
             "covered: not measured (omitted); 21 code units"],
        )
        self.assertEqual(
            study_bundle.describe_detail(self.bundle, 17)[0],
            "detail unit 17 (story:a47ce87356da:u6): unparsable (chunk:not-json)",
        )
        self.assertEqual(
            study_bundle.describe_detail(self.bundle, 15)[:2],
            ["detail unit 15 (story:a47ce87356da:u4): answered: 0 atoms, 0 refused",
             "covered 0 of 8 code units"],
        )
        with self.assertRaisesRegex(study_bundle.BundleError, "no detail unit 99"):
            study_bundle.describe_detail(self.bundle, 99)

    def test_a_non_bmp_character_counts_two_code_units(self):
        self.assertEqual(
            study_bundle.describe_detail(self.bundle, 16)[1:],
            ["covered 11 of 14 code units",
             '[131, 138) perceptual target content "star 🌟"',
             '[139, 143) event target content "fell"'],
        )

    def invent(self, bundle, atoms, covered):
        """Unit 15 as an invented answered unit with a non-BMP character: 'um 🎈 ok' is eight
        UTF-16 code units at [120, 128), the balloon at [123, 125)."""
        row = self.row(bundle, 15)
        row["text"] = "um \U0001f388 ok"
        row["atoms"] = [
            {"id": f"detail:{n}", "start": s, "endExclusive": e, "text": t, "kind": "perceptual",
             "address": "target", "discourse": "content"}
            for n, (s, e, t) in enumerate(atoms)
        ]
        row["coveredCodeUnits"] = covered

    def test_an_invented_non_bmp_unit_slices_in_utf16(self):
        bundle = copy.deepcopy(self.bundle)
        self.invent(bundle, [(123, 125, "\U0001f388"), (125, 128, " ok")], 5)
        study_bundle.check(bundle)
        self.assertEqual(
            study_bundle.describe_detail(bundle, 15)[2:],
            ['[123, 125) perceptual target content "🎈"',
             '[125, 128) perceptual target content " ok"'],
        )

    def test_code_point_offsets_are_refused(self):
        # " ok" is code points [4, 7) of the unit; read as code units it splits the balloon.
        self.refused(lambda b: self.invent(b, [(124, 127, " ok")], 3),
                     "atom-splits-surrogate", 15, 0)

    def test_a_span_that_splits_a_surrogate_pair_is_refused(self):
        self.refused(lambda b: self.invent(b, [(123, 124, "\ud83c")], 1),
                     "atom-splits-surrogate", 15, 0)
        self.refused(lambda b: self.row(b, 16)["atoms"][0].update(endExclusive=137),
                     "atom-splits-surrogate", 16, 0)

    def test_a_span_that_does_not_slice_to_its_text_is_refused(self):
        self.refused(lambda b: self.row(b, 11)["atoms"][1].update(text="rod"),
                     "text-does-not-slice", 11, 1)
        self.refused(lambda b: self.row(b, 11)["atoms"][1].update(start=5, endExclusive=8),
                     "text-does-not-slice", 11, 1)

    def test_an_atom_outside_its_unit_is_refused(self):
        self.refused(lambda b: self.row(b, 11)["atoms"][2].update(endExclusive=33),
                     "atom-outside-unit", 11, 2)
        # The words of the next unit, at their true place, are still not this unit's.
        self.refused(
            lambda b: self.row(b, 11)["atoms"][0].update(start=32, endExclusive=39,
                                                          text="I think"),
            "atom-outside-unit", 11, 0)

    def test_a_repetition_target_must_slice_in_the_unit_it_names(self):
        of = lambda b: self.row(b, 12)["atoms"][1]["of"]  # noqa: E731
        self.refused(lambda b: of(b).update(text="rise"), "repetition-text-does-not-slice", 12, 1)
        self.refused(lambda b: of(b).update(u=13), "repetition-atom-outside-unit", 12, 1)
        self.refused(lambda b: of(b).update(u=99), "repetition-target-invalid", 12, 1)

    def test_unknown_tokens_are_refused(self):
        self.refused(lambda b: self.row(b, 12)["refused"][0].update(reasons=["quote-lost"]),
                     "unknown-reason", 12)
        self.refused(lambda b: self.row(b, 17).update(reason="chunk:lost"), "unknown-reason", 17)
        self.refused(lambda b: self.row(b, 11)["atoms"][0].update(kind="colour"),
                     "unknown-kind", 11, 0)
        self.refused(lambda b: self.row(b, 11)["atoms"][0].update(address="elsewhere"),
                     "unknown-address", 11, 0)
        self.refused(lambda b: self.row(b, 13).update(state="maybe"), "unknown-state", 13)

    def test_covered_code_units_are_the_union_counted_once(self):
        # Unit 11's atoms are 12 + 3 + 18 code units, but 'red' lies inside 'the red kite'.
        self.refused(lambda b: self.row(b, 11).update(coveredCodeUnits=33),
                     "coverage-differs", 11)
        self.refused(lambda b: self.row(b, 11).update(coveredCodeUnits=31),
                     "coverage-differs", 11)

    def test_an_omitted_or_unparsable_unit_carries_no_measures(self):
        def measure(u):
            def change(b):
                row = self.row(b, u)
                total = row.pop("totalCodeUnits")
                row.update(atoms=[], refused=[], coveredCodeUnits=0, totalCodeUnits=total)
            return change
        self.refused(measure(14), "unmeasured-unit-has-measures", 14)
        self.refused(measure(18), "unmeasured-unit-has-measures", 18)

    def test_units_must_align_with_the_scene_units(self):
        def swap(b):
            rows = b["detail"]["units"]
            rows[0], rows[1] = rows[1], rows[0]
        self.refused(swap, "unit-unaligned", 11)
        self.refused(lambda b: self.row(b, 13).update(unit="story:a47ce87356da:u9"),
                     "unit-unaligned", 13)
        self.refused(lambda b: b["detail"]["units"].pop(), "unit-count", None)

    def test_a_unit_span_and_length_must_be_its_text(self):
        self.refused(lambda b: self.row(b, 13)["span"].update(endExclusive=98), "unit-span", 13)
        self.refused(lambda b: self.row(b, 13).update(totalCodeUnits=30), "total-code-units", 13)

    def test_a_unit_must_sit_where_the_mapping_records_place_it(self):
        # Unit 13 and its atoms moved as one, so the block agrees with itself; both records'
        # inventories still place the unit at [68, 97).
        def move(b):
            row = self.row(b, 13)
            row["span"] = {"start": 20068, "endExclusive": 20097}
            for atom in row["atoms"]:
                atom.update(start=atom["start"] + 20000,
                            endExclusive=atom["endExclusive"] + 20000)
        self.refused(move, "unit-span-differs-from-record", 13)

    def test_a_record_inventory_that_places_a_unit_elsewhere_is_refused(self):
        for field in study_bundle.FIELDS:
            def shift(b, field=field):
                inventory = b["interpretations"][field]["record"]["inventory"]
                inventory["units"][2]["spans"][0].update(start=69, end_exclusive=98)
            with self.subTest(field=field):
                self.refused(shift, "unit-span-differs-from-record", 13)

    def test_refusals_must_match_the_state(self):
        self.refused(lambda b: self.row(b, 12).update(state="answered"), "refused-malformed", 12)
        self.refused(lambda b: self.row(b, 13).update(state="partial"), "refused-malformed", 13)
        self.refused(lambda b: self.row(b, 12)["refused"][0].update(index=-1),
                     "refused-malformed", 12)

    def test_the_protocol_and_provenance_are_checked(self):
        self.refused(lambda b: b["detail"].update(protocol="detail-inventory/v2"),
                     "protocol", None)
        self.refused(lambda b: b["detail"]["provenance"].pop("model"), "provenance", None)

    def test_a_bundle_without_detail_reads_as_before(self):
        bundle = copy.deepcopy(self.bundle)
        del bundle["detail"]
        self.assertEqual(study_bundle.summary(study_bundle.check(bundle)),
                         study_bundle.summary(self.bundle)[:-1])
        with self.assertRaisesRegex(study_bundle.BundleError, "no detail block"):
            study_bundle.describe_detail(bundle, 11)
        plain = study_bundle.load(FIXTURE)
        self.assertNotIn("detail", plain)
        self.assertFalse(any(line.startswith("detail") for line in study_bundle.summary(plain)))


class DetailAgainstTranscript(unittest.TestCase):
    """With a transcript in the bundle, a detail unit must be its transcript unit."""

    def setUp(self):
        self.bundle = {
            "provenance": {"participant": "p", "session": "s"},
            "units": [{"u": 1, "unit": "u1"}, {"u": 2, "unit": "u2"}],
            "recall": {"units": [
                {"u": 1, "unit": "u1", "text": "\U0001f600", "spans": [
                    {"start": 0, "endExclusive": 2}]},
                {"u": 2, "unit": "u2", "text": "ab", "spans": [
                    {"start": 3, "endExclusive": 5}]},
            ]},
            "detail": {
                "protocol": "detail-inventory/v1",
                "provenance": dict.fromkeys(study_bundle.DETAIL_PROVENANCE, "x"),
                "units": [
                    {"u": 1, "unit": "u1", "state": "omitted",
                     "span": {"start": 0, "endExclusive": 2}, "text": "\U0001f600",
                     "totalCodeUnits": 2},
                    {"u": 2, "unit": "u2", "state": "omitted",
                     "span": {"start": 3, "endExclusive": 5}, "text": "ab",
                     "totalCodeUnits": 2},
                ],
            },
        }
        # Both mapping records' inventories place each unit where its transcript unit is.
        inventory = {"units": [
            {"id": "u1", "spans": [{"start": 0, "end_exclusive": 2}]},
            {"id": "u2", "spans": [{"start": 3, "end_exclusive": 5}]},
        ]}
        self.bundle["interpretations"] = {
            field: {"record": {"inventory": copy.deepcopy(inventory)}}
            for field in study_bundle.FIELDS
        }

    def test_the_transcript_units_are_accepted(self):
        study_bundle.check_detail(self.bundle)

    def test_a_moved_span_or_changed_text_is_refused(self):
        rows = self.bundle["detail"]["units"]
        for change in (lambda: rows[1]["span"].update(start=2, endExclusive=4),
                       lambda: rows[1].update(text="ba")):
            bundle = copy.deepcopy(self.bundle)
            rows = bundle["detail"]["units"]
            change()
            with self.assertRaises(study_bundle.DetailError) as caught:
                study_bundle.check_detail(bundle)
            self.assertEqual((caught.exception.check, caught.exception.unit),
                             ("unit-unaligned", 2))


if __name__ == "__main__":
    unittest.main()
