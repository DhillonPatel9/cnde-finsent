"""
Step 1 extraction: build the historical news backfill from FNSPID.

Downloads the FNSPID Nasdaq dataset (~10.6 GB) from Hugging Face, keeps only
the project tickers, drops PII (Author) and full article text, and writes one
small Parquet file. Run it in Google Colab (fast network, free temporary disk);
the large download is discarded when the session ends.

Usage in Colab:
    !pip install -q duckdb huggingface_hub
    # set HF_TOKEN in the Secrets panel, then copy it into os.environ
    !python extract_fnspid.py

Output: fnspid_filtered.parquet (~93K rows). Upload it to the GCS landing zone.
"""

import os

import duckdb
from huggingface_hub import snapshot_download

TICKERS = ["GOOG", "DIS", "NVDA", "INTC", "AMD", "WMT", "XOM", "GS", "BA", "MRK"]
KEEP_COLUMNS = ["Date", "Article_title", "Stock_symbol", "Url", "Publisher", "Lsa_summary"]
OUT = "fnspid_filtered.parquet"


def main():
    snapshot_download(
        repo_id="sabareesh88/FNSPID_nasdaq",
        repo_type="dataset",
        revision="refs/convert/parquet",
        local_dir="fnspid",
        token=os.environ.get("HF_TOKEN"),
    )
    symbols = ", ".join(f"'{t}'" for t in TICKERS)
    duckdb.sql(f"""
        COPY (
            SELECT {", ".join(KEEP_COLUMNS)}
            FROM read_parquet('fnspid/default/train/*.parquet')
            WHERE UPPER(TRIM(Stock_symbol)) IN ({symbols})
        ) TO '{OUT}' (FORMAT parquet)
    """)
    print(duckdb.sql(f"SELECT COUNT(*) AS rows FROM '{OUT}'"))


if __name__ == "__main__":
    main()
