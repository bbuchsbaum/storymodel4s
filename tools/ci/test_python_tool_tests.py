"""Tests of python-tool-tests.sh, the script behind the hosted check of the Python tools.

Each case writes throwaway test directories, runs the script on them and asserts the script's
exit status and the totals it shows. The script is always given those directories as its
arguments, so it never runs its default list from here, and this file, which is in that list,
cannot start itself again.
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

# A module with one passing test, for a fixture to run with a runner of its own.
INNER = """
    import unittest


    class Inner(unittest.TestCase):
        def test_inner(self):
            pass
"""

# The sibling whose failure a stopped run must not hide. Its module sorts after the fixture's.
Z_FAILS = """
    import unittest


    class Z_Fails(unittest.TestCase):
        def test_fails(self):
            self.fail("this failure must be seen")
"""

# A test that ends the process with status 0 in the middle of a run.
LEAVES = """
    import os
    import unittest


    class Leaves(unittest.TestCase):
        def test_a_passes(self):
            pass

        def test_b_leaves(self):
            os._exit(0)

        def test_c_fails(self):
            self.fail("this failure must be seen")
"""

# A summary that looks like unittest's own, as a tool under test might print it.
FAKE_SUMMARY = "Ran 5 tests in 0.001s\\n\\nOK\\n"

# A test whose forked child returns into unittest instead of ending, as a test that forgets
# os._exit does. The child waits until the next directory's run has started and then finishes
# its copy of this run; on its way out it marks that it is done. Both live beside d1.
FORKS = """
    import atexit
    import os
    import pathlib
    import time
    import unittest

    ROOT = pathlib.Path(__file__).resolve().parent.parent


    def wait_for(name):
        deadline = time.monotonic() + 5
        while not (ROOT / name).exists() and time.monotonic() < deadline:
            time.sleep(0.01)


    class Forks(unittest.TestCase):
        def test_forks_and_the_child_returns(self):
            if os.fork() == 0:
                atexit.register((ROOT / "straggler-done").touch)
                wait_for("second-started")
"""

# The next directory: it lets the straggler finish, then ends with status 0 before its failure.
WAITS_THEN_LEAVES = """
    import os
    import pathlib
    import time
    import unittest

    ROOT = pathlib.Path(__file__).resolve().parent.parent


    class Leaves(unittest.TestCase):
        def test_a_waits_for_the_straggler_and_leaves(self):
            (ROOT / "second-started").touch()
            deadline = time.monotonic() + 5
            while not (ROOT / "straggler-done").exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            os._exit(0)

        def test_b_fails(self):
            self.fail("this failure must be seen")
