"""Tests of python-tool-tests.sh, the script behind the hosted check of the Python tools.

Each case writes a throwaway test directory, runs the script on it and asserts the script's exit
status. The script is always given that directory as its argument, so it never runs its default
list from here, and this file, which is in that list, cannot start itself again.
"""

import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent / "python-tool-tests.sh"

PASSES = """
    import unittest


    class Passes(unittest.TestCase):
        def test_one(self):
            self.assertEqual(1 + 1, 2)

        def test_two(self):
            self.assertTrue(True)
"""

FAILS = """
    import unittest


    class Fails(unittest.TestCase):
        def test_passes(self):
            pass

        def test_fails(self):
            self.assertEqual(1 + 1, 3)
"""

# A summary that looks like unittest's own, as a tool under test might print it.
FAKE_SUMMARY = "Ran 5 tests in 0.001s\\n\\nOK\\n"


class Script(unittest.TestCase):
    def run_on(self, files, **environment):
        """The script's exit status and output on a directory holding `files`.

        A keyword sets an environment variable for the run, and None removes it.
        """
        env = dict(os.environ, PYTHON=sys.executable)
        for name, value in environment.items():
            if value is None:
                env.pop(name, None)
            else:
                env[name] = value
        with tempfile.TemporaryDirectory() as directory:
            for name, body in files.items():
                pathlib.Path(directory, name).write_text(
                    textwrap.dedent(body), encoding="utf-8"
                )
            done = subprocess.run(
                ["bash", str(SCRIPT), directory],
                capture_output=True,
                env=env,
                timeout=120,
            )
        return done.returncode, (done.stdout + done.stderr).decode("utf-8", "replace")

    def test_a_directory_whose_tests_pass_exits_0_and_shows_its_totals(self):
        code, output = self.run_on({"test_passes.py": PASSES})
        self.assertEqual(code, 0, output)
        self.assertIn(": ran 2, failures 0, errors 0, skipped 0: ok\n", output)

    def test_a_failing_test_exits_1(self):
        code, output = self.run_on({"test_passes.py": PASSES, "test_fails.py": FAILS})
        self.assertEqual(code, 1, output)
        self.assertIn(
            ": ran 4, failures 1, errors 0, skipped 0: FAILED (exit 1)\n", output
        )

    def test_a_test_module_that_cannot_be_imported_exits_1(self):
        broken = "import a_module_that_does_not_exist\n"
        code, output = self.run_on({"test_passes.py": PASSES, "test_broken.py": broken})
        self.assertEqual(code, 1, output)
        self.assertIn(
            ": ran 3, failures 0, errors 1, skipped 0: FAILED (exit 1)\n", output
        )

    def test_a_directory_with_no_test_exits_1(self):
        helper = "def helper():\n    return 1\n"
        code, output = self.run_on({"test_nothing.py": helper})
        self.assertEqual(code, 1, output)
        self.assertIn("no test ran", output)

    def test_a_directory_whose_every_test_skips_exits_1(self):
        skips = """
            import unittest


            class Skips(unittest.TestCase):
                @unittest.skip("never runs")
                def test_one(self):
                    pass

                def test_two(self):
                    self.skipTest("never runs either")
        """
        code, output = self.run_on({"test_skips.py": skips})
        self.assertEqual(code, 1, output)
        self.assertIn(
            ": ran 2, failures 0, errors 0, skipped 2: FAILED (no test ran)\n", output
        )

    def test_a_summary_printed_by_a_test_does_not_hide_a_failure(self):
        prints = f"""
            import sys
            import unittest


            class Prints(unittest.TestCase):
                def test_prints_a_summary_on_both_streams(self):
                    sys.stdout.write("{FAKE_SUMMARY}")
                    sys.stdout.flush()
                    sys.stderr.write("{FAKE_SUMMARY}")
                    sys.stderr.flush()
        """
        code, output = self.run_on(
            {"test_a_prints.py": prints, "test_b_fails.py": FAILS}
        )
        self.assertEqual(code, 1, output)
        self.assertIn(
            ": ran 3, failures 1, errors 0, skipped 0: FAILED (exit 1)\n", output
        )

    def test_a_nested_runner_and_then_sys_exit_0_is_not_a_pass(self):
        # The nested runner writes its own "Ran 1 test ... OK" on stderr. The exit then stops
        # unittest with status 0 before the failing test runs and before the real summary.
        stops = """
            import sys
            import unittest


            class A_Nested(unittest.TestCase):
                def test_runs_a_runner_of_its_own(self):
                    class Inner(unittest.TestCase):
                        def test_inner(self):
                            pass

                    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Inner)
                    unittest.TextTestRunner().run(suite)


            class B_Exits(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    sys.exit(0)

                def test_never_reached(self):
                    pass


            class C_Fails(unittest.TestCase):
                def test_fails(self):
                    self.fail("this failure must be seen")
        """
        code, output = self.run_on({"test_stops.py": stops})
        self.assertEqual(code, 1, output)
        self.assertIn("FAILED (no totals)\n", output)

    def test_os_exit_0_in_the_middle_of_a_run_is_not_a_pass(self):
        stops = """
            import os
            import unittest


            class Stops(unittest.TestCase):
                def test_a_passes(self):
                    pass

                def test_b_leaves(self):
                    os._exit(0)

                def test_c_fails(self):
                    self.fail("this failure must be seen")
        """
        code, output = self.run_on({"test_stops.py": stops})
        self.assertEqual(code, 1, output)
        self.assertIn("FAILED (no totals)\n", output)

    def test_forced_colour_does_not_hide_the_totals(self):
        # Python 3.14 colours unittest's summary when FORCE_COLOR is set, even into a pipe.
        code, output = self.run_on(
            {"test_passes.py": PASSES},
            FORCE_COLOR="1",
            PYTHON_COLORS=None,
            NO_COLOR=None,
        )
        self.assertEqual(code, 0, output)
        self.assertIn(": ran 2, failures 0, errors 0, skipped 0: ok\n", output)

    def test_bytes_that_are_not_text_on_stderr_do_not_fail_a_passing_run(self):
        # BSD sed in a UTF-8 locale refuses input that is not valid UTF-8.
        writes = """
            import sys
            import unittest


            class Writes(unittest.TestCase):
                def test_writes_bytes_that_are_not_utf8(self):
                    sys.stderr.flush()
                    sys.stderr.buffer.write(b"\\xff\\xfe not text\\n")
                    sys.stderr.buffer.flush()
        """
        code, output = self.run_on({"test_writes.py": writes}, LC_ALL="en_US.UTF-8")
        self.assertEqual(code, 0, output)
        self.assertIn(": ran 1, failures 0, errors 0, skipped 0: ok\n", output)


if __name__ == "__main__":
    unittest.main()
