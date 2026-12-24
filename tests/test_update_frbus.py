"""FRB/US updater: never loses the old data file, never installs a bad download (no network)."""
import io
import zipfile

import pytest

from m4a.macro import update_frbus as u

GOOD = b"obs,xgdp,lur\n" + b"2026Q1,1.0,4.0\n" * 80000
OLD = GOOD.replace(b"4.0", b"5.0")


def zipped(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


def fake(monkeypatch, data=GOOD):
    pkg = zipped({"pyfrbus/setup.py": "x", "pyfrbus/models/model.xml": "<m/>"})
    monkeypatch.setattr(u, "_get", lambda url: ((zipped({"d/LONGBASE.TXT": data}) if url == u.DATA_ZIP else pkg), "2026-01-01"))


def test_install_update_archive_restore(tmp_path, monkeypatch):
    fake(monkeypatch)
    f = tmp_path / "pyfrbus" / "data" / "LONGBASE.TXT"
    u.main(["--check"], tmp_path)
    assert not f.exists()
    u.main([], tmp_path)
    assert f.read_bytes() == GOOD and (tmp_path / "pyfrbus" / "setup.py").exists()
    f.write_bytes(OLD)
    u.main(["--check"], tmp_path)
    assert f.read_bytes() == OLD
    u.main(["--package"], tmp_path)
    kept = list((tmp_path / "archive").glob("LONGBASE_*.TXT"))
    assert f.read_bytes() == GOOD and [k.read_bytes() for k in kept] == [OLD]
    u.main(["--restore", str(kept[0])], tmp_path)
    assert f.read_bytes() == OLD and len(list((tmp_path / "archive").glob("LONGBASE_*.TXT"))) == 2


def test_bad_download_changes_nothing(tmp_path, monkeypatch):
    fake(monkeypatch, b"<html>error</html>")
    f = tmp_path / "pyfrbus" / "data" / "LONGBASE.TXT"
    f.parent.mkdir(parents=True)
    f.write_bytes(OLD)
    with pytest.raises(ValueError):
        u.main([], tmp_path)
    assert f.read_bytes() == OLD
