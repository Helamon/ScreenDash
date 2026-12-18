"""Offline tests using synthetic NuGet archives; no drivers, CLR or real DLLs."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import restore_sensors as sensors


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        pytest.fail("Unexpected network access")

    monkeypatch.setattr(sensors, "urlopen", no_network)
    monkeypatch.setattr(sensors, "BIN", tmp_path / "vendor" / "bin")


def make_package(folder: Path, name: str) -> sensors.Package:
    member = f"lib/net472/{name}.dll"
    payload = name.encode("ascii")
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        archive.writestr(member, payload)
        archive.writestr(f"lib/netstandard2.0/{name}.dll", b"wrong framework")
        archive.writestr("../surprise.dll", b"never extract")
    data = buf.getvalue()
    package = sensors.Package(name, "1.2.3", sha256(data).hexdigest(), member, sha256(payload).hexdigest())
    (folder / package.filename).write_bytes(data)
    return package


def test_lock_and_urls_are_read_only(capsys):
    packages = sensors.read_lock(sensors.LOCK)
    assert len(packages) == 21
    lhm = next(p for p in packages if p.id == "LibreHardwareMonitorLib")
    assert lhm.version == "0.9.6"
    assert lhm.member == "runtimes/win-x64/lib/net472/LibreHardwareMonitorLib.dll"
    assert lhm.dll_sha256 == "6ebc194316536ba61af5be24508ad9fcbb2ecc685e716c12e787c79530f66bf0"
    assert sensors.main(["--urls"]) == 0
    urls = capsys.readouterr().out.splitlines()
    assert len(set(urls)) == 21
    assert all(url.startswith("https://api.nuget.org/v3-flatcontainer/") for url in urls)
    assert sensors.main(["--check"]) == 1
    assert not sensors.BIN.parent.exists()
    with pytest.raises(SystemExit):
        sensors.main([])


@pytest.mark.parametrize("change", [
    {"id": "../Escape"}, {"version": "1/2/3"}, {"dll_sha256": ""}, {"member": "../DiskInfoToolkit.dll"},
])
def test_invalid_lock(tmp_path, change):
    rows = json.loads(sensors.LOCK.read_text(encoding="utf-8"))
    rows[0].update(change)
    lock = tmp_path / "bad.json"
    lock.write_text(json.dumps(rows), encoding="utf-8")
    with pytest.raises(ValueError):
        sensors.read_lock(lock)


def test_offline_restore_and_idempotence(tmp_path, monkeypatch):
    packages = [make_package(tmp_path, name) for name in ("Alpha", "Beta")]
    monkeypatch.setattr(sensors, "read_lock", lambda _: packages)
    sensors.BIN.mkdir(parents=True)
    assert sensors.main(["--accept-licenses", "--packages", str(tmp_path)]) == 0
    assert {p.name: p.read_bytes() for p in sensors.BIN.iterdir()} == {
        "Alpha.dll": b"Alpha", "Beta.dll": b"Beta"
    }
    assert list(sensors.BIN.parent.iterdir()) == [sensors.BIN]
    assert sensors.main(["--check"]) == 0
    assert sensors.main(["--accept-licenses"]) == 0  # no fetch for a valid installation
    existing = sensors.BIN / "Alpha.dll"
    existing.write_bytes(b"user data")
    assert sensors.main(["--check"]) == 1
    assert sensors.main(["--accept-licenses", "--packages", str(tmp_path)]) == 1
    assert existing.read_bytes() == b"user data"


@pytest.mark.parametrize("field", ["package_sha256", "dll_sha256", "member"])
def test_late_error_never_publishes_partial_files(tmp_path, field):
    first = make_package(tmp_path, "Alpha")
    bad = replace(make_package(tmp_path, "Beta"), **{field: "0" * 64})
    with pytest.raises(ValueError, match="mismatch|Missing"):
        sensors.restore(sensors.BIN, [first, bad], tmp_path, check=False)
    assert not list(sensors.BIN.parent.iterdir())


def test_offline_missing_package_never_falls_back_to_network(tmp_path):
    assert sensors.main(["--accept-licenses", "--packages", str(tmp_path)]) == 1
    assert not sensors.BIN.exists()


def test_online_restore_uses_pinned_url(tmp_path, monkeypatch):
    package = make_package(tmp_path, "Vendor.Demo")

    def open_package(url, *, timeout):
        assert url == "https://api.nuget.org/v3-flatcontainer/vendor.demo/1.2.3/vendor.demo.1.2.3.nupkg"
        assert 0 < timeout <= 120
        return (tmp_path / package.filename).open("rb")

    monkeypatch.setattr(sensors, "urlopen", open_package)
    sensors.restore(sensors.BIN, [package], None, check=False)
    assert (sensors.BIN / package.dll).read_bytes() == b"Vendor.Demo"


def test_unexpected_files_are_not_merged_or_removed(tmp_path):
    sensors.BIN.mkdir(parents=True)
    existing = sensors.BIN / "unrelated.dll"
    existing.write_bytes(b"keep")
    with pytest.raises(ValueError, match="Unexpected files"):
        sensors.restore(sensors.BIN, [make_package(tmp_path, "Alpha")], tmp_path, check=False)
    assert existing.read_bytes() == b"keep"
