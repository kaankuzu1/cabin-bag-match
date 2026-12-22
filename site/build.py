"""Puts the web demo together from the app's own screen (web/), the parts that replace its server (site/) and the
recorded flights:

    .venv/bin/python site/build.py docs/demo
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
SITE = ROOT / "site"
SCREEN = ["app.css", "crew.js", "logic.js", "main.js", "page.js"]  # exactly as in the app
OWN = ["index.html", "site.css", "setup.js", "server.js", "place.js", "record.js", "flights.js"]
MARK = ".web-demo"  # only a folder this script made is ever emptied


def main(out: Path) -> None:
    if out.exists() and any(out.iterdir()) and not (out / MARK).exists():
        sys.exit(f"{out} holds something else. Choose an empty folder.")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    (out / MARK).touch()
    for name in SCREEN:
        shutil.copy(ROOT / "web" / name, out)
    for name in OWN:
        shutil.copy(SITE / name, out)
    shutil.copytree(ROOT / "web" / "fonts", out / "fonts")
    shutil.copytree(SITE / "flights", out / "flights", ignore=shutil.ignore_patterns(".*"))
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"{out}: {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
