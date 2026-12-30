"""Where the company's own papers and cases lie."""

import os
from pathlib import Path

COMPANY = Path(os.environ.get("COMPANY", Path(__file__).resolve().parents[2] / "company"))
