"""Tests for make_pack.py on the committed synthetic export and cache.

Run from the repository root: python3 -m unittest discover -s tools/preview -p 'test_*.py'

No sbt is run, no model is called and no network is used. Each test builds a pack in a
temporary directory from a copy of the committed synthetic export and cache under
`pipeline/src/test/resources/agentmapping/run-export` (its `ADMISSION.txt` covers the text):
one session, three units in two chunks, the second chunk asked twice. No other text is added.
A second participant, where a test needs one, is that session again under another name, with
an invented identifier on a line of its own in each prompt, so that its prompts key to
records of their own (`Workspace.add_session`). Such a session is one the Python checks take;
the Scala reader would refuse its prompts, and no test runs that.

The command is run in this process, so that what it opens can be watched: an audit hook
records every file the process opens and every directory it lists while a build is watched.
That is how "never opened" is tested, beside builds from an export whose excluded file is
absent or cannot be read. `CommandLine` runs the script as typed.

Whether `run_study.py` takes a pack is asked of `run_study.py`: its own checks are called on
the pack, and the command itself is run on it with `false` standing in for sbt.
"""

import contextlib
import hashlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import unittest.mock

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

import make_pack  # noqa: E402

run_study, client = make_pack.run_study, make_pack.client

FIXTURE = REPO / "pipeline/src/test/resources/agentmapping/run-export"
MODEL = "synthetic-model"
SESSION_FILE = "session-0.json"
# How many tries the committed cache holds for each chunk.
TRIES = (1, 2)
# Invented identifiers, planted where study text is. None may reach what the command prints
# or its receipt, and none of an excluded session's may reach the pack.
MARKED = "Beacon-"
SYSTEM_MARKER, PROMPT_MARKER = MARKED + "System-2f9a", MARKED + "Prompt-7c41"
REPLY_MARKER, UNIT_MARKER = MARKED + "Reply-b0d3", MARKED + "Unit-e685"
SEALED_MARKER = MARKED + "Sealed-41aa"
RECEIPT_KEYS = "schema model condition from export sessions excludedSessions prompts"
RECEIPT_KEYS += " promptsWithoutRecording recordsCopied kept excluded absentExclusionsAllowed"


class Watch:
    """The files this process opened and the directories it listed while `on` was set."""

    on = False
    opened, listed = [], []

    @classmethod
    def start(cls):
        cls.opened, cls.listed, cls.on = [], [], True

    @classmethod
    def stop(cls):
        cls.on = False


def _audit(event, arguments):
    if not Watch.on or not arguments:
        return
    if not isinstance(arguments[0], (str, bytes, os.PathLike)):
        return
    if event == "open":
        Watch.opened.append(os.fsdecode(arguments[0]))
    elif event in ("os.listdir", "os.scandir"):
        Watch.listed.append(os.fsdecode(arguments[0]))


sys.addaudithook(_audit)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def read_json(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def write_json(path, doc):
    pathlib.Path(path).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


def asked(index, prompt, attempt):
    """What try `attempt` of a prompt sends: the prompt, and from the second try the suffix."""
    if attempt == 0:
        return prompt
    return prompt + index["retrySuffix"].replace("{attempt}", str(attempt))


def record_name(index, prompt, attempt):
    key = client.cache_key(
        index["model"], index["system"], asked(index, prompt, attempt)
    )
    return key + ".json"


def tree(directory):
    """{a file's path under the directory: its bytes}, and each directory's path with None.

    A file that cannot be read, as a test makes one, is given by its mode and size instead,
    so a tree that holds one can still be compared before and after a build.
    """
    found = {}
    for path in sorted(pathlib.Path(directory).rglob("*")):
        name = str(path.relative_to(directory))
        if not path.is_file():
            found[name] = None
            continue
        try:
            found[name] = path.read_bytes()
        except PermissionError:
            held = path.stat()
            found[name] = ("unreadable", held.st_mode, held.st_size)
    return found


class Done:
    def __init__(self, code, out, err):
        self.code, self.out, self.err = code, out, err


class Workspace:
    """A temporary directory holding a copy of the committed export and cache, and no pack.

    The directory's name holds a space, so every path the command handles holds one.
    """

    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix="make pack ")
        self.root = pathlib.Path(self.temp.name).resolve()
        self.export, self.cache = self.root / "export", self.root / "cache"
        shutil.copytree(FIXTURE / "export", self.export)
        shutil.copytree(FIXTURE / "cache", self.cache)
        self.pack, self.partial = self.root / "pack", self.root / "pack.partial"

    def close(self):
        for path in self.root.rglob("*"):
            if not path.is_symlink():
                path.chmod(0o755 if path.is_dir() else 0o644)
        self.temp.cleanup()

    def index(self):
        return read_json(self.export / "index.json")

    def edit(self, name, change):
        """Change one JSON file of the export in place."""
        doc = read_json(self.export / name)
        change(doc)
        write_json(self.export / name, doc)

    def chunks(self, file=SESSION_FILE):
        return read_json(self.export / file)["chunks"]

    def name(self, chunk, attempt, file=SESSION_FILE):
        """The cache file name of one try of one chunk."""
        return record_name(self.index(), self.chunks(file)[chunk]["prompt"], attempt)

    def record(self, chunk, attempt, file=SESSION_FILE):
        return self.cache / self.name(chunk, attempt, file)

    def keyed(self, file=SESSION_FILE):
        """The names of the records the committed cache holds for a session's prompts."""
        return sorted(
            self.name(chunk, attempt, file)
            for chunk, tries in enumerate(TRIES)
            for attempt in range(tries)
        )

    def add_session(self, participant, marker):
        """Add the committed session again as another participant's: (its file, its records).

        With a marker, each prompt ends in it on a line of its own and each unit's text ends
        in it, and the replies are recorded under the new prompts' keys with the marker at
        their head. With no marker the prompts, and so the records, are the first session's.
        """
        index = self.index()
        first = index["sessions"][0]
        session = read_json(self.export / first["file"])
        name = f"session-{len(index['sessions'])}.json"
        session["participant"] = participant
        records = []
        for chunk, tries in zip(session["chunks"], TRIES):
            old = chunk["prompt"]
            chunk["prompt"] = old + ("\n" + marker if marker else "")
            for attempt in range(tries):
                record = read_json(self.cache / record_name(index, old, attempt))
                record["promptSha"] = sha(asked(index, chunk["prompt"], attempt))
                record["result"] = (marker + "\n" if marker else "") + record["result"]
                records.append(record_name(index, chunk["prompt"], attempt))
                write_json(self.cache / records[-1], record)
        for unit in session["units"]:
            unit["text"] += " " + marker if marker else ""
        write_json(self.export / name, session)
        entry = dict(first, participant=participant, file=name)
        entry["promptSha256"] = [sha(chunk["prompt"]) for chunk in session["chunks"]]
        index["sessions"].append(entry)
        write_json(self.export / "index.json", index)
        return name, sorted(records)

    def mark(self):
        """Plant a marker in the system prompt, every prompt, every reply and every unit.

        The index's hashes and the cache's keys are made again, so the export and the cache
        are still ones the command takes.
        """
        old_index = self.index()
        index = self.index()
        index["system"] += "\n" + SYSTEM_MARKER
        index["systemSha256"] = sha(index["system"])
        (entry,) = index["sessions"]
        session = read_json(self.export / entry["file"])
        for unit in session["units"]:
            unit["text"] += " " + UNIT_MARKER
        for chunk, tries in zip(session["chunks"], TRIES):
            old = chunk["prompt"]
            chunk["prompt"] = old + "\n" + PROMPT_MARKER
            for attempt in range(tries):
                path = self.cache / record_name(old_index, old, attempt)
                record = read_json(path)
                os.remove(path)
                record["systemSha"] = index["systemSha256"]
                record["promptSha"] = sha(asked(index, chunk["prompt"], attempt))
                record["result"] = REPLY_MARKER + "\n" + record["result"]
                target = record_name(index, chunk["prompt"], attempt)
                write_json(self.cache / target, record)
        entry["promptSha256"] = [sha(chunk["prompt"]) for chunk in session["chunks"]]
        write_json(self.export / entry["file"], session)
        write_json(self.export / "index.json", index)

    def run(self, *extra, pack=None, watch=False):
        """Run the command in this process: its exit status and what it printed."""
        argv = [str(self.export), str(self.cache), str(pack or self.pack), *extra]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if watch:
                Watch.start()
            try:
                code = make_pack.main(argv)
            except SystemExit as stopped:
                code = stopped.code
            finally:
                Watch.stop()
        return Done(code, out.getvalue(), err.getvalue())

    def receipt(self, pack=None):
        return read_json((pack or self.pack) / "pack-receipt.json")

    def packed(self, pack=None):
        """The names in the pack's cache."""
        return sorted(path.name for path in ((pack or self.pack) / "cache").iterdir())

    def exported(self, pack=None):
        """The paths under the pack's export."""
        return sorted(tree((pack or self.pack) / "export"))


