#!/usr/bin/env bash
# Run the Python unit tests of the tools on the delivery path, one directory at a time.
#
# The hosted check (.github/workflows/tools-python.yml) and a local run are the same command:
#
#   bash tools/ci/python-tool-tests.sh
#
# A directory passes when all four hold: its run exits 0, the run leaves a complete result
# record, unittest's result object says it was successful, and at least one test ran that was
# not skipped (a run with no totals did not run). The script exits nonzero if any directory
# does not pass.
#
# Nothing is decided from what a run prints. tools/ci/unittest_dir.py runs unittest's discovery
# for one directory and writes the result object's numbers to a new file this script gives it
# for that directory alone; a test can print a summary, end the process or fork, and none of
# these produces that record. A test that writes the record itself is the limit of this, and is
# not guarded against.
#
# The tests use the standard library only and need Python 3.10 or later. A test that needs the
# data root or ffmpeg skips itself where that is absent, and a hosted runner has no data root.
#
# PYTHON names the interpreter (default python3). Arguments, when given, replace the list of
# directories. tools/ci/test_python_tool_tests.py tests this script on throwaway directories,
# and tools/ci is in the list, so the check also checks itself.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$here/../.."
python="${PYTHON:-python3}"
if [ "$#" -gt 0 ]; then
  dirs=("$@")
else
  dirs=(tools/ci tools/agentmapping tools/filmfestival tools/preview tools/source_cast)
fi

# The one line unittest_dir.py writes. Anything else in the file, or nothing, is "no totals".
record='^ran=([0-9]+) executed=([0-9]+) failures=([0-9]+) errors=([0-9]+) skipped=([0-9]+)'
record="$record unexpected=([0-9]+) successful=(yes|no)\$"
result=""
trap 'rm -f "$result"' EXIT

version="$("$python" --version)"
echo "$version"
totals=""
failed=""
for dir in "${dirs[@]}"; do
  # A run may end without a newline, so each heading starts after a blank line.
  printf '\n== %s\n' "$dir"
  # A new, empty file for each directory, removed once read. A run that dies leaves it empty,
  # and a process left over from an earlier directory holds only that directory's path, so
  # neither can be read as this directory's record.
  result="$(mktemp "${TMPDIR:-/tmp}/python-tool-tests.XXXXXX")"
  status=0
  "$python" "$here/unittest_dir.py" "$dir" "$result" 2>&1 || status=$?
  why=""
  if [ "$status" -ne 0 ]; then
    why="exit $status"
  fi
  if [[ "$(cat "$result")" =~ $record ]]; then
    ran="${BASH_REMATCH[1]}" executed="${BASH_REMATCH[2]}" failures="${BASH_REMATCH[3]}"
    errors="${BASH_REMATCH[4]}" skipped="${BASH_REMATCH[5]}" unexpected="${BASH_REMATCH[6]}"
    successful="${BASH_REMATCH[7]}"
    line="$dir: ran $ran, failures $failures, errors $errors, skipped $skipped"
    if [ "$unexpected" -ne 0 ]; then
      line="$line, unexpected successes $unexpected"
    fi
    if [ "$successful" != yes ]; then
      why="${why:+$why, }not successful"
    elif [ "$executed" -le 0 ]; then
      why="${why:+$why, }no test ran"
    fi
  else
    line="$dir: ran ?, failures ?, errors ?, skipped ?"
    why="${why:+$why, }no totals"
  fi
  if [ -z "$why" ]; then
    line="$line: ok"
  else
    line="$line: FAILED ($why)"
    failed="${failed:+$failed }$dir"
  fi
  rm -f "$result"
  totals="$totals$line"$'\n'
done

printf '\n== totals (%s)\n' "$version"
printf '%s' "$totals"
if [ -n "$failed" ]; then
  echo "Python tool tests FAILED in: $failed"
  exit 1
fi
echo "Python tool tests passed."
