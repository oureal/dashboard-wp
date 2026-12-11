from copy import deepcopy
import json
from pathlib import Path
import re

import pytest

from scripts.research_all_instruments import merge_watchlist_1

ROOT = Path(__file__).resolve().parents[1]


def test_screenshot_watchlist_is_embedded_once_without_changing_champions():
    requested = json.loads((ROOT / "data/market-data/watchlist-1-additions.json").read_text())["entries"]
    html = (ROOT / "index.html").read_text().split("<!-- investment-ranking-v2:start -->", 1)[1]
    entries = json.loads(re.search(r"const entries=(\[.*?\]);", html, re.S)[1])
    before = deepcopy(entries)
    merge_watchlist_1(entries, requested)
    assert entries == before
    assert len({e["championWkn"] for e in entries if e.get("watchlist2")}) == 100
    selected = [e for e in entries if e.get("watchlist1")]
    assert len(selected) == 19
    assert {e["watchlistWkn"] for e in selected} == {item["wkn"] for item in requested}
    assert [e["rank"] for e in entries] == list(range(1, len(entries) + 1))
    by_wkn = {e["watchlistWkn"]: e for e in selected}
    assert by_wkn["A1JWRE"]["isin"] == "US78392B1070"
    assert by_wkn["A3CNLD"]["instrumentId"] == "marvell-technology"
    for wkn in ("869020", "863186"):
        assert by_wkn[wkn]["watchlist2"]
        assert by_wkn[wkn]["status"] == "Bestand"


def test_merge_keeps_existing_valuation_and_leaves_new_entry_unrated():
    existing = {"name": "AMD", "isin": "US0079031078", "rank": 1, "source": "Depot",
                "status": "Bestand", "rankingScore": 7, "watchlist2": True, "championWkn": "863186"}
    entries = [existing.copy()]
    items = [{"name": "Advanced Micro Devices", "wkn": "863186", "isin": "US0079031078"},
             {"name": "Ciena", "wkn": "A0LDA7"}]
    merge_watchlist_1(entries, items)
    assert len(entries) == 2
    assert entries[0] == {**existing, "watchlist1": True, "watchlistWkn": "863186"}
    assert entries[1]["rankingScore"] is None
    assert entries[1]["baseGrowth"] is None
    assert "quote" not in entries[1]


def test_merge_rejects_conflicting_share_class():
    with pytest.raises(ValueError, match="Conflicting"):
        merge_watchlist_1(
            [{"name": "Test", "isin": "US0000000001", "championWkn": "A00001"}],
            [{"name": "Test", "isin": "US0000000002", "wkn": "A00002"}],
        )