class Case(unittest.TestCase):
    """One workspace for each test."""

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.close)

    def assertRefused(self, why, *extra):
        """Exit 2 with one line saying why, nothing printed, and nothing written anywhere."""
        before = tree(self.ws.root)
        done = self.ws.run(*extra)
        found = (done.code, done.err, done.out, tree(self.ws.root) == before)
        self.assertEqual(found, (2, f"refused: {why}\n", "", True))

    def assertBuilt(self, *extra):
        done = self.ws.run(*extra)
        self.assertEqual((done.code, done.err), (0, ""))
        return done

    def counts(self, done):
        """The counts of the first line the command printed."""
        return done.out.splitlines()[0]


class Scenario(unittest.TestCase):
    """One build shared by a class's tests, each of which asserts one thing about it."""

    arguments = ()

    @classmethod
    def prepare(cls, ws):
        pass

    @classmethod
    def setUpClass(cls):
        cls.ws = Workspace()
        cls.addClassCleanup(cls.ws.close)
        cls.prepare(cls.ws)
        cls.before = tree(cls.ws.root)
        cls.done = cls.ws.run(*cls.arguments, watch=True)
        cls.opened, cls.listed = list(Watch.opened), list(Watch.listed)


class FromTheCommittedFixture(Scenario):
    """The committed export and cache, with no option."""

    def test_it_exits_0_and_says_nothing_on_standard_error(self):
        self.assertEqual((self.done.code, self.done.err), (0, ""))

    def test_it_prints_the_counts_the_receipts_checksum_and_the_pack_and_no_more(self):
        expected = [
            "pack: sessions=1 excluded=0 prompts=2 unrecorded=0 records=3",
            f"receipt: sha256={file_sha(self.ws.pack / 'pack-receipt.json')}",
            f"done: pack={self.ws.pack}",
        ]
        self.assertEqual(self.done.out.splitlines(), expected)

    def test_the_pack_holds_the_export_the_cache_and_the_receipt_only(self):
        found = sorted(path.name for path in self.ws.pack.iterdir())
        self.assertEqual(found, ["cache", "export", "pack-receipt.json"])

    def test_the_packs_export_is_the_export_byte_for_byte(self):
        self.assertEqual(tree(self.ws.pack / "export"), tree(FIXTURE / "export"))

    def test_the_packs_cache_holds_the_three_records_the_prompts_key_to(self):
        self.assertEqual(self.ws.packed(), self.ws.keyed())

    def test_each_record_is_copied_byte_for_byte(self):
        self.assertEqual(tree(self.ws.pack / "cache"), tree(FIXTURE / "cache"))

    def test_the_export_and_the_cache_it_was_made_from_are_left_as_they_were(self):
        after = tree(self.ws.root)
        left = {name: raw for name, raw in after.items() if not name.startswith("pack")}
        self.assertEqual(left, self.before)

    def test_no_partial_directory_is_left(self):
        self.assertFalse(self.ws.partial.exists())

    def test_the_receipt_is_this(self):
        index_sha = file_sha(FIXTURE / "export/index.json")
        expected = {
            "schema": "storymodel4s.preview.pack-receipt/v1",
            "model": MODEL,
            "condition": "run-export-test",
            "from": {
                "schema": "storymodel4s.agentmapping.study-export/v2",
                "indexSha256": index_sha,
                "sessions": 1,
            },
            "export": {
                "indexSha256": index_sha,
                "sourceSha256": file_sha(FIXTURE / "export/source.csv"),
                "partsSha256": file_sha(FIXTURE / "export/parts.json"),
                "clockSha256": None,
                "manifest": "copied",
            },
            "sessions": 1,
            "excludedSessions": 0,
            "prompts": 2,
            "promptsWithoutRecording": 0,
            "recordsCopied": 3,
            "kept": [
                {
                    "participant": "synthetic",
                    "session": "trial",
                    "prompts": 2,
                    "promptsWithoutRecording": 0,
                }
            ],
            "excluded": [],
            "absentExclusionsAllowed": [],
        }
        self.assertEqual(self.ws.receipt(), expected)

    def test_the_receipt_holds_these_fields_in_this_order_and_no_time(self):
        self.assertEqual(list(self.ws.receipt()), RECEIPT_KEYS.split())

    def test_the_source_cache_was_never_listed(self):
        self.assertNotIn(str(self.ws.cache), self.listed)

    def test_run_studys_check_of_an_export_takes_the_packs(self):
        index, index_sha, sessions, attempts, _ = run_study.read_export(
            str(self.ws.pack / "export")
        )
        found = (index["model"], index_sha, len(sessions), attempts)
        expected = (MODEL, file_sha(FIXTURE / "export/index.json"), 1, 3)
        self.assertEqual(found, expected)

    def test_run_studys_check_of_the_source_and_the_manifest_takes_the_packs(self):
        export = str(self.ws.pack / "export")
        index = run_study.read_export(export)[0]
        expected = {
            "source.csv": index["sourceSha256"],
            "parts.json": index["partsSha256"],
        }
        self.assertEqual(run_study.read_source(export, index), expected)

    def test_run_studys_check_of_a_cache_takes_the_packs(self):
        self.assertIsNone(run_study.check_cache(str(self.ws.pack / "cache")))

    def test_run_study_counts_every_prompt_of_the_pack_recorded_the_retry_included(
        self,
    ):
        export, cache = str(self.ws.pack / "export"), str(self.ws.pack / "cache")
        index, _, sessions, attempts, suffix = run_study.read_export(export)
        found = run_study.recorded_chunks(index, sessions, attempts, suffix, cache)
        self.assertEqual(found, [[(1, True), (2, True)]])

    @unittest.skipUnless(shutil.which("false"), "needs the `false` command")
    def test_run_study_itself_takes_the_pack_counts_it_and_goes_on_to_start_sbt(self):
        """The command is run as typed, with `false` in place of sbt.

        It refuses a pack before it prints its counts, and it starts sbt after: so the counts
        on its first line and the failure of `false` on its last say the pack was taken, its
        receipt at the top included.
        """
        # OUT is made away from the workspace: run_study.py leaves `OUT.partial` after sbt
        # fails, and the workspace is compared with what it held before the build.
        away = tempfile.TemporaryDirectory(prefix="run study ")
        self.addCleanup(away.cleanup)
        out = pathlib.Path(away.name) / "out"
        argv = [sys.executable, str(HERE / "run_study.py"), str(self.ws.pack), str(out)]
        argv += ["--offline", "--sbt", shutil.which("false")]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run(
            argv, env=env, capture_output=True, text=True, timeout=300
        )
        said = (
            done.returncode,
            done.stdout.splitlines()[0],
            done.stderr.startswith("failed: sbt exited 1; "),
        )
        counts = f"pack: sessions=1 prompts=2 recorded=2 missing=0 model={MODEL}"
        self.assertEqual(said, (3, counts, True))


class Deterministic(Case):
    def test_two_builds_from_the_same_inputs_write_the_same_receipt_bytes(self):
        other = self.ws.root / "other"
        self.ws.run()
        self.ws.run(pack=other)
        first = (self.ws.pack / "pack-receipt.json").read_bytes()
        self.assertEqual(first, (other / "pack-receipt.json").read_bytes())

    def test_two_builds_from_the_same_inputs_write_the_same_pack(self):
        other = self.ws.root / "other"
        self.ws.add_session("sealed", SEALED_MARKER)
        self.ws.run("--exclude-participant", "sealed")
        self.ws.run("--exclude-participant", "sealed", pack=other)
        self.assertEqual(tree(self.ws.pack), tree(other))

    def test_the_receipt_names_no_directory_of_the_build(self):
        self.ws.run()
        text = (self.ws.pack / "pack-receipt.json").read_text()
        named = [word in text for word in (self.ws.root.name, "pack.partial", os.sep)]
        # The two schemas hold the only separators: `.../v1` and `.../v2`.
        self.assertEqual((named, text.count(os.sep)), ([False, False, True], 2))

    def test_the_order_of_the_excluded_ids_and_a_repeated_one_do_not_change_the_pack(
        self,
    ):
        other = self.ws.root / "other"
        self.ws.add_session("sealed", SEALED_MARKER)
        allow = ("--allow-absent-exclusion", "none")
        first = self.ws.run(
            "--exclude-participant", "sealed", "--exclude-participant", "none", *allow
        )
        ids = ["none", "sealed", "none"]
        again = [word for i in ids for word in ("--exclude-participant", i)]
        second = self.ws.run(*again, *allow, *allow, pack=other)
        found = ((first.code, second.code), tree(self.ws.pack) == tree(other))
        self.assertEqual(found, ((0, 0), True))


