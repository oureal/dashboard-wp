from http.client import InvalidURL
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from scripts import research_all_instruments as research


@pytest.mark.parametrize("verified", [True, False, None])
@pytest.mark.parametrize("status", [200, 404, "timeout", "invalid_http", "missing"])
def test_link_check_never_changes_content_verification(monkeypatch, verified, status):
    analysis = {"filing": "Reviewed source text", "primarySourceReachable": True}
    if verified is not None:
        analysis["primarySourceVerified"] = verified
    if status != "missing":
        analysis["filingSource"] = "https://example.com/issuer.pdf"

    mocked = MagicMock()
    if status == "timeout":
        mocked.side_effect = TimeoutError()
    elif status == "invalid_http":
        mocked.side_effect = InvalidURL("invalid input")
    else:
        mocked.return_value.__enter__.return_value = SimpleNamespace(status=status)
    monkeypatch.setattr(research.urllib.request, "urlopen", mocked)

    for today in ("2026-12-09", "2026-12-10"):
        research.check_primary_source_link(analysis, today)
        assert analysis.get("primarySourceVerified") is verified
        assert ("primarySourceVerified" in analysis) is (verified is not None)
        assert analysis["primarySourceReachable"] is (None if status == "missing" else status == 200)
        assert analysis["primarySourceCheckAsOf"] == today
        assert analysis["filing"] == "Reviewed source text"
    assert mocked.call_count == (0 if status == "missing" else 2)


def test_original_wisdomtree_link_is_skipped_before_request(monkeypatch):
    analysis = {
        "filingSource": "https://www.wisdomtree.com/gb/products/digital-assets/wisdomtree-physical-bitcoin) · [Ergänzende Emittentenmitteilung](https://www.wisdomtree.com/gb/important-notices/2026/q4/reduction-of-management-fee-for-wisdomtree-physical-bitcoin",
        "primarySourceVerified": True,
    }
    open_url = MagicMock()
    monkeypatch.setattr(research.urllib.request, "urlopen", open_url)
    research.check_primary_source_link(analysis, "2026-12-10")
    open_url.assert_not_called()
    assert analysis["primarySourceReachable"] is False
    assert analysis["primarySourceVerified"] is True
