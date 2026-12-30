"""Run with Playwright against the local demo image, with Chrome installed."""
from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path("screenshots")
out.mkdir(exist_ok=True)
with sync_playwright() as automation:
    browser = automation.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1360, "height": 920})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:10000/")
    page.wait_for_selector(".row")
    assert page.locator(".row").count() == 5
    assert page.locator("#leader").inner_text() == "East"
    page.screenshot(path=out / "explorer.png", full_page=True)
    for key in ("products", "workflow", "budget", "policy", "missing", "hinglish"):
        with page.expect_response("**/demo/" + key) as response:
            page.click("[data-key=" + key + "]")
        assert response.value.ok
        page.wait_for_function("document.querySelector('#status').textContent !== 'Checking…'")
        assert page.locator("#retry").is_hidden()
        if key == "budget":
            assert page.locator("#leader").inner_text() == "West"
            assert "West.txt" in page.locator("#note").inner_text()
            page.screenshot(path=out / "comparison.png", full_page=True)
        if key == "missing":
            assert page.locator("#status").inner_text() == "No evidence"
    page.set_viewport_size({"width": 390, "height": 850})
    for metric in ("orders", "units", "revenue"):
        page.click("[data-m=" + metric + "]")
        for group in ("category", "quarter", "segment", "region"):
            with page.expect_response("**/demo/" + metric + "-" + group) as response:
                page.select_option("select", group)
            assert response.value.ok
            page.wait_for_function("document.querySelector('#status').textContent !== 'Checking…'")
            assert page.locator("#retry").is_hidden()
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.screenshot(path=out / "mobile.png", full_page=True)
    page.click("summary")
    assert "SELECT" in page.locator("#evidence").inner_text()
    assert not errors
    browser.close()
    print("All 18 guided analyses, evidence display and mobile layout passed.")
