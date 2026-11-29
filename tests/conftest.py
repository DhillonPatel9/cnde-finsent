import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))
# Make BI/ modules (connection, queries, styles) importable for the dashboard tests
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "BI"))
