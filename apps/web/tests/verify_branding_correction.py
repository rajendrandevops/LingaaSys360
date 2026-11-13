"""Review built branding with intercepted APIs; no live application required."""

import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import verify_branding_visuals as branding

ROOT = Path(__file__).resolve().parents[1]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    build = ROOT / "dist/four-groups-build"
    assert (build / "index.html").is_file()
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(QuietHandler, directory=str(build))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        branding.BASE = f"http://127.0.0.1:{server.server_port}"
        branding.OUTPUT = ROOT / "dist/four-groups/branding"
        branding.main()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
