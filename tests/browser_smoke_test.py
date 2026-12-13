#!/usr/bin/env python3
"""Real-browser smoke test for the generated dashboard."""
from __future__ import annotations

import contextlib
import re
import socket
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright

ROOT = Path(__file__).resolve().parents[1]

PAGES = {
    "history": [("#historyKpis .card", 4), ("#historyChart svg", 1), ("#historyBars .bar-row", 1)],
    "movers": [("#moversGrid .mover-card", 4), ("#moversGrid .mover-side", 8)],
    "dashboard": [("#kpis .card", 4), ("#topBars .bar-row", 1), ("#assetLegend .legend-row", 1), ("#assetDonut .donut-segment", 1), ("#assetDonut .donut-callout", 8)],
    "treemap": [("#treemapBox .tile", 1)],
    "sectors": [("#sectorBars .bar-row", 1), ("#sectorLegend .legend-row", 1), ("#sectorDonut .donut-segment", 1), ("#sectorDonut .donut-callout", 8)],
    "regions": [("#nonEquity .bar-row", 4)],
    "risk": [("#riskKpis .card", 4), ("#riskMeters .risk", 1), ("#riskNotes p", 1)],
    "transactions": [("#transactions tbody tr", 440)],
}


def free_port() -> int:
    with contextlib.closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def require_no_browser_errors(browser_errors: list[str], where: str) -> None:
    assert not browser_errors, f"Browser JavaScript/console errors {where}:\n" + "\n".join(browser_errors)


