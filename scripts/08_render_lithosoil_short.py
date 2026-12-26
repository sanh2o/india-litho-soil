#!/usr/bin/env python3
"""Render IndiaLithoSoil v0.2 9:16 vertical Short (1080x1920, 30 fps, 40s) + 4 stills.
Run with system /usr/bin/python3 (Playwright Chromium).
"""
from __future__ import annotations

import functools
import http.server
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

WEB_ROOT = Path("IndiaLithoSoil/main/web")
OUT_DIR = WEB_ROOT / "short" / "output"
FPS = 30
DURATION_S = 40.0
TOTAL_FRAMES = int(FPS * DURATION_S)
WORKERS = 3


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass


def start_server():
    handler = functools.partial(Quiet, directory=str(WEB_ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def render_slice(args):
    url, frames_dir, start_i, end_i, step = args
    with sync_playwright() as sp:
        b = sp.chromium.launch(headless=True)
        p = b.new_page(viewport={"width": 1080, "height": 1920})
        p.goto(url, wait_until="networkidle")
        p.wait_for_function("window.ready === true || window.failed", timeout=30000)
        f = p.evaluate("window.failed || ''")
        if f:
            raise RuntimeError(f)
        for i in range(start_i, end_i, step):
            p.evaluate("t => window.renderAt(t)", i / FPS)
            p.screenshot(path=f"{frames_dir}/{i:05d}.jpg", type="jpeg", quality=90)
        b.close()


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    httpd, port = start_server()
    url = f"http://127.0.0.1:{port}/short/short.html"
    t0 = time.time()
    try:
        # Capture 4 chapter stills
        with sync_playwright() as sp:
            b = sp.chromium.launch(headless=True)
            p = b.new_page(viewport={"width": 1080, "height": 1920})
            p.goto(url, wait_until="networkidle")
            p.wait_for_function("window.ready === true || window.failed", timeout=30000)
            for name, ts in [("still_01_atlas", 2.0), ("still_02_ghats", 16.5), ("still_03_twoclays", 27.5), ("still_04_grace", 35.0)]:
                p.evaluate("t => window.renderAt(t)", ts)
                p.screenshot(path=str(OUT_DIR / f"{name}.png"))
                print(f"Saved {name}.png", flush=True)
            b.close()

        tmp = Path(tempfile.mkdtemp(prefix="lithosoil_short_"))
        try:
            jobs = [(url, str(tmp), w, TOTAL_FRAMES, WORKERS) for w in range(WORKERS)]
            with ProcessPoolExecutor(max_workers=WORKERS) as ex:
                list(ex.map(render_slice, jobs))
            mp4 = OUT_DIR / "india_lithosoil_v02_short.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-framerate", str(FPS), "-i", f"{tmp}/%05d.jpg",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-crf", "23",
                str(mp4),
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print(f"Rendered {mp4.name} ({mp4.stat().st_size/1e6:.2f} MB) in {time.time()-t0:.1f}s", flush=True)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    finally:
        httpd.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
