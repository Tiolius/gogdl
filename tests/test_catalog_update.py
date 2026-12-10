import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import goglibraryapp_backend as desktop
import gogrepoc as cli


class CatalogUpdateTests(unittest.TestCase):
    def test_partial_refresh_saves_successes_and_retries_failed_game(self):
        products = [
            dict(id=game_id, slug=f"game-{game_id}", title=f"Game {game_id}",
                 category="test", url="", image="", rating=0, updates=1)
            for game_id in (101, 102, 103)
        ]
        nested_dlc = dict(title="Nested DLC", backgroundImage="", cdKey="",
                          downloads=[("English", {"windows": []})], galaxyDownloads=[], extras=[], dlcs=[])
        dlc = dict(nested_dlc, title="Expansion", dlcs=[nested_dlc])
        details = dict(backgroundImage="", cdKey="", forumLink="", changelog="", releaseTimestamp=0,
                       messages=[], downloads=[], galaxyDownloads=[], extras=[], dlcs=[dlc])
        attempted = []
        failing = {102}

        def request(_session, url, **_kwargs):
            if url.endswith("/getFilteredProducts"):
                return SimpleNamespace(json=lambda: {"products": products, "totalPages": 1})
            game_id = int(url.rsplit("/", 1)[-1].split(".")[0])
            attempted.append(game_id)
            if game_id in failing:
                # Fail while processing a DLC, after the game detail object has been populated.
                return SimpleNamespace(json=lambda: dict(details, dlcs=[{"title": "Incomplete DLC"}]))
            return SimpleNamespace(json=lambda: details)

        def refresh(mode):
            cli.cmd_update(["windows"], ["en"], False, False, False, [], [], False,
                           "standalone", mode, False, True, True, False, False, False)

        original_dir = Path.cwd()
        with TemporaryDirectory() as temporary, patch.object(cli, "request", side_effect=request), \
                patch.object(cli, "makeGOGSession"), patch.object(cli, "log_exception"), \
                patch.dict(os.environ, {"GOGLIBRARYAPP_REPORT_UPDATES": "1"}):
            os.chdir(temporary)
            try:
                cli.save_manifest([cli.AttrDict(id=102, title="game-102", long_title="Game 102",
                                                changelog="", serials={}, downloads=[], extras=[])])
                with self.assertRaises(SystemExit) as failure:
                    refresh("resume")
                self.assertEqual(failure.exception.code, cli.PARTIAL_UPDATE_EXIT)
                self.assertEqual(attempted, [101, 102, 103])
                games = {game.id: game for game in cli.load_manifest()}
                self.assertEqual(games[101].available_langs["Expansion"], ["English"])
                self.assertEqual(games[103].available_os_types["Nested DLC"], {"English": ["windows"]})
                self.assertNotIn("available_langs", games[102])
                failed, checkpoint = cli.load_resume_manifest()
                self.assertEqual(failed.id, 102)
                self.assertNotIn("available_langs", failed)
                self.assertFalse(checkpoint.complete)

                attempted.clear()
                failing.clear()
                refresh("onlyresume")
                self.assertEqual(attempted, [102])
                self.assertEqual([game.id for game in cli.load_manifest()], [101, 102, 103])
                checkpoint, = cli.load_resume_manifest()
                self.assertTrue(checkpoint.complete)
            finally:
                os.chdir(original_dir)

    def test_desktop_keeps_queue_entries_across_partial_refresh_and_resume(self):
        with TemporaryDirectory() as temporary, \
                patch.object(desktop, "SETTINGS", Path(temporary) / "settings.json"):
            backend = desktop.Backend()
        backend.action = "update"
        backend.pending = {"99": "previous-selection"}

        def finish(lines, exit_code):
            backend.process = SimpleNamespace(stdout=io.BytesIO(lines), stdin=None, wait=lambda: exit_code)
            desktop.read_process(backend.process, backend.events)
            backend.poll()

        with patch.object(backend, "load_catalog") as load_catalog:
            finish(b"12:00:00 | GOGLIBRARYAPP_UPDATE 101 game-101\n", cli.PARTIAL_UPDATE_EXIT)
            self.assertEqual(set(backend.pending), {"99", "101"})
            self.assertIn("Обновление каталога завершено частично", backend.snapshot()["log"])
            backend.checked = {}
            finish(b"12:01:00 | GOGLIBRARYAPP_UPDATE_RESUMING\n12:01:01 | GOGLIBRARYAPP_UPDATE 102 game-102\n", 0)
            self.assertEqual(set(backend.pending), {"99", "101", "102"})
            self.assertEqual(load_catalog.call_count, 2)
