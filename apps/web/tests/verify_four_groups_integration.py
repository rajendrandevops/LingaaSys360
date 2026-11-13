"""Reuse real-backend integration suites against a private production build."""

import threading
from functools import partial
from http.server import ThreadingHTTPServer

import verify_pdf_integration as pdf
import verify_premium_integration as premium
from verify_branding_correction import QuietHandler


def main():
    build = premium.ROOT / "apps/web/dist/four-groups-build"
    assert (build / "index.html").is_file()
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(QuietHandler, directory=str(build))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        premium.BASE = f"http://127.0.0.1:{server.server_port}"
        premium.OUTPUT = premium.ROOT / "apps/web/dist/four-groups/routes"
        premium.main()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    pdf.BUILD = build
    pdf.OUTPUT = premium.ROOT / "apps/web/dist/four-groups/pdf"
    pdf.main()


if __name__ == "__main__":
    main()
