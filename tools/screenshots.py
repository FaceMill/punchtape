"""Take the README screenshots (docs/img/*.png) from the demo site.

Run by tools/screenshots.sh inside the Playwright image, against the demo started from
tests/demo/. 1200 px wide pages at 4/3 scale: 1600 px images, like the earlier ones.
"""
import os

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("BASE", "https://localhost:8443")
OUT = os.environ.get("OUT", "/out")


def shot(page, name, selector=None):
    path = f"{OUT}/{name}.png"
    if selector:
        page.locator(selector).screenshot(path=path)
    else:
        page.screenshot(path=path, full_page=True)
    print("wrote", name)


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(ignore_https_errors=True, viewport={"width": 1200, "height": 900}, device_scale_factor=4 / 3)
    page = ctx.new_page()
    page.goto(BASE + "/login")
    page.fill("#password", "demo-password")
    page.click("button:has-text('Log in')")

    # Serial DNC: a send in progress, with the program the demo FANUC punched in Received
    page.goto(BASE + "/machines/fanuc3")
    expect(page.locator("#programs")).to_be_visible()
    page.wait_for_timeout(9000)          # the demo FANUC punches a program 5 s after connecting
    page.reload()
    row = page.locator("#programs tr", has_text="O0100.NC")
    row.locator("input[name=delay]").fill("0")
    row.locator("button:has-text('Send')").click()
    expect(page.locator("#dnc-progress")).to_be_visible(timeout=10000)
    page.wait_for_timeout(1500)
    shot(page, "serial-dnc")
    expect(page.locator("#dnc-badge")).to_have_text("listening", timeout=60000)

    # FOCAS: live status and the program folder in CNC memory
    page.goto(BASE + "/machines/fanuc5")
    expect(page.locator("#cnc-programs")).to_contain_text("O1000", timeout=10000)
    page.wait_for_timeout(500)
    shot(page, "focas")

    # Status page, once the background check has read the FOCAS control
    page.goto(BASE + "/")
    focas_row = page.locator("tr", has_text="FOCAS, simulated")
    for _ in range(40):
        if "MEM" in focas_row.inner_text():
            break
        page.wait_for_timeout(2000)
        page.reload()
    shot(page, "status")

    shot_page = ctx.new_page()
    shot_page.goto(BASE + "/machines/haas1")
    shot(shot_page, "machine-setup-sheet")

    page.goto(BASE + "/network")
    shot(page, "network")

    page.goto(BASE + "/settings")
    shot(page, "updates", "#updates")
    shot(page, "appearance", "#appearance")
    shot(page, "status-settings", "#machine-status")
    b.close()
