"""Preview merged GogLibraryApp PR release cleanup. Pass --apply to delete verified release IDs."""
import argparse
import json
import re
import subprocess

from retain_releases import inventory, REPO

NAME = REPO.removeprefix("repos/")
TAG = re.compile(r"pr-([1-9][0-9]*)-([0-9a-f]{12})")


def api(path, method="GET"):
    response = subprocess.run(["gh", "api", "--method", method, f"{REPO}/{path}"],
                              text=True, capture_output=True)
    if response.returncode:
        if re.search(r"\(HTTP 404\)\s*$", response.stderr):
            return None
        raise RuntimeError(f"{method} {path}: {response.stderr.strip()}")
    return json.loads(response.stdout) if response.stdout.strip() else None


def identity(row):
    if not row or row.get("draft") is not False or row.get("prerelease") is not True or not row.get("published_at"):
        return None
    tag = row.get("tag_name", "")
    match = TAG.fullmatch(tag)
    if not match:
        return None
    number, prefix = match.groups()
    sha = row.get("target_commitish", "")
    if (not re.fullmatch(r"[0-9a-f]{40}", sha) or not sha.startswith(prefix)
            or row.get("author", {}).get("login") != "github-actions[bot]"
            or row.get("name") != f"GogLibraryApp PR #{number} ({prefix})"
            or row.get("body") != f"Portable Windows x64 preview for #{number}. Extract the ZIP and run GogLibraryApp.exe."):
        return None
    return int(number), tag, sha


def eligible(pr, number):
    return (pr and pr.get("number") == number and pr.get("state") == "closed" and pr.get("merged") is True
            and pr.get("merged_at") and pr["base"]["ref"] == "main" and pr["head"]["ref"] == "work"
            and all((pr[side].get("repo") or {}).get("full_name") == NAME for side in ("base", "head")))


def cleanup(apply=False, only=None):
    for row in inventory():
        candidate = identity(row)
        if not candidate:
            continue
        number, tag, sha = candidate
        if only is not None and only != number:
            continue
        pr = api(f"pulls/{number}")
        if not eligible(pr, number):
            continue
        if sha != pr["head"]["sha"]:
            commits = subprocess.check_output(["gh", "api", "--paginate", f"{REPO}/pulls/{number}/commits?per_page=100",
                                              "--jq", ".[].sha"], text=True)
            if sha not in commits.splitlines():
                continue
        ref = api(f"git/ref/tags/{tag}")
        if not ref or ref["object"]["type"] != "commit" or ref["object"]["sha"] != sha:
            continue
        path = f"releases/{int(row['id'])}"
        current = api(path)
        if not current or current["id"] != row["id"] or identity(current) != candidate:
            continue
        print(f"{'Removing' if apply else 'Would remove'} release {row['id']}: {tag}", flush=True)
        if apply:
            api(path, "DELETE")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--pr", type=int, help="Check a single PR after publishing its ZIP")
    args = parser.parse_args()
    cleanup(args.apply, args.pr)
