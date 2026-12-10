"""Retain the three most recently published stable GogLibraryApp releases."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.parse import quote

REPO = "repos/Tiolius/GogLibraryApp"
ASSET = "GogLibraryApp-Windows-x64.zip"


def gh(*args):
    return subprocess.check_output(["gh", "api", *args], text=True)


def get(path):
    return json.loads(gh(f"{REPO}/{path}"))


def inventory():
    rows = gh("--paginate", f"{REPO}/releases?per_page=100", "--jq", ".[] | @json")
    return [json.loads(row) for row in rows.splitlines()]


def plan(rows, latest):
    stable = []
    for row in rows:
        if row["draft"] or row["prerelease"]:
            continue
        published = datetime.fromisoformat(row["published_at"].replace("Z", "+00:00"))
        stable.append((published, row["id"], row["tag_name"]))
    stable.sort(reverse=True)
    if len({item[1] for item in stable}) != len(stable):
        raise ValueError("Duplicate release IDs")
    if len(stable) > 3 and stable[2][0] == stable[3][0]:
        raise ValueError("Publication times tie at the retention boundary")
    if latest not in {item[1] for item in stable[:3]}:
        raise ValueError("GitHub Latest is outside the three newest published stable releases")
    return stable[:3], stable[3:]


def snapshot():
    return plan(inventory(), get("releases/latest")["id"])


def tag_ref(tag):
    return get("git/ref/tags/" + quote(tag, safe=""))["object"]["sha"]


def verify_upload(tag, artifact):
    release = get("releases/tags/" + quote(tag, safe=""))
    if release["tag_name"] != tag or release["draft"] or release["prerelease"] or not release["published_at"]:
        raise ValueError("Expected a published stable release")
    with artifact.open("rb") as stream:
        digest = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
    matches = [asset for asset in release["assets"] if asset["name"] == ASSET]
    if len(matches) != 1 or matches[0]["state"] != "uploaded" or matches[0]["digest"] != digest or not (
        matches[0]["size"] == artifact.stat().st_size > 0
    ):
        raise ValueError("Published ZIP does not match the successfully built artifact")
    return release["id"]


def retain(apply, release_id=None):
    keep, old = snapshot()
    if release_id is not None and release_id not in {item[1] for item in keep}:
        raise ValueError("The newly published release is outside the retention window")
    print("Keep:", [tag for _, _, tag in keep], "Older:", [tag for _, _, tag in old], flush=True)
    refs = {tag: tag_ref(tag) for _, _, tag in old}
    if not apply:
        return
    for n, (_, rid, tag) in enumerate(old):
        if snapshot() != (keep, old[n:]):
            raise ValueError("Stable release inventory changed")
        exact = get(f"releases/{rid}")
        if exact["id"] != rid or exact["tag_name"] != tag or exact["draft"] or exact["prerelease"] or not exact["published_at"]:
            raise ValueError("Release identity or status changed")
        if tag_ref(tag) != refs[tag]:
            raise ValueError("Tag changed")
        gh("--method", "DELETE", f"{REPO}/releases/{rid}")
        print("Deleted release:", rid, tag, flush=True)
    if snapshot() != (keep, []):
        raise ValueError("Unexpected stable releases after cleanup")
    for tag, sha in refs.items():
        if tag_ref(tag) != sha:
            raise ValueError("Tag verification failed: " + tag)
    print("Verified retained releases and original tag references.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--published-tag")
    parser.add_argument("--artifact", type=Path)
    args = parser.parse_args()
    if bool(args.published_tag) != bool(args.artifact):
        parser.error("Supply both --published-tag and --artifact")
    retain(args.apply, verify_upload(args.published_tag, args.artifact) if args.artifact else None)
