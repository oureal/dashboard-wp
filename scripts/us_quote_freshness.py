"""Freshness of depot quotes on U.S. exchanges, not a quote-selection rule."""
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from exchange_calendars import get_calendar

NEW_YORK = ZoneInfo("America/New_York")
# Yahoo's full exchange names and short codes for the U.S. venues in the depot.
US_EXCHANGES = {
    "nyse", "nyq", "xnys", "nasdaq", "nasdaqgs", "nasdaqgm", "nasdaqcm",
    "nms", "ngm", "ncm", "xnas", "nyse arca", "nysearca", "pcx", "arcx",
    "nyse american", "nyseamerican", "ase", "xase",
}


@lru_cache(maxsize=32)
def _session_cutoff(as_of):
    # These U.S. equities venues share the regular-session trading calendar.
    calendar = get_calendar("XNYS")
    candidate = calendar.date_to_session(as_of.date().isoformat(), direction="previous")
    if as_of < calendar.session_close(candidate):
        return calendar, calendar.previous_session(candidate).date()
    return calendar, candidate.date()


def us_quote_stale_reason(quote, as_of):
    """Return a warning for a fresh-tagged Yahoo U.S. quote only."""
    if (
        quote["status"] != "fresh" or quote["provider"] != "yfinance"
        or quote["currency"] != "USD"
        or (quote.get("exchange") or "").strip().lower() not in US_EXCHANGES
    ):
        return None

    local_now = as_of.astimezone(NEW_YORK)
    calendar, expected = _session_cutoff(local_now)
    try:
        # A date-only bar is already a session date. A timestamp belongs to
        # its New York date, not necessarily its UTC date.
        raw = quote["market_time"]
        market_time = datetime.fromisoformat(raw)
        if market_time.tzinfo is None and raw != market_time.date().isoformat():
            raise ValueError("ambiguous timestamp")
        if market_time.tzinfo is not None:
            market_time = market_time.astimezone(NEW_YORK)
            if market_time > local_now:
                raise ValueError("future timestamp")
        session_date = market_time.date()
        if session_date > local_now.date():
            raise ValueError("future date")
    except (KeyError, TypeError, ValueError, OverflowError):
        return f"US quote has no valid market timestamp (latest closed session: {expected})"

    if session_date < expected:
        return f"US quote from {session_date} predates latest closed session {expected}"
    if not calendar.is_session(session_date.isoformat()) or local_now < calendar.session_open(session_date.isoformat()):
        return f"US quote date {session_date} is not an open or completed regular session"
    return None