class AnExcludedParticipant(Scenario):
    """Two participants; the second is excluded, and so is an ID that no session has, which
    is allowed to be absent.

    The excluded session's prompts, unit texts and recorded replies hold a marker, and its
    records are in the cache beside the kept session's.
    """

    arguments = (
        "--exclude-participant",
        "sealed",
        "--exclude-participant",
        "nobody",
        "--allow-absent-exclusion",
        "nobody",
    )

    @classmethod
    def prepare(cls, ws):
        cls.source_index = ws.index()
        cls.file, cls.records = ws.add_session("sealed", SEALED_MARKER)
        cls.whole_index = ws.index()

    def test_it_exits_0_and_says_nothing_on_standard_error(self):
        self.assertEqual((self.done.code, self.done.err), (0, ""))

    def test_it_prints_the_counts_and_how_many_sessions_each_id_excluded(self):
        expected = [
            "pack: sessions=1 excluded=1 prompts=2 unrecorded=0 records=3",
            "excluded: nobody=0 sealed=1",
        ]
        self.assertEqual(self.done.out.splitlines()[:2], expected)

    def test_the_written_index_omits_the_excluded_session(self):
        listed = read_json(self.ws.pack / "export/index.json")["sessions"]
        named = [(entry["participant"], entry["file"]) for entry in listed]
        self.assertEqual(named, [("synthetic", SESSION_FILE)])

    def test_the_written_index_is_the_exports_with_that_entry_out_and_nothing_else(
        self,
    ):
        expected = dict(self.whole_index)
        expected["sessions"] = self.whole_index["sessions"][:1]
        written = read_json(self.ws.pack / "export/index.json")
        self.assertEqual((written, list(written)), (expected, list(self.whole_index)))

    def test_the_written_index_still_records_the_whole_studys_manifest_hash(self):
        written = read_json(self.ws.pack / "export/index.json")
        self.assertEqual(
            written["manifestSha256"], file_sha(FIXTURE / "export/manifest.json")
        )

    def test_the_pack_holds_no_file_of_the_excluded_session_and_no_manifest(self):
        expected = ["index.json", "parts.json", SESSION_FILE, "source.csv"]
        self.assertEqual(self.ws.exported(), expected)

    def test_the_excluded_sessions_file_was_never_opened(self):
        self.assertNotIn(str(self.ws.export / self.file), self.opened)

    def test_the_kept_sessions_file_was_opened_so_the_watch_sees_an_opened_file(self):
        self.assertIn(str(self.ws.export / SESSION_FILE), self.opened)

    def test_the_exports_manifest_was_never_opened(self):
        self.assertNotIn(str(self.ws.export / "manifest.json"), self.opened)

    def test_the_excluded_sessions_records_are_in_the_cache_under_other_names(self):
        held = sorted(path.name for path in self.ws.cache.iterdir())
        both = sorted(self.records + self.ws.keyed())
        self.assertEqual((held, len(set(both))), (both, 6))

    def test_the_excluded_sessions_records_are_not_copied(self):
        self.assertEqual(self.ws.packed(), self.ws.keyed())

    def test_the_excluded_sessions_records_were_never_opened(self):
        opened = [
            name for name in self.records if str(self.ws.cache / name) in self.opened
        ]
        self.assertEqual(opened, [])

    def test_the_kept_sessions_records_were_opened_so_the_watch_sees_a_record(self):
        kept = self.ws.keyed()
        opened = [name for name in kept if str(self.ws.cache / name) in self.opened]
        self.assertEqual(opened, kept)

    def test_the_source_cache_was_never_listed(self):
        self.assertNotIn(str(self.ws.cache), self.listed)

    def test_the_excluded_sessions_marker_is_in_what_the_pack_was_made_from(self):
        held = [
            SEALED_MARKER.encode() in (self.ws.export / self.file).read_bytes(),
            SEALED_MARKER.encode() in (self.ws.cache / self.records[0]).read_bytes(),
        ]
        self.assertEqual(held, [True, True])

    def test_no_file_of_the_pack_holds_the_excluded_sessions_marker(self):
        holding = [
            name
            for name, raw in tree(self.ws.pack).items()
            if raw is not None and SEALED_MARKER.encode() in raw
        ]
        self.assertEqual(holding, [])

    def test_the_receipt_counts_the_kept_and_the_excluded_sessions(self):
        receipt = self.ws.receipt()
        found = [receipt[key] for key in ("sessions", "excludedSessions", "prompts")]
        self.assertEqual(found + [receipt["from"]["sessions"]], [1, 1, 2, 2])

    def test_the_receipt_names_each_excluded_id_and_how_many_sessions_it_excluded(self):
        expected = [
            {"participant": "nobody", "sessions": 0},
            {"participant": "sealed", "sessions": 1},
        ]
        self.assertEqual(self.ws.receipt()["excluded"], expected)

    def test_the_receipt_names_the_id_that_was_allowed_to_be_absent(self):
        self.assertEqual(self.ws.receipt()["absentExclusionsAllowed"], ["nobody"])

    def test_the_receipt_names_the_kept_session_only(self):
        kept = [(s["participant"], s["session"]) for s in self.ws.receipt()["kept"]]
        self.assertEqual(kept, [("synthetic", "trial")])

    def test_the_receipt_gives_the_checksum_of_the_index_it_was_made_from_and_of_its_own(
        self,
    ):
        receipt = self.ws.receipt()
        found = (receipt["from"]["indexSha256"], receipt["export"]["indexSha256"])
        expected = (
            file_sha(self.ws.export / "index.json"),
            file_sha(self.ws.pack / "export/index.json"),
        )
        self.assertEqual((found, found[0] != found[1]), (expected, True))

    def test_the_receipt_says_the_manifest_was_left_out(self):
        self.assertEqual(self.ws.receipt()["export"]["manifest"], "left-out")

    def test_run_study_takes_the_pack_and_counts_the_kept_sessions_prompts_recorded(
        self,
    ):
        export, cache = str(self.ws.pack / "export"), str(self.ws.pack / "cache")
        index, _, sessions, attempts, suffix = run_study.read_export(export)
        run_study.read_source(export, index)
        run_study.check_cache(cache)
        found = run_study.recorded_chunks(index, sessions, attempts, suffix, cache)
        self.assertEqual(found, [[(1, True), (2, True)]])


class ExcludedFilesThatCannotBeRead(Case):
    """An excluded session's files are not needed: the pack is built without them."""

    def setUp(self):
        super().setUp()
        self.file, self.records = self.ws.add_session("sealed", SEALED_MARKER)
        self.exclude = ("--exclude-participant", "sealed")

    def test_the_pack_is_built_though_the_excluded_sessions_file_is_absent(self):
        os.remove(self.ws.export / self.file)
        done = self.assertBuilt(*self.exclude)
        self.assertEqual(
            self.counts(done),
            "pack: sessions=1 excluded=1 prompts=2 unrecorded=0 records=3",
        )

    def test_the_same_export_is_refused_when_that_participant_is_not_excluded(self):
        os.remove(self.ws.export / self.file)
        self.assertRefused(f"cannot copy {self.file} into the pack (FileNotFoundError)")

    @unittest.skipIf(os.geteuid() == 0, "the superuser can read any file")
    def test_the_pack_is_built_though_the_excluded_sessions_file_cannot_be_read(self):
        (self.ws.export / self.file).chmod(0)
        self.assertBuilt(*self.exclude)
        self.assertEqual(self.ws.receipt()["excludedSessions"], 1)

    @unittest.skipIf(os.geteuid() == 0, "the superuser can read any file")
    def test_a_file_that_cannot_be_read_is_refused_when_its_session_is_kept(self):
        (self.ws.export / self.file).chmod(0)
        self.assertRefused(f"cannot copy {self.file} into the pack (PermissionError)")

    def test_the_pack_is_built_though_the_excluded_sessions_file_is_not_json(self):
        (self.ws.export / self.file).write_text("{")
        self.assertBuilt(*self.exclude)
        self.assertEqual(self.ws.exported().count(self.file), 0)

    def test_the_pack_is_built_though_the_excluded_sessions_records_are_not_json(self):
        for name in self.records:
            (self.ws.cache / name).write_text("{")
        self.assertBuilt(*self.exclude)
        self.assertEqual(self.ws.packed(), self.ws.keyed())

    @unittest.skipIf(os.geteuid() == 0, "the superuser can read any file")
    def test_the_pack_is_built_though_the_manifest_cannot_be_read(self):
        (self.ws.export / "manifest.json").chmod(0)
        self.assertBuilt(*self.exclude)
        self.assertEqual(self.ws.receipt()["export"]["manifest"], "left-out")


