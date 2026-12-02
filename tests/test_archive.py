import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from gogdl_backend import scan_archive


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
