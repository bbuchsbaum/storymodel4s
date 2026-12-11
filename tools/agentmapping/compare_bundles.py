#!/usr/bin/env python3
"""Compare two runs' bundles and tables byte for byte, and say where they differ.

Usage:
    compare_bundles.py A B

A and B are both directories of bundles (`*.bundle.json`, one per participant-session, named
PARTICIPANT_SESSION.bundle.json), or both a run's output directory, as
`tools/preview/run_study.py` writes one: then their `bundles/` are compared, and their
`units.tsv`. One of each is refused. A bundle file that only one side has is a difference, and
so is a table that only one side has.

Two files are the same only when their bytes are. Where they differ, the difference is said
by session and, where it is in a unit, by the unit's number `u`, with the names of what
differs in it: a bundle's top-level fields, or a unit's fields (`narrative`, `referent`,
`extras`, ...); a table row's columns. Nothing is quoted from either side: no unit, prompt or
reply text and no value, only the study's own names for its sessions, unit numbers, and the
names of fields and columns. A field is named only when its name is one of the bundle's or
the table's own (`BUNDLE_FIELDS`, `UNIT_FIELDS`, the table's columns); any other key is said
as "unnamed", as is a session name that is not one the study could have given (a file name,
or a table cell, that is not an identifier).

Exit status: 0 when the two are identical; 1 when they differ (one line per difference on
standard output); 2 for a refusal (A or B is not a directory, or one is a run's output and
the other is not).

`tools/agentmapping/compare_sherlock.py` compares the predictions of two bundle formats, which
legitimately differ in bytes; this command asks whether two runs made the same files.
"""

import argparse
import hashlib
import json
import os
import re
import sys

import bundle_table
import study_bundle

SUFFIX = ".bundle.json"
BUNDLES, TABLE = "bundles", "units.tsv"
# The study's names for participants and sessions (bundle_table's NAME), joined by `_`.
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
UNNAMED = "unnamed"
# The names a difference may give: a v2 bundle's top-level fields, a unit's, a table's columns.
BUNDLE_FIELDS = frozenset(
    ("schema", "provenance", "meaning", "interpretations", "units", "source", "recall")
)
UNIT_FIELDS = frozenset(study_bundle.RESERVED + ("extras",))
COLUMNS = frozenset(name for name, _, _ in bundle_table.COLUMNS)


class LayoutError(ValueError):
    """A and B are not both directories of bundles, nor both runs' outputs."""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def session_name(text):
    """A session's name as it may be said: the study's identifier, or `unnamed`."""
    return text if isinstance(text, str) and NAME.fullmatch(text) else UNNAMED


def difference(session, what, unit=None, fields=()):
    """One difference: the session, the unit number or None, what differs, and where in it."""
    return {"session": session, "unit": unit, "what": what, "fields": list(fields)}


def describe(entry, sides=("A", "B")):
    """One line for a difference. Only identifiers and names of fields appear in it."""
    where = f"session {entry['session']}"
    if entry["unit"] is not None:
        where += f" unit {entry['unit']}"
    what = entry["what"]
    what = what.replace("{A}", sides[0]).replace("{B}", sides[1])
    if entry["fields"]:
        what += ": " + ", ".join(entry["fields"])
    return f"{where}: {what}"


def read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, RecursionError):
        return None


def keyed_units(units):
    """{u: unit} of a bundle's units, or None when they are not keyed by distinct numbers."""
    if not isinstance(units, list):
        return None
    keyed = {}
    for unit in units:
        u = unit.get("u") if isinstance(unit, dict) else None
        if not is_int(u) or u in keyed:
            return None
        keyed[u] = unit
    return keyed


ABSENT = object()


def same(a, b):
    """Whether two parsed JSON values are the same value, kind for kind.

    Python's `==` takes `true` for `1`, and `1` for `1.0`; JSON tells them apart, and so does
    this. A key that one side lacks is never the same as one that holds `null`: compare with
    `ABSENT` for a missing key.
    """
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def field_name(key, known):
    """A field's or column's name as it may be said: one of `known`, or `unnamed`."""
    return key if isinstance(key, str) and key in known else UNNAMED


def changed_keys(a, b, known):
    """The names of the keys whose values differ, one that either side lacks included.

    A key that is not in `known` is said as `unnamed`: a key is chosen by whoever wrote the
    file, and could hold text.
    """
    keys = [k for k in set(a) | set(b) if not same(a.get(k, ABSENT), b.get(k, ABSENT))]
    return sorted({field_name(k, known) for k in keys})


