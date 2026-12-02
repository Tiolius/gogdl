"""Application state and background jobs for the WebView2 interface."""

import ast
import codecs
import json
import math
import os
import queue
import re
import runpy
import secrets
import shutil
import subprocess
import sys
import threading
import time
import sqlite3
import stat
from contextlib import contextmanager
from collections import defaultdict, deque
from dataclasses import asdict
from fnmatch import fnmatch
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from gogdl_updater import available_release, download_update
from gogdl_settings import DOWNLOAD_FIELDS, LOG_FIELDS, UPDATE_FIELDS, cli_options, language_codes, load_settings, save_settings, validate_settings

APP_VERSION = "0.7.0"
APP_AUTHOR = "Evered"
APP_VERSION_DATE = "2026-12-03"
PROJECT = Path(__file__).resolve().parent
CLI = PROJECT / "gogrepoc.py"
SETTINGS = PROJECT / "gogdl-settings.json"
FIELD_GROUPS = {"Каталог": UPDATE_FIELDS, "Загрузка": DOWNLOAD_FIELDS, "Журнал": LOG_FIELDS}
FIELDS = (*UPDATE_FIELDS, *DOWNLOAD_FIELDS, *LOG_FIELDS)
RESUME_PROMPT = "(D)iscard incompatible manifest or (A)bort? (D/d/A/a): "


def callback_code(url, expected_state):
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.netloc != "embed.gog.com" or parsed.path != "/on_login_success":
        return None
    params = parse_qs(parsed.query, keep_blank_values=True)
    codes = params.get("code", [])
    states = params.get("state", [])
    if len(codes) != 1 or not codes[0] or len(states) != 1:
        return None
    if secrets.compare_digest(states[0].encode(), expected_state.encode()):
        return codes[0]
    return None


def auth_url(state):
    cli = runpy.run_path(str(CLI))
    return cli["GOG_AUTH_URL"] + "?" + urlencode({
        "client_id": cli["GOG_CLIENT_ID"],
        "redirect_uri": cli["GOG_GALAXY_REDIRECT_URL"] + "?origin=client",
        "response_type": "code",
        "layout": "client2",
        "state": state,
    })


def format_size(size):
    for unit in ("Б", "КиБ", "Mb", "Gb", "ТиБ"):
        if size < 1024 or unit == "ТиБ":
            value = f"{size:.2f}".rstrip("0").rstrip(".").replace(".", ",")
            return f"{value} {unit}"
        size /= 1024


def read_process(process, events):
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    pending = ""
    with process.stdout:
        while chunk := process.stdout.read1(8192):
            pending += decoder.decode(chunk)
            while "\n" in pending:
                line, pending = pending.split("\n", 1)
                match = re.search(r"\| GOGDL_UPDATE (\d+) (\S+)\s*$", line)
                events.put(("game", match.groups()) if match else ("log", line))
            if pending.endswith(RESUME_PROMPT):
                pending = ""
                events.put(("resume", True))
    if pending:
        events.put(("log", pending))
    events.put(("exit", process.wait()))


class ScanCancelled(Exception):
    pass


def file_signature(meta):
    return (meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns, meta.st_dev, meta.st_ino)


