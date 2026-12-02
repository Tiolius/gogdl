"""Run with Playwright and Chromium installed, optionally setting CHROMIUM_PATH."""
import json
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path
import unittest

from gogdl_backend import Backend

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright is required for the browser smoke test")
class NavigationTests(unittest.TestCase):
    def test_catalog_search_queue_and_controls(self):
        backend = Backend()
        assets = Path(__file__).resolve().parents[1] / "assets"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
            page = browser.new_page(viewport={"width": 600, "height": 680})
            page.add_init_script("""
                window.chrome.webview = {
                    postMessage(message) { window.lastAction = JSON.parse(message); document.body.dataset.lastAction = window.lastAction.action },
                    addEventListener(_, handler) {
                        window.receive = (kind, data) => handler({data: JSON.stringify({kind, data})})
                    }
                }
            """)
            page.route("http://localhost/**", lambda route: route.fulfill(
                path=assets / route.request.url.split("localhost/")[1]))
            page.goto("http://localhost/index.html")

            def push(kind, data):
                page.evaluate("([kind, data]) => window.receive(kind, data)", [kind, data])

            games = [[str(i), f"Example {i}", f"example_{i}", 1024] for i in range(12)]
            backend.catalog = {game[0]: {"title": game[1]} for game in games}
            for language, theme in [("en", "light"), ("ru", "dark")]:
                backend.settings.update(language=language, theme=theme)
                push("settings", backend.settings_info())
                counts = [0, 1, 2, 5, 11, 21, 22, 626]
                nouns = ["игр", "игра", "игры", "игр", "игр", "игра", "игры", "игр"]
                for count, ru in zip(counts, nouns):
                    push("state", dict(backend.snapshot(), catalogStatus="", catalogCount=count))
                    noun = ru if language == "ru" else ("game" if count == 1 else "games")
                    self.assertEqual(page.locator("#catalogStatus").inner_text(), f"· {count} {noun}")
                push("catalog", games)
                push("state", backend.snapshot())
                self.assertEqual(page.locator("#sidebar button").count(), 2)
                page.fill("#search", "")
                self.assertEqual(page.locator("#matches button").count(), 0)
                page.fill("#search", "Example")
                self.assertEqual(page.locator("#matches button").count(), 5)
                page.fill("#search", "11")
                page.locator("#matches button").first.click()
                page.click("#enqueueGame")
                self.assertEqual(page.evaluate("window.lastAction"), {"action": "enqueue", "value": "11"})
                backend.enqueue("11")
                push("state", backend.snapshot())
                self.assertTrue(page.locator("#queue input").is_checked())
                page.click("#downloadQueue")
                self.assertEqual(page.evaluate("window.lastAction"), {"action": "queue", "value": ["11"]})
                push("state", dict(backend.snapshot(), busy=True, log="Example 11"))
                self.assertEqual(page.locator("#log").inner_text(), "Example 11")
                page.click("#stop")
                page.click("#dialogAccept")
                page.locator('body[data-last-action="stop"]').wait_for()
                push("state", backend.snapshot())
                page.focus("#settings")
                page.keyboard.press("Enter")
                self.assertTrue(page.locator("#preferences").is_visible())
                page.click("#navCatalog")
                self.assertTrue(page.locator("#home").evaluate("(p) => p.scrollWidth <= p.clientWidth"))
                backend.pending.clear()
                push("state", backend.snapshot())
            browser.close()


class LegacySettingsTests(unittest.TestCase):
    def test_startup_ignores_retired_settings_without_touching_files(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            sample = Path(directory) / "installer.bin"
            sample.write_bytes(b"installer")
            saved = json.dumps({"language": "ru", "archive_root": directory, "archive_matches": [sample.name]})
            path.write_text(saved, encoding="utf-8")
            with patch("gogdl_backend.SETTINGS", path):
                backend = Backend()
            self.assertEqual(backend.settings["language"], "ru")
            self.assertNotIn("archive_root", backend.settings)
            self.assertEqual(path.read_text(encoding="utf-8"), saved)
            self.assertEqual(sample.read_bytes(), b"installer")


class DownloadLifecycleTests(unittest.TestCase):
    def test_stop_queued_download_and_keep_log(self):
        import time
        backend = Backend()
        backend.catalog = {"7": {"title": "sample"}}
        with TemporaryDirectory() as directory:
            cli = Path(directory) / "fixture.py"
            cli.write_text("import time\nprint('fixture progress', flush=True)\ntime.sleep(10)", encoding="utf-8")
            backend.settings["destination"] = directory
            backend.enqueue("7")
            with patch("gogdl_backend.CLI", cli):
                backend.download(["7"], batch=True)
                try:
                    deadline = time.monotonic() + 3
                    while "fixture progress" not in backend.logs and time.monotonic() < deadline:
                        backend.poll()
                        time.sleep(0.01)
                    self.assertIn("fixture progress", backend.logs)
                finally:
                    backend.stop()
                    backend.process.wait(timeout=3)
                deadline = time.monotonic() + 3
                while backend.process and time.monotonic() < deadline:
                    backend.poll()
                    time.sleep(0.01)
                self.assertFalse(backend.snapshot()["busy"])
                self.assertIn("7", backend.pending)
                self.assertEqual(backend.status, "Остановлено")
