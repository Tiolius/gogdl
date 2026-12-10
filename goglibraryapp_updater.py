"""Download and install the application's GitHub main snapshot."""

import hashlib
import io
import json
import re
from http.client import HTTPException
import os
import shutil
import stat
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

REPOSITORY = "Tiolius/GogLibraryApp"
ARCHIVE_URL = f"https://codeload.github.com/{REPOSITORY}/zip/refs/heads/main"
MAX_SIZE = 32 * 1024 * 1024
ROOT_FILES = {
    "goglibraryapp_backend.py", "goglibraryapp_settings.py", "goglibraryapp_updater.py", "goglibraryapp_window.py",
    "gogrepoc.py", "Start-GogLibraryApp.cmd", "Setup-GogLibraryApp.cmd", "requirements.txt",
    "README.md", "LICENSE-gogrepoc.txt",
}
REQUIRED = ROOT_FILES | {"assets/index.html", "assets/app.css", "assets/app.js"}


def available_release(installed):
    url = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
    try:
        with urlopen(url, timeout=5) as response:
            release = json.loads(response.read(256 * 1024))
        tag = release.get("tag_name") if isinstance(release, dict) else None
        if not isinstance(tag, str) or not re.fullmatch(r"[vV]?[0-9]+(?:\.[0-9]+){2}", tag):
            return ""
        version = tag.lstrip("vV")
        if tuple(map(int, version.split("."))) > tuple(map(int, installed.split("."))):
            return version
    except (OSError, HTTPException, ValueError):
        pass
    return ""


def application_file(name):
    parts = name.split("/")
    return (name in ROOT_FILES or
            len(parts) == 2 and parts[0] == "assets" and
            Path(name).suffix in {".css", ".js", ".html", ".ico", ".ttf", ".txt", ".json"} or
            len(parts) == 3 and parts[:2] == ["assets", "material"] and name.endswith(".svg"))


def read_archive(data):
    files = {}
    seen = set()
    total = 0
    with ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            _, _, name = entry.filename.partition("/")
            if not application_file(name):
                continue
            parts = name.split("/")
            if (any(not part or part in {".", ".."} or part.endswith((".", " ")) or
                    any(char in part for char in '\\:<>"|?*') for part in parts)
                    or stat.S_ISLNK(entry.external_attr >> 16)
                    or name.lower() in seen):
                raise ValueError("Invalid path in GitHub archive")
            seen.add(name.lower())
            total += entry.file_size
            if total > MAX_SIZE:
                raise ValueError("GitHub archive is too large")
            files[name] = archive.read(entry)
    if not REQUIRED <= files.keys():
        raise ValueError("The main branch does not yet contain a compatible app update")
    return files


def target_file(project, name):
    target = project / name
    if target.resolve() != target:
        raise ValueError("Application file redirects outside its expected path")
    return target


def download_update(project):
    with urlopen(ARCHIVE_URL, timeout=20) as response:
        data = response.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise ValueError("GitHub archive is too large")
    files = read_archive(data)
    changed = {}
    for name, content in files.items():
        target = target_file(project, name)
        if not target.is_file() or target.read_bytes() != content:
            changed[name] = content
    return changed


def ensure_runtime(project):
    runtime = project / ".goglibraryapp-runtime"
    python = Path(sys.executable)
    if python.parent == runtime and (runtime / "pythonw.exe").is_file():
        return runtime

    requirements = project / "requirements.txt"
    contents = requirements.read_bytes()
    fingerprint = hashlib.sha256(contents)
    fingerprint.update(sys.version.encode())
    fingerprint.update(sysconfig.get_platform().encode())
    dependencies = runtime / fingerprint.hexdigest()
    if dependencies.is_dir():
        return dependencies

    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    runtime.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="install-", dir=runtime) as work:
        staged = Path(work) / "packages"
        staged.mkdir()
        result = subprocess.run(
            [str(python), "-m", "pip", "--disable-pip-version-check", "install",
             "--target", str(staged), "-r", str(requirements)],
            cwd=project, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode:
            details = "\n".join(result.stdout.strip().splitlines()[-12:])
            raise OSError(f"Could not install GogLibraryApp's Python dependencies.\n\n{details}")
        if requirements.read_bytes() != contents:
            raise OSError("requirements.txt changed during installation. Start GogLibraryApp again.")
        try:
            staged.rename(dependencies)
        except OSError:
            if not dependencies.is_dir():
                raise
    return dependencies


def install_and_restart(project, files):
    """Apply the staged files after the application window has closed."""
    applied = []
    work = Path(tempfile.mkdtemp(prefix=".goglibraryapp-update-", dir=project))
    keep_backup = False
    try:
        for index, data in enumerate(files.values()):
            (work / f"new-{index}").write_bytes(data)

        try:
            for index, name in enumerate(files):
                target = target_file(project, name)
                backup = work / f"old-{index}"
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    os.replace(target, backup)
                applied.append((target, backup))
                os.replace(work / f"new-{index}", target)
            if "requirements.txt" in files:
                ensure_runtime(project)
            restart(project)
        except (OSError, ValueError):
            for target, backup in reversed(applied):
                try:
                    if backup.exists():
                        os.replace(backup, target)
                    else:
                        target.unlink(missing_ok=True)
                except OSError:
                    keep_backup = True
            if keep_backup:
                raise OSError(f"Could not restore all application files. Backups: {work}")
            raise
    finally:
        if not keep_backup:
            shutil.rmtree(work, ignore_errors=True)


def restart(project):
    subprocess.Popen([sys.executable, str(project / "goglibraryapp_window.py")], cwd=project)


if __name__ == "__main__":
    ensure_runtime(Path(__file__).resolve().parent)
