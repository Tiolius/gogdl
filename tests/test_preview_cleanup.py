import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / ".github/scripts"), *sys.path]):
    import cleanup_previews as preview


class PreviewCleanupTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.tag = "pr-18-" + self.sha[:12]
        self.row = dict(id=31, tag_name=self.tag, published_at="2026-12-01T09:00:00Z", draft=False,
                        prerelease=True, target_commitish=self.sha, author={"login": "github-actions[bot]"},
                        name="GogLibraryApp PR #18 (aaaaaaaaaaaa)",
                        body="Portable Windows x64 preview for #18. Extract the ZIP and run GogLibraryApp.exe.")
        self.pr = dict(number=18, state="closed", merged=True, merged_at="2026-12-01T10:00:00Z",
                       head=dict(ref="work", sha=self.sha, repo={"full_name": preview.NAME}),
                       base=dict(ref="main", repo={"full_name": preview.NAME}))
        self.data = {"pulls/18": self.pr, "releases/31": self.row,
                     f"git/ref/tags/{self.tag}": {"object": {"type": "commit", "sha": self.sha}}}
        self.deletes = []

    def fake_api(self, path, method="GET"):
        if method == "DELETE":
            self.deletes.append(path)
            return None
        return self.data[path]

    def run_cleanup(self, apply=True, only=None):
        with patch.object(preview, "inventory", return_value=[self.row]), patch.object(preview, "api", self.fake_api), \
                redirect_stdout(StringIO()) as output:
            preview.cleanup(apply, only)
        return output.getvalue()

    def test_only_verified_release_id_is_deleted(self):
        self.assertIn(self.tag, self.run_cleanup(False))
        self.assertFalse(self.deletes)
        self.run_cleanup(only=19)
        self.assertFalse(self.deletes)
        self.run_cleanup()
        self.assertEqual(self.deletes, ["releases/31"])

    def test_stable_draft_unrelated_and_changed_release(self):
        for changes in (dict(prerelease=False), dict(draft=True), dict(tag_name="v1.0.0"),
                        dict(tag_name=self.tag + "-other"), dict(target_commitish="b" * 40),
                        dict(author={"login": "someone"}), dict(name="Other preview"), dict(body="Other")):
            self.assertIsNone(preview.identity(dict(self.row, **changes)))
        for exact in (None, dict(self.row, draft=True), dict(self.row, id=32)):
            self.data["releases/31"] = exact
            self.run_cleanup()
        self.assertFalse(self.deletes)

    def test_pr_and_tag_guards(self):
        for changes in (dict(state="open"), dict(merged=False), dict(merged_at=None),
                        dict(head=dict(self.pr["head"], ref="other")),
                        dict(head=dict(self.pr["head"], repo={"full_name": "fork/goglibraryapp"})),
                        dict(base=dict(self.pr["base"], ref="other"))):
            self.data["pulls/18"] = dict(self.pr, **changes)
            self.run_cleanup()
        self.data["pulls/18"] = self.pr
        self.data[f"git/ref/tags/{self.tag}"]["object"]["sha"] = "b" * 40
        self.run_cleanup()
        self.assertFalse(self.deletes)

    def test_previous_revision_must_belong_to_pr(self):
        self.pr["head"]["sha"] = "c" * 40
        with patch.object(subprocess, "check_output", side_effect=["b" * 40, self.sha + "\n"]):
            self.run_cleanup()
            self.assertFalse(self.deletes)
            self.run_cleanup()
        self.assertEqual(self.deletes, ["releases/31"])

    def test_concurrent_404_is_success_other_errors_surface(self):
        with patch.object(subprocess, "run") as run:
            for method in ("GET", "DELETE"):
                run.return_value = subprocess.CompletedProcess([], 1, "", "gh: Not Found (HTTP 404)\n")
                self.assertIsNone(preview.api("releases/31", method))
            run.return_value = subprocess.CompletedProcess([], 1, "", "gh: Forbidden (HTTP 403)")
            with self.assertRaises(RuntimeError):
                preview.api("releases/31", "DELETE")