"""

FAILED = "FAILED (exit 1, not successful)\n"
STOPPED = ": ran ?, failures ?, errors ?, skipped ?: FAILED (exit 3, no totals)\n"
DIED = ": ran ?, failures ?, errors ?, skipped ?: FAILED (no totals)\n"


class Script(unittest.TestCase):
    def run_on(self, *directories):
        """The script's exit status and output on throwaway directories d1, d2, ...

        Each argument is one directory, as a mapping from file name to text. The script's
        temporary files go to a directory of their own, which must be empty once it ends.
        """
        self.assertTrue(directories, "the script must be given a directory")
        with tempfile.TemporaryDirectory() as root:
            paths = []
            for number, files in enumerate(directories, start=1):
                directory = pathlib.Path(root, f"d{number}")
                directory.mkdir()
                for name, body in files.items():
                    (directory / name).write_text(
                        textwrap.dedent(body), encoding="utf-8"
                    )
                paths.append(str(directory))
            scratch = pathlib.Path(root, "tmp")
            scratch.mkdir()
            done = subprocess.run(
                ["bash", str(SCRIPT), *paths],
                capture_output=True,
                env=dict(os.environ, PYTHON=sys.executable, TMPDIR=str(scratch)),
                timeout=120,
            )
            left = sorted(path.name for path in scratch.iterdir())
        self.assertEqual(left, [], "the script left temporary files behind")
        return done.returncode, (done.stdout + done.stderr).decode("utf-8", "replace")

    def test_a_directory_whose_tests_pass_exits_0_and_shows_its_totals(self):
        code, output = self.run_on({"test_passes.py": PASSES})
        self.assertEqual(code, 0, output)
        self.assertIn("/d1: ran 2, failures 0, errors 0, skipped 0: ok\n", output)

    def test_a_failing_test_exits_1(self):
        code, output = self.run_on({"test_passes.py": PASSES, "test_fails.py": FAILS})
        self.assertEqual(code, 1, output)
        self.assertIn("/d1: ran 4, failures 1, errors 0, skipped 0: " + FAILED, output)

    def test_a_test_module_that_cannot_be_imported_exits_1(self):
        broken = "import a_module_that_does_not_exist\n"
        code, output = self.run_on({"test_passes.py": PASSES, "test_broken.py": broken})
        self.assertEqual(code, 1, output)
        self.assertIn("/d1: ran 3, failures 0, errors 1, skipped 0: " + FAILED, output)

    def test_an_unexpected_success_exits_1(self):
        succeeds = """
            import unittest


            class Succeeds(unittest.TestCase):
                @unittest.expectedFailure
                def test_was_expected_to_fail(self):
                    pass
        """
        code, output = self.run_on({"test_succeeds.py": succeeds})
        self.assertEqual(code, 1, output)
        totals = "/d1: ran 1, failures 0, errors 0, skipped 0, unexpected successes 1: "
        self.assertIn(totals + FAILED, output)

    def test_a_directory_with_no_test_exits_1(self):
        helper = "def helper():\n    return 1\n"
        code, output = self.run_on({"test_nothing.py": helper})
        self.assertEqual(code, 1, output)
        self.assertIn(
            "/d1: ran 0, failures 0, errors 0, skipped 0: FAILED (no test ran)\n",
            output,
        )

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
            "/d1: ran 2, failures 0, errors 0, skipped 2: FAILED (no test ran)\n",
            output,
        )

    def test_one_passing_test_beside_a_class_level_skip_passes(self):
        # A skip raised by setUpClass is one entry in unittest's skipped list for tests that
        # never started. Taking it from the tests that ran would leave none.
        skips = """
            import unittest


            class SkipsAsAClass(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    raise unittest.SkipTest("the class fixture is absent")

                def test_a(self):
                    self.fail("never runs")

                def test_b(self):
                    self.fail("never runs")
        """
        passes = """
            import unittest


            class Passes(unittest.TestCase):
                def test_passes(self):
                    self.assertEqual(1, 1)
        """
        code, output = self.run_on({"test_passes.py": passes, "test_skips.py": skips})
        self.assertEqual(code, 0, output)
        self.assertIn("/d1: ran 1, failures 0, errors 0, skipped 1: ok\n", output)

    def test_passing_tests_beside_skipped_subtests_pass(self):
        # Each skipped subtest is an entry in unittest's skipped list for the one test that
        # holds it. Taking every entry from the tests that ran would leave none.
        subtests = """
            import unittest


            class Subtests(unittest.TestCase):
                def test_a_passes(self):
                    pass

                def test_b_passes(self):
                    pass

                def test_c_skips_three_subtests(self):
                    for case in range(3):
                        with self.subTest(case=case):
                            self.skipTest("the subtest's fixture is absent")
        """
        code, output = self.run_on({"test_subtests.py": subtests})
        self.assertEqual(code, 0, output)
        self.assertIn("/d1: ran 3, failures 0, errors 0, skipped 3: ok\n", output)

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
        self.assertIn("/d1: ran 3, failures 1, errors 0, skipped 0: " + FAILED, output)

    def test_stderr_written_at_exit_by_a_passing_run_passes(self):
        # Nothing is read from what a run prints, so text after unittest's summary is harmless.
        writes = """
            import atexit
            import sys
            import unittest

            atexit.register(lambda: sys.stderr.write("cleanup done\\n"))


            class Passes(unittest.TestCase):
                def test_passes(self):
                    pass
        """
        code, output = self.run_on({"test_writes.py": writes})
        self.assertEqual(code, 0, output)
        self.assertIn("/d1: ran 1, failures 0, errors 0, skipped 0: ok\n", output)

    def test_unittest_main_called_in_setUpClass_is_not_a_pass(self):
        # unittest.main runs the inner module, prints its summary and exits 0. That stops the
        # outer run before the failing sibling, with a summary as the last thing printed.
        fixture = """
            import unittest


            class A_Fixture(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    unittest.main(module="inner_suite", argv=["inner"])

                def test_never_reached(self):
                    pass
        """
        files = {
            "inner_suite.py": INNER,
            "test_a_fixture.py": fixture,
            "test_b_fails.py": Z_FAILS,
        }
        code, output = self.run_on(files)
        self.assertEqual(code, 1, output)
        self.assertIn("/d1" + STOPPED, output)

    def test_unittest_main_called_in_setUpModule_is_not_a_pass(self):
        fixture = """
            import unittest


            def setUpModule():
                unittest.main(module="inner_suite", argv=["inner"])


            class A_Fixture(unittest.TestCase):
                def test_never_reached(self):
                    pass
        """
        files = {
            "inner_suite.py": INNER,
            "test_a_fixture.py": fixture,
            "test_b_fails.py": Z_FAILS,
        }
        code, output = self.run_on(files)
        self.assertEqual(code, 1, output)
        self.assertIn("/d1" + STOPPED, output)

    def test_a_runner_and_then_sys_exit_0_in_setUpClass_is_not_a_pass(self):
        fixture = """
            import sys
            import unittest

            import inner_suite


            class A_Fixture(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    suite = unittest.defaultTestLoader.loadTestsFromModule(inner_suite)
                    unittest.TextTestRunner().run(suite)
                    sys.exit(0)

                def test_never_reached(self):
                    pass
        """
        files = {
            "inner_suite.py": INNER,
            "test_a_fixture.py": fixture,
            "test_b_fails.py": Z_FAILS,
        }
        code, output = self.run_on(files)
        self.assertEqual(code, 1, output)
        self.assertIn("/d1" + STOPPED, output)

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
        self.assertIn("/d1" + STOPPED, output)

    def test_os_exit_0_in_the_middle_of_a_run_is_not_a_pass(self):
        code, output = self.run_on({"test_leaves.py": LEAVES})
        self.assertEqual(code, 1, output)
        self.assertIn("/d1" + DIED, output)

    def test_exit_0_at_shutdown_does_not_hide_a_failure(self):
        # The hook runs after the record is written and makes the exit status 0, so only the
        # record says that a test failed.
        hides = """
            import atexit
            import os
            import unittest

            atexit.register(os._exit, 0)


            class Fails(unittest.TestCase):
                def test_fails(self):
                    self.fail("this failure must be seen")
        """
        code, output = self.run_on({"test_hides.py": hides})
        self.assertEqual(code, 1, output)
        totals = (
            "/d1: ran 1, failures 1, errors 0, skipped 0: FAILED (not successful)\n"
        )
        self.assertIn(totals, output)

    def test_a_nonzero_exit_after_every_test_passed_is_not_a_pass(self):
        # The record says the run was successful, so only the exit status says otherwise.
        breaks = """
            import atexit
            import os
            import unittest

            atexit.register(os._exit, 7)


            class Passes(unittest.TestCase):
                def test_passes(self):
                    pass
        """
        code, output = self.run_on({"test_breaks.py": breaks})
        self.assertEqual(code, 1, output)
        self.assertIn(
            "/d1: ran 1, failures 0, errors 0, skipped 0: FAILED (exit 7)\n", output
        )

    def test_a_directory_that_fails_before_one_that_passes_exits_1_and_shows_both(self):
        code, output = self.run_on({"test_fails.py": FAILS}, {"test_passes.py": PASSES})
        self.assertEqual(code, 1, output)
        self.assertIn("/d1: ran 2, failures 1, errors 0, skipped 0: " + FAILED, output)
        self.assertIn("/d2: ran 2, failures 0, errors 0, skipped 0: ok\n", output)

    def test_a_run_that_dies_is_not_read_as_the_directory_before_it(self):
        code, output = self.run_on(
            {"test_passes.py": PASSES}, {"test_leaves.py": LEAVES}
        )
        self.assertEqual(code, 1, output)
        self.assertIn("/d1: ran 2, failures 0, errors 0, skipped 0: ok\n", output)
        self.assertIn("/d2" + DIED, output)


    def test_a_forked_straggler_is_not_read_as_the_next_directory(self):
        # The child of d1's test finishes d1's run while d2's run is under way. Its record must
        # not reach d2, whose run dies before its failing test, and it must not be written
        # anywhere else either.
        code, output = self.run_on(
            {"test_forks.py": FORKS}, {"test_leaves.py": WAITS_THEN_LEAVES}
        )
        self.assertEqual(code, 1, output)
        self.assertIn("/d1: ran 1, failures 0, errors 0, skipped 0: ok\n", output)
        self.assertIn("/d2" + DIED, output)
        self.assertIn("a forked copy of the run writes no record", output)


if __name__ == "__main__":
    unittest.main()
