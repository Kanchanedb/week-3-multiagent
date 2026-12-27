"""Private, opt-in trajectory archive checks using disposable directories."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from marketlens.trace_store import TraceStoreError, save_trace
from marketlens.trajectory import Trajectory, span


@skipUnless(os.name == "posix", "Private trace storage needs POSIX directory descriptors.")
class TraceStoreTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.directory = self.root / ".marketlens" / "traces"
        self.enterContext(patch("marketlens.trace_store.TRACE_DIR", self.directory))
        with Trajectory() as trace, span("tool", "search_features", query="sk-private"):
            pass
        self.snapshot = trace.snapshot() | {"status": "complete"}

    def test_private_archive_is_atomic_and_repeatable(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            targets = list(pool.map(save_trace, [self.snapshot] * 8))
        file = targets[0]
        self.assertEqual(set(targets), {self.directory / (self.snapshot["run_id"] + ".json")})
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)
        self.assertNotIn("sk-private", file.read_text())
        with self.assertRaises(TraceStoreError):
            save_trace(self.snapshot | {"status": "failed"})
        self.assertEqual(json.loads(file.read_text()), self.snapshot)
        self.assertEqual(list(self.directory.iterdir()), [file])

    def test_invalid_envelopes_do_not_create_an_archive(self):
        for update in (
            {"schema": True},
            {"schema": 2},
            {"status": "running"},
            {"run_id": "../private"},
            {"run_id": "A" * 32},
        ):
            with self.subTest(update=update), self.assertRaises(TraceStoreError):
                save_trace(self.snapshot | update)
        self.assertFalse(self.directory.exists())

    def test_links_and_exposed_folder_are_refused(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir(mode=0o700)
        name = self.snapshot["run_id"] + ".json"
        for link in (self.directory.parent, self.directory, self.directory / name):
            link.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            link.symlink_to(elsewhere)
            with self.assertRaises(TraceStoreError) as error:
                save_trace(self.snapshot)
            self.assertNotIn(str(self.root), str(error.exception))
            self.assertFalse(list(elsewhere.iterdir()))
            link.unlink()
        self.directory.chmod(0o755)
        with self.assertRaises(TraceStoreError):
            save_trace(self.snapshot)
        self.assertFalse(list(self.directory.iterdir()))
