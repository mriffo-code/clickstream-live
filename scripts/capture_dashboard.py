"""Screenshot the live dashboard once it has rendered (used by .agent/gif.ps1, runs in the Playwright image)."""

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

url, out_dir, n = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
out_dir.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1600, "height": 1250})
    page.goto(url)
    # Wait for real data, not Streamlit's loading skeleton.
    page.wait_for_selector("text=Revenue, last full minute", timeout=120_000)
    page.wait_for_selector("canvas, svg.marks", timeout=60_000)
    time.sleep(3)
    for i in range(1, n + 1):
        page.screenshot(path=str(out_dir / f"frame{i:02d}.png"), full_page=True)
        print(f"frame {i}: {(out_dir / f'frame{i:02d}.png').stat().st_size} bytes", flush=True)
        time.sleep(3)
    browser.close()
