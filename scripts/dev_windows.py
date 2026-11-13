"""Windows foreground development launcher; never installs or migrates."""

import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if os.name != "nt":
        raise RuntimeError("Use the existing Linux launcher on non-Windows hosts.")
    python = ROOT / ".venv/Scripts/python.exe"
    vite = ROOT / "node_modules/vite/bin/vite.js"
    node = shutil.which("node.exe")
    if not node or any(not path.is_file() for path in (python, vite, ROOT / "apps/api/.env")):
        raise RuntimeError("Missing prerequisites. Follow docs/windows-development.md.")
    for port in (8000, 5173):
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                listener.bind(("127.0.0.1", port))
            except OSError:
                raise RuntimeError(f"Port {port} is occupied; inspect its owner before starting.") from None
    result = subprocess.run([str(python), "-B", "scripts/check_db_revision.py"], cwd=ROOT, check=False)
    if result.returncode:
        raise RuntimeError("Read-only schema check failed. No migration was executed.")
    owned = []
    try:
        api = subprocess.Popen(
            [str(python), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=ROOT / "apps/api", creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        owned.append(api)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if api.poll() is not None:
                raise RuntimeError("FastAPI exited before becoming healthy.")
            try:
                with urllib.request.urlopen("http://127.0.0.1:8000/api/v1/health", timeout=1) as response:
                    if response.status == 200:
                        break
            except (OSError, urllib.error.URLError):
                time.sleep(0.25)
        else:
            raise RuntimeError("FastAPI health check timed out.")
        web = subprocess.Popen(
            [node, str(vite), "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
            cwd=ROOT / "apps/web", creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        owned.append(web)
        print("Web: http://127.0.0.1:5173/#/login | API: http://127.0.0.1:8000/docs", flush=True)
        print("Press Ctrl+C to stop both owned servers. PostgreSQL remains running.", flush=True)
        while all(process.poll() is None for process in owned):
            time.sleep(0.5)
        raise RuntimeError("A development server exited.")
    finally:
        for process in reversed(owned):
            if process.poll() is None:
                # Stop only this launcher's tracked process tree, including Vite's esbuild.
                subprocess.run(
                    ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    check=False,
                )
                process.wait(timeout=10)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Development servers stopped.")
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
