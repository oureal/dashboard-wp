import json
from datetime import UTC, datetime

import pytest

from providers.base import ProviderError
from providers.simple_page import WISDOMTREE_ID, SimplePageProvider
from scripts.update_yahoo_prices import update_prices


class Headers:
    @staticmethod
    def get_content_charset():
        return "utf-8"


class Response:
    headers = Headers()

    def __init__(self, document):
        self.document = document

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self):
        return self.document.encode()


def provider(document):
    return SimplePageProvider(
        opener=lambda _request, timeout: Response(document),
        now=lambda: datetime(2026, 8, 24, 12, 0, tzinfo=UTC),
    )


def test_boersede_aktienfonds_headline_price():
    document = """
    <html><body>
    boerse.de-Aktienfonds (thesaurierend) WKN A2PZMR ISIN: LU2115464500
    Typ: Aktienfonds 140,21 EUR 0,30 EUR 0,21 % 11:46:20 Stuttgart (EUWAX)
    </body></html>
    """
    quote = provider(document).quote(
        "boerse-de-aktienfonds", "LU2115464500",
        url="https://www.boerse.de/fonds/boersede-Aktienfonds-thesaurierend/LU2115464500",
    )
    assert str(quote.price) == "140.21"
    assert quote.currency == "EUR"
    assert quote.provider == "simple_page"


def test_boersede_technologiefonds_headline_price():
    document = """
    <html><body>
    boerse.de-Technologiefonds (thesaurierend) WKN TMG4TT ISIN: LU2479335734
    Typ: Aktienfonds 156,32 EUR 2,47 EUR 1,61 % 21:55:04 Stuttgart (EUWAX)
    </body></html>
    """
    quote = provider(document).quote(
        "boerse-de-technologiefonds", "LU2479335734",
        url="https://www.boerse.de/fonds/boersede-Technologiefonds-thesaurierend/LU2479335734",
    )
    assert str(quote.price) == "156.32"


def wbit_document(instrument_changes=None, bid_changes=None):
    instrument = {
        "entityValue": "166422207", "isin": "GB00BJYDH287", "symbol": "WBIT",
        **(instrument_changes or {}),
    }
    bid = {
        "idInstrument": "166422207", "isoCurrency": "EUR",
        "market": {"codeMarket": "@_BBF", "name": "Baader Trading"},
        "bid": 13.364, "datetimeBid": "2026-08-24T13:40:27+02:00",
        "ask": 13.4, "datetimeAsk": "2026-08-24T13:45:15+02:00",
        "last": 13.37, "datetimeLast": "2026-08-24T13:50:00+02:00",
        **(bid_changes or {}),
    }
    other_venue = {
        **bid, "market": {"name": "Xetra", "codeMarket": "XETR"},
        "bid": 13.97, "datetimeBid": "2026-08-24T13:54:50+02:00",
    }
    snapshot = {"instrument": instrument, "quoteList": {"list": [other_venue, bid]}}
    payload = {"props": {"pageProps": {"data": {"snapshot": snapshot}}}}
    return (
        '<html><body>WisdomTree Physical Bitcoin ISIN GB00BJYDH287 '
        'Emissionsdatum 26.11.2019 Baader Trading (EUR) Geld 13,111 EUR '
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(payload)}</script>'
        '</body></html>'
    )


def test_wbit_onvista_eur_bid_and_time_from_same_venue():
    quote = provider(wbit_document()).quote(WISDOMTREE_ID, "WBIT")
    assert str(quote.price) == "13.364"
    assert quote.exchange == "Baader Trading"
    assert quote.market_time == "2026-08-24T11:40:27Z"
    assert quote.fetched_at == "2026-08-24T12:00:00Z"


@pytest.mark.parametrize("changes", [
    {"datetimeBid": None},
    {"datetimeBid": "2019-11-26T12:00:00+00:00"},
    {"datetimeBid": "2026-08-24T12:00:01Z"},
    {"datetimeBid": "2026-08-24T11:40:27"},
    {"market": {"name": "gettex", "codeMarket": "@_BBF"}},
    {"isoCurrency": "USD"},
    {"idInstrument": "wrong"},
    {"bid": 0},
])
def test_wbit_rejects_unpaired_or_invalid_evidence(changes):
    with pytest.raises(ProviderError):
        provider(wbit_document(bid_changes=changes)).quote(WISDOMTREE_ID, "WBIT")


def test_wbit_rejects_wrong_isin_even_with_matching_page_text():
    with pytest.raises(ProviderError):
        provider(wbit_document(instrument_changes={"isin": "wrong"})).quote(WISDOMTREE_ID, "WBIT")


def test_wbit_rejects_text_only_price():
    with pytest.raises(ProviderError, match="quote data is missing"):
        provider("ISIN GB00BJYDH287 WBIT Baader Trading (EUR) Geld 13,364 EUR").quote(WISDOMTREE_ID, "WBIT")


def update_wbit(document, previous):
    return update_prices(
        [{"id": WISDOMTREE_ID}],
        {"mappings": [{"instrument_id": WISDOMTREE_ID, "enabled_for_test": True, "symbol": "WBIT.DE"}]},
        {"prices": [previous] if previous else []},
        object(),
        now=datetime(2026, 8, 24, 12, 0, tzinfo=UTC),
        simple_page_provider=provider(document),
    )


def test_wbit_update_uses_verified_bid_then_marks_cached_bid_stale():
    valid = update_wbit(wbit_document(), None)["prices"][0]
    assert valid["status"] == "fresh"
    assert valid["valuation_price_eur"] == "13.364"
    failed_refresh = update_wbit(wbit_document(bid_changes={"datetimeBid": None}), valid)
    assert failed_refresh["prices"] == [{**valid, "status": "stale"}]
    assert any("stale" in warning for warning in failed_refresh["warnings"])


def test_wbit_cached_issue_date_never_used_for_new_valuation():
    current = update_wbit(wbit_document(), None)["prices"][0]
    old = {key: value for key, value in current.items() if key != "quote_kind"}
    old["market_time"] = "2019-11-26"
    with pytest.raises(ValueError, match="publication stopped"):
        update_wbit(wbit_document(bid_changes={"datetimeBid": None}), old)


def test_wrong_url_or_missing_isin_is_rejected():
    with pytest.raises(ProviderError):
        provider("LU2115464500 140,21 EUR").quote(
            "boerse-de-aktienfonds", "LU2115464500", url="https://example.com"
        )
    with pytest.raises(ProviderError):
        provider("Typ: Aktienfonds 140,21 EUR").quote(
            "boerse-de-aktienfonds", "LU2115464500",
            url="https://www.boerse.de/fonds/boersede-Aktienfonds-thesaurierend/LU2115464500",
        )
