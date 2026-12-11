"""R08-OOS Stage 1 (ADR-044): Fetch, cross-reconcile, and seal 2025-2026 0050 data.

Strictly separated from Stage 2 (`scripts/r08_oos_eval.py`), which has zero
network imports and runs 100% offline against the sealed archive.

Private non-commercial research use only; zero redistribution; raw archive lives
outside git under `../owner/research-archives/r08-oos-2025-2026/`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path.cwd().parent
DEFAULT_ARCHIVE_DIR = ROOT / "owner/research-archives/r08-oos-2025-2026"
TW_TZ = timezone(timedelta(hours=8))

UA = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.twse.com.tw/",
}

TWSE_STOCK_DAY_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"
TWSE_FMTQIK_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK"
TWSE_ETFDIV_URL = "https://www.twse.com.tw/rwd/zh/ETF/etfDiv"
TWSE_TWT49U_URL = "https://www.twse.com.tw/rwd/zh/exRight/TWT49U"
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"

MONTHS_2025_2026 = [f"{y}{m:02d}" for y in (2025, 2026) for m in range(1, 13)]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def _write_csv_bytes(rows: list[dict]) -> bytes:
    import io

    if not rows:
        return b""
    buf = io.StringIO()
    cols = list(dict.fromkeys(k for r in rows for k in r))
    writer = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _http_fetch(
    url: str,
    *,
    timeout: int = 60,
    retries: int = 3,
    retry_sleep: float = 4.0,
) -> tuple[int, str, bytes]:
    ctx = ssl.create_default_context()
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
                return resp.status, resp.geturl(), resp.read()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries:
                time.sleep(retry_sleep * attempt)
    raise RuntimeError(
        f"HTTP fetch failed after {retries} retries for {url}: {last_err}"
    )


def _parse_any_date(text: str) -> str | None:
    s = str(text or "").strip()
    if not s or s in ("--", "---", "N/A", "null"):
        return None
    m_iso = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", s)
    if m_iso:
        y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        return date(y, m, d).isoformat()
    m_roc = re.match(r"^(\d{2,3})[-/](\d{1,2})[-/](\d{1,2})$", s)
    if m_roc:
        y, m, d = int(m_roc.group(1)) + 1911, int(m_roc.group(2)), int(m_roc.group(3))
        return date(y, m, d).isoformat()
    m_zh = re.match(r"^(\d{2,3})年(\d{1,2})月(\d{1,2})日$", s)
    if m_zh:
        y, m, d = int(m_zh.group(1)) + 1911, int(m_zh.group(2)), int(m_zh.group(3))
        return date(y, m, d).isoformat()
    return None


def _parse_decimal(val: object) -> Decimal | None:
    if val in (None, "", "--", "---"):
        return None
    s = str(val).strip().replace(",", "")
    try:
        d = Decimal(s)
        return d if d.is_finite() else None
    except InvalidOperation:
        return None


def _fetch_cached_or_live(
    url: str,
    dest: Path,
    *,
    force: bool,
    sleep_sec: float,
) -> tuple[bytes, bool]:
    if not force and dest.exists():
        return dest.read_bytes(), False
    status, _, raw = _http_fetch(url, timeout=60)
    if status != 200:
        raise RuntimeError(f"HTTP {status} fetching {url}")
    _atomic_write_bytes(dest, raw)
    if sleep_sec > 0:
        time.sleep(sleep_sec)
    return raw, True


def _fetch_twse_stock_day(
    archive_dir: Path, *, force: bool, sleep_sec: float = 1.2
) -> tuple[list[dict], list[dict]]:
    entries: list[dict] = []
    bars_by_date: dict[str, dict] = {}
    for month in MONTHS_2025_2026:
        rel = f"raw/twse-stock-day/{month}.json"
        dest = archive_dir / rel
        url = f"{TWSE_STOCK_DAY_URL}?response=json&date={month}01&stockNo=0050"
        raw, _ = _fetch_cached_or_live(url, dest, force=force, sleep_sec=sleep_sec)
        obj = json.loads(raw.decode("utf-8"))
        entries.append(
            {
                "rel_path": rel,
                "source": "TWSE_STOCK_DAY",
                "month": month,
                "url": url,
                "bytes": len(raw),
                "sha256": _sha256_bytes(raw),
                "stat": obj.get("stat"),
            }
        )
        if obj.get("stat") != "OK" or not obj.get("data"):
            continue
        fields = obj.get("fields", [])
        expected = [
            "日期",
            "成交股數",
            "成交金額",
            "開盤價",
            "最高價",
            "最低價",
            "收盤價",
        ]
        if fields[: len(expected)] != expected:
            raise ValueError(f"Unexpected STOCK_DAY fields for {month}: {fields}")
        if "0050" not in str(obj.get("title", "")):
            raise ValueError(
                f"Unexpected STOCK_DAY title for {month}: {obj.get('title')}"
            )
        for row in obj["data"]:
            d_iso = _parse_any_date(row[0])
            if d_iso is None or d_iso.replace("-", "")[:6] != month:
                raise ValueError(f"Unexpected date in STOCK_DAY {month}: {row[0]}")
            o_d = _parse_decimal(row[3])
            h_d = _parse_decimal(row[4])
            l_d = _parse_decimal(row[5])
            c_d = _parse_decimal(row[6])
            v_d = _parse_decimal(row[1])
            if None in (o_d, h_d, l_d, c_d, v_d):
                raise ValueError(f"Missing OHLCV on {d_iso}: {row}")
            if l_d <= Decimal(0) or l_d > min(o_d, c_d) or h_d < max(o_d, c_d):
                raise ValueError(f"Invalid OHLC geometry on {d_iso}: {row}")
            if d_iso in bars_by_date:
                raise ValueError(f"Duplicate STOCK_DAY row {d_iso}")
            bars_by_date[d_iso] = {
                "symbol": "0050",
                "date": d_iso,
                "open": str(o_d),
                "high": str(h_d),
                "low": str(l_d),
                "close": str(c_d),
                "volume": str(int(v_d)),
                "calendar_status": "TRADABLE_VALID",
                "market_status": "OPEN",
                "twse_snapshot_sha256": _sha256_bytes(raw),
            }
    bars = [bars_by_date[d] for d in sorted(bars_by_date)]
    return entries, bars


def _fetch_twse_fmtqik(
    archive_dir: Path, *, force: bool, sleep_sec: float = 1.2
) -> tuple[list[dict], list[dict]]:
    entries: list[dict] = []
    cal_by_date: dict[str, dict] = {}
    for month in MONTHS_2025_2026:
        rel = f"raw/twse-fmtqik/{month}.json"
        dest = archive_dir / rel
        url = f"{TWSE_FMTQIK_URL}?response=json&date={month}01"
        raw, _ = _fetch_cached_or_live(url, dest, force=force, sleep_sec=sleep_sec)
        obj = json.loads(raw.decode("utf-8"))
        entries.append(
            {
                "rel_path": rel,
                "source": "TWSE_FMTQIK",
                "month": month,
                "url": url,
                "bytes": len(raw),
                "sha256": _sha256_bytes(raw),
                "stat": obj.get("stat"),
            }
        )
        if obj.get("stat") != "OK" or not obj.get("data"):
            continue
        fields = obj.get("fields", [])
        if fields[:3] != ["日期", "成交股數", "成交金額"]:
            raise ValueError(f"Unexpected FMTQIK fields for {month}: {fields}")
        sha = _sha256_bytes(raw)
        for row in obj["data"]:
            d_iso = _parse_any_date(row[0])
            if d_iso is None or d_iso.replace("-", "")[:6] != month:
                raise ValueError(f"Unexpected FMTQIK date {row[0]} in {month}")
            cal_by_date[d_iso] = {
                "date": d_iso,
                "market_status": "OPEN",
                "fmtqik_sha256": sha,
            }
    return entries, [cal_by_date[d] for d in sorted(cal_by_date)]


def _fetch_twse_dividends(
    archive_dir: Path, *, force: bool, sleep_sec: float = 1.2
) -> tuple[list[dict], list[dict], list[dict]]:
    entries: list[dict] = []

    rel_etf = "raw/twse-div/etfDiv-2025-2026.json"
    url_etf = f"{TWSE_ETFDIV_URL}?stkNo=0050&startDate=20250101&endDate=20261231&response=json"
    raw_etf, _ = _fetch_cached_or_live(
        url_etf, archive_dir / rel_etf, force=force, sleep_sec=sleep_sec
    )
    obj_etf = json.loads(raw_etf.decode("utf-8"))
    entries.append(
        {
            "rel_path": rel_etf,
            "source": "TWSE_ETF_DIV",
            "url": url_etf,
            "bytes": len(raw_etf),
            "sha256": _sha256_bytes(raw_etf),
            "stat": obj_etf.get("stat"),
        }
    )

    rel_twt = "raw/twse-div/TWT49U-2025-2026.json"
    url_twt = f"{TWSE_TWT49U_URL}?response=json&strDate=20250101&endDate=20261231"
    raw_twt, _ = _fetch_cached_or_live(
        url_twt, archive_dir / rel_twt, force=force, sleep_sec=sleep_sec
    )
    obj_twt = json.loads(raw_twt.decode("utf-8"))
    entries.append(
        {
            "rel_path": rel_twt,
            "source": "TWSE_TWT49U",
            "url": url_twt,
            "bytes": len(raw_twt),
            "sha256": _sha256_bytes(raw_twt),
            "stat": obj_twt.get("stat"),
        }
    )

    etf_rows: list[dict] = []
    if str(
        obj_etf.get("status") or obj_etf.get("stat") or ""
    ).lower() == "ok" and obj_etf.get("data"):
        fields = [str(f).strip() for f in obj_etf.get("fields", [])]
        for row in obj_etf["data"]:
            rec = dict(zip(fields, row, strict=True))
            stk = str(rec.get("ETF代號") or rec.get("證券代號") or "").strip()
            if stk and stk != "0050":
                continue
            ex_d = _parse_any_date(
                rec.get("除息交易日") or rec.get("除權息交易日") or ""
            )
            pay_d = _parse_any_date(
                rec.get("收益分配發放日") or rec.get("現金股利發放日") or ""
            )
            amt_raw = None
            for k, v in rec.items():
                if "分配金額" in k or "現金股利" in k:
                    amt_raw = v
                    break
            amt = _parse_decimal(amt_raw)
            if ex_d and amt is not None and amt > Decimal(0):
                etf_rows.append(
                    {
                        "source": "TWSE_ETF_DIV",
                        "effective_ex_date": ex_d,
                        "payment_date": pay_d or "",
                        "cash_per_share": str(amt),
                        "raw": rec,
                    }
                )

    twt_rows: list[dict] = []
    if obj_twt.get("stat") == "OK" and obj_twt.get("data"):
        fields = [str(f).strip() for f in obj_twt.get("fields", [])]
        for row in obj_twt["data"]:
            rec = dict(zip(fields, row, strict=True))
            stk = str(rec.get("股票代號") or rec.get("證券代號") or "").strip()
            if stk != "0050":
                continue
            ex_d = _parse_any_date(rec.get("資料日期") or "")
            if not ex_d:
                continue
            amt = None
            for k, v in rec.items():
                if "權值" in k or "息值" in k:
                    amt = _parse_decimal(v)
                    if amt is not None and amt > Decimal(0):
                        break
            if amt is not None and amt > Decimal(0):
                twt_rows.append(
                    {
                        "source": "TWSE_TWT49U",
                        "effective_ex_date": ex_d,
                        "cash_per_share": str(amt),
                        "raw": rec,
                    }
                )

    return entries, etf_rows, twt_rows


def _fetch_finmind(
    archive_dir: Path, *, force: bool, sleep_sec: float = 1.2
) -> tuple[list[dict], list[dict], list[dict]]:
    token = os.environ.get("FINMIND_API_TOKEN", "").strip()
    entries: list[dict] = []
    outputs: dict[str, list[dict]] = {}
    datasets = (
        ("price", "TaiwanStockPrice", "raw/finmind/0050-price-2025-2026.json"),
        ("div", "TaiwanStockDividend", "raw/finmind/0050-dividend-2025-2026.json"),
    )
    for key, ds_name, rel in datasets:
        params = {
            "dataset": ds_name,
            "data_id": "0050",
            "start_date": "2025-01-01",
            "end_date": "2026-12-31",
        }
        req_params = dict(params)
        if token:
            req_params["token"] = token
        query_url = f"{FINMIND_URL}?{urllib.parse.urlencode(req_params)}"
        public_url = f"{FINMIND_URL}?{urllib.parse.urlencode(params)}"
        raw, _ = _fetch_cached_or_live(
            query_url, archive_dir / rel, force=force, sleep_sec=sleep_sec
        )
        obj = json.loads(raw.decode("utf-8"))
        if obj.get("msg") != "success":
            raise RuntimeError(f"FinMind {ds_name} error: {obj.get('msg')}")
        rows = obj.get("data", [])
        outputs[key] = rows
        entries.append(
            {
                "rel_path": rel,
                "source": f"FinMind_{ds_name}",
                "url": public_url,
                "bytes": len(raw),
                "sha256": _sha256_bytes(raw),
                "rows": len(rows),
            }
        )
    return entries, outputs["price"], outputs["div"]


def _reconcile_bars_and_split(
    twse_bars: list[dict],
    cal_rows: list[dict],
    fm_prices: list[dict],
    actions: list[dict],
) -> tuple[dict, list[dict]]:
    bar_dates = {b["date"] for b in twse_bars}
    cal_dates = [c["date"] for c in cal_rows]
    max_bar_date = max(bar_dates)
    cal_up_to_bar = [d for d in cal_dates if d <= max_bar_date]
    missing_from_bars = sorted(set(cal_up_to_bar) - bar_dates)

    # Expect exactly June 2025 split suspension days: 2025-06-11 .. 2025-06-17 (5 sessions)
    expected_suspension = [
        "2025-06-11",
        "2025-06-12",
        "2025-06-13",
        "2025-06-16",
        "2025-06-17",
    ]
    if missing_from_bars != expected_suspension:
        raise ValueError(
            f"Unexpected market-open missing 0050 sessions: {missing_from_bars} "
            f"(expected only {expected_suspension})"
        )
    extra_bar_dates = sorted(bar_dates - set(cal_dates))
    if extra_bar_dates:
        raise ValueError(f"Bars on non-FMTQIK dates: {extra_bar_dates}")

    # Detect and verify June 2025 1-for-4 split from TWSE official bars
    splits: list[dict] = []
    div_by_ex = {a["effective_ex_date"]: Decimal(a["cash_per_share"]) for a in actions}
    for i in range(1, len(twse_bars)):
        prev_b = twse_bars[i - 1]
        cur_b = twse_bars[i]
        prev_c = Decimal(prev_b["close"])
        cur_o = Decimal(cur_b["open"])
        cur_c = Decimal(cur_b["close"])
        ratio_o = float(prev_c / cur_o)
        if 3.70 <= ratio_o <= 4.30:
            splits.append(
                {
                    "split_id": f"0050-split-{cur_b['date']}",
                    "effective_split_date": cur_b["date"],
                    "last_pre_split_date": prev_b["date"],
                    "split_ratio": "4",
                    "suspended_sessions": str(len(missing_from_bars)),
                    "suspension_dates": "|".join(missing_from_bars),
                    "pre_split_close": prev_b["close"],
                    "resumption_open": cur_b["open"],
                    "observed_close_to_open_ratio": f"{ratio_o:.6f}",
                    "verification": "TWSE_STOCK_DAY_FMTQIK_VERIFIED",
                }
            )
            continue
        adj_c = cur_c + div_by_ex.get(cur_b["date"], Decimal(0))
        ret_ratio = float(adj_c / prev_c)
        if not (0.80 <= ret_ratio <= 1.25):
            raise ValueError(
                f"Unexplained overnight price jump {prev_b['date']} ({prev_c}) -> "
                f"{cur_b['date']} ({cur_c}, div={div_by_ex.get(cur_b['date'], 0)}): "
                f"ratio={ret_ratio:.4f}"
            )

    if len(splits) != 1 or splits[0]["effective_split_date"] != "2025-06-18":
        raise ValueError(f"Failed 2025-06-18 1-for-4 split verification: {splits}")

    # FinMind OHLC reconciliation check
    twse_by_date = {b["date"]: b for b in twse_bars}
    fm_by_date = {r["date"]: r for r in fm_prices}
    overlap_dates = sorted(bar_dates & set(fm_by_date))
    exact_ohlc = 0
    post_split_exact_ohlc = 0
    post_split_total = 0
    pre_split_ratio4_exact = 0
    pre_split_total = 0
    ohlc_diffs = []
    for d in overlap_dates:
        tb = twse_by_date[d]
        fb = fm_by_date[d]
        f_o = _parse_decimal(fb.get("open"))
        f_h = _parse_decimal(fb.get("max", fb.get("high")))
        f_l = _parse_decimal(fb.get("min", fb.get("low")))
        f_c = _parse_decimal(fb.get("close"))
        same = (
            Decimal(tb["open"]) == f_o
            and Decimal(tb["high"]) == f_h
            and Decimal(tb["low"]) == f_l
            and Decimal(tb["close"]) == f_c
        )
        if same:
            exact_ohlc += 1
        if d >= "2025-06-18":
            post_split_total += 1
            if same:
                post_split_exact_ohlc += 1
            else:
                ohlc_diffs.append({"date": d, "twse": tb["close"], "fm": str(f_c)})
        else:
            pre_split_total += 1
            if (
                f_c is not None and abs(float(Decimal(tb["close"]) / f_c) - 4.0) < 0.05
            ) or same:
                pre_split_ratio4_exact += 1

    # Also build calendar rows including split suspension markers
    bar_map = {b["date"]: b for b in twse_bars}
    cal_out = []
    for c in cal_rows:
        d = c["date"]
        if d > max_bar_date:
            continue
        is_susp = d in expected_suspension
        has_bar = d in bar_map
        cal_out.append(
            {
                "date": d,
                "market_status": "OPEN",
                "instrument_status": "SPLIT_SUSPENDED"
                if is_susp
                else ("TRADABLE_VALID" if has_bar else "MISSING"),
                "fmtqik_sha256": c["fmtqik_sha256"],
            }
        )

    reconcile_summary = {
        "twse_bars_count": len(twse_bars),
        "first_bar_date": twse_bars[0]["date"],
        "last_bar_date": twse_bars[-1]["date"],
        "calendar_open_days": len(cal_out),
        "split_suspended_days": missing_from_bars,
        "finmind_overlap_dates": len(overlap_dates),
        "finmind_post_split_exact_ohlc": f"{post_split_exact_ohlc}/{post_split_total}",
        "finmind_pre_split_consistent": f"{pre_split_ratio4_exact}/{pre_split_total}",
        "finmind_post_split_diffs": ohlc_diffs,
    }
    return reconcile_summary, splits, cal_out


def _reconcile_dividends(
    etf_rows: list[dict],
    twt_rows: list[dict],
    fm_divs: list[dict],
    max_bar_date: str,
) -> tuple[list[dict], dict]:
    # Build lookup by effective_ex_date
    etf_by_ex = {
        r["effective_ex_date"]: r
        for r in etf_rows
        if r["effective_ex_date"] <= max_bar_date
    }
    twt_by_ex = {
        r["effective_ex_date"]: r
        for r in twt_rows
        if r["effective_ex_date"] <= max_bar_date
    }

    fm_by_ex: dict[str, dict] = {}
    for row in fm_divs:
        ex_d = _parse_any_date(
            row.get("CashExDividendTradingDate") or row.get("date") or ""
        )
        pay_d = _parse_any_date(row.get("CashDividendPaymentDate") or "")
        amt = _parse_decimal(row.get("CashEarningsDistribution"))
        if amt is None or amt == Decimal(0):
            amt = _parse_decimal(row.get("CashDividend"))
        if (
            ex_d
            and "2025-01-01" <= ex_d <= max_bar_date
            and amt is not None
            and amt > Decimal(0)
        ):
            fm_by_ex[ex_d] = {
                "effective_ex_date": ex_d,
                "payment_date": pay_d or "",
                "cash_per_share": str(amt),
                "raw": row,
            }

    all_ex = sorted(set(etf_by_ex) | set(twt_by_ex) | set(fm_by_ex))
    actions: list[dict] = []
    exact_matches = 0
    for ex_d in all_ex:
        e_rec = etf_by_ex.get(ex_d)
        t_rec = twt_by_ex.get(ex_d)
        f_rec = fm_by_ex.get(ex_d)

        official_amt = (
            Decimal(e_rec["cash_per_share"])
            if e_rec
            else (Decimal(t_rec["cash_per_share"]) if t_rec else None)
        )
        pay_d = (
            (e_rec or {}).get("payment_date") or (f_rec or {}).get("payment_date") or ""
        )
        if not pay_d:
            raise ValueError(f"Missing verified payment_date for dividend on {ex_d}")

        fm_amt = Decimal(f_rec["cash_per_share"]) if f_rec else None
        if official_amt is None and fm_amt is None:
            continue
        if official_amt is not None and fm_amt is not None and official_amt != fm_amt:
            raise ValueError(
                f"Dividend cash mismatch on {ex_d}: official={official_amt} vs finmind={fm_amt}"
            )
        amt = official_amt if official_amt is not None else fm_amt
        matched = bool(
            official_amt is not None and fm_amt is not None and official_amt == fm_amt
        )
        if matched:
            exact_matches += 1
        actions.append(
            {
                "action_id": f"0050-dividend-{ex_d}",
                "type": "dividend",
                "effective_ex_date": ex_d,
                "payment_date": pay_d,
                "cash_per_share": str(amt),
                "official_cash": str(official_amt) if official_amt is not None else "",
                "finmind_cash": str(fm_amt) if fm_amt is not None else "",
                "reconciled": "EXACT_MATCH"
                if matched
                else ("OFFICIAL_ONLY" if official_amt is not None else "FINMIND_ONLY"),
            }
        )

    if not any(a["effective_ex_date"].startswith("2026-") for a in actions):
        raise ValueError("Expected at least one verified 2026 cash dividend for 0050")

    return actions, {
        "total_dividends": len(actions),
        "exact_cross_source_matches": exact_matches,
        "twse_etfdiv_rows": len(etf_by_ex),
        "twse_twt49u_rows": len(twt_by_ex),
        "finmind_div_rows": len(fm_by_ex),
    }


def fetch_and_seal(archive_dir: Path, *, force: bool = False) -> dict:
    archive_dir.mkdir(parents=True, exist_ok=True)
    print(f"[R08-OOS Stage 1] Target archive: {archive_dir}", flush=True)

    print("[1/4] Fetching TWSE official 0050 STOCK_DAY (202501–202612)...", flush=True)
    stock_entries, bars = _fetch_twse_stock_day(archive_dir, force=force)
    if not bars or not any(b["date"].startswith("2026-") for b in bars):
        last_d = bars[-1]["date"] if bars else "NONE"
        raise RuntimeError(
            f"No 2026 TWSE STOCK_DAY bars returned yet (latest date: {last_d})."
        )
    print(
        f"      Done: {len(bars)} bars ({bars[0]['date']} .. {bars[-1]['date']})",
        flush=True,
    )

    print(
        "[2/4] Fetching TWSE official FMTQIK market calendar (202501–202612)...",
        flush=True,
    )
    cal_entries, cal_rows = _fetch_twse_fmtqik(archive_dir, force=force)
    print(f"      Done: {len(cal_rows)} open sessions", flush=True)

    print("[3/4] Fetching TWSE official dividends (etfDiv + TWT49U)...", flush=True)
    twse_div_entries, etf_rows, twt_rows = _fetch_twse_dividends(
        archive_dir, force=force
    )
    print(
        f"      Done: etfDiv={len(etf_rows)} TWT49U={len(twt_rows)}",
        flush=True,
    )

    print(
        "[4/4] Fetching FinMind 0050 price + dividend for cross-reconciliation...",
        flush=True,
    )
    fm_entries, fm_prices, fm_divs = _fetch_finmind(archive_dir, force=force)
    print(
        f"      Done: price={len(fm_prices)} div={len(fm_divs)}",
        flush=True,
    )

    max_bar_date = bars[-1]["date"]
    actions, div_summary = _reconcile_dividends(
        etf_rows, twt_rows, fm_divs, max_bar_date
    )
    bar_summary, splits, cal_out = _reconcile_bars_and_split(
        bars, cal_rows, fm_prices, actions
    )

    normalized_specs = (
        ("0050-oos-2025-2026-bars.csv", _write_csv_bytes(bars), len(bars)),
        ("0050-oos-2025-2026-actions.csv", _write_csv_bytes(actions), len(actions)),
        ("0050-oos-2025-2026-splits.csv", _write_csv_bytes(splits), len(splits)),
        ("0050-oos-2025-2026-calendar.csv", _write_csv_bytes(cal_out), len(cal_out)),
    )
    norm_entries = []
    for rel, content_bytes, n_rows in normalized_specs:
        _atomic_write_bytes(archive_dir / rel, content_bytes)
        norm_entries.append(
            {
                "rel_path": rel,
                "source": "NORMALIZED_OFFICIAL_PRIMARY",
                "bytes": len(content_bytes),
                "sha256": _sha256_bytes(content_bytes),
                "rows": n_rows,
            }
        )

    all_raw = stock_entries + cal_entries + twse_div_entries + fm_entries
    all_entries = all_raw + norm_entries
    manifest = {
        "archive_id": "r08-oos-2025-2026",
        "adr_reference": "decisions/ADR-044.md",
        "accessed_at_taipei": datetime.now(TW_TZ).isoformat(timespec="seconds"),
        "usage_scope": (
            "Private offline non-commercial research only; zero redistribution; "
            "raw archive stored outside git."
        ),
        "terms_notes": {
            "TWSE": (
                "TWSE public web / Open Government Data (STOCK_DAY, FMTQIK, etfDiv, TWT49U) "
                "for non-commercial research with attribution; no commercial redistribution."
            ),
            "FinMind": (
                "FinMind non-commercial research tier (Apache-2.0 client); "
                "secondary cross-reconciliation only; no redistribution."
            ),
        },
        "reconciliation": {
            "bars_and_split": bar_summary,
            "dividends": div_summary,
            "splits": splits,
            "actions": actions,
        },
        "file_count": len(all_entries),
        "total_bytes": sum(e["bytes"] for e in all_entries),
        "files": sorted(all_entries, key=lambda x: x["rel_path"]),
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(
        "utf-8"
    )
    _atomic_write_bytes(archive_dir / "fetch-manifest.json", manifest_bytes)

    sha_rows = [
        (_sha256_bytes(manifest_bytes), "fetch-manifest.json"),
        *((e["sha256"], e["rel_path"]) for e in manifest["files"]),
    ]
    sha_rows.sort(key=lambda item: item[1])
    sha_text = "".join(f"{digest}  {rel}\n" for digest, rel in sha_rows)
    _atomic_write_bytes(archive_dir / "SHA256SUMS", sha_text.encode("utf-8"))

    print(
        f"[SEALED] {len(sha_rows)} entries in SHA256SUMS | "
        f"bars={bar_summary['first_bar_date']}..{bar_summary['last_bar_date']} "
        f"({bar_summary['twse_bars_count']} sessions) | "
        f"divs={div_summary['total_dividends']} ({div_summary['exact_cross_source_matches']} exact) | "
        f"split={splits[0]['effective_split_date']} (x{splits[0]['split_ratio']})",
        flush=True,
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="R08-OOS Stage 1 polite archive fetcher (2025-2026 0050)."
    )
    parser.add_argument(
        "archive_dir",
        nargs="?",
        default=str(DEFAULT_ARCHIVE_DIR),
        help="Destination outside git (default: ../owner/research-archives/r08-oos-2025-2026).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download existing files instead of resuming from cache.",
    )
    args = parser.parse_args(argv)
    fetch_and_seal(Path(args.archive_dir), force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
