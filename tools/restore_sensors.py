"""Restore ScreenDash's optional Windows x64 sensor assemblies. See docs/SENSORS.md."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import file_digest, sha256
from http.client import HTTPException
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

TOOLS = Path(__file__).resolve().parent
LOCK = TOOLS / "sensors.lock.json"
BIN = TOOLS.parent / "vendor" / "bin"
MAX_PACKAGE = 32 * 1024 * 1024
FRAMEWORKS = ("lib/net46", "lib/net462", "lib/net472", "lib/netstandard2.0", "runtimes/win-x64/lib/net472")


@dataclass(frozen=True)
class Package:
    id: str
    version: str
    package_sha256: str
    member: str
    dll_sha256: str

    @property
    def dll(self) -> str:
        return self.id + ".dll"

    @property
    def filename(self) -> str:
        return f"{self.id.lower()}.{self.version}.nupkg"

    @property
    def url(self) -> str:
        return f"https://api.nuget.org/v3-flatcontainer/{self.id.lower()}/{self.version}/{self.filename}"


def read_lock(path: Path) -> list[Package]:
    packages = [Package(**row) for row in json.loads(path.read_text(encoding="utf-8"))]
    names = set()
    for p in packages:
        if not (
            re.fullmatch(r"[A-Za-z][A-Za-z0-9.-]*", p.id)
            and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", p.version)
            and re.fullmatch(r"[0-9a-f]{64}", p.package_sha256)
            and re.fullmatch(r"[0-9a-f]{64}", p.dll_sha256)
            and p.member in {f"{folder}/{p.dll}" for folder in FRAMEWORKS}
            and p.dll.lower() not in names
        ):
            raise ValueError(f"Invalid or duplicate sensor package: {p.id}")
        names.add(p.dll.lower())
    if len(packages) != 21:
        raise ValueError("Expected 21 packages in sensors.lock.json")
    return packages


def fetch_dll(p: Package, offline: Path | None) -> bytes:
    source = (offline / p.filename).open("rb") if offline is not None else urlopen(p.url, timeout=60)
    with source as f:
        data = f.read(MAX_PACKAGE + 1)
    if len(data) > MAX_PACKAGE or sha256(data).hexdigest() != p.package_sha256:
        raise ValueError(f"Package SHA-256 mismatch: {p.filename}")
    # Never extract archive paths or run package installation scripts.
    with ZipFile(BytesIO(data)) as archive:
        if p.member not in archive.namelist():
            raise ValueError(f"Missing {p.member} in {p.filename}")
        dll = archive.read(p.member)
    if sha256(dll).hexdigest() != p.dll_sha256:
        raise ValueError(f"DLL SHA-256 mismatch: {p.dll}")
    return dll


def verify(dest: Path, packages: list[Package]) -> None:
    if not dest.is_dir():
        raise ValueError(f"Missing directory: {dest}")
    unexpected = {f.name for f in dest.iterdir()} - {p.dll for p in packages}
    if unexpected:
        raise ValueError(f"Unexpected files in {dest}: {', '.join(sorted(unexpected))}")
    for p in packages:
        path = dest / p.dll
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or linked DLL: {path}")
        with path.open("rb") as f:
            if file_digest(f, "sha256").hexdigest() != p.dll_sha256:
                raise ValueError(f"DLL SHA-256 mismatch: {path}")


def restore(dest: Path, packages: list[Package], offline: Path | None, *, check: bool) -> None:
    for directory in (dest.parent, dest):
        if directory.is_symlink() or directory.is_junction():
            raise ValueError(f"Refusing linked directory: {directory}")
    if check or (dest.exists() and any(dest.iterdir())):
        verify(dest, packages)  # Never overwrite or merge an existing installation.
        return

    dest.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".sensors-", dir=dest.parent) as tmp:
        stage = Path(tmp) / "bin"
        stage.mkdir()
        for p in packages:
            print(f"Verifying {p.filename} ...", flush=True)
            (stage / p.dll).write_bytes(fetch_dll(p, offline))
        verify(stage, packages)
        if dest.exists():
            dest.rmdir()  # Only an empty directory can be removed.
        stage.rename(dest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="verify installed DLLs offline, read-only")
    action.add_argument("--urls", action="store_true", help="print the official NuGet URLs, read-only")
    action.add_argument("--accept-licenses", action="store_true",
                        help="accept the upstream terms in docs/SENSORS.md and restore DLLs")
    parser.add_argument("--packages", type=Path, help="restore only from this directory of .nupkg files")
    args = parser.parse_args(argv)
    if args.packages is not None and not args.accept_licenses:
        parser.error("--packages requires --accept-licenses")
    try:
        packages = read_lock(LOCK)
        if args.urls:
            for p in packages:
                print(p.url)
            return 0
        restore(BIN, packages, args.packages, check=args.check)
    except (OSError, ValueError, TypeError, HTTPException, BadZipFile) as exc:
        print(f"Sensor restore failed: {exc}\nSee docs/SENSORS.md.", file=sys.stderr)
        return 1
    print(f"Verified {len(packages)} DLLs in {BIN}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
