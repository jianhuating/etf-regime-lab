"""Recover only matching issuer filings, preserving earlier amount versions."""

import re
from datetime import datetime
from fractions import Fraction
from html import unescape
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")


def verified_final(text, event_day, value):
    # TWSE archive labels the issuer filing time in Taiwan local time.
    text = unescape(re.sub(r"<[^>]*>", " ", text))
    flat = re.sub(r"\s+", "", text)
    date_time = re.search(r"發言日期(\d{4}\.\d\d\.\d\d)發言時間(\d\d:\d\d:\d\d)", flat)
    amounts = set(re.findall(r"實際配發金額(?:為|新臺幣)*([\d.]+)元", flat))
    y, m, d = map(int, event_day.split("-"))
    date_pattern = rf"(?:{y}|{y - 1911})[年/.-]0?{m}[月/.-]0?{d}(?:日|[。；，(]|$)"
    if (
        not date_time
        or not re.search(r"元大台灣卓越50|元大台灣50|0050", flat)
        or not re.search(r"除息交易日[:：]?" + date_pattern, flat)
        or not amounts
        or {Fraction(x) for x in amounts} != {Fraction(value)}
    ):
        return None
    published = datetime.fromisoformat(
        date_time[1].replace(".", "-") + "T" + date_time[2]
    ).replace(tzinfo=TAIPEI)
    return published if published.date().isoformat() <= event_day else None


def recover(registry, snapshots, checksum):
    result = {}
    for r in registry:
        date = r["effective_ex_date"]
        for folder in ("announcements", "announcements-followup"):
            source = snapshots / folder / f"final-{date}.raw"
            if not source.exists():
                continue
            when = verified_final(
                source.read_text(errors="replace"), date, r["cash_per_unit"]
            )
            if when is not None:
                result[r["action_id"]] = (when, checksum(source), folder)
                break
    return result