def bundle_differences(session, path_a, path_b):
    """Where two bundle files of one session differ: nothing when their bytes are the same."""
    if sha256_file(path_a) == sha256_file(path_b):
        return []
    a, b = read_json(path_a), read_json(path_b)
    if not (isinstance(a, dict) and isinstance(b, dict)):
        return [difference(session, "bundle differs, and one is not a JSON object")]
    if same(a, b):
        return [difference(session, "bundle differs in its bytes only")]
    found = []
    parts = [k for k in changed_keys(a, b, BUNDLE_FIELDS) if k != "units"]
    units_a, units_b = keyed_units(a.get("units")), keyed_units(b.get("units"))
    if not same(a.get("units", ABSENT), b.get("units", ABSENT)):
        if units_a is None or units_b is None:
            parts.append("units")
        else:
            for u in sorted(set(units_a) | set(units_b)):
                if u not in units_b:
                    found.append(difference(session, "unit only in {A}", u))
                elif u not in units_a:
                    found.append(difference(session, "unit only in {B}", u))
                elif not same(units_a[u], units_b[u]):
                    left, right = units_a[u], units_b[u]
                    fields = (
                        changed_keys(left, right, UNIT_FIELDS)
                        if isinstance(left, dict) and isinstance(right, dict)
                        else []
                    )
                    found.append(difference(session, "unit differs", u, fields))
            # The order of the units both sides have: one that only one side has is said above.
            both = set(units_a) & set(units_b)
            order_a = [unit["u"] for unit in a["units"] if unit["u"] in both]
            if order_a != [unit["u"] for unit in b["units"] if unit["u"] in both]:
                parts.append("units (order)")
    if parts:
        found.insert(0, difference(session, "bundle differs", None, sorted(parts)))
    return found


def bundle_names(directory):
    return sorted(n for n in os.listdir(directory) if n.endswith(SUFFIX))


def compare_directories(a, b):
    """Every difference between two directories of bundles, session by session."""
    names_a, names_b = set(bundle_names(a)), set(bundle_names(b))
    found = []
    for name in sorted(names_a | names_b):
        session = session_name(name[: -len(SUFFIX)])
        if name not in names_b:
            found.append(difference(session, "bundle only in {A}"))
        elif name not in names_a:
            found.append(difference(session, "bundle only in {B}"))
        else:
            found += bundle_differences(
                session, os.path.join(a, name), os.path.join(b, name)
            )
    return found


def row_key(row):
    """(session, u) of a table row, as they may be said."""
    names = (row.get("participant"), row.get("session"))
    named = all(isinstance(n, str) and NAME.fullmatch(n) for n in names)
    session = f"{names[0]}_{names[1]}" if named else UNNAMED
    u = row.get("u")
    return session, u if is_int(u) else None


def compare_tables(a, b):
    """Every difference between two tables of units, row by row: nothing when bytes agree."""
    present = (os.path.isfile(a), os.path.isfile(b))
    if present != (True, True):
        if present == (False, False):
            return []
        side = "{A}" if present[0] else "{B}"
        return [difference("-", f"table only in {side}")]
    if sha256_file(a) == sha256_file(b):
        return []
    try:
        rows_a, rows_b = bundle_table.read_table(a), bundle_table.read_table(b)
    except (bundle_table.TableError, OSError, ValueError, RecursionError):
        return [difference("-", "table differs, and one cannot be read as a table")]
    if rows_a == rows_b:
        return [difference("-", "table differs in its bytes only")]
    keyed_a, keyed_b = {}, {}
    for rows, keyed in ((rows_a, keyed_a), (rows_b, keyed_b)):
        for row in rows:
            keyed.setdefault(row_key(row), []).append(row)
    found = []
    order = sorted(
        set(keyed_a) | set(keyed_b), key=lambda k: (k[0], k[1] is None, k[1] or 0)
    )
    for key in order:
        session, u = key
        left, right = keyed_a.get(key, []), keyed_b.get(key, [])
        if left == right:
            continue
        if not right:
            found.append(difference(session, "table row only in {A}", u))
        elif not left:
            found.append(difference(session, "table row only in {B}", u))
        elif len(left) != len(right):
            found.append(difference(session, "table rows differ in number", u))
        else:
            fields = sorted(
                {k for x, y in zip(left, right) for k in changed_keys(x, y, COLUMNS)}
            )
            found.append(difference(session, "table row differs", u, fields))
    if not found:
        found.append(difference("-", "table rows differ in order"))
    return found


def compare_runs(a, b):
    """Every difference between two runs' outputs: their `bundles/` and their `units.tsv`."""
    found = compare_directories(os.path.join(a, BUNDLES), os.path.join(b, BUNDLES))
    return found + compare_tables(os.path.join(a, TABLE), os.path.join(b, TABLE))


def compare(a, b):
    """Every difference between two runs' outputs, or between two directories of bundles.

    Both must be the one or both the other: a run's output compared as a directory of bundles
    would leave its table out.
    """
    runs = [os.path.isdir(os.path.join(d, BUNDLES)) for d in (a, b)]
    if runs == [True, True]:
        return compare_runs(a, b)
    if runs == [False, False]:
        return compare_directories(a, b)
    raise LayoutError("one of A and B is a run's output and the other is not")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "a", metavar="A", help="a directory of bundles, or a run's output"
    )
    parser.add_argument("b", metavar="B", help="the same, for the other run")
    args = parser.parse_args(argv)
    for directory in (args.a, args.b):
        if not os.path.isdir(directory):
            print("refused: A and B must both be directories", file=sys.stderr)
            return 2
    try:
        found = compare(args.a, args.b)
    except LayoutError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    except OSError as error:
        print(
            f"refused: a file cannot be read ({type(error).__name__})", file=sys.stderr
        )
        return 2
    for entry in found:
        print(describe(entry))
    print(f"differences: {len(found)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