def is_redirect(meta):
    return stat.S_ISLNK(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


@contextmanager
def archive_cache(path, root):
    db = None
    try:
        if path and not path.resolve().is_relative_to(root):
            path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(path, timeout=0.1)
            db.execute("CREATE TABLE IF NOT EXISTS hashes (path TEXT PRIMARY KEY, signature TEXT, md5 TEXT)")
    except (OSError, sqlite3.Error):
        if db:
            db.close()
        db = None
    try:
        yield db
        if db:
            try:
                db.commit()
            except sqlite3.Error:
                pass
    finally:
        if db:
            db.close()


def scan_archive(root, entries, *, cache_path=None, full=False, progress=None, cancel=None):
    from gogrepoc import hashfile

    started = time.monotonic()
    root = Path(root).absolute()
    if root.resolve(strict=True) != root or is_redirect(root.lstat()) or not root.is_dir():
        raise ValueError(str(root))
    by_size = defaultdict(lambda: defaultdict(list))
    unverifiable = []
    unchecked_names = set()
    expected = set()
    candidates = []
    state = dict(stage="list", candidates=0, done=0, totalBytes=0, readBytes=0, cachedBytes=0,
                 hits=0, file="")
    last = 0

    def checkpoint():
        if cancel and cancel.is_set():
            raise ScanCancelled()

    def publish(force=False):
        nonlocal last
        checkpoint()
        now = time.monotonic()
        if progress and (force or now - last >= 0.15):
            last = now
            progress(state.copy())

    publish(True)
    for game, entry in entries:
        publish()
        name, size, digest = (entry.get(field) for field in ("name", "size", "md5"))
        if not name or type(size) is not int or size < 0 or not re.fullmatch("[a-fA-F0-9]{32}", digest or ""):
            unverifiable.append(f"{game} / {name or entry.get('desc', '?')}")
            unchecked_names.add((name or "").casefold())
            continue
        key = (game, name, size, digest.lower())
        if key not in expected:
            expected.add(key)
            by_size[size][key[3]].append(key)

    found = set()
    recognized, unknown = [], []
    incomplete = False

    def failed(error):
        nonlocal incomplete
        incomplete = True
        unverifiable.append(str(error))

    def unmatched(path):
        target = unverifiable if path.name.casefold() in unchecked_names else unknown
        target.append(str(path.relative_to(root)))

    directories = [root]
    while directories:
        directory = directories.pop()
        publish()
        try:
            if directory.resolve(strict=True) != directory or is_redirect(directory.lstat()):
                unverifiable.append(str(directory.relative_to(root)))
                continue
            with os.scandir(directory) as children:
                for child in children:
                    publish()
                    path = Path(child.path)
                    try:
                        meta = child.stat(follow_symlinks=False)
                    except OSError as error:
                        failed(error)
                        continue
                    if is_redirect(meta):
                        unverifiable.append(str(path.relative_to(root)))
                    elif stat.S_ISDIR(meta.st_mode):
                        directories.append(path)
                    elif not stat.S_ISREG(meta.st_mode):
                        unverifiable.append(str(path.relative_to(root)))
                    elif meta.st_size in by_size:
                        candidates.append((path, file_signature(meta)))
                        state["candidates"] += 1
                        state["totalBytes"] += meta.st_size
                    else:
                        unmatched(path)
        except OSError as error:
            failed(error)

    indexed = time.monotonic()
    state["stage"] = "verify"

    def read_chunk(count):
        state["readBytes"] += count
        publish()

    with archive_cache(cache_path, root) as db:
        for path, signature in candidates:
            relative = str(path.relative_to(root))
            state["file"] = relative
            publish(force=state["done"] == 0)
            try:
                meta = path.lstat()
                if is_redirect(meta) or path.resolve(strict=True) != path or file_signature(meta) != signature:
                    raise OSError(relative)
                key = os.path.normcase(str(path))
                stamp = json.dumps(signature)
                digest = None
                if db and not full:
                    try:
                        row = db.execute("SELECT md5 FROM hashes WHERE path=? AND signature=?", (key, stamp)).fetchone()
                        if row and isinstance(row[0], str) and re.fullmatch("[0-9a-f]{32}", row[0]):
                            digest = row[0]
                    except sqlite3.Error:
                        pass
                cached = digest is not None
                if not cached:
                    with path.open("rb") as stream:
                        if file_signature(os.fstat(stream.fileno())) != signature:
                            raise OSError(relative)
                        digest = hashfile(stream, blocksize=1024 * 1024, on_chunk=read_chunk)
                        if file_signature(os.fstat(stream.fileno())) != signature:
                            raise OSError(relative)
                checkpoint()
                if path.resolve(strict=True) != path or file_signature(path.lstat()) != signature:
                    raise OSError(relative)
                if cached:
                    state["hits"] += 1
                    state["cachedBytes"] += signature[0]
                elif db:
                    try:
                        db.execute("INSERT OR REPLACE INTO hashes VALUES (?, ?, ?)", (key, stamp, digest))
                    except sqlite3.Error:
                        pass
                matches = by_size[signature[0]].get(digest, [])
                if matches:
                    recognized.extend((relative, game, name) for game, name, _, _ in matches)
                    found.update(matches)
                else:
                    unmatched(path)
            except OSError as error:
                failed(error)
            state["done"] += 1
        publish(True)

    missing = sorted(expected - found)
    if incomplete:
        unverifiable.extend(f"{game} / {name}" for game, name, _, _ in missing)
        missing = []
    metrics = dict(indexSeconds=indexed - started, verifySeconds=time.monotonic() - indexed,
                   readBytes=state["readBytes"], hits=state["hits"], candidates=len(candidates))
    return dict(root=str(root), recognized=sorted(recognized), unknown=sorted(unknown),
                unverifiable=sorted(set(unverifiable)), missing=missing, metrics=metrics)


class Backend:
    def __init__(self, runtime=None):
        self.runtime = runtime if runtime is not None else PROJECT / ".gogdl-runtime"
        self.events = queue.Queue()
        self.status = "Готово к запуску"
        try:
            self.settings = load_settings(SETTINGS)
            validate_settings(self.settings, CLI)
        except (OSError, ValueError, StopIteration) as error:
            self.settings = load_settings(SETTINGS, defaults_only=True)
            self.status = f"Не удалось прочитать настройки: {error}"
        self.logs = deque(maxlen=400)
        self.catalog = {}
        self.catalog_status = "Чтение каталога…"
        self.pending = {}
        self.archive_queue = {}
        self.archive_preview = None
        self.scan_cancel = None
        self.scan_progress = None
        self.scanning = False
        self.checked = {}
        self.process = None
        self.action = ""
        self.queue_generation = 0
        self.batch = deque()
        self.current = None
        self.stopped = False
        self.resume = False
        self.authenticating = False
        self.updating_app = False
        self.app_update_status = ""
        self.available_version = ""
        self.login_state = None
        self.login_cancel = None
        self.login_status = ""
        self.free_space = "…"
        self.disk_pending = False
        self.messages = []
        self.dirty = True

    def load_catalog(self):
        def read():
            try:
                games = ast.literal_eval((PROJECT / "gog-manifest.dat").read_text(encoding="utf-8-sig"))
                catalog = {str(game["id"]): game for game in games}
                catalog = dict(sorted(catalog.items(), key=lambda item: self.title(item[1]).casefold()))
                result = catalog, f"Игр в каталоге: {len(catalog)}"
            except FileNotFoundError:
                result = {}, "Сначала обновите каталог"
            except (OSError, SyntaxError, TypeError, ValueError, KeyError):
                result = {}, "Не удалось прочитать каталог"
            self.events.put(("catalog", result))

        threading.Thread(target=read, daemon=True).start()

    def refresh_disk(self):
        if self.disk_pending:
            return
        self.disk_pending = True
        destination = self.settings["destination"]

        def read():
            try:
                free = format_size(shutil.disk_usage(destination).free)
            except (OSError, ValueError):
                free = "недоступно"
            self.events.put(("disk", (destination, free)))

        threading.Thread(target=read, daemon=True).start()

    @staticmethod
    def title(game):
        return game.get("long_title") or game.get("title", "")

    def allowed(self, game_id):
        excluded = set(self.settings["download_skipids"].split())
        title = self.catalog.get(game_id, {}).get("title", self.pending.get(game_id))
        return game_id not in excluded and title not in excluded

    def download_entries(self, game):
        settings = self.settings
        platforms = set(settings["download_os"].split()) or {"windows", "linux", "mac"}
        platforms.difference_update(settings["download_skipos"].split())
        codes = language_codes(CLI)
        allowed_codes = set(settings["download_lang"].split()) or set(codes)
        languages = {codes[code] for code in allowed_codes.difference(settings["download_skiplang"].split())}
        patterns = [part.strip() for part in settings["download_skipfiles"].split(";") if part.strip()]
        for group, flag in (("downloads", "skipstandalone"), ("galaxyDownloads", "skipgalaxy"),
                            ("sharedDownloads", "skipshared"), ("extras", "skipextras")):
            if settings[flag]:
                continue
            for entry in game.get(group, []):
                if group != "extras" and (entry.get("os_type") not in platforms or entry.get("lang") not in languages):
                    continue
                if not any(fnmatch(entry.get("name") or "", pattern) for pattern in patterns):
                    yield entry

    def estimate(self, game):
        sizes = {}
        for entry in self.download_entries(game):
            name, size = entry.get("name"), entry.get("size")
            if name and type(size) is int and size >= 0:
                sizes[name] = max(sizes.get(name, 0), size)
        return sum(sizes.values())

    def scan(self, root, full=False):
        if self.snapshot()["busy"]:
            return
        if not self.catalog:
            raise ValueError("Сначала обновите каталог")
        catalog = self.catalog
        self.scanning = self.dirty = True
        self.archive_preview = None
        token = self.scan_cancel = threading.Event()
        self.scan_progress = None

        def emit(kind, data):
            self.events.put((kind, (token, data)))

        def read():
            try:
                entries = ((game_id, entry) for game_id, game in catalog.items() if self.allowed(game_id)
                           for entry in self.download_entries(game))
                cache_dir = Path(os.getenv("LOCALAPPDATA") or os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache")
                report = scan_archive(root, entries, cache_path=cache_dir / "GOGDL" / "archive-md5.sqlite",
                                      full=full, progress=lambda data: emit("scanProgress", data), cancel=token)
                emit("archive", report)
            except ScanCancelled:
                return
            except (ImportError, OSError, ValueError, TypeError, RuntimeError) as error:
                emit("archiveError", str(error))

        threading.Thread(target=read, daemon=True).start()

    def cancel_scan(self):
        if self.scan_cancel:
            self.scan_cancel.set()
            self.scan_cancel = self.scan_progress = None
            self.scanning = False
            self.dirty = True

    def attach_archive(self, queue_missing):
        report = self.archive_preview
        if not report or self.snapshot()["busy"]:
            return
        self.save(archive_root=report["root"], archive_matches=report["recognized"])
        self.archive_queue = {f"archive:{i}": row for i, row in enumerate(report["missing"])} if queue_missing else {}
        self.archive_preview = None
        self.queue_generation += 1
        self.dirty = True

    def catalog_info(self):
        return [(game_id, self.title(game), game.get("title", ""), self.estimate(game))
                for game_id, game in self.catalog.items() if self.allowed(game_id)]

    def snapshot(self):
        return {
            "status": self.status, "scanning": self.scanning, "scanProgress": self.scan_progress, "archiveRoot": self.settings["archive_root"], "busy": bool(self.scanning or self.process or self.authenticating or self.updating_app),
            "availableVersion": self.available_version,
            "updatingApp": self.updating_app, "appUpdateStatus": self.app_update_status,
            "authenticating": self.authenticating, "awaitingLogin": bool(self.login_state),
            "loginStatus": self.login_status,
            "signedIn": (PROJECT / "gog-token.dat").is_file(), "resume": self.resume,
            "free": self.free_space, "catalogStatus": self.catalog_status,
            "queueGeneration": self.queue_generation,
            "queue": [(game_id, self.title(self.catalog.get(game_id, {})) or slug)
                      for game_id, slug in self.pending.items() if self.allowed(game_id)] +
                     [(key, f"{self.title(self.catalog[row[0]])} / {row[1]}") for key, row in self.archive_queue.items()],
            "archiveSizes": {key: row[2] for key, row in self.archive_queue.items()},
            "log": "\n".join(self.logs),
        }

    def settings_info(self):
        return {"version": {"number": APP_VERSION, "author": APP_AUTHOR, "date": APP_VERSION_DATE},
                "theme": self.settings["theme"], "language": self.settings["language"],
                "savedLogin": bool(self.settings["saved_login"]),
                "groups": {name: [{**asdict(field), "value": self.settings[field.key]} for field in fields]
                           for name, fields in FIELD_GROUPS.items()}}

    def apply_settings(self, values):
        updated = self.settings.copy()
        for field in FIELDS:
            value = values.get(field.key, updated[field.key])
            if type(value) is not type(field.default):
                raise ValueError(f"Проверьте значение поля «{field.label}».")
            updated[field.key] = value.strip() if isinstance(value, str) else value
        if not Path(updated["destination"]).is_absolute():
            raise ValueError("Укажите полный путь к папке загрузки.")
        validate_settings(updated, CLI)
        self.save(**updated)
        self.archive_queue.clear()
        self.archive_preview = None
        self.refresh_disk()
        self.messages.append(("catalog", self.catalog_info()))

    def save(self, **changes):
        updated = {**self.settings, **changes}
        save_settings(SETTINGS, updated)
        self.settings = updated

    def start(self, args, *, keep_log=False):
        if self.process or self.authenticating or self.updating_app:
            return False
        if not keep_log:
            self.logs.clear()
        python = Path(sys.executable)
        if python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        action = args[0]
        runtime_path = str(self.runtime)
        if os.environ.get("PYTHONPATH"):
            runtime_path += os.pathsep + os.environ["PYTHONPATH"]
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=runtime_path)
        env["GOGDL_REPORT_UPDATES" if action == "update" else "GOGDL_STRICT_DOWNLOAD"] = "1"
        if action == "download":
            env["GOGDL_REPLACE_DOWNLOAD"] = "1"
        try:
            self.process = subprocess.Popen(
                [str(python), "-u", str(CLI), *args, *cli_options(LOG_FIELDS, self.settings)],
                cwd=PROJECT, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                stdin=subprocess.PIPE if action == "update" else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
        except OSError as error:
            self.status = f"Ошибка запуска: {error}"
            self.logs.append(self.status)
            self.dirty = True
            return False
        self.action = action
        self.stopped = False
        self.status = "Проверка каталога…" if action == "update" else "Загрузка…"
        self.logs.append("> " + subprocess.list2cmdline([CLI.name, *args]))
        threading.Thread(target=read_process, args=(self.process, self.events), daemon=True).start()
        self.dirty = True
        return True

    def update(self):
        self.checked = {}
        self.start(["update", *cli_options(UPDATE_FIELDS, self.settings)])

    def download(self, ids, batch):
        if self.process or self.authenticating or self.updating_app:
            return
        chosen = [game_id for game_id in dict.fromkeys(ids) if self.allowed(game_id)
                  and (game_id in (self.pending if batch else self.catalog) or batch and game_id in self.archive_queue)]
        if not chosen:
            return
        destination = Path(self.settings["destination"])
        if not destination.is_dir():
            raise ValueError("Выберите существующую папку загрузки в настройках.")
        if self.settings["archive_root"]:
            root, target = Path(self.settings["archive_root"]).resolve(), destination.resolve()
            if root.is_relative_to(target) or target.is_relative_to(root):
                raise ValueError("Выберите папку загрузки отдельно от подключённого архива.")
        self.download_args = ["download", str(destination), *cli_options(DOWNLOAD_FIELDS, self.settings)]
        if batch:
            self.batch = deque(chosen)
            self.next_download()
        else:
            self.start([*self.download_args, "-ids", chosen[0]])

    def next_download(self, *, keep_log=False):
        self.current = self.batch.popleft() if self.batch else None
        if not self.current:
            return
        args = [*self.download_args, "-ids", self.current]
        if self.current in self.archive_queue:
            game, name, size, digest = self.archive_queue[self.current]
            args = [*self.download_args, "-ids", game, "--archive-file", name, str(size), digest]
        if not self.start(args, keep_log=keep_log):
            self.batch.clear()
            self.current = None

    def stop(self):
        if self.process and self.process.poll() is None:
            self.stopped = True
            self.process.terminate()

    def resume_answer(self, discard):
        if self.resume and self.process and self.process.stdin:
            self.resume = False
            self.stopped = not discard
            try:
                self.process.stdin.write(b"d\n" if discard else b"a\n")
                self.process.stdin.flush()
            except OSError:
                pass
            self.dirty = True

    def check_release(self):
        def check():
            self.events.put(("availableVersion", available_release(APP_VERSION)))

        threading.Thread(target=check, daemon=True).start()

    def update_application(self):
        if self.process or self.authenticating or self.updating_app:
            return
        self.updating_app = True
        self.status = self.app_update_status = "Проверяем обновление GOGDL…"
        self.dirty = True

        def check():
            try:
                files = download_update(PROJECT)
            except Exception as error:
                self.events.put(("appUpdateError", str(error)))
            else:
                self.events.put(("appUpdate", files))

        threading.Thread(target=check, daemon=True).start()

    def begin_login(self, open_browser, callback_urls):
        if self.process or self.authenticating or self.updating_app:
            return
        self.logs.clear()
        state = secrets.token_urlsafe(24)
        self.dirty = True
        try:
            open_browser(auth_url(state))
        except OSError:
            self.status = self.login_status = "Не удалось открыть браузер"
            return
        self.login_state = state
        cancel = self.login_cancel = threading.Event()
        self.authenticating = True
        self.status = self.login_status = "Войдите в GOG в браузере. Приложение получит токен автоматически"

        def wait_for_callback():
            deadline = time.monotonic() + 600
            try:
                while not cancel.is_set() and time.monotonic() < deadline:
                    for url in callback_urls():
                        if code := callback_code(url, state):
                            self.events.put(("browserCallback", (state, code, "")))
                            return
                    cancel.wait(0.5)
            except Exception as exc:
                # Never include exception text unless it is a known diagnostic code.
                error = "Не удалось отследить завершение входа в браузере"
                code = str(exc) if type(exc) is RuntimeError else ""
                if code in {"UIA-20", "UIA-21", "UIA-22", "UIA-23"}:
                    error += " · " + code
            else:
                error = "Время ожидания входа истекло"
            if not cancel.is_set():
                self.events.put(("browserCallback", (state, None, error)))

        threading.Thread(target=wait_for_callback, daemon=True).start()

    def cancel_login(self):
        if self.login_state:
            self.login_cancel.set()
            self.login_cancel = None
            self.login_state = None
            self.authenticating = False
            self.status = self.login_status = "Вход отменён"
            self.dirty = True

    def save_manual_token(self, value):
        if self.process or self.authenticating or self.updating_app:
            return
        value = value.strip()
        invalid = "Введите токен доступа GOG или JSON с токеном."
        if not value or len(value) > 32768:
            raise ValueError(invalid)
        if value.startswith("{"):
            try:
                data = json.loads(value)
            except (ValueError, RecursionError):
                raise ValueError(invalid) from None
        else:
            data = {"access_token": value}
        access = data.get("access_token") if isinstance(data, dict) else None
        refresh = data.get("refresh_token") if isinstance(data, dict) else None
        if not isinstance(access, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", access):
            raise ValueError(invalid)
        token = {"access_token": access}
        if refresh is not None:
            if not isinstance(refresh, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", refresh):
                raise ValueError(invalid)
            expiry = data.get("expiry", 0)
            if type(expiry) not in (int, float) or not 0 <= expiry <= 253402300799 or not math.isfinite(expiry):
                raise ValueError(invalid)
            token.update(refresh_token=refresh, expiry=expiry)
        try:
            save_settings(PROJECT / "gog-token.dat", token)
        except OSError:
            raise ValueError("Не удалось сохранить токен GOG") from None
        self.status = self.login_status = "Токен GOG сохранён"
        self.dirty = True

    def remove_token(self):
        if self.process or self.authenticating or self.updating_app:
            return
        try:
            (PROJECT / "gog-token.dat").unlink(missing_ok=True)
        except OSError:
            raise ValueError("Не удалось удалить токен GOG") from None
        self.status = self.login_status = "Токен GOG удалён"
        self.dirty = True

    def exchange_code(self, code, state):
        self.status = self.login_status = "Получение токена GOG…"
        self.dirty = True

        def exchange():
            try:
                cli = runpy.run_path(str(CLI))
                cli["rootLogger"].handlers.clear()
                with cli["makeGOGSession"](True) as session:
                    success = cli["exchange_login_code"](session, code, PROJECT / "gog-token.dat")
            except Exception:
                # The endpoint URL in an exception can contain the authorization code.
                success = False
            self.events.put(("auth", (success, state)))

        threading.Thread(target=exchange, daemon=True).start()

    def poll(self):
        for _ in range(120):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            self.dirty = True
            if kind == "log":
                self.logs.append(value)
            elif kind == "game":
                self.checked[value[0]] = value[1]
            elif kind in ("scanProgress", "archive", "archiveError"):
                token, value = value
                if token is not self.scan_cancel:
                    continue
                if kind == "scanProgress":
                    self.scan_progress = value
                    continue
                self.scan_cancel = self.scan_progress = None
                self.scanning = False
                self.archive_preview = value if kind == "archive" else None
                self.messages.append(("archive" if kind == "archive" else "error", value))
            elif kind == "catalog":
                self.archive_queue.clear()
                self.archive_preview = None
                self.catalog, self.catalog_status = value
                self.messages.append(("catalog", self.catalog_info()))
            elif kind == "disk":
                self.disk_pending = False
                if value[0] == self.settings["destination"]:
                    self.free_space = value[1]
                else:
                    self.refresh_disk()
            elif kind == "resume":
                self.resume = True
            elif kind == "availableVersion":
                self.available_version = value
            elif kind == "appUpdateError":
                self.updating_app = False
                self.status = self.app_update_status = f"Не удалось обновить GOGDL: {value}"
            elif kind == "appUpdate":
                if value:
                    self.status = self.app_update_status = "Перезапускаем GOGDL…"
                    self.messages.append(("restartWithUpdate", value))
                else:
                    self.updating_app = False
                    self.status = self.app_update_status = "Установлена актуальная версия GOGDL"
            elif kind == "browserCallback":
                state, code, error = value
                if self.login_state != state:
                    continue
                self.login_state = None
                self.login_cancel = None
                if code:
                    self.exchange_code(code, state)
                else:
                    self.authenticating = False
                    self.status = self.login_status = error
            elif kind == "auth":
                success, state = value
                self.authenticating = False
                self.status = self.login_status = "Вход в GOG выполнен" if success else "Не удалось получить токен GOG"
                self.logs.append(self.status)
                if success:
                    self.messages.append(("showSignInComplete", state))
            elif kind == "exit":
                success = value == 0 and not self.stopped
                self.status = "Остановлено" if self.stopped else f"Процесс завершён · код {value}"
                self.logs.append(self.status)
                if self.process.stdin:
                    try:
                        self.process.stdin.close()
                    except OSError:
                        pass
                self.process = None
                self.resume = False
                if self.action == "update" and success:
                    self.pending = self.checked
                    self.queue_generation += 1
                    self.load_catalog()
                elif self.current:
                    if success:
                        self.archive_queue.pop(self.current, None)
                        self.pending.pop(self.current, None)
                        self.next_download(keep_log=True)
                    else:
                        self.batch.clear()
                        self.current = None
