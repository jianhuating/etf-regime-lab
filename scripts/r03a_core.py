"""Official-primary historical reconciliation on immutable snapshots."""

import csv
import hashlib
import json
import re
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from html import unescape
from pathlib import Path

ROOT = Path.cwd().parent
R03 = ROOT / "owner/benchmark/r03-v1.0"
R02 = ROOT / "owner/benchmark/r02-v1.0"
FIELDS = ("open", "high", "low", "close", "volume")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def write(output, name, rows):
    rows = list(rows)
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (output / name).open("x", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)


def dump(output, name, data):
    (output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def seal_check(path):
    for row in (path / "SHA256SUMS").read_text().splitlines():
        expected, name = row.split(maxsplit=1)
        if digest(path / name) != expected:
            raise ValueError(f"snapshot modified: {name}")


def roc(date_text):
    y, m, d = map(int, date_text.split("/"))
    return date(y + 1911, m, d).isoformat()


def numeric(value):
    if value in (None, "", "--", "---"):
        return None
    try:
        result = Decimal(str(value).strip().replace(",", ""))
        return result if result.is_finite() else None
    except InvalidOperation:
        return None


def unique(rows, column):
    values = {}
    for row in rows:
        key = row[column]
        if key in values:
            raise ValueError(f"duplicate {key}")
        values[key] = row
    return values


def field_comparison(name, a, b, *, volume_scope=True):
    x, y = numeric(a), numeric(b)
    minimum = 0 if name == "volume" else Decimal("0.000001")
    if x is not None and (
        x < minimum or name == "volume" and x != x.to_integral_value()
    ):
        return "UNAVAILABLE", None, x, y
    if name == "volume" and not volume_scope:
        return "NOT_COMPARABLE", None, x, y
    if x is None:
        return ("VENDOR_ONLY" if y is not None else "UNAVAILABLE"), None, x, y
    if y is None:
        return "OFFICIAL_ONLY", x, x, y
    if x == y:
        return "EXACT_MATCH", x, x, y
    return "UNEXPLAINED_DIFFERENCE", None, x, y


def admit_ohlc(row):
    """Remove unverified fields without conflating missing High with missing Close."""
    o, h, low, c = (numeric(row.get(k)) for k in FIELDS[:4])
    if h is not None and any(x is not None and h < x for x in (o, low, c)):
        row["high"] = None
    if low is not None and any(x is not None and low > x for x in (o, h, c)):
        row["low"] = None
    return row


def calendar_state(market, bar, suspended=False, price=None):
    if market is None or market is False and bar:
        return "UNKNOWN"
    if not market:
        return "MARKET_CLOSED"
    if suspended:
        return "UNKNOWN" if bar else "SUSPENDED"
    if not bar:
        return "TRADABLE_MISSING"
    if price is None:
        return "NO_EXECUTION"
    return "TRADABLE_VALID"


def raw_registry(raw):
    registry = [
        json.loads(r) for r in (raw / "retrieval.jsonl").read_text().splitlines()
    ]
    accepted = {}
    for event in registry:
        p = raw / f"{event['id']}.{event['attempt']}.raw"
        if event["sha256"] and digest(p) != event["sha256"]:
            raise ValueError(f"unverified snapshot {p}")
        if event["http"] == "200" and event["exit"] == 0:
            accepted[event["id"]] = (event, p)
    return registry, accepted


def official_month(accepted, prefix, month):
    found = accepted.get(f"{prefix}-{month}")
    if not found:
        return None
    entry, p = found
    try:
        content = json.loads(p.read_bytes())
    except (ValueError, UnicodeError):
        return None
    if content.get("stat") != "OK" or not isinstance(content.get("data"), list):
        return None
    expected = (
        ["日期", "成交股數", "成交金額", "開盤價", "最高價", "最低價", "收盤價"]
        if prefix == "stock"
        else ["日期", "成交股數", "成交金額"]
    )
    if content.get("fields", [])[: len(expected)] != expected:
        return None
    if prefix == "stock" and "0050" not in content.get("title", ""):
        return None
    metadata = {}
    for row in content["data"]:
        day = roc(row[0])
        if day.replace("-", "")[:6] != month or day in metadata:
            raise ValueError(f"wrong or duplicate official date {day}")
        metadata[day] = (
            {
                **dict(zip(FIELDS, [*row[3:7], row[1]], strict=True)),
                "hash": entry["sha256"],
            }
            if prefix == "stock"
            else entry["sha256"]
        )
    return metadata


def dates_in(month):
    y, m = int(month[:4]), int(month[-2:])
    first = date(y, m, 1)
    return [(first + timedelta(days=i)).isoformat() for i in range(monthrange(y, m)[1])]


def reconcile(accepted):
    baseline = unique(read(R03 / "0050-r03-extension-v1-bars.csv"), "date")
    official_calendar, instrument, observations, reconciliation, fields, canonical = (
        [] for _ in range(6)
    )
    for y in range(2010, 2018):
        for m in range(1, 13):
            month = f"{y}{m:02}"
            org = official_month(accepted, "stock", month)
            market = official_month(accepted, "calendar", month)
            for day in dates_in(month):
                official = (org or {}).get(day)
                prior = baseline.get(day)
                market_open = day in market if market is not None else None
                contradictory = market_open is False and (official or prior)
                status = calendar_state(
                    market_open,
                    bool(official),
                    price=numeric((official or {}).get("open")),
                )
                if market_open and org is None or contradictory:
                    status = "UNKNOWN"
                official_calendar.append(
                    {
                        "date": day,
                        "market_status": "OPEN"
                        if market_open
                        else "CLOSED"
                        if market_open is False
                        else "UNKNOWN",
                        "evidence": accepted.get(f"calendar-{month}", ({}, None))[
                            0
                        ].get("sha256", ""),
                    }
                )
                instrument.append(
                    {
                        "date": day,
                        "instrument_id": "TW0000050004",
                        "instrument_status": "TRADED"
                        if official and market_open
                        else "MARKET_CLOSED"
                        if status == "MARKET_CLOSED"
                        else "UNKNOWN",
                        "suspension_status": "not applicable on observed trading day"
                        if official
                        else "not independently established",
                        "calendar_status": status,
                    }
                )
                market_status = official_calendar[-1]["market_status"]
                row = {"symbol": "0050", "date": day}
                if market_open or prior or official:
                    for f in FIELDS:
                        a, b = (x.get(f) if x else None for x in (official, prior))
                        cls, accepted_value, x, z = field_comparison(f, a, b)
                        fields.append(
                            {
                                "date": day,
                                "field": f,
                                "official_raw": a,
                                "finmind_raw": b,
                                "official_normalized": x,
                                "finmind_normalized": z,
                                "comparison": cls,
                                "resolution": "official primary"
                                if accepted_value is not None
                                else "quarantined or unavailable",
                                "official_snapshot_sha256": (official or {}).get(
                                    "hash"
                                ),
                            }
                        )
                        row[f] = accepted_value
                    admit_ohlc(row)
                if market_open is not False:
                    canonical.append(
                        row
                        | {"calendar_status": status, "market_status": market_status}
                    )
                observations.append(
                    {
                        "date": day,
                        "official_present": bool(official),
                        "vendor_present": bool(prior),
                        "observation_status": status,
                        "official_open_structural": row.get("open") is not None,
                        "validated_close": row.get("close") is not None,
                    }
                )
                reconciliation.append(
                    {
                        "date": day,
                        "market_status": market_status,
                        "official_0050": bool(official),
                        "finmind_0050": bool(prior),
                        "status": status,
                        "discrepancy": "OFFICIAL_ONLY"
                        if official and not prior
                        else "VENDOR_ONLY"
                        if prior and not official
                        else "UNKNOWN"
                        if status == "UNKNOWN"
                        else "",
                    }
                )
    return (
        official_calendar,
        instrument,
        observations,
        reconciliation,
        fields,
        canonical,
    )


def plain(html):
    return unescape(re.sub(r"<[^>]*>", "", html)).strip()


def official_cash(html):
    rows = []
    for tr in re.findall(
        r"<tr\b[^>]*>(.*?)</tr>", html, flags=re.DOTALL | re.IGNORECASE
    ):
        columns = [
            plain(c)
            for c in re.findall(
                r"<td\b[^>]*>(.*?)</td>", tr, flags=re.DOTALL | re.IGNORECASE
            )
        ]
        if len(columns) != 6 or columns[0] != "0050":
            continue
        ex, pay = (
            date.fromisoformat(x.replace("/", "-")).isoformat() for x in columns[2:4]
        )
        if "2010-01-01" <= ex <= "2017-12-31":
            rows.append({"date": ex, "payment": pay, "cash": numeric(columns[4])})
    return unique(rows, "date")
