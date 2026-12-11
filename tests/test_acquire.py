import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "fenix_acquire",
    Path(__file__).resolve().parent.parent / "fenix-acquire.py",
)
assert spec is not None and spec.loader is not None
fenix_acquire = importlib.util.module_from_spec(spec)
sys.modules["fenix_acquire"] = fenix_acquire
spec.loader.exec_module(fenix_acquire)

from fenix_acquire import (  # noqa: E402
    acquire_via_adb,
    classify_path,
    main,
    scan,
    summarize,
)


def test_classify_path_by_components():
    assert classify_path(["DCIM", "Camera"]) == "Images"
    assert classify_path(["Pictures"]) == "Images"
    assert classify_path(["Download"]) == "Downloads"
    assert classify_path(["Movies"]) == "Videos"
    assert classify_path(["Music"]) == "Music"
    assert classify_path(["Documents"]) == "Documents"
    assert classify_path(["contacts"]) == "Contacts"
    assert classify_path(["Android", "data", "com.app"]) == "AppData"
    assert classify_path(["Android", "obb", "com.app"]) == "AppData"


def test_classify_path_ignores_substrings():
    # "DCIM" dentro de otro nombre no debe clasificar como Images.
    assert classify_path(["miDCIMviejos"]) is None
    assert classify_path(["foo", "bar"]) is None


def test_scan_groups_directories(tmp_path):
    (tmp_path / "DCIM" / "Camera").mkdir(parents=True)
    (tmp_path / "Download").mkdir()
    (tmp_path / "Music").mkdir()
    (tmp_path / "Android" / "data" / "com.app").mkdir(parents=True)
    (tmp_path / "misc").mkdir()

    result = scan(tmp_path)

    assert result["Images"]
    assert result["Downloads"]
    assert result["Music"]
    assert result["AppData"]
    assert all("misc" not in item["path"] for item in result["Images"])


def test_scan_with_sizes(tmp_path):
    dcim = tmp_path / "DCIM"
    dcim.mkdir()
    (dcim / "foto.jpg").write_bytes(b"x" * 32)

    result = scan(tmp_path, with_sizes=True)

    assert result["Images"][0]["size_bytes"] >= 32
    assert summarize(result)["Images"]["size_bytes"] >= 32


def test_main_exports_json(tmp_path):
    (tmp_path / "Download").mkdir()
    out = tmp_path / "inventario.json"

    code = main(
        ["--root", str(tmp_path), "--json", str(out), "--sizes", "--quiet"]
    )

    assert code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["summary"]["Downloads"]["count"] == 1


def test_main_missing_root(tmp_path):
    code = main(["--root", str(tmp_path / "noexiste"), "--quiet"])
    assert code == 1


def test_adb_requires_dest(tmp_path):
    code = main(["--source", "adb", "--quiet"])
    assert code == 1


def test_adb_missing_binary(monkeypatch, tmp_path):
    monkeypatch.setattr(fenix_acquire.shutil, "which", lambda _name: None)
    code = main(
        ["--source", "adb", "--dest", str(tmp_path / "pull"), "--quiet"]
    )
    assert code == 1


def test_acquire_via_adb_without_adb(monkeypatch, tmp_path):
    monkeypatch.setattr(fenix_acquire.shutil, "which", lambda _name: None)
    try:
        acquire_via_adb("auto", "/storage/emulated/0", tmp_path / "pull")
    except RuntimeError as exc:
        assert "adb no encontrado" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("se esperaba RuntimeError")
