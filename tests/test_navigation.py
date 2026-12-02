"""Run with Playwright and Chromium installed, optionally setting CHROMIUM_PATH."""
import os
from pathlib import Path
import unittest

from gogdl_backend import Backend

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright is required for the browser smoke test")
class NavigationTests(unittest.TestCase):
    def test_sections_preserve_scan_and_queue(self):
        backend = Backend()
        assets = Path(__file__).resolve().parents[1] / "assets"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
            page = browser.new_page(viewport={"width": 600, "height": 680})
            page.add_init_script("""
                window.chrome.webview = {
                    postMessage(message) { window.lastAction = JSON.parse(message).action },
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

            push("settings", backend.settings_info())
            push("catalog", [["1", "Example", "example", 1024]])
            state = dict(backend.snapshot(), archiveRoot="D:/Archive", queue=[["1", "Example"]])
            push("state", state)
            page.click("#navDownloads")
            page.check("#queue input")
            page.click("#navLibrary")
            self.assertEqual(page.evaluate("window.lastAction"), "openArchive")
            push("archiveLibrary", {"recognized": [["example.exe", "1", "setup.exe"]]})
            self.assertIn("example.exe", page.locator("#libraryFiles").inner_text())
            page.focus("#settings")
            page.keyboard.press("Enter")
            self.assertTrue(page.locator("#preferences").is_visible())
            page.click("#navCatalog")
            push("state", dict(state, scanning=True, busy=True))
            page.click("#navDownloads")
            self.assertTrue(page.locator("#queue input").is_checked())
            page.click("#navCatalog")
            self.assertTrue(page.locator("#scanPanel").is_visible())
            self.assertTrue(page.locator("#home").evaluate("(p) => p.scrollWidth <= p.clientWidth"))
            browser.close()
