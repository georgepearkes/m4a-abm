"""Download or update the Federal Reserve's FRB/US files (they are not part of this repository; see docs/FRBUS_SETUP.md).

    python -m m4a.macro.update_frbus --check      # compare installed files with the Fed's; changes nothing
    python -m m4a.macro.update_frbus              # update the data file (first run: also downloads the model package)
    python -m m4a.macro.update_frbus --package    # also replace the model package (code and equations)
    python -m m4a.macro.update_frbus --restore frbus/archive/<file>.TXT    # go back to an archived data file

The Fed serves only the latest data, so the file being replaced is kept in frbus/archive/. Results change slightly with
each data release: rerun `frbus` and `scenarios --frbus` after an update. Folder: M4A_FRBUS_DIR, else frbus/ here.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import shutil
import tempfile
import urllib.request
import zipfile
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

from .frbus_bridge import FRBUS_DIR

BASE = "https://www.federalreserve.gov/econres/files/"
DATA_ZIP, PACKAGE_ZIP = BASE + "data_only_package.zip", BASE + "pyfrbus.zip"
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-data-loader)"}
PUBLISHED_SHA = "e9df6ad21f5313e42dea8e7d9983c3e1a0604594c90b8cb8220592a1b21d95ca"   # data behind the published results


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _get(url: str) -> tuple[bytes, str]:
    """(content, Last-Modified date)"""
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        lm = r.headers.get("Last-Modified")
        return r.read(), parsedate_to_datetime(lm).date().isoformat() if lm else "unknown date"


def _data_from_zip(blob: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        data = z.read(next(n for n in z.namelist() if n.upper().endswith("LONGBASE.TXT")))
    head = data[:20000].split(b"\n", 1)[0].lower().split(b",")
    if len(data) < 1_000_000 or b"xgdp" not in [h.strip().strip(b'"') for h in head]:
        raise ValueError("The downloaded LONGBASE.TXT does not look like FRB/US data; nothing was changed.")
    return data


def _archive(current: Path, root: Path) -> None:
    digest = _sha(current)
    d = root / "archive"
    d.mkdir(exist_ok=True)
    if any(_sha(f) == digest for f in d.glob("LONGBASE_*.TXT")):
        return
    tag = "published_results" if digest == PUBLISHED_SHA else f"replaced_{datetime.now():%Y-%m-%d}"
    keep = d / f"LONGBASE_{tag}_{digest[:8]}.TXT"
    shutil.copy2(current, keep)
    print(f"kept the old data file: {keep}")


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)                       # the old file stays in place until the new one is complete


def _install_package(blob: bytes, root: Path) -> None:
    """Replace code and equations; keep pyfrbus/data and archive the old package."""
    pkg = root / "pyfrbus"
    with tempfile.TemporaryDirectory() as t:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            z.extractall(t)
        new = Path(t) / "pyfrbus"
        if not (new / "models" / "model.xml").exists() or not (new / "setup.py").exists():
            raise ValueError("The Fed's package layout changed; nothing was changed. Install by hand (docs/FRBUS_SETUP.md).")
        if pkg.exists():
            old = root / "archive" / f"pyfrbus_replaced_{datetime.now():%Y-%m-%d_%H%M%S}"
            shutil.copytree(pkg, old, ignore=shutil.ignore_patterns("data", "__pycache__"))
            print(f"kept the old package: {old}")
        shutil.copytree(new, pkg, dirs_exist_ok=True)


def main(argv: list[str] | None = None, root: Path = FRBUS_DIR) -> None:
    ap = argparse.ArgumentParser(description="Download or update the FRB/US files")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="report only; change nothing")
    g.add_argument("--package", action="store_true", help="also replace the model package")
    g.add_argument("--restore", type=Path, metavar="FILE", help="install an archived data file")
    a = ap.parse_args(argv)
    data = root / "pyfrbus" / "data" / "LONGBASE.TXT"
    print(f"FRB/US folder: {root}")
    if a.restore:
        new = a.restore.read_bytes()
        if data.exists():
            _archive(data, root)
        _write(data, new)
        print(f"restored {a.restore}")
        return
    blob, when = _get(DATA_ZIP)
    new = _data_from_zip(blob)
    have = _sha(data) if data.exists() else None
    same = have == hashlib.sha256(new).hexdigest()
    first = not (root / "pyfrbus" / "setup.py").exists()
    state = "not installed" if have is None else "up to date" if same else "a different version is available"
    print(f"data: {state} (the Fed's file is dated {when})")
    if have:
        print("the installed data " + ("is" if have == PUBLISHED_SHA else "is not") + " the version behind the published results")
    if a.check:
        if first:
            print("model package: not installed")
        return
    if first or a.package:
        blob, when = _get(PACKAGE_ZIP)
        root.mkdir(parents=True, exist_ok=True)
        _install_package(blob, root)
        print(f"model package installed (dated {when})")
    if not same:
        if have:
            _archive(data, root)
        _write(data, new)
        print("data updated")
    if first:
        print("Next: create the FRB/US environment (docs/FRBUS_SETUP.md, step 2)")


if __name__ == "__main__":
    main()