class MessagesPack(Case):
    def test_uncertain_delivery_does_not_get_packed_as_a_fresh_miss(self):
        prompt = self.ws.chunks()[0]["prompt"]
        key = make_pack.driver.messages_api.cache_key(MODEL, self.ws.index()["system"], prompt)
        (self.ws.cache / (key + ".pending")).touch()
        self.assertRefused(f"CACHE cannot be used: check uncertain delivery before retrying {key}.pending",
                           "--provider", "anthropic-messages-v1")

    def test_no_subscription_records_are_copied_for_the_api(self):
        self.assertBuilt("--provider", "anthropic-messages-v1")
        receipt = self.ws.receipt()
        self.assertEqual(receipt["provider"], "anthropic-messages-v1")
        self.assertEqual(receipt["promptsWithoutRecording"], 2)
        self.assertEqual(self.ws.packed(), [])


class TheCache(Case):
    def others(self):
        """Put in the cache what a shared cache holds beside this study's records."""
        record = read_json(self.ws.record(0, 0))
        record["model"] = "another-model"
        prompt = self.ws.chunks()[0]["prompt"]
        key = client.cache_key("another-model", self.ws.index()["system"], prompt)
        write_json(self.ws.cache / f"{key}.json", record)
        (self.ws.cache / "stray.json").write_text("{")
        (self.ws.cache / f"{key}.attempt").write_text("")
        (self.ws.cache / "notes.txt").write_text("not a record")
        (self.ws.cache / "older").mkdir()
        shutil.copyfile(self.ws.record(0, 0), self.ws.cache / "older" / "kept.json")
        return [f"{key}.json", "stray.json", f"{key}.attempt", "notes.txt", "older"]

    def test_only_the_records_the_prompts_key_to_are_copied_when_the_cache_holds_others(
        self,
    ):
        self.others()
        self.assertBuilt()
        self.assertEqual(self.ws.packed(), self.ws.keyed())

    def test_a_cache_file_no_prompt_keys_to_is_never_opened(self):
        others = self.others()
        self.ws.run(watch=True)
        opened = [name for name in others if str(self.ws.cache / name) in Watch.opened]
        self.assertEqual(opened, [])

    def test_the_cache_is_never_listed_though_it_holds_other_files(self):
        self.others()
        self.ws.run(watch=True)
        listed = [str(self.ws.cache), str(self.ws.cache / "older")]
        self.assertEqual([path in Watch.listed for path in listed], [False, False])

    def test_the_watch_sees_a_directory_that_is_listed(self):
        self.ws.run(watch=True)
        self.assertIn(str(self.ws.partial / "cache"), Watch.listed)

    def test_every_record_of_a_retried_prompt_is_copied(self):
        self.assertBuilt()
        chain = [self.ws.name(1, 0), self.ws.name(1, 1)]
        self.assertEqual([name in self.ws.packed() for name in chain], [True, True])

    def test_a_prompt_whose_every_try_failed_has_every_try_copied_and_is_recorded(self):
        index, prompt = self.ws.index(), self.ws.chunks()[1]["prompt"]
        unparsed = read_json(self.ws.record(1, 0))
        for attempt in (1, 2):
            record = dict(unparsed, promptSha=sha(asked(index, prompt, attempt)))
            write_json(self.ws.record(1, attempt), record)
        done = self.assertBuilt()
        chain = [self.ws.name(1, attempt) in self.ws.packed() for attempt in range(3)]
        counts = "pack: sessions=1 excluded=0 prompts=2 unrecorded=0 records=4"
        self.assertEqual((self.counts(done), chain), (counts, [True] * 3))

    def test_a_prompt_whose_retry_is_not_recorded_is_counted_and_the_pack_is_built(
        self,
    ):
        os.remove(self.ws.record(1, 1))
        done = self.assertBuilt()
        self.assertEqual(
            self.counts(done),
            "pack: sessions=1 excluded=0 prompts=2 unrecorded=1 records=2",
        )

    def test_the_recorded_first_try_of_a_prompt_whose_retry_is_missing_is_still_copied(
        self,
    ):
        os.remove(self.ws.record(1, 1))
        self.ws.run()
        expected = sorted([self.ws.name(0, 0), self.ws.name(1, 0)])
        self.assertEqual(self.ws.packed(), expected)

    def test_a_prompt_whose_first_try_is_not_recorded_is_counted(self):
        os.remove(self.ws.record(0, 0))
        done = self.assertBuilt()
        self.assertEqual(
            self.counts(done),
            "pack: sessions=1 excluded=0 prompts=2 unrecorded=1 records=2",
        )

    def test_a_retry_recorded_after_a_try_that_is_missing_is_not_copied(self):
        os.remove(self.ws.record(1, 0))
        self.ws.run()
        self.assertEqual(self.ws.packed(), [self.ws.name(0, 0)])

    def test_the_receipt_counts_the_prompts_without_a_recording_and_says_whose(self):
        os.remove(self.ws.record(1, 1))
        self.ws.run()
        receipt = self.ws.receipt()
        found = (
            receipt["promptsWithoutRecording"],
            receipt["recordsCopied"],
            receipt["kept"][0]["promptsWithoutRecording"],
        )
        self.assertEqual(found, (1, 2, 1))

    def test_run_study_counts_the_same_prompt_of_the_pack_as_not_recorded(self):
        os.remove(self.ws.record(1, 1))
        self.ws.run()
        export, cache = str(self.ws.pack / "export"), str(self.ws.pack / "cache")
        index, _, sessions, attempts, suffix = run_study.read_export(export)
        found = run_study.recorded_chunks(index, sessions, attempts, suffix, cache)
        self.assertEqual(found, [[(1, True), None]])

    def test_an_empty_cache_makes_a_pack_with_an_empty_cache_and_every_prompt_counted(
        self,
    ):
        shutil.rmtree(self.ws.cache)
        self.ws.cache.mkdir()
        done = self.assertBuilt()
        counts = "pack: sessions=1 excluded=0 prompts=2 unrecorded=2 records=0"
        self.assertEqual((self.counts(done), self.ws.packed()), (counts, []))

    def test_a_record_two_sessions_prompts_share_is_copied_once(self):
        self.ws.add_session("twin", None)
        done = self.assertBuilt()
        counts = "pack: sessions=2 excluded=0 prompts=4 unrecorded=0 records=3"
        self.assertEqual(
            (self.counts(done), self.ws.packed()), (counts, self.ws.keyed())
        )

    def test_a_record_of_another_exchange_under_a_prompts_name_is_refused(self):
        first, second = self.ws.record(0, 0), self.ws.record(1, 0)
        shutil.copyfile(first, second)
        self.assertRefused(
            f"CACHE cannot be used: the record {second.name} is unusable: it records "
            "another exchange"
        )

    def test_a_file_that_is_not_json_under_a_prompts_name_is_refused(self):
        self.ws.record(0, 0).write_text("{")
        self.assertRefused(
            f"CACHE cannot be used: the record {self.ws.name(0, 0)} is not JSON"
        )

    def test_a_record_the_import_would_refuse_under_a_prompts_name_is_refused(self):
        record = read_json(self.ws.record(0, 0))
        del record["usage"]
        write_json(self.ws.record(0, 0), record)
        self.assertRefused(
            f"CACHE cannot be used: the record {self.ws.name(0, 0)} is unusable: its "
            "usage has no input_tokens count"
        )

    def test_a_record_that_vanishes_during_the_walk_starts_no_process(self):
        """Each record vanishes after the driver has seen that it exists, before it is read.

        The driver would then start the client. The search path is emptied, so a process
        that is started cannot be the client: it fails, and the build is refused. Started
        no process, the prompts are counted as not recorded and the pack is built.
        """
        call = client.call

        def vanishing(model, prompt, system, cache_dir, version, **settings):
            path = os.path.join(cache_dir, client.cache_key(model, system, prompt) + ".json")
            if version is None and os.path.exists(path):
                os.rename(path, path + ".gone")
            return call(model, prompt, system, cache_dir, version, **settings)

        self.addCleanup(setattr, client, "call", call)
        client.call = vanishing
        empty = self.ws.root / "no programs"
        empty.mkdir()
        with unittest.mock.patch.dict(os.environ, {"PATH": str(empty)}):
            done = self.ws.run()
        counts = "pack: sessions=1 excluded=0 prompts=2 unrecorded=2 records=0"
        found = (done.code, done.err, done.out.splitlines()[:1])
        self.assertEqual(found, (0, "", [counts]))

    def test_a_cache_that_does_not_exist_is_refused(self):
        shutil.rmtree(self.ws.cache)
        self.assertRefused("CACHE is not a directory")

    def test_a_cache_that_is_a_file_is_refused(self):
        shutil.rmtree(self.ws.cache)
        self.ws.cache.write_text("{}")
        self.assertRefused("CACHE is not a directory")

    def test_a_packed_cache_without_a_record_that_was_found_fails_and_leaves_nothing(
        self,
    ):
        """The copy is made to drop the retry's record, as a defect in the copying would."""
        dropped, copy = str(self.ws.record(1, 1)), make_pack.copy

        def lossy(origin, target):
            if origin != dropped:
                copy(origin, target)

        self.addCleanup(setattr, make_pack, "copy", copy)
        make_pack.copy = lossy
        before = tree(self.ws.root)
        done = self.ws.run()
        why = (
            "failed: the cache that was packed does not hold the tries found recorded\n"
        )
        found = (done.code, done.err, done.out, tree(self.ws.root) == before)
        self.assertEqual(found, (3, why, "", True))


