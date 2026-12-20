"""Verify the recorded synthetic study preparation without running a client."""
import json
from pathlib import Path
import tempfile
import unittest

import detail_fixture as fixture
import run_export
import subscription_cli


class FixtureTest(unittest.TestCase):
    def test_presegmented_prompt_and_recording_match_each_admitted_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture.prepare(root)
            fixture.source(root)
            index, _, sessions = run_export.load_export(root / "scene")
            self.assertEqual(index["schema"], "storymodel4s.agentmapping.study-export/v1")
            self.assertEqual(len(sessions), 3)
            counts = []
            for entry, chunks in sessions:
                chunk, = chunks
                path = fixture.EXAMPLE / "export" / entry["file"]
                admitted = json.loads(path.read_bytes())["units"]
                prompt = chunk["prompt"]
                for row in admitted:
                    self.assertIn(index["unitLine"].format(**row), prompt.splitlines())
                key = subscription_cli.cache_key(fixture.MODEL, index["system"], prompt)
                reply = json.loads((root / "scene-cache" / (key + ".json")).read_bytes())
                self.assertEqual(reply["seconds"], 0)
                self.assertEqual(len(json.loads(reply["result"])["units"]), len(admitted))
                counts.append(sum(len(fixture.extraction(entry["participant"], u)["atoms"])
                                  for u in admitted))
            self.assertEqual(counts, [7, 4, 6])
            with self.assertRaises(FileExistsError):
                fixture.prepare(root)


if __name__ == "__main__":
    unittest.main()
