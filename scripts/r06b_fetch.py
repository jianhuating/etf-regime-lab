"""R06-B Stage 1 (ADR-041): Polite network acquisition and SHA-256 archive sealing.

Strictly separated from Stage 2 (`scripts/r06b_external.py`), which has zero network
imports and runs 100% offline against the sealed archive.

Private non-commercial research use only; zero redistribution; raw archive lives
outside git under `../owner/research-archives/r06b-v1.0/`.
"""

import argparse
import calendar
import hashlib
import io
import json
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path.cwd().parent
DEFAULT_ARCHIVE_DIR = ROOT / "owner/research-archives/r06b-v1.0"

UA = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}
YEARS = tuple(range(2015, 2025))
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
TWSE_BFI82U_URL = "https://www.twse.com.tw/rwd/zh/fund/BFI82U"
TAIFEX_FUT_DOWN_URL = "https://www.taifex.com.tw/cht/3/futDataDown"
TAIFEX_OPT_DOWN_URL = "https://www.taifex.com.tw/cht/3/optDataDown"
TAIFEX_PCRATIO_DOWN_URL = "https://www.taifex.com.tw/cht/3/pcRatioDown"
TW_TZ = timezone(timedelta(hours=8))


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def _http_fetch(
    url: str,
    *,
    form_data: dict[str, str] | None = None,
    timeout: int = 90,
    retries: int = 3,
    retry_sleep: float = 5.0,
) -> tuple[int, str, bytes]:
    ctx = ssl.create_default_context()
    encoded = (
        urllib.parse.urlencode(form_data).encode("utf-8")
        if form_data is not None
        else None
    )
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, data=encoded, headers=UA)
            with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
                raw = resp.read()
                return resp.status, resp.geturl(), raw
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries:
                time.sleep(retry_sleep * attempt)
    raise RuntimeError(
        f"HTTP fetch failed after {retries} retries for {url}: {last_err}"
    )


def _fetch_finmind_bfi82u(
    archive_dir: Path, *, force: bool, sleep_sec: float = 1.2
) -> list[dict]:
    out_dir = archive_dir / "raw/finmind"
    token = os.environ.get("FINMIND_API_TOKEN", "").strip()
    entries = []
    for yr in YEARS:
        rel = f"raw/finmind/bfi82u-{yr}.json"
        dest = out_dir / f"bfi82u-{yr}.json"
        start_d = "2015-05-01" if yr == 2015 else f"{yr}-01-01"
        end_d = f"{yr}-12-31"
        params = {
            "dataset": "TaiwanStockTotalInstitutionalInvestors",
            "start_date": start_d,
            "end_date": end_d,
        }
        req_params = dict(params)
        if token:
            req_params["token"] = token
        query_url = f"{FINMIND_URL}?{urllib.parse.urlencode(req_params)}"
        public_url = f"{FINMIND_URL}?{urllib.parse.urlencode(params)}"
        if force or not dest.exists():
            status, _, raw = _http_fetch(query_url, timeout=60)
            obj = json.loads(raw.decode("utf-8"))
            if status != 200 or obj.get("msg") != "success" or not obj.get("data"):
                raise RuntimeError(
                    f"FinMind BFI82U validation failed for {yr}: "
                    f"status={status}, msg={obj.get('msg')}, rows={len(obj.get('data', []))}"
                )
            _atomic_write_bytes(dest, raw)
            time.sleep(sleep_sec)
        else:
            raw = dest.read_bytes()
            obj = json.loads(raw.decode("utf-8"))
            if obj.get("msg") != "success" or not obj.get("data"):
                raise RuntimeError(f"Cached FinMind BFI82U invalid: {dest}")
        entries.append(
            {
                "rel_path": rel,
                "source": "FinMind/TaiwanStockTotalInstitutionalInvestors",
                "url": public_url,
                "bytes": len(raw),
                "rows": len(obj["data"]),
                "sha256": _sha256_bytes(raw),
            }
        )
    return entries


