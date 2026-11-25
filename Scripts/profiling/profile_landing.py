"""Step 10: Landing-zone profiling report (Category 2).

Reads the raw landing zone exactly as received and writes:
  Docs/profiling/landing_profile.md      human-readable report
  Docs/profiling/*.csv                   every table in the report
  Docs/profiling/charts/*.png            coverage + volume charts

Usage (from repo root, project .venv active):
  python Scripts/profiling/profile_landing.py                      # read gs://$GCS_BUCKET/landing
  gcloud storage cp -r gs://cnde-finsent-rs/landing ./data/        # optional local mirror (data/ is gitignored)
  python Scripts/profiling/profile_landing.py --local ./data       # read ./data/landing
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make Scripts/ importable
from transform.rules import normalize_headline  # noqa: E402, RUF100

FINNHUB_CAP = 250          # Finnhub free tier returns at most ~250 articles per request
BIG_MOVE = 0.50            # flag |daily adj return| above this
ET = "America/New_York"
PART_RE = re.compile(r"(\w+)=([^/]+)")

FIELD_DESC = {
    "finnhub": {
        "category": "Finnhub news category (e.g. 'company')",
        "datetime": "Publish time, Unix seconds, UTC",
        "headline": "Article headline (text scored by FinBERT)",
        "id": "Finnhub article id (natural key)",
        "image": "Thumbnail URL (often blank)",
        "related": "Ticker the article was requested for",
        "source": "Publisher name",
        "summary": "Short article summary from Finnhub",
        "url": "Article URL",
    },
    "fnspid": {
        "Date": "Publish timestamp as string (UTC)",
        "Article_title": "Article headline",
        "Stock_symbol": "Ticker the article is tagged with",
        "Url": "Article URL (natural key; hashed for article_id)",
        "Publisher": "Publisher name",
        "Lsa_summary": "Extractive (LSA) summary from the FNSPID authors",
    },
    "tiingo_prices": {
        "date": "Trading date (ISO timestamp at 00:00 UTC)",
        "open": "Raw open", "high": "Raw high", "low": "Raw low", "close": "Raw close",
        "volume": "Raw share volume",
        "adjOpen": "Split/dividend-adjusted open", "adjHigh": "Adjusted high",
        "adjLow": "Adjusted low", "adjClose": "Adjusted close (use for returns)",
        "adjVolume": "Split-adjusted volume",
        "divCash": "Cash dividend paid on this date",
        "splitFactor": "Split factor on this date (1.0 = none)",
    },
}


# --------------------------------------------------------------------------- storage
class Landing:
    """Lists and reads files under <root>/landing from GCS or a local mirror."""

    def __init__(self, bucket: str | None, local: str | None, prefix: str = "landing"):
        self.prefix, self.local = prefix, Path(local) if local else None
        if self.local is None:
            from google.cloud import storage
            self.bucket = storage.Client().bucket(bucket)
            self.label = f"gs://{bucket}/{prefix}"
        else:
            self.label = str(self.local / prefix)

    def list(self, sub: str) -> list[str]:
        if self.local:
            base = self.local / self.prefix / sub
            return sorted(p.relative_to(self.local).as_posix() for p in base.rglob("*") if p.is_file())
        return sorted(b.name for b in self.bucket.client.list_blobs(self.bucket, prefix=f"{self.prefix}/{sub}"))

    def read(self, path: str) -> bytes:
        if self.local:
            return (self.local / path).read_bytes()
        return self.bucket.blob(path).download_as_bytes()


def load_json_dir(land: Landing, sub: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Explode every JSON array under `sub` into rows, adding lineage from the path."""
    paths = [p for p in land.list(sub) if p.endswith(".json")]

    def one(p: str):
        data = json.loads(land.read(p))
        return p, PART_RE.findall(p), data if isinstance(data, list) else [data]

    with ThreadPoolExecutor(max_workers=16) as ex:
        results = list(ex.map(one, paths))
    rows, files = [], []
    for p, parts, data in results:
        parts = dict(parts)
        lineage = {"_source_file": p, "_ticker": parts.get("ticker"), "_extract_date": parts.get("extract_date")}
        files.append({**lineage, "name": p.rsplit("/", 1)[-1], "records": len(data)})
        rows.extend({**r, **lineage} for r in data)
    return pd.DataFrame(rows), pd.DataFrame(files)


