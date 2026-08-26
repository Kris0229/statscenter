"""Screenshots the report HTML to a PNG (§4.7). Chromium launch is the
expensive part (~200-400ms cold) — DEPLOY.md's guidance to render lazily
and cache (app/api/reports.py's image endpoint) is what keeps this off the
hot path in practice.
"""
from playwright.sync_api import sync_playwright

from app.services.report_template import CANVAS_H, CANVAS_W


def render_html_to_png(html: str) -> bytes:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": CANVAS_W, "height": CANVAS_H})
            page.set_content(html, wait_until="networkidle")
            return page.screenshot(type="png")
        finally:
            browser.close()
