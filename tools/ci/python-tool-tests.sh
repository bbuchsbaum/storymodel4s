#!/usr/bin/env bash
# Run the Python unit tests of the tools on the delivery path, one directory at a time.
#
# The hosted check (.github/workflows/tools-python.yml) and a local run are the same command:
#
#   bash tools/ci/python-tool-tests.sh
#
# It exits nonzero when a directory has a failing test, when no test in a directory ran (a run
# with no totals did not run), or when a directory's run does not end with its totals.
#
# The tests use the standard library only and need Python 3.10 or later. A test that needs the
# data root or ffmpeg skips itself where that is absent, and a hosted runner has no data root.
# A skipped test is counted, and it does not count as a test that ran.
#
# PYTHON names the interpreter (default python3). Arguments, when given, replace the list of
# directories. Each directory is run on its own with `python -m unittest discover`.
# tools/ci/test_python_tool_tests.py tests this script on throwaway directories, and tools/ci
# is in the list, so the check also checks itself.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
python="${PYTHON:-python3}"
if [ "$#" -gt 0 ]; then
  dirs=("$@")
else
  dirs=(tools/ci tools/agentmapping tools/filmfestival)
fi

# unittest reports on stderr, and a tool under test may print anything on stdout. Both are
# shown, but only stderr is kept for reading the totals.
log="$(mktemp)"
trap 'rm -f "$log"' EXIT

# The count unittest gives for one key of its last line, as in `FAILED (failures=1, skipped=2)`.
# The key must follow `(` or `, `, so that `failures` does not read `expected failures`.
# sed runs in the C locale throughout, because BSD sed refuses bytes that are not valid text.
count() { LC_ALL=C sed -n -E "s/^.*(\\(|, )$1=([0-9]+).*$/\\2/p" <<<"$2"; }

version="$("$python" --version)"
echo "$version"
totals=""
failed=""
for dir in "${dirs[@]}"; do
  echo "== $dir"
  status=0
  # PYTHON_COLORS=0 keeps the totals plain where FORCE_COLOR would colour them (Python 3.14).
  { PYTHON_COLORS=0 "$python" -m unittest discover -s "$dir" -p 'test_*.py' 2>&1 1>&3 \
    | tee "$log"; } 3>&1 || status=$?
  # The totals are the end of what unittest wrote: the `Ran` line, a blank line, the verdict.
  # A summary anywhere else came from a test, or from a runner inside one, and a run that
  # stopped before its own summary (sys.exit or os._exit in a test) has no totals.
  ran="$(tail -n 3 "$log" | LC_ALL=C sed -n -E '1s/^Ran ([0-9]+) tests? in [0-9.]+s$/\1/p')"
  verdict="$(tail -n 1 "$log" | LC_ALL=C sed -n -E '/^(OK|FAILED|NO TESTS RAN)( \(.*\))?$/p')"
  failures="$(count failures "$verdict")"
  errors="$(count errors "$verdict")"
  skipped="$(count skipped "$verdict")"
  if [ -n "$verdict" ]; then
    # unittest names a key only when its count is not zero.
    failures="${failures:-0}" errors="${errors:-0}" skipped="${skipped:-0}"
  fi
  why=""
  if [ "$status" -ne 0 ]; then
    why="exit $status"
  fi
  if [ -z "$ran" ] || [ -z "$verdict" ]; then
    why="${why:+$why, }no totals"
  elif [ "$((ran - skipped))" -le 0 ]; then
    why="${why:+$why, }no test ran"
  elif [ "$status" -eq 0 ] && [ "${verdict%% *}" != OK ]; then
    why="unittest exited 0 but reported: $verdict"
  fi
  line="$dir: ran ${ran:-?}, failures ${failures:-?}, errors ${errors:-?}, skipped ${skipped:-?}"
  if [ -z "$why" ]; then
    line="$line: ok"
  else
    line="$line: FAILED ($why)"
    failed="${failed:+$failed }$dir"
  fi
  totals="$totals$line"$'\n'
done

echo "== totals ($version)"
printf '%s' "$totals"
if [ -n "$failed" ]; then
  echo "Python tool tests FAILED in: $failed"
  exit 1
fi
echo "Python tool tests passed."