def _select_twse_audit_dates(archive_dir: Path) -> tuple[list[str], list[str]]:
    """Deterministically select >=24 TWSE audit dates including >=6 non-zero Foreign_Dealer_Self."""
    all_dates: set[str] = set()
    nonzero_fds_by_year: dict[int, list[str]] = {}
    for yr in YEARS:
        path = archive_dir / f"raw/finmind/bfi82u-{yr}.json"
        obj = json.loads(path.read_bytes().decode("utf-8"))
        for row in obj["data"]:
            d = row["date"]
            all_dates.add(d)
            if (
                yr >= 2018
                and row["name"] == "Foreign_Dealer_Self"
                and (int(row["buy"]) + int(row["sell"])) > 0
            ):
                nonzero_fds_by_year.setdefault(yr, []).append(d)

    sorted_dates = sorted(all_dates)
    selected: set[str] = set()
    # 2 stratified dates per year (early + late half)
    for yr in YEARS:
        yr_dates = [d for d in sorted_dates if d.startswith(f"{yr}-")]
        if len(yr_dates) < 2:
            raise RuntimeError(f"Insufficient BFI82U dates for {yr}: {len(yr_dates)}")
        selected.add(yr_dates[len(yr_dates) // 5])
        selected.add(yr_dates[(4 * len(yr_dates)) // 5])

    # Explicit 2017-12-18 schema boundary dates
    for boundary in ("2017-12-15", "2017-12-18", "2017-12-19"):
        if boundary in all_dates:
            selected.add(boundary)

    # At least 6 distinct post-2018 dates where Foreign_Dealer_Self (buy + sell) > 0
    fds_picked: list[str] = []
    for yr in sorted(nonzero_fds_by_year):
        cands = sorted(set(nonzero_fds_by_year[yr]))
        # Pick 1–2 deterministically per year
        mid = cands[len(cands) // 2]
        fds_picked.append(mid)
        if len(cands) >= 3 and len(fds_picked) < 8:
            fds_picked.append(cands[(3 * len(cands)) // 4])
    fds_unique = sorted(set(fds_picked))
    if len(fds_unique) < 6:
        # Top up across all available post-2018 non-zero dates
        pool = sorted(
            {d for cands in nonzero_fds_by_year.values() for d in cands}
            - set(fds_unique)
        )
        step = max(1, len(pool) // max(1, 6 - len(fds_unique)))
        for idx in range(0, len(pool), step):
            fds_unique.append(pool[idx])
            if len(fds_unique) >= 6:
                break
        fds_unique = sorted(set(fds_unique))
    if len(fds_unique) < 6:
        raise RuntimeError(
            f"Expected >= 6 post-2018 non-zero Foreign_Dealer_Self dates, found {len(fds_unique)}"
        )

    selected.update(fds_unique)
    return sorted(selected), fds_unique


def _fetch_twse_audit_samples(
    archive_dir: Path, audit_dates: list[str], *, force: bool, sleep_sec: float = 2.6
) -> list[dict]:
    out_dir = archive_dir / "raw/twse-audit"
    entries = []
    for d_iso in audit_dates:
        ymd = d_iso.replace("-", "")
        rel = f"raw/twse-audit/bfi82u-{ymd}.json"
        dest = out_dir / f"bfi82u-{ymd}.json"
        url = f"{TWSE_BFI82U_URL}?type=day&dayDate={ymd}&response=json"
        if force or not dest.exists():
            status, _, raw = _http_fetch(url, timeout=40)
            obj = json.loads(raw.decode("utf-8"))
            if status != 200 or obj.get("stat") != "OK" or len(obj.get("data", [])) < 5:
                raise RuntimeError(
                    f"TWSE BFI82U audit fetch failed for {d_iso}: "
                    f"status={status}, stat={obj.get('stat')}"
                )
            _atomic_write_bytes(dest, raw)
            time.sleep(sleep_sec)
        else:
            raw = dest.read_bytes()
            obj = json.loads(raw.decode("utf-8"))
            if obj.get("stat") != "OK" or len(obj.get("data", [])) < 5:
                raise RuntimeError(f"Cached TWSE BFI82U invalid: {dest}")
        entries.append(
            {
                "rel_path": rel,
                "source": "TWSE/BFI82U",
                "url": url,
                "date": d_iso,
                "bytes": len(raw),
                "rows": len(obj["data"]),
                "sha256": _sha256_bytes(raw),
            }
        )
    return entries


def _validate_taifex_zip(raw: bytes, *, expected_symbol: str, label: str) -> list[str]:
    if not raw.startswith(b"PK\x03\x04"):
        raise RuntimeError(
            f"TAIFEX {label} response is not a ZIP file (magic={raw[:8]!r})"
        )
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"TAIFEX {label} corrupt zip member: {bad}")
        csv_names = sorted(n for n in zf.namelist() if n.lower().endswith(".csv"))
        if not csv_names:
            raise RuntimeError(f"TAIFEX {label} zip has no CSV members")
        sample_text = zf.read(csv_names[0]).decode("cp950", errors="strict")
        needle = f",{expected_symbol},"
        if needle not in sample_text and f",{expected_symbol} " not in sample_text:
            raise RuntimeError(
                f"TAIFEX {label} first CSV {csv_names[0]} missing expected symbol {expected_symbol}"
            )
    return csv_names


def _fetch_taifex_annual_zips(
    archive_dir: Path,
    *,
    kind: str,
    post_url: str,
    expected_symbol: str,
    force: bool,
    sleep_sec: float = 3.2,
) -> list[dict]:
    sub = f"raw/taifex-{kind}"
    out_dir = archive_dir / sub
    entries = []
    for yr in YEARS:
        rel = f"{sub}/{yr}_{kind}.zip"
        dest = out_dir / f"{yr}_{kind}.zip"
        label = f"{kind.upper()}_{yr}"
        if force or not dest.exists():
            status, final_url, raw = _http_fetch(
                post_url,
                form_data={"down_type": "2", "his_year": str(yr)},
                timeout=120,
            )
            if status != 200 or "404.htm" in final_url:
                raise RuntimeError(
                    f"TAIFEX {label} download failed (fail-closed, NO FinMind fallback): "
                    f"status={status}, final_url={final_url}"
                )
            csv_names = _validate_taifex_zip(
                raw, expected_symbol=expected_symbol, label=label
            )
            _atomic_write_bytes(dest, raw)
            time.sleep(sleep_sec)
        else:
            raw = dest.read_bytes()
            csv_names = _validate_taifex_zip(
                raw, expected_symbol=expected_symbol, label=label
            )
        entries.append(
            {
                "rel_path": rel,
                "source": f"TAIFEX/{kind}_annual_zip",
                "url": post_url,
                "post_params": {"down_type": "2", "his_year": str(yr)},
                "bytes": len(raw),
                "csv_members": csv_names,
                "sha256": _sha256_bytes(raw),
            }
        )
    return entries


def _fetch_taifex_pcratio_2024(
    archive_dir: Path, *, force: bool, sleep_sec: float = 2.6
) -> list[dict]:
    out_dir = archive_dir / "raw/taifex-pcratio"
    entries = []
    for month in range(1, 13):
        last_day = calendar.monthrange(2024, month)[1]
        start_s = f"2024/{month:02d}/01"
        end_s = f"2024/{month:02d}/{last_day:02d}"
        rel = f"raw/taifex-pcratio/pcratio-2024-{month:02d}.csv"
        dest = out_dir / f"pcratio-2024-{month:02d}.csv"
        if force or not dest.exists():
            status, final_url, raw = _http_fetch(
                TAIFEX_PCRATIO_DOWN_URL,
                form_data={"queryStartDate": start_s, "queryEndDate": end_s},
                timeout=40,
            )
            text = raw.decode("cp950", errors="strict")
            lines = [ln for ln in text.splitlines() if ln.strip()]
            if (
                status != 200
                or "404.htm" in final_url
                or "買賣權未平倉量比率%" not in lines[0]
                or len(lines) < 10
            ):
                raise RuntimeError(
                    f"TAIFEX pcRatio 2024-{month:02d} failed: status={status}, lines={len(lines)}"
                )
            _atomic_write_bytes(dest, raw)
            time.sleep(sleep_sec)
        else:
            raw = dest.read_bytes()
            text = raw.decode("cp950", errors="strict")
            lines = [ln for ln in text.splitlines() if ln.strip()]
            if "買賣權未平倉量比率%" not in lines[0] or len(lines) < 10:
                raise RuntimeError(f"Cached TAIFEX pcRatio invalid: {dest}")
        entries.append(
            {
                "rel_path": rel,
                "source": "TAIFEX/pcRatioDown",
                "url": TAIFEX_PCRATIO_DOWN_URL,
                "post_params": {"queryStartDate": start_s, "queryEndDate": end_s},
                "bytes": len(raw),
                "rows": len(lines) - 1,
                "sha256": _sha256_bytes(raw),
            }
        )
    return entries


def fetch_and_seal(archive_dir: Path, *, force: bool = False) -> dict:
    archive_dir.mkdir(parents=True, exist_ok=True)
    print(f"[R06-B Stage 1] Target archive: {archive_dir}", flush=True)

    print(
        "[1/5] Fetching FinMind TaiwanStockTotalInstitutionalInvestors (2015–2024)...",
        flush=True,
    )
    fm_entries = _fetch_finmind_bfi82u(archive_dir, force=force)
    print(f"      Done: {len(fm_entries)} files", flush=True)

    audit_dates, nonzero_fds_dates = _select_twse_audit_dates(archive_dir)
    print(
        f"[2/5] Fetching {len(audit_dates)} direct TWSE BFI82U audit dates "
        f"(incl. {len(nonzero_fds_dates)} non-zero Foreign_Dealer_Self dates)...",
        flush=True,
    )
    twse_entries = _fetch_twse_audit_samples(archive_dir, audit_dates, force=force)
    print(f"      Done: {len(twse_entries)} files", flush=True)

    print("[3/5] Fetching TAIFEX annual futures ZIPs (2015–2024)...", flush=True)
    fut_entries = _fetch_taifex_annual_zips(
        archive_dir,
        kind="fut",
        post_url=TAIFEX_FUT_DOWN_URL,
        expected_symbol="TX",
        force=force,
    )
    print(f"      Done: {len(fut_entries)} files", flush=True)

    print("[4/5] Fetching TAIFEX annual options ZIPs (2015–2024)...", flush=True)
    opt_entries = _fetch_taifex_annual_zips(
        archive_dir,
        kind="opt",
        post_url=TAIFEX_OPT_DOWN_URL,
        expected_symbol="TXO",
        force=force,
    )
    print(f"      Done: {len(opt_entries)} files", flush=True)

    print(
        "[5/5] Fetching 2024 TAIFEX pcRatio monthly reconciliation CSVs (01–12)...",
        flush=True,
    )
    pc_entries = _fetch_taifex_pcratio_2024(archive_dir, force=force)
    print(f"      Done: {len(pc_entries)} files", flush=True)

    all_entries = fm_entries + twse_entries + fut_entries + opt_entries + pc_entries
    manifest = {
        "archive_id": "r06b-v1.0",
        "adr_reference": "decisions/ADR-041.md",
        "accessed_at_taipei": datetime.now(TW_TZ).isoformat(timespec="seconds"),
        "usage_scope": (
            "Private offline non-commercial research only; zero redistribution; "
            "raw archive stored outside git."
        ),
        "terms_notes": {
            "TWSE_BFI82U": (
                "TWSE public web / Open Government Data non-commercial research with "
                "attribution; no commercial redistribution."
            ),
            "FinMind": (
                "FinMind free non-commercial research tier (Apache-2.0 client); "
                "subject to upstream TWSE rules; no redistribution."
            ),
            "TAIFEX": (
                "TAIFEX official public annual downloads (dailyQuoteDownload/optDataDown/"
                "pcRatioDown); website Terms restrict unauthorized reproduction/redistribution "
                "outside data.gov.tw; Owner approved private offline non-commercial research "
                "copy under ADR-041 with zero redistribution and zero git commit."
            ),
        },
        "twse_audit_dates": audit_dates,
        "twse_nonzero_fds_audit_dates": nonzero_fds_dates,
        "file_count": len(all_entries),
        "total_bytes": sum(e["bytes"] for e in all_entries),
        "files": sorted(all_entries, key=lambda x: x["rel_path"]),
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(
        "utf-8"
    )
    manifest_path = archive_dir / "fetch-manifest.json"
    _atomic_write_bytes(manifest_path, manifest_bytes)

    # Seal SHA256SUMS compatible with scripts/r04_cre.py::verify_sha256sums
    sha_rows = [
        (_sha256_bytes(manifest_bytes), "fetch-manifest.json"),
        *((e["sha256"], e["rel_path"]) for e in manifest["files"]),
    ]
    sha_rows.sort(key=lambda item: item[1])
    sha_text = "".join(f"{digest}  {rel}\n" for digest, rel in sha_rows)
    _atomic_write_bytes(archive_dir / "SHA256SUMS", sha_text.encode("utf-8"))

    print(
        f"[SEALED] {len(sha_rows)} entries in {archive_dir / 'SHA256SUMS'} "
        f"({manifest['total_bytes'] / (1024 * 1024):.1f} MiB raw)",
        flush=True,
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="R06-B Stage 1 polite archive fetcher."
    )
    parser.add_argument(
        "archive_dir",
        nargs="?",
        default=str(DEFAULT_ARCHIVE_DIR),
        help="Destination directory outside git (default: ../owner/research-archives/r06b-v1.0).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download existing files instead of resuming.",
    )
    args = parser.parse_args(argv)
    fetch_and_seal(Path(args.archive_dir), force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
