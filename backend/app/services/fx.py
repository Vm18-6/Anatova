"""Daily RUB and EGP quotes for USD-priced plans, from the Bank of Russia's official daily XML.

Only used when DAILY_FX_PRICING is on. A quote is a display and record aid for manual payment: nothing is charged here.
If no recent rate can be read, there is no quote (we never fall back to an old fixed price).
"""

from __future__ import annotations

import datetime as dt
import logging
import time
import xml.etree.ElementTree as ET
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

import httpx

from app.core.config import settings

log = logging.getLogger("anatova")

URL = "https://www.cbr.ru/scripts/XML_daily.asp"
SOURCE = "Bank of Russia"
CURRENCIES = ("RUB", "EGP")
MAX_AGE_DAYS = 14  # long public holidays publish no new rate
_RETRY_AFTER_FAILURE = 300
_cache: dict[str, object] = {}


def reset_cache() -> None:
    _cache.clear()


def today() -> dt.date:
    return dt.datetime.now(ZoneInfo("Europe/Moscow")).date()


def parse(xml: bytes, on: dt.date) -> dict:
    """RUB per 1 USD and per 1 EGP, honouring each currency's nominal (EGP is quoted per 10)."""
    root = ET.fromstring(xml)
    effective = dt.datetime.strptime(root.attrib["Date"], "%d.%m.%Y").date()
    if effective > on or (on - effective).days > MAX_AGE_DAYS:
        raise ValueError(f"rate date {effective} is not usable on {on}")
    per_unit: dict[str, Decimal] = {}
    for node in root.findall("Valute"):
        code = node.findtext("CharCode")
        if code in ("USD", "EGP"):
            per_unit[code] = Decimal(node.findtext("Value", "").replace(",", ".")) / Decimal(node.findtext("Nominal", ""))
    if set(per_unit) != {"USD", "EGP"} or min(per_unit.values()) <= 0:
        raise ValueError("USD or EGP rate missing")
    return {"date": effective, "usd": per_unit["USD"], "egp": per_unit["EGP"]}


def _fetch(on: dt.date) -> bytes:
    res = httpx.get(URL, params={"date_req": on.strftime("%d/%m/%Y")}, timeout=6.0, follow_redirects=True)
    res.raise_for_status()
    return res.content


def rates() -> dict | None:
    """Today's rates, read at most once per day after success and once per 5 minutes after a failure."""
    on = today()
    if _cache.get("day") == on:
        return _cache["rates"]  # type: ignore[return-value]
    if time.monotonic() < float(_cache.get("retry_at", 0)):  # type: ignore[arg-type]
        return None
    try:
        found = parse(_fetch(on), on)
    except Exception as e:  # network, format or freshness: no quote
        log.warning("exchange rate unavailable: %s", type(e).__name__)
        _cache["retry_at"] = time.monotonic() + _RETRY_AFTER_FAILURE
        return None
    _cache.update(day=on, rates=found)
    return found


def _whole(v: Decimal) -> int:
    return int(v.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def quotes() -> dict | None:
    r = rates()
    if not r:
        return None
    usd = {"PRO": settings.PRICE_USD_PRO, "PREMIUM": settings.PRICE_USD_PREMIUM}
    plans = {}
    for plan, amount in usd.items():
        rub = Decimal(amount) * r["usd"]
        plans[plan] = {"USD": amount, "RUB": _whole(rub), "EGP": _whole(rub / r["egp"])}
    return {"source": SOURCE, "rate_date": r["date"].isoformat(), "plans": plans}