def load_fnspid(land: Landing) -> pd.DataFrame:
    paths = [p for p in land.list("source=fnspid/") if p.endswith(".parquet")]
    frames = [pd.read_parquet(BytesIO(land.read(p))).assign(_source_file=p) for p in paths]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def parse_fnspid_dates(s: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(s):
        return s.dt.tz_localize("UTC") if s.dt.tz is None else s.dt.tz_convert("UTC")
    cleaned = s.astype("string").str.strip().str.replace(r"\s*UTC$", "", regex=True)
    return pd.to_datetime(cleaned, utc=True, errors="coerce", format="mixed")


# --------------------------------------------------------------------------- profiling helpers
def null_profile(df: pd.DataFrame, source: str, cols: list[str]) -> list[dict]:
    out, n = [], len(df)
    for c in cols:
        if c not in df:
            out.append({"source": source, "field": c, "rows": n, "null": n, "null_pct": 100.0,
                        "blank": 0, "blank_pct": 0.0, "note": "field missing"})
            continue
        s = df[c]
        nulls = int(s.isna().sum())
        is_text = pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)
        blank = int((s.astype("string").str.strip() == "").fillna(False).sum()) if is_text else 0
        out.append({"source": source, "field": c, "rows": n, "null": nulls,
                    "null_pct": round(100 * nulls / n, 3) if n else 0.0,
                    "blank": blank, "blank_pct": round(100 * blank / n, 3) if n else 0.0, "note": ""})
    return out


def dup_row(source: str, check: str, df: pd.DataFrame, cols: list[str], note: str = "") -> dict:
    n = len(df)
    d = int(df.duplicated(subset=cols).sum()) if n else 0
    return {"source": source, "check": check, "rows": n, "unique": n - d, "duplicates": d,
            "dup_pct": round(100 * d / n, 3) if n else 0.0, "note": note}


def schema_table(df: pd.DataFrame, source: str, desc: dict[str, str]) -> list[dict]:
    out = []
    for c in [c for c in df.columns if not c.startswith("_")]:
        s = df[c].dropna()
        s = s[s.astype(str).str.strip() != ""]
        ex = s.iloc[0] if len(s) else None
        out.append({"source": source, "field": c,
                    "type": type(ex).__name__ if ex is not None else str(df[c].dtype),
                    "example": (str(ex)[:60] + "…") if ex is not None and len(str(ex)) > 60 else ex,
                    "description": desc.get(c, "")})
    return out


def contiguous_ranges(periods: list[pd.Period]) -> list[tuple[pd.Period, pd.Period]]:
    ranges, start, prev = [], None, None
    for p in periods:
        if start is None:
            start = prev = p
        elif p == prev + 1:
            prev = p
        else:
            ranges.append((start, prev))
            start = prev = p
    if start is not None:
        ranges.append((start, prev))
    return ranges


def classify_split(f: float) -> str:
    if f > 1 and abs(f - round(f)) < 1e-6:
        return f"forward split {round(f)}:1"
    if 0 < f < 1 and abs(1 / f - round(1 / f)) < 1e-6:
        return f"reverse split 1:{round(1 / f)}"
    return "non-integer factor: corporate-action adjustment (e.g. spin-off), not a split"


def to_md(df: pd.DataFrame, max_rows: int = 60, index: bool = False) -> str:
    if df is None or df.empty:
        return "_(none)_\n"
    df = df.reset_index() if index else df
    shown = df.head(max_rows)

    def fmt(v, col):
        if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NA or v is pd.NaT:
            return ""
        if isinstance(v, (bool, np.bool_)):
            return str(bool(v))
        if isinstance(v, (int, np.integer)):
            return str(v) if col in {"year", "window_days"} else f"{v:,}"
        if isinstance(v, (float, np.floating)):
            return f"{v:,.3f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.0f}"
        if isinstance(v, pd.Timestamp):
            return v.strftime("%Y-%m-%d")
        return str(v).replace("|", "\\|").replace("\n", " ")

    cols = [str(c) for c in shown.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(fmt(v, c) for v, c in zip(row, cols)) + " |" for row in shown.itertuples(index=False)]
    if len(df) > max_rows:
        lines.append(f"\n_{len(df) - max_rows} more rows in the CSV._")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- main
