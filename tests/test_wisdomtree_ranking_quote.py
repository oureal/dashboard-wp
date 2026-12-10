import datetime as dt

import pytest

from scripts import research_all_instruments as research


NOW = dt.datetime(2026, 12, 10, 14, tzinfo=dt.timezone.utc)
ENTRY = {"isin": "GB00BJYDH287"}
SYMBOL = "WBIT.DE"
MAPPING = {"officially_verified_mapping": {
    "isin": "GB00BJYDH287", "yahoo_symbol": SYMBOL, "trading_currency": "EUR",
}}
GOOD = {
    "symbol": SYMBOL, "exchange": "GER", "currency": "EUR",
    "longName": "WisdomTree Physical Bitcoin", "regularMarketPrice": 28.5,
    "regularMarketTime": (NOW - dt.timedelta(hours=1)).timestamp(),
}


@pytest.mark.parametrize("info", [
    {},
    GOOD | {"regularMarketTime": dt.datetime(2019, 11, 26, tzinfo=dt.timezone.utc).timestamp()},
    GOOD | {"regularMarketTime": None},
    GOOD | {"regularMarketTime": (NOW + dt.timedelta(hours=1)).timestamp()},
    GOOD | {"regularMarketPrice": None, "currentPrice": 28.5},
    GOOD | {"regularMarketPrice": -2},
    GOOD | {"currency": "USD"},
    GOOD | {"exchange": "PAR"},
    GOOD | {"symbol": "WBTC.PA"},
    GOOD | {"isin": "incorrect"},
    GOOD | {"longName": "Unrelated Product"},
])
def test_wisdomtree_requires_recent_matching_trade(info):
    assert research.wisdomtree_current_quote(ENTRY, info, SYMBOL, MAPPING, NOW) is None


def test_wisdomtree_accepts_a_verified_xetra_quote():
    assert research.wisdomtree_current_quote(ENTRY, GOOD, SYMBOL, MAPPING, NOW) == {
        "price": 28.5, "currency": "EUR", "date": "2026-12-10T13:00:00+00:00",
        "source": "https://finance.yahoo.com/quote/WBIT.DE/", "venue": "Xetra",
    }


def test_wisdomtree_requires_matching_mapping():
    assert research.wisdomtree_current_quote(ENTRY, GOOD, SYMBOL, {}, NOW) is None