class ADetailExport(Case):
    """A detail export is walked by the detail rule, as the driver and the replay walk it.

    The export is the committed one with its protocol named `detail-inventory/v1`, and its
    cache is replaced by invented stub records: the first chunk answered lawfully; the second
    chunk's first reply holds an extra top-level key, which the detail reader refuses and the
    scene rule takes, and its retry is lawful.
    """

    def stub(self, index, prompt, attempt, reply):
        doc = {
            "model": MODEL,
            "cliVersion": "stub",
            "systemSha": sha(index["system"]),
            "promptSha": sha(asked(index, prompt, attempt)),
            "seconds": 1.0,
            "usage": {"input_tokens": 1, "output_tokens": 1},
            "modelUsage": [MODEL],
            "result": json.dumps(reply),
        }
        write_json(self.ws.cache / record_name(index, prompt, attempt), doc)

    def setUp(self):
        super().setUp()
        self.ws.edit(
            "index.json",
            lambda index: index.update(replyProtocol=make_pack.driver.DETAIL_PROTOCOL),
        )
        shutil.rmtree(self.ws.cache)
        self.ws.cache.mkdir()
        index = self.ws.index()
        first, second = (chunk["prompt"] for chunk in self.ws.chunks())
        both = {"units": [{"u": 1, "atoms": []}, {"u": 2, "atoms": []}]}
        third = {"units": [{"u": 3, "atoms": []}]}
        self.stub(index, first, 0, both)
        self.stub(index, second, 0, dict(third, note="an extra key"))
        self.stub(index, second, 1, third)

    def test_both_tries_of_the_second_chunk_are_packed(self):
        done = self.assertBuilt()
        counts = "pack: sessions=1 excluded=0 prompts=2 unrecorded=0 records=3"
        self.assertEqual((self.counts(done), self.ws.packed()), (counts, self.ws.keyed()))

    def test_run_study_replays_the_pack_with_the_retry(self):
        self.assertBuilt()
        export, cache = str(self.ws.pack / "export"), str(self.ws.pack / "cache")
        index, _, sessions, attempts, suffix = run_study.read_export(export)
        run_study.read_source(export, index)
        run_study.check_cache(cache)
        found = run_study.recorded_chunks(index, sessions, attempts, suffix, cache)
        self.assertEqual(found, [[(1, True), (2, True)]])


class SourceAndParts(Case):
    def move_out(self, name, to):
        """Take a file out of the export, as an export that never held it; its new path."""
        target = self.ws.root / to
        os.rename(self.ws.export / name, target)
        return str(target)

    def given(self):
        source = self.move_out("source.csv", "annotations.csv")
        parts = self.move_out("parts.json", "study parts.json")
        return ["--source", source, "--parts", parts]

    def test_a_source_table_and_a_parts_file_given_are_copied_in_under_the_fixed_names(
        self,
    ):
        self.assertBuilt(*self.given())
        export = tree(self.ws.pack / "export")
        found = {name: export.get(name) for name in ("source.csv", "parts.json")}
        expected = {
            name: (FIXTURE / "export" / name).read_bytes()
            for name in ("source.csv", "parts.json")
        }
        self.assertEqual(
            (found, sorted(export)), (expected, sorted(tree(FIXTURE / "export")))
        )

    def test_the_receipt_gives_the_checksums_of_the_given_source_and_parts(self):
        self.ws.run(*self.given())
        export = self.ws.receipt()["export"]
        expected = (
            file_sha(FIXTURE / "export/source.csv"),
            file_sha(FIXTURE / "export/parts.json"),
        )
        self.assertEqual((export["sourceSha256"], export["partsSha256"]), expected)

    def test_run_study_takes_a_pack_made_with_a_given_source_and_parts(self):
        self.ws.run(*self.given())
        export = str(self.ws.pack / "export")
        index = run_study.read_export(export)[0]
        self.assertEqual(len(run_study.read_source(export, index)), 2)

    def test_an_export_with_no_source_table_and_none_given_is_refused(self):
        self.move_out("source.csv", "annotations.csv")
        self.assertRefused("EXPORT has no source.csv and none was given with --source")

    def test_an_export_with_no_parts_file_and_none_given_is_refused(self):
        self.move_out("parts.json", "study parts.json")
        self.assertRefused("EXPORT has no parts.json and none was given with --parts")

    def test_a_source_table_given_for_an_export_that_holds_its_own_is_refused(self):
        other = self.ws.root / "annotations.csv"
        shutil.copyfile(self.ws.export / "source.csv", other)
        self.assertRefused(
            "EXPORT holds its own source.csv; --source is for an export that has none",
            "--source",
            str(other),
        )

    def test_a_parts_file_given_for_an_export_that_holds_its_own_is_refused(self):
        other = self.ws.root / "study parts.json"
        shutil.copyfile(self.ws.export / "parts.json", other)
        self.assertRefused(
            "EXPORT holds its own parts.json; --parts is for an export that has none",
            "--parts",
            str(other),
        )

    def test_a_source_table_given_that_does_not_exist_is_refused(self):
        os.remove(self.ws.export / "source.csv")
        self.assertRefused(
            "the file given with --source is not a file",
            "--source",
            str(self.ws.root / "absent.csv"),
        )

    def test_a_given_source_table_without_the_hash_the_index_records_is_refused(self):
        given = self.given()
        with open(given[1], "a") as handle:
            handle.write("\n")
        self.assertRefused(
            "source.csv does not have the hash the index records", *given
        )

    def test_a_given_parts_file_without_the_hash_the_index_records_is_refused(self):
        given = self.given()
        with open(given[3], "a") as handle:
            handle.write("\n")
        self.assertRefused(
            "parts.json does not have the hash the index records", *given
        )

    def test_a_given_source_for_an_index_that_records_no_hash_gets_its_checksum_written(
        self,
    ):
        given = self.given()
        with open(given[1], "a") as handle:
            handle.write("\n")
        self.ws.edit("index.json", lambda index: index.pop("sourceSha256"))
        self.assertBuilt(*given)
        self.assertEqual(
            self.ws.receipt()["export"]["sourceSha256"], file_sha(given[1])
        )


