from datetime import datetime
from decimal import Decimal

import pytest

from providers.base import PriceQuote
from scripts.update_yahoo_prices import update_prices
from us_quote_freshness import us_quote_stale_reason


@pytest.mark.parametrize(("as_of", "market_time", "stale"), [
    ("2026-12-17T01:52:00Z", "2026-12-15T00:00:00-05:00", True),
    ("2026-12-17T01:52:00Z", "2026-12-16T00:00:00-05:00", False),
    ("2026-12-16T20:59:59Z", "2026-12-15", False),
    ("2026-12-16T21:00:00Z", "2026-12-15", True),
    ("2026-12-16T20:59:59Z", "2026-12-16T15:59:00Z", False),
    ("2026-12-16T12:00:00Z", "2026-12-16", True),  # pre-open date alone
    ("2026-12-20T14:00:00Z", "2026-12-18", False),  # weekend
    ("2026-12-20T14:00:00Z", "2026-12-19", True),
    ("2026-12-25T18:00:00Z", "2026-12-24", False),  # holiday
    ("2026-12-24T17:59:59Z", "2026-12-23", False),  # before early close
    ("2026-12-24T18:00:00Z", "2026-12-23", True),
    ("2026-12-24T18:00:00Z", "2026-12-24", False),
    ("2026-08-03T20:00:00Z", "2026-07-31", True),  # NY daylight saving
    ("2026-12-17T12:00:00Z", "2026-12-18", True),
    ("2026-12-17T12:00:00Z", None, True),
    ("2026-12-17T12:00:00Z", "2026-12-16T18:59:00", True),
])
def test_us_quote_session_cutoff(as_of, market_time, stale):
    now = datetime.fromisoformat(as_of)
    quote = dict(provider="yfinance", currency="USD", exchange="NYSE", market_time=market_time, status="fresh")
    assert bool(us_quote_stale_reason(quote, now)) == stale


@pytest.mark.parametrize(("provider", "currency", "exchange", "status"), [
    ("yfinance", "USD", "Toronto", "fresh"),
    ("yfinance", "EUR", "Xetra", "fresh"),
    ("simple_page", "EUR", "Baader Trading", "fresh"),
    ("boersede_fund", "EUR", "Stuttgart", "fresh"),
    ("yfinance", "USD", "NasdaqGS", "stale"),
    ("manual_or_legacy_fallback", "USD", "NYSE", "fallback"),
])
def test_non_target_and_existing_fallback_labels_are_unchanged(provider, currency, exchange, status):
    quote = dict(provider=provider, currency=currency, exchange=exchange, status=status, market_time=None)
    assert us_quote_stale_reason(quote, datetime.fromisoformat("2026-12-17T01:52:00Z")) is None


def test_depot_keeps_identical_us_quote_and_eur_value_when_label_changes():
    class FixedProvider:
        def quote(self, instrument_id, symbol, **_metadata):
            if symbol == "USDEUR=X":
                return PriceQuote(instrument_id, Decimal("0.90"), "EUR", "yfinance", symbol,
                                  "CCY", "2026-12-16", "2026-12-16T21:30:00Z")
            return PriceQuote(instrument_id, Decimal("125.00"), "USD", "yfinance", symbol,
                              "NasdaqGS", "2026-12-15T00:00:00-05:00", "2026-12-16T21:30:00Z")

    args = (
        [{"id": "test-equity"}],
        {"mappings": [{"instrument_id": "test-equity", "symbol": "TEST", "enabled_for_test": True,
                       "expected_name_tokens": [], "allowed_quote_types": ["EQUITY"]}]},
        {"prices": []}, FixedProvider(),
    )
    before = update_prices(*args, now=datetime.fromisoformat("2026-12-16T20:59:00Z"))
    after = update_prices(*args, now=datetime.fromisoformat("2026-12-16T21:30:00Z"))
    assert before["prices"][0]["status"] == "fresh"
    assert after["prices"][0] == {**before["prices"][0], "status": "stale"}
    assert Decimal(after["prices"][0]["valuation_price_eur"]) == Decimal("112.50")
    assert after["warnings"] == ["test-equity: US quote from 2026-12-15 predates latest closed session 2026-12-16"]
