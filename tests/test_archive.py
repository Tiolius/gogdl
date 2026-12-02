import hashlib
import os
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from gogdl_backend import Backend, ScanCancelled, scan_archive


class ArchiveScanTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.entries = [("1", {"name": name, "size": len(data), "md5": hashlib.md5(data).hexdigest()})
                        for name, data in [("setup.exe", b"have"), ("part.bin", b"need")]]

    def test_repeated_scan_preserves_sources(self):
        files = {"renamed": b"have", "notes": b"else", "manual.pdf": b"book"}
        self.entries.append(("1", {"name": "manual.pdf", "size": 4, "md5": None}))
        for name, data in files.items():
            (self.root / name).write_bytes(data)
        for _ in range(2):
            report = scan_archive(self.root, self.entries)
            self.assertEqual(report["recognized"], [("renamed", "1", "setup.exe")])
            self.assertEqual([row[1] for row in report["missing"]], ["part.bin"])
            self.assertEqual(report["unknown"], ["notes"])
            self.assertIn("manual.pdf", report["unverifiable"])
        self.assertEqual({path.name: path.read_bytes() for path in self.root.iterdir()}, files)

    def test_read_failure_does_not_queue_unconfirmed_absences(self):
        (self.root / "candidate").write_bytes(b"have")
        with patch("gogrepoc.hashfile", side_effect=PermissionError("candidate")):
            report = scan_archive(self.root, self.entries)
        self.assertFalse(report["missing"])
        self.assertIn("candidate", report["unverifiable"])


    def test_cache_identity_manifest_and_full_verification(self):
        root = self.root / "archive"
        root.mkdir()
        source = root / "setup"
        source.write_bytes(b"have")
        cache = self.root / "cache.sqlite"

        def scan(full=False):
            return scan_archive(root, self.entries, cache_path=cache, full=full)

        self.assertEqual(scan()["metrics"]["readBytes"], 4)
        self.assertEqual(scan()["metrics"]["hits"], 1)
        self.entries[0][1]["md5"] = "0" * 32
        report = scan()
        self.assertEqual(report["metrics"]["readBytes"], 0)
        self.assertFalse(report["recognized"])
        self.assertEqual(scan(True)["metrics"]["readBytes"], 4)
        source.write_bytes(b"need")
        os.utime(source, ns=(source.stat().st_atime_ns, source.stat().st_mtime_ns + 1000000000))
        report = scan()
        self.assertEqual(report["metrics"]["hits"], 0)
        self.assertEqual(report["recognized"], [("setup", "1", "part.bin")])
        source.rename(root / "other")
        self.assertEqual(scan()["metrics"]["hits"], 0)
        cache.write_bytes(b"invalid database")
        self.assertEqual(scan()["metrics"]["readBytes"], 4)
        blocked = self.root / "ordinary-file"
        blocked.touch()
        report = scan_archive(root, self.entries, cache_path=blocked / "cache")
        self.assertEqual(report["metrics"]["readBytes"], 4)
        scan_archive(root, self.entries, cache_path=root / "inside")
        self.assertFalse((root / "inside").exists())

    def test_changed_during_hash_never_cached(self):
        import gogrepoc
        source = self.root / "file"
        source.write_bytes(b"have")
        original = gogrepoc.hashfile

        def change(*args, **kwargs):
            digest = original(*args, **kwargs)
            source.write_bytes(b"need")
            os.utime(source, ns=(source.stat().st_atime_ns, source.stat().st_mtime_ns + 1000000000))
            return digest

        with TemporaryDirectory() as other:
            cache = Path(other) / "cache"
            with patch("gogrepoc.hashfile", side_effect=change):
                report = scan_archive(self.root, self.entries, cache_path=cache)
            self.assertFalse(report["recognized"])
            self.assertFalse(report["missing"])
            self.assertEqual(scan_archive(self.root, self.entries, cache_path=cache)["metrics"]["hits"], 0)

    def test_cancel_during_listing_and_inside_file(self):
        source = self.root / "large"
        with source.open("wb") as stream:
            stream.truncate(64 * 1024 * 1024)
        entries = [("1", {"name": "large", "size": source.stat().st_size, "md5": "0" * 32})]
        token = threading.Event()
        def cancel_listing(state):
            if state["stage"] == "list":
                token.set()
        with self.assertRaises(ScanCancelled):
            scan_archive(self.root, entries, progress=cancel_listing, cancel=token)
        token.clear()
        seen = []
        def cancel_read(state):
            seen.append(state)
            if state["readBytes"]:
                token.set()
        # Advance the reporting clock per checkpoint without slowing the test.
        with TemporaryDirectory() as other, patch("gogdl_backend.time.monotonic", side_effect=range(1000)):
            cache = Path(other) / "cache"
            with self.assertRaises(ScanCancelled):
                scan_archive(self.root, entries, progress=cancel_read, cancel=token, cache_path=cache)
            self.assertGreater(seen[-1]["readBytes"], 0)
            self.assertLess(seen[-1]["readBytes"], source.stat().st_size)
            self.assertEqual(scan_archive(self.root, entries, cache_path=cache)["metrics"]["hits"], 0)

    def test_links_are_excluded_and_notifications_are_throttled(self):
        with TemporaryDirectory() as other:
            target = Path(other) / "installer"
            target.write_bytes(b"have")
            link = self.root / "link"
            try:
                link.symlink_to(target)
                (self.root / "dirlink").symlink_to(other, target_is_directory=True)
            except OSError as error:
                self.skipTest(str(error))
            for i in range(20):
                (self.root / str(i)).write_bytes(b"have")
            updates = []
            with patch("gogdl_backend.time.monotonic", return_value=100.0):
                report = scan_archive(self.root, self.entries, progress=updates.append)
            self.assertEqual(report["metrics"]["candidates"], 20)
            self.assertEqual(report["unverifiable"], ["dirlink", "link"])
            self.assertEqual([s["stage"] for s in updates], ["list", "verify", "verify"])

    def test_cancel_discards_late_results_and_preserves_queue(self):
        backend = Backend()
        backend.scanning = True
        token = backend.scan_cancel = threading.Event()
        backend.archive_queue = {"previous": ("1", "file", 4, "0" * 32)}
        backend.cancel_scan()
        backend.events.put(("archive", (token, {"missing": []})))
        backend.poll()
        self.assertTrue(token.is_set())
        self.assertFalse(backend.scanning)
        self.assertIsNone(backend.archive_preview)
        self.assertFalse(backend.messages)
        self.assertIn("previous", backend.archive_queue)

    def test_archive_download_preserves_other_files_in_clean_download_mode(self):
        import gogrepoc as cli

        game_dir = self.root / "fixture"
        game_dir.mkdir()
        (game_dir / "part.bin").write_bytes(b"need")
        (game_dir / "notes").write_bytes(b"keep")
        entries = [cli.AttrDict(**entry, os_type="windows", lang="English") for _, entry in self.entries]
        game = cli.AttrDict(id=1, title="fixture", folder_name="fixture", downloads=entries, extras=[])
        with patch.object(cli, "makeGOGSession"), patch.object(cli, "load_manifest", return_value=[game]), \
                patch.dict("os.environ", GOGDL_REPLACE_DOWNLOAD="1"):
            cli.cmd_download(str(self.root), False, [], False, ["1"], ["windows"], ["en"], False, False,
                             False, [], False, False, True, False,
                             archive_file=["part.bin", "4", entries[1].md5])
        self.assertEqual({p.name: p.read_bytes() for p in game_dir.iterdir()},
                         {"part.bin": b"need", "notes": b"keep"})
