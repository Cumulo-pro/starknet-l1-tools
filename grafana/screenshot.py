"""Takes screenshots of the dashboard from a running Grafana, in light and dark.

    python3 grafana/screenshot.py <grafana url> <out dir> <minutes of data>

Writes starknet-l1-light.png and starknet-l1-dark.png (1280x900, the top of the dashboard),
and starknet-l1-full-light.png and starknet-l1-full-dark.png (the whole dashboard).
Needs Playwright with Chromium (pip install playwright; python -m playwright install chromium).
"""

import sys

from playwright.sync_api import sync_playwright


def main() -> None:
    base, out_dir, minutes = sys.argv[1], sys.argv[2], int(sys.argv[3])
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for theme in ("light", "dark"):
            url = (f"{base}/d/starknet-l1/starknet-l1-node?orgId=1&from=now-{minutes}m&to=now"
                   f"&theme={theme}&kiosk&refresh=")
            # The top of the dashboard, as the README shows it.
            page = browser.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
            page.goto(url, wait_until="networkidle")
            page.wait_for_timeout(8000)
            page.screenshot(path=f"{out_dir}/starknet-l1-{theme}.png")
            page.close()
            # The whole dashboard: a tall window, so every panel loads.
            page = browser.new_page(viewport={"width": 1600, "height": 4200}, device_scale_factor=1)
            page.goto(url, wait_until="networkidle")
            page.wait_for_timeout(12000)
            page.screenshot(path=f"{out_dir}/starknet-l1-full-{theme}.png", full_page=True)
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