def main() -> int:
    port = free_port()
    handler = lambda *a, **kw: SimpleHTTPRequestHandler(*a, directory=str(ROOT), **kw)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    browser_errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda exc: browser_errors.append(f"pageerror: {exc}"))
            page.on("console", lambda msg: browser_errors.append(f"console error: {msg.text}") if msg.type == "error" else None)
            response = page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
            assert response and response.ok, f"Dashboard HTTP load failed: {response.status if response else 'no response'}"

            try:
                page.locator("#historyKpis .card").first.wait_for(state="attached", timeout=10000)
                page.locator("#historyChart svg").wait_for(state="attached", timeout=10000)
            except PlaywrightTimeoutError as exc:
                require_no_browser_errors(browser_errors, "while waiting for initial history render")
                raise AssertionError("History page did not finish rendering within 10 seconds") from exc
            require_no_browser_errors(browser_errors, "after initial render")

            theme_toggle = page.locator("#themeToggle")
            assert theme_toggle.count() == 1, "Theme switch missing"
            assert page.locator("html").get_attribute("data-theme") == "dark", "Dashboard must default to dark theme"
            assert "Hell" in (theme_toggle.inner_text() or ""), "Dark theme must offer switch to light"
            theme_toggle.click()
            assert page.locator("html").get_attribute("data-theme") == "light", "Theme switch did not activate light mode"
            assert page.evaluate("localStorage.getItem('alex-wertpapiere-theme')") == "light", "Light theme preference was not persisted"
            assert "Dunkel" in (theme_toggle.inner_text() or ""), "Light theme must offer switch to dark"
            page.reload(wait_until="load")
            theme_toggle = page.locator("#themeToggle")
            theme_toggle.wait_for(state="visible")
            assert page.locator("html").get_attribute("data-theme") == "light", "Persisted light theme was lost after reload"
            theme_toggle.click()
            assert page.locator("html").get_attribute("data-theme") == "dark", "Theme switch did not return to dark mode"
            assert page.evaluate("localStorage.getItem('alex-wertpapiere-theme')") == "dark", "Dark theme preference was not persisted"

            for page_id, checks in PAGES.items():
                nav = page.locator(f'#nav button[data-page="{page_id}"]')
                assert nav.count() == 1, f"Navigation button missing for {page_id}"
                nav.click()
                section = page.locator(f"#{page_id}")
                section.wait_for(state="visible")
                assert "active" in (section.get_attribute("class") or "").split(), f"Page {page_id} did not activate"
                for selector, minimum in checks:
                    locator = page.locator(selector)
                    if minimum > 0:
                        try:
                            locator.first.wait_for(state="attached", timeout=5000)
                        except PlaywrightTimeoutError:
                            require_no_browser_errors(browser_errors, f"on page {page_id}")
                    count = locator.count()
                    assert count >= minimum, f"Page {page_id}: expected >= {minimum} elements for {selector}, got {count}"
                if page_id == "dashboard":
                    expected_companies = page.evaluate("""
                        [...DATA.companies].sort((a, b) => b.total - a.total)
                            .slice(0, 25).map(company => company.name)
                    """)
                    assert page.locator("#topBars .bar-row > div:first-child").all_text_contents() == expected_companies
                    expected_assets = page.evaluate("""
                        [...DATA.assets].sort((a, b) => b.value - a.value).map(asset => asset.name)
                    """)
                    assert page.locator("#assetLegend .legend-row span:nth-child(2)").all_text_contents() == expected_assets
                require_no_browser_errors(browser_errors, f"on page {page_id}")

            page.locator('#nav button[data-page="history"]').click()
            active_range = page.locator('#historyRangeControls button.active')
            active_checkpoint = page.locator('#checkpointControls button.active')
            assert active_range.get_attribute("data-range") == "y3", "History must default to the 3-year view"
            assert active_checkpoint.get_attribute("data-mode") == "year", "Checkpoint comparison must default to yearly"

            years = page.locator("#historyChart .history-year-label")
            quarters = page.locator("#historyChart .history-quarter-label")
            assert years.count() >= 4, f"Expected at least four year labels in 3-year view, got {years.count()}"
            assert quarters.count() >= 12, f"Expected quarterly labels in 3-year view, got {quarters.count()}"
            assert all(re.fullmatch(r"20\d{2}", (years.nth(i).text_content() or "").strip()) for i in range(years.count()))
            assert all(re.fullmatch(r"Q[1-4]", (quarters.nth(i).text_content() or "").strip()) for i in range(quarters.count()))
            chart_text = page.locator("#historyChart").text_content() or ""
            assert "Kumulierter Geldfluss" in chart_text
            assert "Nettoeinzahlungen" not in chart_text

            history_rows = page.locator("#historyBars .bar-row")
            assert history_rows.count() >= 6
            for i in range(history_rows.count()):
                row_text = history_rows.nth(i).inner_text()
                assert re.search(r"20\d{2}", row_text), f"Missing year in row {i}: {row_text}"
                assert not re.search(r"\bH[12]\b", row_text), f"Half-year label shown in yearly default row {i}: {row_text}"
                assert "%" not in row_text, f"Unexpected percentage in Stichtagsvergleich row {i}: {row_text}"
                assert "€" in row_text, f"Missing EUR value in Stichtagsvergleich row {i}: {row_text}"
                assert not re.search(r"\d{2}\.\d{2}\.20\d{2}", row_text), f"Raw date still shown in row {i}: {row_text}"

            page.locator('#checkpointControls button[data-mode="half"]').click()
            half_rows = page.locator("#historyBars .bar-row")
            assert half_rows.count() >= 10, f"Expected half-year checkpoint rows, got {half_rows.count()}"
            for i in range(half_rows.count()):
                row_text = half_rows.nth(i).inner_text()
                assert re.search(r"20\d{2}\s*·\s*H[12]", row_text), f"Missing half-year interval in row {i}: {row_text}"

            page.locator('#historyRangeControls button[data-range="max"]').click()
            max_years = page.locator("#historyChart .history-year-label")
            max_quarters = page.locator("#historyChart .history-quarter-label")
            assert max_years.count() >= 6, f"Expected full-history year labels, got {max_years.count()}"
            assert max_quarters.count() >= 20, f"Expected full-history quarterly labels, got {max_quarters.count()}"

            for selector in ("#assetDonut .donut-segment", "#sectorDonut .donut-segment"):
                segments = page.locator(selector)
                assert segments.count() > 0
                for i in range(segments.count()):
                    title = segments.nth(i).locator("title").text_content() or ""
                    assert "·" in title and "%" in title, f"Missing name/percentage tooltip for {selector} segment {i}"

            page.locator('#nav button[data-page="watchlists"]').click()
            page.locator("#rk-filter").select_option("1")
            search = page.locator("#rk-search")
            for wkn, name in (("A1JWRE", "SK Hynix (GDR)"), ("869020", "Micron Technology"),
                              ("A3CNLD", "Marvell Technology"), ("A3CQU7", "Seagate Technology")):
                search.fill(wkn)
                rows = page.locator("#rk-rows tr")
                assert rows.count() == 1, f"Watchlist 1: expected one row for {wkn}"
                assert name in rows.first.inner_text()
                rows.first.locator("button").click()
                assert f"WKN {wkn}" in page.locator("#rk-detail h3").inner_text()
            search.fill("A1JWRE")
            page.locator("#rk-filter").select_option("2")
            assert page.locator("#rk-rows tr").count() == 0, "Personal GDR leaked into Champions filter"

            require_no_browser_errors(browser_errors, "at end of smoke test")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()

    print("Browser gate passed: all pages render; persistent light/dark theme switching works; history defaults to 3 years with yearly checkpoints and supports half-year/max views.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