def main() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bucket", default=os.getenv("GCS_BUCKET", "cnde-finsent-rs"))
    ap.add_argument("--local", help="local directory containing a landing/ mirror")
    ap.add_argument("--out", default="Docs/profiling")
    ap.add_argument("--no-charts", action="store_true")
    args = ap.parse_args()

    out = Path(args.out)
    (out / "charts").mkdir(parents=True, exist_ok=True)
    land = Landing(args.bucket, args.local)
    print(f"Reading {land.label}")

    fh, fh_files = load_json_dir(land, "source=finnhub/dataset=company_news/")
    tg, tg_files = load_json_dir(land, "source=tiingo/dataset=prices/")
    meta, meta_files = load_json_dir(land, "source=tiingo/dataset=meta/")
    fn = load_fnspid(land)
    print(f"Loaded finnhub={len(fh):,} rows/{len(fh_files):,} files, tiingo={len(tg):,} rows/{len(tg_files):,} files, "
          f"meta={len(meta_files)} files, fnspid={len(fn):,} rows")

    # ---- standardize just enough to profile (no cleaning is persisted)
    fh["ticker"] = fh["_ticker"].str.upper().str.strip()
    fh["published_utc"] = pd.to_datetime(pd.to_numeric(fh["datetime"], errors="coerce"), unit="s", utc=True)
    fh["norm_headline"] = fh["headline"].map(normalize_headline)
    fh["pub_date"] = fh["published_utc"].dt.date

    fn["ticker"] = fn["Stock_symbol"].astype("string").str.upper().str.strip()
    fn["published_utc"] = parse_fnspid_dates(fn["Date"])
    fn["norm_headline"] = fn["Article_title"].map(normalize_headline)
    fn["pub_date"] = fn["published_utc"].dt.date

    tg["ticker"] = tg["_ticker"].str.upper().str.strip()
    tg["trade_date"] = pd.to_datetime(tg["date"], utc=True, errors="coerce").dt.tz_convert(None).dt.normalize()
    tg_d = (tg.sort_values(["_extract_date", "_source_file"])
              .drop_duplicates(["ticker", "trade_date"], keep="last")
              .sort_values(["ticker", "trade_date"]).reset_index(drop=True))

    news = pd.concat([
        pd.DataFrame({"source": "finnhub", "ticker": fh["ticker"], "published_utc": fh["published_utc"],
                      "key": fh["id"].astype(str)}),
        pd.DataFrame({"source": "fnspid", "ticker": fn["ticker"], "published_utc": fn["published_utc"],
                      "key": fn["Url"].astype(str)}),
    ], ignore_index=True)
    news["year"] = news["published_utc"].dt.year.astype("Int64")
    uniq_news = news.drop_duplicates(["source", "ticker", "key"])

    # ---- 1. counts per source x ticker x year
    counts = (news.groupby(["source", "ticker", "year"]).size().rename("raw_rows").to_frame()
              .join(uniq_news.groupby(["source", "ticker", "year"]).size().rename("unique_articles"))
              .reset_index())
    price_counts = (tg_d.assign(year=tg_d["trade_date"].dt.year).groupby(["ticker", "year"]).size()
                    .rename("unique_articles").reset_index().assign(source="tiingo", raw_rows=np.nan))
    counts = pd.concat([counts, price_counts[counts.columns]], ignore_index=True)
    counts.to_csv(out / "counts_by_source_ticker_year.csv", index=False)
    pivots = {s: g.pivot_table(index="ticker", columns="year", values="unique_articles", aggfunc="sum", fill_value=0)
              for s, g in counts.groupby("source")}
    for s, p in pivots.items():
        p["total"] = p.sum(axis=1)
        p.loc["TOTAL"] = p.sum()

    totals = pd.DataFrame([
        {"source": "finnhub", "files": len(fh_files), "raw_rows": len(fh), "unique_rows": int((~fh.duplicated(["id", "ticker"])).sum())},
        {"source": "fnspid", "files": fn["_source_file"].nunique() if len(fn) else 0, "raw_rows": len(fn),
         "unique_rows": int((~fn.duplicated(["Url", "ticker"])).sum())},
        {"source": "tiingo prices", "files": len(tg_files), "raw_rows": len(tg), "unique_rows": len(tg_d)},
        {"source": "tiingo meta", "files": len(meta_files), "raw_rows": len(meta), "unique_rows": meta["_ticker"].nunique() if len(meta) else 0},
    ])
    totals.to_csv(out / "totals.csv", index=False)

    # ---- 2. coverage + gap
    cov = (uniq_news.groupby(["source", "ticker"])
           .agg(articles=("key", "size"), first=("published_utc", "min"), last=("published_utc", "max"))
           .reset_index())
    pcov = (tg_d.groupby("ticker").agg(articles=("trade_date", "size"), first=("trade_date", "min"), last=("trade_date", "max"))
            .reset_index().assign(source="tiingo"))
    cov = pd.concat([cov, pcov[cov.columns]], ignore_index=True)
    cov["first"] = pd.to_datetime(cov["first"], utc=True).dt.date
    cov["last"] = pd.to_datetime(cov["last"], utc=True).dt.date
    span_years = ((pd.to_datetime(cov["last"]) - pd.to_datetime(cov["first"])).dt.days.clip(lower=1)) / 365.25
    cov["per_year"] = (cov["articles"] / span_years).round(0)

    gaps = []
    for t, g in uniq_news.dropna(subset=["published_utc"]).groupby("ticker"):
        d = pd.Series(sorted(g["published_utc"].dt.tz_convert(None).dt.normalize().unique()))
        if len(d) >= 2:
            diffs = d.diff().dt.days
            i = int(diffs.idxmax())
            gaps.append({"ticker": t, "gap_from": d[i - 1].date(), "gap_to": d[i].date(), "gap_days": int(diffs[i])})
    gaps = pd.DataFrame(gaps)
    cov = cov.merge(gaps, on="ticker", how="left")
    cov.loc[cov["source"] == "tiingo", ["gap_from", "gap_to", "gap_days"]] = None
    cov.to_csv(out / "coverage.csv", index=False)

    monthly = (uniq_news.dropna(subset=["published_utc"])
               .assign(month=lambda d: d["published_utc"].dt.tz_convert(None).dt.to_period("M"))
               .groupby(["month", "source"]).size().unstack(fill_value=0))
    zero_ranges: list[tuple] = []
    if len(monthly):
        monthly = monthly.reindex(pd.period_range(monthly.index.min(), monthly.index.max(), freq="M"), fill_value=0)
        zero_ranges = contiguous_ranges([m for m, v in monthly.sum(axis=1).items() if v == 0])
        monthly.rename_axis("month").to_csv(out / "monthly_news.csv")
    price_bdays = pd.bdate_range(tg_d["trade_date"].min(), tg_d["trade_date"].max()) if len(tg_d) else []
    price_missing_bdays = len(set(price_bdays) - set(tg_d["trade_date"]))  # ~holidays only, if no gap

    # timestamp semantics (feeds the step-13 trading-date rule)
    ts_rows = []
    for name, s in [("finnhub", fh["published_utc"]), ("fnspid", fn["published_utc"])]:
        s = s.dropna()
        et = s.dt.tz_convert(ET)
        ts_rows.append({
            "source": name, "rows": len(s),
            "midnight_utc_pct": round(100 * ((s.dt.hour == 0) & (s.dt.minute == 0) & (s.dt.second == 0)).mean(), 2),
            "after_16et_pct": round(100 * (et.dt.hour >= 16).mean(), 2),
            "weekend_et_pct": round(100 * (et.dt.day_of_week >= 5).mean(), 2),
        })
    ts = pd.DataFrame(ts_rows)
    ts.to_csv(out / "timestamp_semantics.csv", index=False)
    fnspid_date_samples = fn["Date"].astype(str).drop_duplicates().head(3).tolist() if len(fn) else []
    fnspid_unparsed = int(fn["published_utc"].isna().sum()) if len(fn) else 0

    # ---- 3. null rates
    nulls = pd.DataFrame(
        null_profile(fh, "finnhub", ["id", "datetime", "headline", "summary", "url", "source", "related", "category", "image"])
        + null_profile(fn, "fnspid", ["Date", "Article_title", "Url", "Publisher", "Lsa_summary", "Stock_symbol"])
        + null_profile(tg, "tiingo_prices", ["date", "open", "high", "low", "close", "volume",
                                             "adjOpen", "adjHigh", "adjLow", "adjClose", "adjVolume", "divCash", "splitFactor"])
    )
    nulls.to_csv(out / "null_rates.csv", index=False)

    # ---- 4. duplicates (two-pass, mirrors step-13 Silver logic)
    fh1 = fh.drop_duplicates(["id", "ticker"])
    fn1 = fn.drop_duplicates(["Url", "ticker"])
    hd = ["ticker", "norm_headline", "pub_date"]
    ids_multi_ticker = int((fh1.groupby("id")["ticker"].nunique() > 1).sum())
    dups = pd.DataFrame([
        dup_row("finnhub", "id (global)", fh, ["id"], f"{ids_multi_ticker:,} ids legitimately tagged to >1 ticker"),
        dup_row("finnhub", "pass 1: id + ticker", fh, ["id", "ticker"], "overlap/boundary duplicates"),
        dup_row("finnhub", "url + ticker", fh, ["url", "ticker"]),
        dup_row("finnhub", "pass 2: norm headline + ticker + date (after pass 1)", fh1[fh1["norm_headline"] != ""], hd,
                "syndicated copies"),
        dup_row("fnspid", "pass 1: url + ticker", fn, ["Url", "ticker"]),
        dup_row("fnspid", "pass 2: norm headline + ticker + date (after pass 1)", fn1[fn1["norm_headline"] != ""], hd,
                "syndicated copies"),
        dup_row("tiingo_prices", "ticker + trade_date", tg, ["ticker", "trade_date"], "expected: 5-day re-fetch overlap"),
    ])
    g = tg.groupby(["ticker", "trade_date"]).agg(n=("close", "size"), close_v=("close", "nunique"),
                                                 adj_v=("adjClose", "nunique"), vol_v=("volume", "nunique"))
    overlap = g[g["n"] > 1]
    conflicts = overlap[(overlap[["close_v", "adj_v", "vol_v"]] > 1).any(axis=1)].reset_index()
    conflicts.to_csv(out / "tiingo_overlap_conflicts.csv", index=False)
    related_mismatch = int((fh["related"].astype(str).str.upper().str.strip() != fh["ticker"]).sum()) if "related" in fh else 0
    dups.to_csv(out / "duplicates.csv", index=False)

    # ---- 5. schema
    schema = pd.DataFrame(schema_table(fh.drop(columns=["ticker", "published_utc", "norm_headline", "pub_date"]), "finnhub", FIELD_DESC["finnhub"])
                          + schema_table(fn.drop(columns=["ticker", "published_utc", "norm_headline", "pub_date"]), "fnspid", FIELD_DESC["fnspid"])
                          + schema_table(tg.drop(columns=["ticker", "trade_date"]), "tiingo_prices", FIELD_DESC["tiingo_prices"])
                          + schema_table(meta, "tiingo_meta", {}))
    schema.to_csv(out / "schema.csv", index=False)

    # ---- 6. Finnhub capped requests
    w = fh_files["name"].str.extract(r"^(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_")
    fh_files["from"], fh_files["to"] = pd.to_datetime(w[0]), pd.to_datetime(w[1])
    fh_files["window_days"] = (fh_files["to"] - fh_files["from"]).dt.days + 1
    fh_files["at_cap"] = fh_files["records"] >= FINNHUB_CAP
    fh_files["ticker"] = fh_files["_ticker"].str.upper()
    capped_files = fh_files[fh_files["at_cap"]].sort_values(["ticker", "from"])
    capped_files[["ticker", "_extract_date", "from", "to", "window_days", "records", "_source_file"]].to_csv(
        out / "finnhub_capped_files.csv", index=False)
    daily_fh = fh1.groupby(["ticker", "pub_date"]).size()
    capped = (fh_files.groupby("ticker").agg(
        files=("name", "size"),
        capped_single_day=("at_cap", lambda s: int((s & (fh_files.loc[s.index, "window_days"] == 1)).sum())),
        capped_multi_day=("at_cap", lambda s: int((s & (fh_files.loc[s.index, "window_days"] > 1)).sum())))
        .join(daily_fh.groupby("ticker").agg(median_per_day="median", p95_per_day=lambda s: s.quantile(.95), max_per_day="max"))
        .join((daily_fh >= FINNHUB_CAP).groupby("ticker").sum().rename("days_ge_cap"))
        .reset_index())
    capped.to_csv(out / "finnhub_capped_summary.csv", index=False)

    # ---- 7. splits, dividends, price sanity
    sf = pd.to_numeric(tg_d["splitFactor"], errors="coerce")
    splits = tg_d.loc[sf.ne(1) & sf.notna(), ["ticker", "trade_date", "splitFactor"]].copy()
    splits["interpretation"] = splits["splitFactor"].astype(float).map(classify_split)
    splits.to_csv(out / "splits.csv", index=False)
    divs = (tg_d.assign(div=pd.to_numeric(tg_d["divCash"], errors="coerce"))
            .query("div > 0").groupby("ticker").agg(dividend_events=("div", "size"), total_div_cash=("div", "sum"),
                                                    last_dividend=("trade_date", "max")).reset_index())
    divs.to_csv(out / "dividends.csv", index=False)
    tg_d["adj_return"] = tg_d.groupby("ticker")["adjClose"].pct_change()
    sanity = pd.DataFrame([{
        "check": "high < low", "rows": int((tg_d["high"] < tg_d["low"]).sum())}, {
        "check": "close outside [low, high]", "rows": int(((tg_d["close"] > tg_d["high"]) | (tg_d["close"] < tg_d["low"])).sum())}, {
        "check": "non-positive close or adjClose", "rows": int(((tg_d["close"] <= 0) | (tg_d["adjClose"] <= 0)).sum())}, {
        "check": "zero volume", "rows": int((tg_d["volume"] == 0).sum())}, {
        "check": f"|adj daily return| > {BIG_MOVE:.0%}", "rows": int((tg_d["adj_return"].abs() > BIG_MOVE).sum())}, {
        "check": "business days with no price row (≈ market holidays)", "rows": price_missing_bdays},
    ])
    sanity.to_csv(out / "price_sanity.csv", index=False)
    top_moves = (tg_d.dropna(subset=["adj_return"]).assign(abs_ret=lambda d: d["adj_return"].abs())
                 .nlargest(10, "abs_ret")[["ticker", "trade_date", "adjClose", "adj_return"]])
    top_moves.to_csv(out / "price_top_moves.csv", index=False)
    meta_per_ticker = meta_files.groupby("_ticker").size().rename("meta_files").reset_index().rename(columns={"_ticker": "ticker"})

    # ---- 8. volume skew
    skew_lines = []
    for s, g in cov[cov["source"] != "tiingo"].groupby("source"):
        hi, lo = g.loc[g["per_year"].idxmax()], g.loc[g["per_year"].idxmin()]
        skew_lines.append(f"- **{s}**: highest {hi['ticker']} (~{hi['per_year']:,.0f}/yr), lowest {lo['ticker']} "
                          f"(~{lo['per_year']:,.0f}/yr), ratio {hi['per_year'] / max(lo['per_year'], 1):.1f}×.")

    # ---- charts
    charts = []
    if not args.no_charts and len(monthly):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(11, 4))
        for col in monthly.columns:
            ax.plot(monthly.index.to_timestamp(), monthly[col], label=col)
        for a, b in zero_ranges:
            ax.axvspan(a.to_timestamp(), (b + 1).to_timestamp(), color="grey", alpha=.25)
        ax.set(title="Unique news articles per month (grey = no news coverage)", ylabel="articles")
        ax.legend()
        fig.tight_layout()
        fig.savefig(out / "charts/news_monthly.png", dpi=120)
        plt.close(fig)
        pv = cov[cov["source"] != "tiingo"].pivot(index="ticker", columns="source", values="per_year").fillna(0)
        ax = pv.sort_values(pv.columns[0]).plot.barh(figsize=(8, 5), title="Articles per year by ticker (volume skew)")
        ax.set_xlabel("articles / year")
        ax.figure.tight_layout()
        ax.figure.savefig(out / "charts/articles_per_ticker.png", dpi=120)
        plt.close(ax.figure)
        charts = ["news_monthly.png", "articles_per_ticker.png"]

    # ---- report
    gap_txt = ", ".join(f"{a} → {b} ({(b - a).n + 1} months)" for a, b in zero_ranges) or "none"
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    md = [
        "# Landing-Zone Profiling Report", "",
        (f"Generated {now} by `Scripts/profiling/profile_landing.py` from `{land.label}`. "
        "All numbers describe raw data as received; nothing here is cleaned. Re-run the script to refresh."), "",
        "## 1. Inventory", "", to_md(totals), "",
        "## 2. Record counts per source × ticker × year", "",
        ("Unique articles (Finnhub by `id`+ticker, FNSPID by URL+ticker) and unique trading days for Tiingo. "
        "Raw vs unique per cell is in `counts_by_source_ticker_year.csv`."), "",
    ]
    for s, p in pivots.items():
        md += [f"### {s}", "", to_md(p, index=True), ""]
    md += [
        "## 3. Date coverage and the news gap", "", to_md(cov), "",
        (f"**Months with zero news from either source:** {gap_txt}. Prices have no comparable gap: "
        f"{price_missing_bdays} weekdays without a price row across the price history, consistent with market holidays."), "",
    ]
    md += [f"![monthly news](charts/{charts[0]})", ""] if charts else []
    md += [
        "### Timestamp semantics", "", to_md(ts), "",
        (f"FNSPID `Date` samples: {', '.join(f'`{x}`' for x in fnspid_date_samples)}; {fnspid_unparsed:,} values failed to parse. "
        "`midnight_utc_pct` near 100% means the source carries dates only; its `after_16et_pct` is then an artifact "
        "(00:00 UTC = 19:00/20:00 ET the previous day) and the after-16:00 ET rule cannot apply to it. "
        "`after_16et_pct` and `weekend_et_pct` preview how many articles the step-13 trading-date rule will roll forward."), "",
        "## 4. Null and blank rates", "", to_md(nulls.drop(columns=["note"])), "",
        "## 5. Duplicates", "", to_md(dups), "",
        (f"Tiingo overlapping (ticker, date) keys whose values differ between fetches: **{len(conflicts):,}** "
        "(`tiingo_overlap_conflicts.csv`). Adjusted prices are re-based after each dividend, so small `adjClose` differences "
        "between fetches are expected; Silver keeps the latest `extract_date`. "
        f"Finnhub rows where `related` ≠ requested ticker: {related_mismatch:,}."), "",
        "## 6. Schema by source", "", to_md(schema, max_rows=200), "",
        f"## 7. Finnhub capped requests (≥ {FINNHUB_CAP} articles)", "",
        ("A capped single-day file means that day is probably truncated (window can't be split further). "
        "Capped multi-day files from daily runs mean the 2-day re-fetch window may also be truncated. "
        "Per-file list in `finnhub_capped_files.csv`."), "", to_md(capped), "",
        "## 8. Splits, dividends and price sanity", "", "### Split factors ≠ 1", "", to_md(splits), "",
        "### Dividends", "", to_md(divs), "", "### Sanity checks (deduplicated prices)", "", to_md(sanity), "",
        "### Largest adjusted daily moves", "", to_md(top_moves), "",
        "### Tiingo metadata files per ticker", "", to_md(meta_per_ticker),
        "More than one file means a rerun; Bronze keeps both and Silver keeps the latest.", "",
        "## 9. Volume skew", "", *skew_lines, "",
    ]
    md += [f"![articles per ticker](charts/{charts[1]})", ""] if charts else []
    (out / "landing_profile.md").write_text("\n".join(md), encoding="utf-8")
    print(f"Wrote {out / 'landing_profile.md'} and {len(list(out.glob('*.csv')))} CSVs")


if __name__ == "__main__":
    main()