class OtherFiles(Case):
    def test_a_clock_file_is_copied_and_the_receipt_gives_its_checksum(self):
        write_json(
            self.ws.export / "clock.json", {"schema": "a clock", "collections": []}
        )
        self.assertBuilt()
        clock = self.ws.pack / "export/clock.json"
        found = (clock.read_bytes(), self.ws.receipt()["export"]["clockSha256"])
        expected = (
            (self.ws.export / "clock.json").read_bytes(),
            file_sha(self.ws.export / "clock.json"),
        )
        self.assertEqual(found, expected)

    def test_a_clock_file_is_copied_when_a_participant_is_excluded(self):
        self.ws.add_session("sealed", SEALED_MARKER)
        write_json(
            self.ws.export / "clock.json", {"schema": "a clock", "collections": []}
        )
        self.assertBuilt("--exclude-participant", "sealed")
        self.assertIn("clock.json", self.ws.exported())

    def test_a_file_of_the_export_that_the_index_does_not_name_is_not_copied(self):
        (self.ws.export / "notes.txt").write_text("not a session")
        shutil.copyfile(
            self.ws.export / SESSION_FILE, self.ws.export / "session-9.json"
        )
        self.assertBuilt()
        self.assertEqual(self.ws.exported(), sorted(tree(FIXTURE / "export")))

    def test_a_session_file_in_a_directory_of_the_export_keeps_its_place(self):
        (self.ws.export / "sessions").mkdir()
        os.rename(self.ws.export / SESSION_FILE, self.ws.export / "sessions/first.json")

        def change(index):
            index["sessions"][0]["file"] = "sessions/first.json"

        self.ws.edit("index.json", change)
        self.assertBuilt()
        self.assertIn("sessions/first.json", self.ws.exported())

    def test_an_export_without_a_manifest_makes_a_pack_without_one(self):
        os.remove(self.ws.export / "manifest.json")
        self.assertBuilt()
        found = (
            "manifest.json" in self.ws.exported(),
            self.ws.receipt()["export"]["manifest"],
        )
        self.assertEqual(found, (False, "absent"))

    def test_an_excluded_id_that_names_no_session_is_refused_and_nothing_is_written(self):
        self.assertRefused(
            "an excluded ID names no session in the index: nobody; give it also with "
            "--allow-absent-exclusion if that is expected",
            "--exclude-participant",
            "nobody",
        )

    def test_a_mistyped_id_is_refused_and_the_session_it_meant_is_not_packed(self):
        """An ID that differs only in case names no session: it is refused, not kept."""
        self.ws.add_session("sealed", SEALED_MARKER)
        self.assertRefused(
            "an excluded ID names no session in the index: Sealed; give it also with "
            "--allow-absent-exclusion if that is expected",
            "--exclude-participant",
            "Sealed",
        )

    def test_only_the_ids_that_name_no_session_and_are_not_allowed_are_refused(self):
        self.ws.add_session("sealed", SEALED_MARKER)
        arguments = ["--exclude-participant", "sealed", "--exclude-participant", "gone"]
        arguments += ["--exclude-participant", "typo", "--allow-absent-exclusion", "gone"]
        self.assertRefused(
            "an excluded ID names no session in the index: typo; give it also with "
            "--allow-absent-exclusion if that is expected",
            *arguments,
        )

    def test_an_id_allowed_to_be_absent_excludes_nothing_and_the_index_is_copied_whole(
        self,
    ):
        done = self.assertBuilt(
            "--exclude-participant", "nobody", "--allow-absent-exclusion", "nobody"
        )
        found = (
            done.out.splitlines()[:2],
            (self.ws.pack / "export/index.json").read_bytes(),
            self.ws.receipt()["absentExclusionsAllowed"],
        )
        expected = (
            [
                "pack: sessions=1 excluded=0 prompts=2 unrecorded=0 records=3",
                "excluded: nobody=0",
            ],
            (FIXTURE / "export/index.json").read_bytes(),
            ["nobody"],
        )
        self.assertEqual(found, expected)

    def test_an_id_allowed_to_be_absent_that_is_not_excluded_is_refused(self):
        self.assertRefused(
            "--allow-absent-exclusion names an ID that is not excluded: nobody",
            "--allow-absent-exclusion",
            "nobody",
        )

    def test_an_id_allowed_to_be_absent_that_names_a_session_is_still_excluded(self):
        self.ws.add_session("sealed", SEALED_MARKER)
        self.assertBuilt(
            "--exclude-participant", "sealed", "--allow-absent-exclusion", "sealed"
        )
        receipt = self.ws.receipt()
        found = (receipt["excludedSessions"], receipt["absentExclusionsAllowed"])
        self.assertEqual(found, (1, []))


class Refusals(Case):
    def test_a_pack_that_exists_is_refused_and_left_as_it_was(self):
        self.ws.pack.mkdir()
        (self.ws.pack / "kept.txt").write_text("kept")
        self.assertRefused("PACK exists; a pack is never written over another")

    def test_an_empty_directory_named_as_the_pack_is_refused(self):
        self.ws.pack.mkdir()
        self.assertRefused("PACK exists; a pack is never written over another")

    def test_a_partial_directory_left_by_a_stopped_build_is_refused_and_left_as_it_was(
        self,
    ):
        self.ws.partial.mkdir()
        (self.ws.partial / "kept.txt").write_text("kept")
        self.assertRefused(
            f"{self.ws.partial} exists, left by a build that was stopped; remove it, or "
            "name another PACK"
        )

    def test_a_pack_whose_parent_does_not_exist_is_refused_and_no_parent_is_made(self):
        self.ws.pack = self.ws.root / "absent" / "pack"
        self.assertRefused("the directory PACK is to be made in does not exist")

    def test_a_path_that_holds_the_delete_character_is_refused(self):
        self.ws.pack = self.ws.root / "pa\x7fck"
        self.assertRefused("a path holds a control character")

    def test_a_session_file_with_a_fixed_name_in_another_case_is_refused(self):
        """`Source.csv` and `source.csv` are one file where case is not kept apart."""
        os.rename(self.ws.export / "source.csv", self.ws.root / "annotations.csv")
        os.rename(self.ws.export / SESSION_FILE, self.ws.export / "Source.csv")

        def change(index):
            index["sessions"][0]["file"] = "Source.csv"

        self.ws.edit("index.json", change)
        self.assertRefused(
            "the index names a session file that is not a path inside EXPORT, or that "
            "has a name the pack fixes",
            "--source",
            str(self.ws.root / "annotations.csv"),
        )

    def test_a_path_that_holds_a_control_character_is_refused(self):
        self.ws.pack = self.ws.root / "pa\nck"
        self.assertRefused("a path holds a control character")

    def test_an_export_with_no_index_is_refused(self):
        os.remove(self.ws.export / "index.json")
        self.assertRefused("EXPORT has no readable index.json")

    def test_an_index_that_is_not_json_is_refused(self):
        (self.ws.export / "index.json").write_text("{")
        self.assertRefused("EXPORT's index.json is not JSON")

    def test_an_index_that_lists_no_sessions_is_refused(self):
        self.ws.edit("index.json", lambda index: index.pop("sessions"))
        self.assertRefused(
            "EXPORT's index.json does not name each session's participant, session and "
            "file"
        )

    def test_an_entry_that_names_no_participant_is_refused_not_kept(self):
        self.ws.add_session("sealed", SEALED_MARKER)
        self.ws.edit(
            "index.json", lambda index: index["sessions"][1].pop("participant")
        )
        self.assertRefused(
            "EXPORT's index.json does not name each session's participant, session and "
            "file",
            "--exclude-participant",
            "sealed",
        )

    def test_an_entry_that_names_no_participant_has_no_session_file_opened(self):
        file, _ = self.ws.add_session("sealed", SEALED_MARKER)
        self.ws.edit(
            "index.json", lambda index: index["sessions"][1].pop("participant")
        )
        self.ws.run("--exclude-participant", "sealed", watch=True)
        files = [str(self.ws.export / name) for name in (SESSION_FILE, file)]
        self.assertEqual([path in Watch.opened for path in files], [False, False])

    def test_an_export_of_another_schema_is_refused(self):
        self.ws.edit("index.json", lambda index: index.update(schema="another/v1"))
        self.assertRefused("the pack's export cannot be run: not a study export")

    def test_a_prompt_without_its_recorded_hash_is_refused(self):
        def change(session):
            session["chunks"][1]["prompt"] += " "

        self.ws.edit(SESSION_FILE, change)
        self.assertRefused(
            f"the pack's export cannot be run: {SESSION_FILE}: a prompt does not have "
            "its recorded hash"
        )

    def test_a_system_prompt_without_its_recorded_hash_is_refused(self):
        self.ws.edit("index.json", lambda index: index.update(system="Another."))
        self.assertRefused(
            "the pack's export cannot be run: the system prompt does not have its "
            "recorded hash"
        )

    def test_an_index_the_table_cannot_use_is_refused(self):
        def change(index):
            index["sessions"][0]["participant"] = "syn thetic"

        self.ws.edit("index.json", change)
        self.ws.edit(SESSION_FILE, lambda s: s.update(participant="syn thetic"))
        self.assertRefused(
            "the pack's export cannot be run: the export's index.json is not a study "
            "export's index"
        )

    def test_a_manifest_without_its_recorded_hash_is_refused(self):
        with open(self.ws.export / "manifest.json", "a") as handle:
            handle.write("\n")
        self.assertRefused("manifest.json does not have the hash the index records")

    def test_a_kept_sessions_file_that_is_absent_is_refused(self):
        os.remove(self.ws.export / SESSION_FILE)
        self.assertRefused(
            f"cannot copy {SESSION_FILE} into the pack (FileNotFoundError)"
        )

    def test_every_session_excluded_is_refused(self):
        self.assertRefused(
            "the pack's export lists no sessions", "--exclude-participant", "synthetic"
        )

    def test_a_session_file_named_outside_the_export_is_refused(self):
        """The file is there, and is the session: only its place is wrong."""
        os.rename(self.ws.export / SESSION_FILE, self.ws.root / SESSION_FILE)

        def change(index):
            index["sessions"][0]["file"] = "../" + SESSION_FILE

        self.ws.edit("index.json", change)
        self.assertRefused(
            "the index names a session file that is not a path inside EXPORT, or that "
            "has a name the pack fixes"
        )

    def test_a_session_file_named_by_its_full_path_is_refused(self):
        def change(index):
            index["sessions"][0]["file"] = str(self.ws.export / SESSION_FILE)

        self.ws.edit("index.json", change)
        self.assertRefused(
            "the index names a session file that is not a path inside EXPORT, or that "
            "has a name the pack fixes"
        )

    def test_a_session_file_with_the_name_of_the_source_table_is_refused(self):
        """Its copy would be written over by the source table's."""
        os.rename(self.ws.export / "source.csv", self.ws.root / "annotations.csv")
        os.rename(self.ws.export / SESSION_FILE, self.ws.export / "source.csv")

        def change(index):
            index["sessions"][0]["file"] = "source.csv"

        self.ws.edit("index.json", change)
        self.assertRefused(
            "the index names a session file that is not a path inside EXPORT, or that "
            "has a name the pack fixes",
            "--source",
            str(self.ws.root / "annotations.csv"),
        )

    def kept_entry_names_the_excluded_file(self, spelling):
        """A kept entry is made to name the excluded session's file, spelled some way."""
        file, _ = self.ws.add_session("sealed", SEALED_MARKER)

        def change(index):
            index["sessions"][0]["file"] = spelling(file)

        self.ws.edit("index.json", change)
        return file

    def test_a_kept_entry_that_names_an_excluded_sessions_file_is_refused(self):
        self.kept_entry_names_the_excluded_file(lambda file: file)
        self.assertRefused(
            "a kept session and an excluded one name the same file",
            "--exclude-participant",
            "sealed",
        )

    def test_a_kept_entry_that_names_it_in_another_case_is_refused(self):
        self.kept_entry_names_the_excluded_file(lambda file: file.upper())
        self.assertRefused(
            "a kept session and an excluded one name the same file",
            "--exclude-participant",
            "sealed",
        )

    def test_a_kept_file_that_is_a_hard_link_to_an_excluded_sessions_file_is_refused(
        self,
    ):
        file, _ = self.ws.add_session("sealed", SEALED_MARKER)
        os.remove(self.ws.export / SESSION_FILE)
        os.link(self.ws.export / file, self.ws.export / SESSION_FILE)
        self.assertRefused(
            "a kept session and an excluded one name the same file",
            "--exclude-participant",
            "sealed",
        )

    def test_a_hard_link_to_an_excluded_sessions_file_has_neither_name_opened(self):
        file, _ = self.ws.add_session("sealed", SEALED_MARKER)
        os.remove(self.ws.export / SESSION_FILE)
        os.link(self.ws.export / file, self.ws.export / SESSION_FILE)
        self.ws.run("--exclude-participant", "sealed", watch=True)
        files = [str(self.ws.export / name) for name in (SESSION_FILE, file)]
        self.assertEqual([path in Watch.opened for path in files], [False, False])

    def normalizations_are_one_name(self):
        """Whether this file system takes the NFC and NFD spellings of a name as one file."""
        probe = unicodedata.normalize("NFC", "probe-\u00e9.txt")
        (self.ws.root / probe).write_text("")
        return (self.ws.root / unicodedata.normalize("NFD", probe)).exists()

    def test_a_kept_entry_that_names_an_excluded_file_in_another_normalization_is_refused(
        self,
    ):
        if not self.normalizations_are_one_name():
            self.skipTest("this file system keeps the two normalizations apart")
        file, _ = self.ws.add_session("sealed", SEALED_MARKER)
        composed = unicodedata.normalize("NFC", "s\u00e9ance.json")
        os.rename(self.ws.export / file, self.ws.export / composed)

        def change(index):
            index["sessions"][1]["file"] = composed
            index["sessions"][0]["file"] = unicodedata.normalize("NFD", composed)

        self.ws.edit("index.json", change)
        self.assertRefused(
            "a kept session and an excluded one name the same file",
            "--exclude-participant",
            "sealed",
        )

    def kept_file_links_to_the_excluded_file(self):
        """The kept session's file is made a symbolic link to the excluded session's."""
        file, _ = self.ws.add_session("sealed", SEALED_MARKER)
        os.remove(self.ws.export / SESSION_FILE)
        os.symlink(file, self.ws.export / SESSION_FILE)
        return file

    def test_a_kept_file_that_links_to_an_excluded_sessions_file_is_refused(self):
        self.kept_file_links_to_the_excluded_file()
        self.assertRefused(
            "a kept session and an excluded one name the same file",
            "--exclude-participant",
            "sealed",
        )

    def test_a_kept_file_that_links_to_an_excluded_sessions_file_has_neither_opened(
        self,
    ):
        file = self.kept_file_links_to_the_excluded_file()
        self.ws.run("--exclude-participant", "sealed", watch=True)
        files = [str(self.ws.export / name) for name in (SESSION_FILE, file)]
        self.assertEqual([path in Watch.opened for path in files], [False, False])

    # With the excluded session's file absent, `os.stat` sees no file, so these three show
    # that the comparison of names refuses by itself.
    def absent_excluded_file(self, spelling):
        file = self.kept_entry_names_the_excluded_file(spelling)
        os.remove(self.ws.export / file)
        return file

    def test_a_kept_entry_that_names_an_absent_excluded_file_is_refused(self):
        self.absent_excluded_file(lambda file: file)
        self.assertRefused(
            "a kept session and an excluded one name the same file",
            "--exclude-participant",
            "sealed",
        )

    def test_a_kept_entry_that_names_an_absent_excluded_file_in_another_case_is_refused(
        self,
    ):
        self.absent_excluded_file(lambda file: file.upper())
        self.assertRefused(
            "a kept session and an excluded one name the same file",
            "--exclude-participant",
            "sealed",
        )

    def test_a_kept_file_that_links_to_an_absent_excluded_file_is_refused(self):
        file = self.kept_file_links_to_the_excluded_file()
        os.remove(self.ws.export / file)
        self.assertRefused(
            "a kept session and an excluded one name the same file",
            "--exclude-participant",
            "sealed",
        )

    def test_a_kept_entry_that_names_an_excluded_sessions_file_does_not_have_it_opened(
        self,
    ):
        file = self.kept_entry_names_the_excluded_file(lambda file: file)
        self.ws.run("--exclude-participant", "sealed", watch=True)
        self.assertNotIn(str(self.ws.export / file), Watch.opened)


