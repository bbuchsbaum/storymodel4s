#!/usr/bin/env bash
# Run the Python unit tests of the tools on the delivery path, one directory at a time.
#
# The hosted check (.github/workflows/tools-python.yml) and a local run are the same command:
#
#   bash tools/ci/python-tool-tests.sh
#
# It exits nonzero when a directory has a failing test, when no test in a directory ran (a run
# with no totals did not run), or when a directory's totals cannot be read.
#
# The tests use the standard library only and need Python 3.10 or later. A test that needs the
# data root or ffmpeg skips itself where that is absent, and a hosted runner has no data root.
# A skipped test is counted, and it does not count as a test that ran.
#
# PYTHON names the interpreter (default python3). Arguments, when given, replace the list of
# directories. Each directory is run on its own with `python -m unittest discover`.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
python="${PYTHON:-python3}"
if [ "$#" -gt 0 ]; then
  dirs=("$@")
else
  dirs=(tools/agentmapping tools/filmfestival)
fi

# unittest reports on stderr, and a tool under test may print anything on stdout. Both are
# shown, but only stderr is kept for reading the totals, and the last matching line is read.
log="$(mktemp)"
trap 'rm -f "$log"' EXIT

# The count unittest gives for one key of its last line, as in `FAILED (failures=1, skipped=2)`.
# The key must follow `(` or `, `, so that `failures` does not read `expected failures`.
count() { sed -n -E "s/^.*(\\(|, )$1=([0-9]+).*$/\\2/p" <<<"$2"; }

version="$("$python" --version)"
echo "$version"
totals=""
failed=""
for dir in "${dirs[@]}"; do
  echo "== $dir"
  status=0
  { "$python" -m unittest discover -s "$dir" -p 'test_*.py' 2>&1 1>&3 | tee "$log"; } 3>&1 \
    || status=$?
  ran="$(sed -n -E 's/^Ran ([0-9]+) tests? in [0-9.]+s$/\1/p' "$log" | tail -n 1)"
  verdict="$(sed -n -E '/^(OK|FAILED|NO TESTS RAN)( \(.*\))?$/p' "$log" | tail -n 1)"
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
