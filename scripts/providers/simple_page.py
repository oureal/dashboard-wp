"""Very small provider for three explicitly reviewed public quote pages.

This is intentionally not a generic scraper. It only accepts three hard-coded
instrument/URL pairs used by this private portfolio and falls back to the last
stored positive price if the page layout changes or the request fails.
"""
from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from .base import MarketDataProvider, PriceQuote, ProviderError

WISDOMTREE_ID = "wisdomtree-physical-bitcoin"
WISDOMTREE_BID_KIND = "onvista_baader_bid"

APPROVED = {
    "boerse-de-aktienfonds": {
        "isin": "LU2115464500",
        "url": "https://www.boerse.de/fonds/boersede-Aktienfonds-thesaurierend/LU2115464500",
        "provider_symbol": "LU2115464500",
        "exchange": "Stuttgart (EUWAX)",
        "kind": "boerse_de_fund",
    },
    "boerse-de-technologiefonds": {
        "isin": "LU2479335734",
        "url": "https://www.boerse.de/fonds/boersede-Technologiefonds-thesaurierend/LU2479335734",
        "provider_symbol": "LU2479335734",
        "exchange": "Stuttgart (EUWAX)",
        "kind": "boerse_de_fund",
    },
    WISDOMTREE_ID: {
        "isin": "GB00BJYDH287",
        "url": "https://www.onvista.de/derivate/ETCs/166422207-A3GKGK-GB00BJYDH287",
        "provider_symbol": "WBIT",
        "exchange": "Baader Trading",
        "kind": "onvista_wbit",
    },
}


def _text(document: str) -> str:
    document = re.sub(r"(?is)<(?:script|style)\b[^>]*>.*?</(?:script|style)>", " ", document)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", document))).strip()


def _decimal(raw: str) -> Decimal:
    raw = raw.strip().replace("\xa0", " ")
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    else:
        raw = raw.replace(",", ".")
    try:
        value = Decimal(raw)
    except InvalidOperation as error:
        raise ProviderError(f"Invalid webpage price: {raw!r}") from error
    if not value.is_finite() or value <= 0:
        raise ProviderError("Webpage price must be positive")
    return value


def _onvista_wisdomtree_bid(document: str, fetched: datetime) -> tuple[Decimal, str]:
    # Next.js embeds the instrument identity and per-venue quotes. Never pair
    # a price with a date found elsewhere on the page (e.g. the issue date).
    payload = re.search(
        r'<script\b(?=[^>]*\bid="__NEXT_DATA__")(?=[^>]*\btype="application/json")[^>]*>(.*?)</script>',
        document, flags=re.I | re.S,
    )
    if not payload:
        raise ProviderError("onvista quote data is missing")
    try:
        snapshot = json.loads(payload[1], parse_float=Decimal)["props"]["pageProps"]["data"]["snapshot"]
        instrument = snapshot["instrument"]
        if (instrument["entityValue"], instrument["isin"], instrument["symbol"]) != (
            "166422207", APPROVED[WISDOMTREE_ID]["isin"], "WBIT",
        ):
            raise ProviderError("onvista instrument identity mismatch")
        matches = [
            quote for quote in snapshot["quoteList"]["list"]
            if quote.get("idInstrument") == instrument["entityValue"]
            and quote.get("isoCurrency") == "EUR"
            and quote["market"].get("codeMarket") == "@_BBF"
            and quote["market"].get("name") == APPROVED[WISDOMTREE_ID]["exchange"]
        ]
        if len(matches) != 1:
            raise ProviderError("Expected one Baader Trading EUR quote")
        bid = _decimal(str(matches[0]["bid"]))
        market_time = datetime.fromisoformat(matches[0]["datetimeBid"])
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as error:
        raise ProviderError("Invalid or missing onvista bid or bid timestamp") from error
    if market_time.utcoffset() is None or not timedelta(0) <= fetched - market_time <= timedelta(days=4):
        raise ProviderError("onvista bid timestamp is invalid or too old")
    return bid, market_time.astimezone(UTC).isoformat().replace("+00:00", "Z")


class SimplePageProvider(MarketDataProvider):
    name = "simple_page"

    def __init__(self, opener: Callable[..., Any] = urllib.request.urlopen, now: Callable[[], datetime] | None = None):
        self.opener = opener
        self.now = now or (lambda: datetime.now(UTC))

    def search(self, keywords: str):
        raise ProviderError("Simple webpage quotes require an explicitly reviewed instrument mapping")

    def _load(self, url: str) -> str:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; private-portfolio-dashboard/1.0)",
                "Accept-Language": "de-DE,de;q=0.9,en;q=0.7",
            },
        )
        try:
            with self.opener(request, timeout=20) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                return response.read().decode(charset, errors="replace")
        except (OSError, urllib.error.URLError, urllib.error.HTTPError) as error:
            raise ProviderError(f"Webpage request failed: {error}") from error

    def quote(self, instrument_id: str, symbol: str, **metadata: Any) -> PriceQuote:
        approved = APPROVED.get(instrument_id)
        if approved is None:
            raise ProviderError("Instrument is not approved for simple webpage pricing")
        url = str(metadata.get("url") or approved["url"])
        if url != approved["url"]:
            raise ProviderError("URL does not match the approved instrument mapping")

        document = self._load(url)
        fetched = self.now()
        isin = approved["isin"]
        extra = {}
        if approved["kind"] == "onvista_wbit":
            price, market_time = _onvista_wisdomtree_bid(document, fetched)
            extra["quote_kind"] = WISDOMTREE_BID_KIND
        else:
            text = _text(document)
            if isin not in text:
                raise ProviderError(f"ISIN not found on quote page: {isin}")
            patterns = [
                rf"ISIN\s*:?\s*{re.escape(isin)}.*?Typ\s*:?\s*Aktienfonds\s+([0-9]{{1,4}}(?:[.,][0-9]{{1,6}})?)\s*EUR",
                r"aktueller Kurs\s*:?\s*([0-9]{1,4}(?:[.,][0-9]{1,6})?)",
            ]
            match = next(
                (m for pattern in patterns if (m := re.search(pattern, text, flags=re.I | re.S))), None,
            )
            if not match:
                raise ProviderError("No positive EUR quote found on approved webpage")
            price = _decimal(match.group(1))
            date_match = re.search(r"(\d{2}[./]\d{2}[./]\d{4}|\d{4}-\d{2}-\d{2})", text)
            market_time = fetched.isoformat().replace("+00:00", "Z")
            if date_match:
                raw = date_match.group(1).replace("/", ".")
                try:
                    market_time = datetime.strptime(raw, "%d.%m.%Y").date().isoformat() if "." in raw else raw
                except ValueError:
                    pass

        return PriceQuote(
            instrument_id=instrument_id,
            price=price,
            currency="EUR",
            provider=self.name,
            provider_symbol=approved["provider_symbol"],
            exchange=approved["exchange"],
            market_time=market_time,
            fetched_at=fetched.isoformat().replace("+00:00", "Z"),
            metadata={
                "isin": isin,
                "valuation_price_eur": str(price),
                "source_url": url,
                **extra,
            },
        )
