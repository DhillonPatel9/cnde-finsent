"""Shared project configuration."""

# Final ticker list, chosen in step 1 from FNSPID coverage (2019-2023, >=300 articles every year).
TICKERS = ["GOOG", "DIS", "NVDA", "INTC", "AMD", "WMT", "XOM", "GS", "BA", "MRK"]

SECTORS = {
    "GOOG": "Communication Services",
    "DIS": "Communication Services",
    "NVDA": "Information Technology",
    "INTC": "Information Technology",
    "AMD": "Information Technology",
    "WMT": "Consumer Staples",
    "XOM": "Energy",
    "GS": "Financials",
    "BA": "Industrials",
    "MRK": "Health Care",
}