class OtherFilesOfAnExcludedSession(Case):
    """Every other file the build opens or copies is tested as a kept session's file is.

    The source table, the parts file, the clock and a cache record are each made, by a
    symbolic or a hard link, the excluded session's file. Each build is refused, and neither
    the link nor the file it leads to is opened.
    """

    EXCLUDE = ("--exclude-participant", "sealed")

    def setUp(self):
        super().setUp()
        self.file, _ = self.ws.add_session("sealed", SEALED_MARKER)
        self.sealed = self.ws.export / self.file

    def given(self, name, link):
        """The export without its own source and parts; they are given, `name` as a link."""
        paths = {}
        for held in ("source.csv", "parts.json"):
            paths[held] = self.ws.root / ("given " + held)
            os.rename(self.ws.export / held, paths[held])
        os.remove(paths[name])
        link(self.sealed, paths[name])
        extra = ["--source", str(paths["source.csv"]), "--parts", str(paths["parts.json"])]
        return extra, paths[name]

    def own(self, name, link):
        """The export's own file `name` made a link to the excluded session's file."""
        path = self.ws.export / name
        if os.path.lexists(path):
            os.remove(path)
        link(self.sealed, path)
        return path

    def assertRefusedUnopened(self, why, path, *extra):
        self.assertRefused(why, *extra, *self.EXCLUDE)
        self.ws.run(*extra, *self.EXCLUDE, watch=True)
        opened = [str(name) in Watch.opened for name in (path, self.sealed)]
        self.assertEqual(opened, [False, False])

    def test_api_record_linked_to_an_excluded_session_is_never_opened(self):
        prompt = self.ws.chunks()[0]["prompt"]
        key = make_pack.driver.messages_api.cache_key(MODEL, self.ws.index()["system"], prompt)
        path = self.ws.cache / (key + ".json")
        os.link(self.sealed, path)
        self.assertRefusedUnopened("a cache record a kept prompt keys to is an excluded session's file",
                                   path, "--provider", "anthropic-messages-v1")

    def test_a_given_source_table_that_links_to_an_excluded_sessions_file_is_refused(self):
        extra, path = self.given("source.csv", os.symlink)
        why = "source.csv would be copied from an excluded session's file"
        self.assertRefusedUnopened(why, path, *extra)

    def test_a_given_source_table_that_is_a_hard_link_to_it_is_refused(self):
        extra, path = self.given("source.csv", os.link)
        why = "source.csv would be copied from an excluded session's file"
        self.assertRefusedUnopened(why, path, *extra)

    def test_a_given_parts_file_that_links_to_an_excluded_sessions_file_is_refused(self):
        extra, path = self.given("parts.json", os.symlink)
        why = "parts.json would be copied from an excluded session's file"
        self.assertRefusedUnopened(why, path, *extra)

    def test_a_given_parts_file_that_is_a_hard_link_to_it_is_refused(self):
        extra, path = self.given("parts.json", os.link)
        why = "parts.json would be copied from an excluded session's file"
        self.assertRefusedUnopened(why, path, *extra)

    def test_the_exports_own_source_table_as_a_link_to_it_is_refused(self):
        path = self.own("source.csv", os.symlink)
        why = "source.csv would be copied from an excluded session's file"
        self.assertRefusedUnopened(why, path)

    def test_the_exports_own_parts_file_as_a_hard_link_to_it_is_refused(self):
        path = self.own("parts.json", os.link)
        why = "parts.json would be copied from an excluded session's file"
        self.assertRefusedUnopened(why, path)

    def test_a_clock_file_that_is_a_hard_link_to_it_is_refused(self):
        path = self.own("clock.json", os.link)
        why = "clock.json would be copied from an excluded session's file"
        self.assertRefusedUnopened(why, path)

    def test_a_kept_prompts_cache_record_that_links_to_it_is_refused(self):
        path = self.ws.record(0, 0)
        os.remove(path)
        os.symlink(self.sealed, path)
        why = "a cache record a kept prompt keys to is an excluded session's file"
        self.assertRefusedUnopened(why, path)

    def test_a_kept_prompts_retry_record_that_is_a_hard_link_to_it_is_refused(self):
        path = self.ws.record(1, 1)
        os.remove(path)
        os.link(self.sealed, path)
        why = "a cache record a kept prompt keys to is an excluded session's file"
        self.assertRefusedUnopened(why, path)

    def test_the_same_links_with_no_exclusion_are_not_refused_by_this_check(self):
        """A positive control: with the participant kept, the links are ordinary files."""
        self.own("clock.json", os.link)
        done = self.ws.run()
        self.assertNotIn("excluded session", done.err)


