import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

script = Path(__file__).resolve().parents[1] / ".github/scripts/retain_releases.py"
spec = importlib.util.spec_from_file_location("retain_releases", script)
retention = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retention)


def release(i):
    return dict(id=i, tag_name=f"v{i}", published_at=f"2026-12-0{i}T00:00:00Z", draft=False, prerelease=False)


class RetentionTests(unittest.TestCase):
    def test_publication_order_and_exclusions(self):
        rows = [release(i) for i in (2, 4, 1, 3)]
        rows.extend([dict(release(5), draft=True), dict(release(6), prerelease=True)])
        keep, old = retention.plan(rows, 4)
        self.assertEqual([r[1] for r in keep], [4, 3, 2])
        self.assertEqual([r[1] for r in old], [1])
        with self.assertRaises(ValueError):
            retention.plan(rows, 1)
        rows[2]["published_at"] = rows[0]["published_at"]
        with self.assertRaises(ValueError):
            retention.plan(rows, 4)

    def test_dry_run_and_changed_inventory(self):
        rows = [release(i) for i in range(1, 5)]
        with patch.object(retention, "get", return_value={"id": 4}), patch.object(retention, "tag_ref", return_value="sha"), \
                patch.object(retention, "inventory", side_effect=[rows, rows, rows + [release(5)]]), \
                patch.object(retention, "gh") as api:
            retention.retain(False)
            with self.assertRaises(ValueError):
                retention.retain(True)
            api.assert_not_called()

    def test_asset_gate(self):
        with TemporaryDirectory() as tmp:
            asset = Path(tmp) / retention.ASSET
            asset.write_bytes(b"zip")
            item = dict(name=retention.ASSET, size=3, state="uploaded",
                        digest="sha256:" + retention.hashlib.sha256(b"zip").hexdigest())
            row = dict(release(1), assets=[item])
            with patch.object(retention, "get", return_value=row):
                self.assertEqual(retention.verify_upload("v1", asset), 1)
                for rewrite in [dict(digest="wrong"), dict(size=0), dict(state="new")]:
                    row["assets"] = [dict(item, **rewrite)]
                    with self.assertRaises(ValueError):
                        retention.verify_upload("v1", asset)
