"""Safe source-runtime entry. Windows packaging/native verification is still pending."""
import argparse
import http.client
import json
import os
import sqlite3
import stat
import sys
import threading
import webbrowser
from contextlib import contextmanager
from pathlib import Path

VERSION = "0.5.0"

class StartupError(RuntimeError):
    pass

def data_directory(explicit=None):
    if explicit is not None:
        path = Path(explicit)
    elif os.name == "nt":
        root = os.getenv("LOCALAPPDATA")
        if not root:
            raise StartupError("LOCALAPPDATA is unavailable; no fallback directory was created.")
        path = Path(root) / "Miora"
    else:
        # Preserve the original prototype's data location on non-Windows.
        path = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Miora"
    if not path.is_absolute():
        raise StartupError("Use an absolute local data directory.")
    if os.name == "nt" and (not path.drive or path.drive.startswith("\\\\") or str(path).startswith(("\\\\", "//"))):
        raise StartupError("Network data directories are not supported.")
    return path

def ordinary(path, directory=False):
    """Reject known links/reparse objects, wrong types. Not hostile-local-user isolation."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    reparse = getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if reparse or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise StartupError("The data directory contains an unsupported link or file type.")
    return True

def prepare_data(path):
    if not ordinary(path, directory=True):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    ordinary(path, directory=True)
    for name in ("library.db", "library.db-wal", "library.db-shm", "library.db-journal", "instance.lock"):
        ordinary(path / name)

@contextmanager
def instance_lock(path):
    lockfile = path / "instance.lock"
    # Keep the lock inode after release; deleting it would permit races.
    fd = os.open(lockfile, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0), 0o600)
    try:
        if not ordinary(lockfile) or not stat.S_ISREG(os.fstat(fd).st_mode):
            raise StartupError("Unsupported lock file.")
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"0")
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise StartupError("Miora is already running or the data directory is locked. Close the other instance.") from None
        yield
    finally:
        # Closing releases the operating-system lock, including after process exit.
        os.close(fd)

def verify_existing_db(path):
    if not ordinary(path):
        return
    # Never downgrade an unknown future schema or silently replace a damaged DB.
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1, 2):
            raise StartupError("Unsupported library database version. Keep the files and use a compatible version.")
        if conn.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
            raise StartupError("Library database integrity check failed. Original files were not replaced.")
    finally:
        conn.close()

def verify_assets():
    from .server import WEB, ASSETS
    for name, _ in ASSETS.values():
        path = WEB / name
        if not ordinary(path) or not path.stat().st_size:
            raise StartupError("Application files are missing or invalid; use a complete source archive.")
    if os.name == "nt":
        try:
            import tkinter
        except ImportError:
            raise StartupError("Python Tk is required for the Windows file picker. Install it from the official Python distribution.") from None

def verify_health(server, token):
    # No proxies, DNS, remote calls, retries or capability in diagnostic output.
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        connection.request("GET", "/api/health", headers={"X-Miora-Session": token})
        response = connection.getresponse()
        if response.status != 200 or json.loads(response.read(2048)) != {"status":"ok", "version":VERSION,"schema":2}:
            raise StartupError("Local runtime health check failed.")
    finally:
        connection.close()

def run(folder, *, port=0, check=False, no_browser=False, opener=webbrowser.open):
    from .server import create_server
    verify_assets()
    prepare_data(folder)
    with instance_lock(folder):
        verify_existing_db(folder / "library.db")
        server, token = create_server(folder / "library.db", port)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            verify_health(server, token)
            if check:
                print("Miora " + VERSION + ": local data, SQLite and authenticated loopback health OK.")
                print("Windows native picker, game launch and installer are not verified by this check.")
                return 0
            url = f"http://127.0.0.1:{server.server_port}/#{token}"
            if no_browser:
                # Explicit local developer option only; never persist this capability.
                print(url, flush=True)
            elif not opener(url):
                raise StartupError("The local interface could not be opened. Check your default browser.")
            print("Miora is running. Keep this window open; Ctrl+C stops it.", flush=True)
            while worker.is_alive():
                worker.join(0.5)
        except KeyboardInterrupt:
            return 0
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
    return 0

def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir")
    parser.add_argument("--port", type=int, default=0)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    try:
        if sys.version_info < (3, 11):
            raise StartupError("Python 3.11 or later is required.")
        if not 0 <= args.port <= 65535:
            raise StartupError("Invalid local port.")
        return run(data_directory(args.data_dir), port=args.port, check=args.check, no_browser=args.no_browser)
    except StartupError as exc:
        print("Miora startup: " + str(exc), file=sys.stderr)
    except (OSError, sqlite3.Error, ValueError):
        print("Miora startup failed: local files, database or loopback unavailable. Existing data was not reset.", file=sys.stderr)
    return 1

if __name__ == "__main__":
    raise SystemExit(main())