class Marked(Case):
    """The export's system prompt, prompts, unit texts and replies each hold a marker."""

    def setUp(self):
        super().setUp()
        self.ws.mark()

    def assertNothingQuoted(self, done, status):
        said = done.out + done.err
        receipt = self.ws.pack / "pack-receipt.json"
        said += receipt.read_text() if receipt.exists() else ""
        self.assertEqual((done.code, MARKED in said), (status, False))


class NothingQuoted(Marked):
    """No path of the command prints, or writes to its receipt, a word of study text."""

    def test_the_markers_are_in_what_the_command_reads_and_in_the_pack_it_writes(self):
        done = self.ws.run()
        export, cache = self.ws.pack / "export", self.ws.pack / "cache"
        session = (export / SESSION_FILE).read_text()
        held = {
            "system": SYSTEM_MARKER in (export / "index.json").read_text(),
            "prompt": PROMPT_MARKER in session,
            "unit": UNIT_MARKER in session,
            "reply": all(REPLY_MARKER in path.read_text() for path in cache.iterdir()),
        }
        self.assertEqual((done.code, held), (0, dict.fromkeys(held, True)))

    def test_a_build_that_completes(self):
        self.assertNothingQuoted(self.ws.run(), 0)

    def test_a_build_that_excludes_a_participant(self):
        self.ws.add_session("sealed", SEALED_MARKER)
        self.assertNothingQuoted(self.ws.run("--exclude-participant", "sealed"), 0)

    def test_a_build_with_a_prompt_that_lacks_a_recording(self):
        os.remove(self.ws.record(1, 1))
        self.assertNothingQuoted(self.ws.run(), 0)

    def test_a_refusal_for_a_prompt_without_its_hash(self):
        def change(session):
            session["chunks"][0]["prompt"] += " " + PROMPT_MARKER

        self.ws.edit(SESSION_FILE, change)
        self.assertNothingQuoted(self.ws.run(), 2)

    def test_a_refusal_for_a_system_prompt_without_its_hash(self):
        self.ws.edit("index.json", lambda index: index.update(systemSha256="0" * 64))
        self.assertNothingQuoted(self.ws.run(), 2)

    def test_a_refusal_for_a_record_of_another_exchange(self):
        shutil.copyfile(self.ws.record(0, 0), self.ws.record(1, 0))
        self.assertNothingQuoted(self.ws.run(), 2)

    def test_a_refusal_for_a_record_that_is_not_json(self):
        self.ws.record(0, 0).write_text(json.dumps([REPLY_MARKER])[:-1])
        self.assertNothingQuoted(self.ws.run(), 2)

    def test_a_refusal_for_a_pack_that_exists(self):
        self.ws.pack.mkdir()
        self.assertNothingQuoted(self.ws.run(), 2)

    def test_a_failure_of_the_packed_caches_check(self):
        copy = make_pack.copy
        self.addCleanup(setattr, make_pack, "copy", copy)
        make_pack.copy = lambda origin, target: (
            None if origin == str(self.ws.record(1, 1)) else copy(origin, target)
        )
        self.assertNothingQuoted(self.ws.run(), 3)

    def test_an_error_nobody_foresaw(self):
        def broken(origin, target):
            raise KeyError(UNIT_MARKER)

        self.addCleanup(setattr, make_pack, "copy", make_pack.copy)
        make_pack.copy = broken
        self.assertNothingQuoted(self.ws.run(), 3)


class Failures(Case):
    def test_a_pack_made_by_another_during_the_build_is_left_and_the_build_fails(self):
        """An empty directory named PACK appears part-way; renaming onto it would succeed."""
        copy = make_pack.copy

        def appearing(origin, target):
            self.ws.pack.mkdir(exist_ok=True)
            copy(origin, target)

        self.addCleanup(setattr, make_pack, "copy", copy)
        make_pack.copy = appearing
        done = self.ws.run()
        found = (
            done.code,
            done.err,
            sorted(self.ws.pack.iterdir()),
            self.ws.partial.exists(),
        )
        self.assertEqual(
            found, (3, "failed: PACK appeared during the build\n", [], False)
        )

    def breaking(self, error):
        """Make the copy of a cache record raise `error`; the export's files are copied."""
        copy = make_pack.copy

        def broken(origin, target):
            if origin.startswith(str(self.ws.cache)):
                raise error
            copy(origin, target)

        self.addCleanup(setattr, make_pack, "copy", copy)
        make_pack.copy = broken

    def test_an_error_nobody_foresaw_is_named_by_its_kind_and_place_only(self):
        self.breaking(KeyError(UNIT_MARKER))
        done = self.ws.run()
        self.assertRegex(
            done.err,
            r"^failed: an unexpected KeyError at test_make_pack\.py:[0-9]+\n$",
        )

    def test_an_error_nobody_foresaw_exits_3_and_leaves_nothing(self):
        self.breaking(KeyError("x"))
        before = tree(self.ws.root)
        done = self.ws.run()
        self.assertEqual((done.code, tree(self.ws.root) == before), (3, True))

    def test_a_build_that_is_interrupted_exits_3_and_leaves_nothing(self):
        self.breaking(KeyboardInterrupt())
        before = tree(self.ws.root)
        done = self.ws.run()
        found = (done.code, done.err, tree(self.ws.root) == before)
        self.assertEqual(found, (3, "failed: interrupted\n", True))

    def test_the_export_is_already_in_the_partial_directory_when_such_a_build_stops(
        self,
    ):
        """So the two tests above do show a removal: there was something to remove."""
        seen = []
        self.breaking(KeyError("x"))
        broken = make_pack.copy

        def watching(origin, target):
            seen.append(
                sorted(tree(self.ws.partial)) if self.ws.partial.exists() else None
            )
            broken(origin, target)

        make_pack.copy = watching
        self.ws.run()
        self.assertIn("export/index.json", seen[-1])


class CommandLine(Case):
    def typed(self, *arguments):
        argv = [sys.executable, str(HERE / "make_pack.py"), *arguments]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(
            argv, env=env, capture_output=True, text=True, timeout=300
        )

    def test_the_script_run_as_typed_makes_the_pack(self):
        done = self.typed(str(self.ws.export), str(self.ws.cache), str(self.ws.pack))
        expected = [
            "pack: sessions=1 excluded=0 prompts=2 unrecorded=0 records=3",
            f"receipt: sha256={file_sha(self.ws.pack / 'pack-receipt.json')}",
            f"done: pack={self.ws.pack}",
        ]
        said = (done.returncode, done.stderr, done.stdout.splitlines())
        self.assertEqual(said, (0, "", expected))

    def test_the_script_run_as_typed_refuses_with_exit_2(self):
        self.ws.pack.mkdir()
        done = self.typed(str(self.ws.export), str(self.ws.cache), str(self.ws.pack))
        expected = "refused: PACK exists; a pack is never written over another\n"
        self.assertEqual((done.returncode, done.stderr, done.stdout), (2, expected, ""))

    def test_help_names_the_arguments_the_pack_and_the_exit_statuses(self):
        done = self.typed("--help")
        words = ("EXPORT CACHE PACK", "PACK/export/", "PACK/cache/", "Exit status:")
        named = [word in done.stdout for word in words]
        self.assertEqual((done.returncode, named), (0, [True] * 4))

    def test_an_argument_that_is_missing_exits_2_and_writes_nothing(self):
        before = tree(self.ws.root)
        done = self.typed(str(self.ws.export), str(self.ws.cache))
        self.assertEqual((done.returncode, tree(self.ws.root) == before), (2, True))


if __name__ == "__main__":
    unittest.main()
