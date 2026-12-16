"""Export the API's answers as static JSON files for the web page.

The page in site/ reads site/data/*.json, so it works both behind the FastAPI
service and on a plain static host such as GitHub Pages.

Usage:
    python -m portwatch.export
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from portwatch import api, db
from portwatch.fetch import ROOT

SITE_DATA = ROOT / "site" / "data"


def write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))


def main() -> int:
    db.build()
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    overview = api.list_ports()
    overview["health"] = api.health()
    write(SITE_DATA / "ports.json", overview)
    for port in overview["ports"]:
        pid = port["portid"]
        write(SITE_DATA / f"{pid}.json", {
            "portid": pid,
            "name": port["name"],
            "weeks": api.get_weekly(pid, since=None)["weeks"],
            "closure_days": api.get_closures(pid)["closure_days"],
        })
    print(f"Wrote {len(overview['ports']) + 1} files to {SITE_DATA.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
