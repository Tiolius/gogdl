"""Run with Playwright and Chromium installed, optionally setting CHROMIUM_PATH."""
import json
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path
import unittest

from goglibraryapp_backend import Backend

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

            games = [[str(i), f"Example {i}", f"example_{i}", 1024] for i in range(24)]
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
                field, menu = page.locator("#search"), page.locator("#matches")
                options = menu.get_by_role("option")
                field.fill("")
                field.click()
                self.assertEqual(options.count(), 24)
                self.assertFalse(page.locator("#downloadGame").is_enabled())
                box, popup = field.bounding_box(), menu.bounding_box()
                self.assertEqual((box["x"], box["width"]), (popup["x"], popup["width"]))
                self.assertAlmostEqual(box["y"] + box["height"], popup["y"], delta=1)
                self.assertEqual(menu.evaluate("(m) => m.clientHeight"), 10 * 36)
                home = page.locator("#home")
                before = home.evaluate("(p) => p.scrollTop")
                menu.hover()
                page.mouse.wheel(0, 180)
                page.wait_for_function("(m) => m.scrollTop > 0", arg=menu.element_handle())
                page.mouse.wheel(0, 3000)
                page.wait_for_function("(m) => m.scrollTop + m.clientHeight >= m.scrollHeight", arg=menu.element_handle())
                page.mouse.wheel(0, 500)
                page.mouse.wheel(0, -3000)
                page.wait_for_function("(m) => m.scrollTop === 0", arg=menu.element_handle())
                page.mouse.wheel(0, -500)
                self.assertEqual(home.evaluate("(p) => p.scrollTop"), before)
                self.assertEqual(field.bounding_box(), box)
                field.press("Escape")
                self.assertTrue(menu.is_hidden())
                page.click("#toggleGames")
                self.assertTrue(menu.is_visible())
                page.click("#pageHeading")
                self.assertTrue(menu.is_hidden())
                field.press("ArrowDown")
                field.press("Shift+Tab")
                self.assertTrue(menu.is_hidden())
                self.assertTrue(page.locator("#update").evaluate("(p) => p === document.activeElement"))
                field.fill("absent")
                self.assertEqual(options.count(), 0)
                self.assertEqual(menu.inner_text(), "Совпадений нет" if language == "ru" else "No matches")
                field.fill("Example 1")
                self.assertEqual(options.count(), 11)
                field.fill("11")
                field.press("ArrowDown")
                field.press("Enter")
                self.assertTrue(menu.is_hidden())
                self.assertEqual(field.input_value(), "Example 11")
                field.press("Tab")
                self.assertTrue(page.locator("#enqueueGame").evaluate("(p) => p === document.activeElement"))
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
            with patch("goglibraryapp_backend.SETTINGS", path):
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
            with patch("goglibraryapp_backend.CLI", cli):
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
