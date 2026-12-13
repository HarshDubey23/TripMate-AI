"""Optional browser regression tests. Install playwright and Chrome to enable them."""

from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

pw = pytest.importorskip("playwright.sync_api")


@pytest.mark.parametrize("width", [320, 390, 1440])
def test_planner_browser(width, fake_llm, monkeypatch):
    from langgraph.checkpoint.memory import InMemorySaver

    from app import main
    from app.graph import build_graph

    monkeypatch.setattr(main, "graph", build_graph(InMemorySaver()))
    client = TestClient(main.app)
    errors = []

    def serve(route):
        req = route.request
        path = urlsplit(req.url).path
        response = client.request(
            req.method, path, content=req.post_data, headers={"content-type": "application/json"}
        )
        route.fulfill(
            body=response.content,
            status=response.status_code,
            content_type=response.headers.get("content-type", "text/plain"),
        )

    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome")
        except pw.Error as exc:
            if "not found" in str(exc) or "doesn't exist" in str(exc):
                pytest.skip("Install Chrome for browser tests")
            raise
        page = browser.new_page(viewport={"width": width, "height": 850}, reduced_motion="reduce")
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", serve)
        page.goto("http://testserver/")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#chat")
        page.keyboard.press("Escape")
        page.click(".postcards button")
        assert page.input_value("[name=to]") == "Goa"
        page.fill("[name=from]", "Delhi")
        page.fill("[name=budget]", "50000")
        page.fill("[name=days]", "31")
        page.click(".btn-plan")
        assert "30" in page.inner_text("#form-error")
        page.fill("[name=days]", "5")
        page.click(".options summary")
        page.fill("[name=notes]", "Vegetarian food")
        page.route("**/api/chat", lambda r: r.fulfill(status=503, body=""), times=1)
        page.click(".btn-plan")
        page.wait_for_selector("#drawer[open] .msg-error")
        page.keyboard.press("Escape")
        assert page.input_value("[name=notes]") == "Vegetarian food"
        page.click(".btn-plan")
        page.wait_for_selector("[data-approve]")
        assert page.locator(".band-text").bounding_box()["width"] >= 150
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click(".band .btn-quiet")
        assert page.is_visible("#input")
        page.fill("#input", "Keep this budget")
        page.click("#send")
        page.click("[data-approve]")
        page.wait_for_selector("a[download$='.pdf']")
        assert page.is_visible("a[download$='.ics']")
        if width < 861:
            page.click("#chat")
        page.click("#new-run")
        page.click("#saved")
        page.click(".run-btn")
        page.wait_for_selector("a[download$='.pdf']")
        assert page.evaluate("localStorage.getItem('tripmate-thread')") is None
        assert not errors
        browser.close()
