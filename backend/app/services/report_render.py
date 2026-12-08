"""Screenshots the report HTML to a PNG (§4.7). Chromium launch is the
expensive part (~200-400ms cold) — DEPLOY.md's guidance to render lazily
and cache (app/api/reports.py's image endpoint) is what keeps this off the
hot path in practice.
"""
import subprocess

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from app.services.report_template import CANVAS_H, CANVAS_W

_MISSING_EXECUTABLE_MARKER = "Executable doesn't exist"


def _install_chromium() -> None:
    # --only-shell: launch() runs headless, which only needs the ~125 MB
    # headless shell. Pulling the full Chrome for Testing build as well
    # pushed the 512 MB Render instance over its memory limit (2026-12-08).
    subprocess.run(["playwright", "install", "--only-shell", "chromium"], check=True)


def render_html_to_png(html: str) -> bytes:
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except PlaywrightError as exc:
            # Render's native Python runtime doesn't always carry the
            # Chromium binary downloaded by render.yaml's buildCommand
            # through to the running instance's filesystem — self-heal by
            # installing on first use rather than failing every request
            # until someone notices and redeploys.
            if _MISSING_EXECUTABLE_MARKER not in str(exc):
                raise
            _install_chromium()
            browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": CANVAS_W, "height": CANVAS_H})
            page.set_content(html, wait_until="networkidle")
            return page.screenshot(type="png")
        finally:
            browser.close()
