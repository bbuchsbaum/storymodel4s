"""Run one directory's unittest discovery and record what the result object says.

python-tool-tests.sh runs this once for each directory:

    python tools/ci/unittest_dir.py DIRECTORY RESULT_FILE

A directory passes on what unittest's result object says, never on what the run printed or on
an exit status of 0 alone. A test can print a summary of its own, and it can end the process
with status 0, so neither is evidence of a pass. unittest runs here with exit=False: an exit
that reaches this file came from a test or a fixture, and it is a failure.

The numbers are written to RESULT_FILE as the last act, and only by the process that started
the run. A process that dies first, as with os._exit in a test, leaves the file as the script
made it, empty, and the script reports "no totals". A test that forks and whose child returns
into unittest instead of ending would otherwise write a second record, possibly after the
script has moved on; the child writes none, and the script gives each directory a new file. The
remaining limit is deliberate forgery: a test that writes RESULT_FILE itself and then ends the
process is believed.

Exit status: 0 when unittest was successful, 1 when it was not, 2 for wrong arguments, and 3
when an exception or an exit stopped the run.
"""

import os
import sys
import unittest

PATTERN = "test_*.py"


def executed(result):
    """How many tests started and were not skipped.

    unittest counts a test skipped in its body or by a decorator in both testsRun and skipped. A
    skip raised by setUpClass or setUpModule adds one entry to skipped for a class or module
    whose tests never started, so it is not taken from testsRun here. A skipped subtest is an
    entry for its parent test, which counts once however many of its subtests skipped.
    """
    started = {
        id(getattr(test, "test_case", test))
        for test, _ in result.skipped
        if isinstance(test, unittest.TestCase)
    }
    return result.testsRun - len(started)


def main():
    if len(sys.argv) != 3:
        sys.stderr.write("usage: unittest_dir.py DIRECTORY RESULT_FILE\n")
        return 2
    directory, result_file = sys.argv[1], sys.argv[2]
    # Give the tests what `python -m unittest discover` gives them: its arguments, and the
    # working directory, not this file's directory, first on the import path.
    sys.argv = ["python -m unittest", "discover", "-s", directory, "-p", PATTERN]
    here = os.path.dirname(os.path.abspath(__file__))
    if sys.path and os.path.abspath(sys.path[0]) == here:
        sys.path[0] = os.getcwd()
    owner = os.getpid()
    try:
        program = unittest.main(module=None, exit=False)
    except BaseException as stop:
        sys.stderr.write(f"{directory}: the run was stopped by {stop!r}\n")
        return 3
    if os.getpid() != owner:
        sys.stderr.write(f"{directory}: a forked copy of the run writes no record\n")
        return 3
    result = program.result
    successful = result.wasSuccessful()
    record = (
        f"ran={result.testsRun} executed={executed(result)}"
        f" failures={len(result.failures)} errors={len(result.errors)}"
        f" skipped={len(result.skipped)} unexpected={len(result.unexpectedSuccesses)}"
        f" successful={'yes' if successful else 'no'}\n"
    )
    with open(result_file, "w", encoding="ascii") as handle:
        handle.write(record)
    return 0 if successful else 1


if __name__ == "__main__":
    sys.exit(main())
