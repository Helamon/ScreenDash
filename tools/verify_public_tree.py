"""Release gate for public files; run after `git add`, before commit/tag/release.

Checks the reviewed catalogue, excludes local/third-party binaries and verifies
the docs and screenshot set. It complements (not replaces) manual privacy,
security and rights review.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READY = ("tide", "horizon", "silk", "vermilion", "nocturne", "mocha", "isle", "byte", "noir", "ronin", "drive", "wave", "cypress")
MOTION = tuple(t for t in READY if t != "nocturne")
FORBIDDEN_SUFFIXES = {
    ".exe", ".dll", ".sys", ".cat", ".inf", ".msi", ".msix", ".appx", ".cab",
    ".ttf", ".ttc", ".otf", ".woff", ".woff2", ".nupkg", ".whl", ".pyd",
    ".zip", ".7z", ".rar", ".lnk", ".pem", ".pfx", ".p12", ".key", ".pkl",
}
FORBIDDEN_TOP = {
    ".venv", ".runtime", ".tmp", "vendor", "drivers", "dist", "build", "output",
    "config", "node_modules", ".art", ".dsh-vision-router", "dsh-image-gen",
    "unpacked", "__pycache__", ".pytest_cache",
}
REQUIRED_DOCS = (
    "README.md", "LICENSE", "CHANGELOG.md", "CONTRIBUTING.md", "PRIVACY.md",
    "SECURITY.md", "THIRD_PARTY_NOTICES.md", "docs/GUIDE.md", "docs/ARTWORK.md",
    "docs/SENSORS.md", "docs/BINARY-DISTRIBUTION.md", "docs/RELEASING.md",
    "docs/VERIFICATION.md", "docs/media/home1366.png", "docs/media/cinema.png",
    "docs/media/editor.png", "docs/media/personal.png", "docs/media/nocturne.png",
)
ALLOWED_NON_MEDIA = frozenset("""
.editorconfig
.gitattributes
.gitignore
.github/ISSUE_TEMPLATE/bug_report.yml
.github/ISSUE_TEMPLATE/config.yml
.github/ISSUE_TEMPLATE/feature_request.yml
.github/PULL_REQUEST_TEMPLATE.md
.github/dependabot.yml
.github/workflows/ci.yml
.github/workflows/release.yml
CHANGELOG.md
CONTRIBUTING.md
LICENSE
PRIVACY.md
README.md
SECURITY.md
ScreenDash.cmd
THIRD_PARTY_NOTICES.md
assets/icon/screendash-1024.png
assets/icon/screendash-128.png
assets/icon/screendash-16.png
assets/icon/screendash-20.png
assets/icon/screendash-24.png
assets/icon/screendash-256.png
assets/icon/screendash-32.png
assets/icon/screendash-40.png
assets/icon/screendash-48.png
assets/icon/screendash-64.png
assets/icon/screendash.ico
docs/ARTWORK.md
docs/BINARY-DISTRIBUTION.md
docs/GUIDE.md
docs/RELEASING.md
docs/SENSORS.md
docs/VERIFICATION.md
docs/media/cinema.png
docs/media/editor.png
docs/media/home1366.png
docs/media/nocturne.png
docs/media/personal.png
requirements-bootstrap.txt
requirements-dev.txt
requirements.txt
src/app.py
src/assets.py
src/autostart.py
src/desktop.py
src/editor_server.py
src/hidwin.py
src/imaging.py
src/lhm.py
src/msdisplay.py
src/pages.py
src/panel_color.py
src/render.py
src/schema.py
src/selfcheck.py
src/studio.py
src/telemetry.py
src/theme_store.py
src/usbfix.py
src/version.py
src/widgets.py
src/web/editor.css
src/web/editor.js
src/web/geom.js
src/web/index.html
src/web/screendash.svg
src/web/studio-media.js
src/web/studio-pair.js
src/web/studio-themes.js
src/web/studio.css
src/web/studio.js
tests/test_acceptance.py
tests/test_autostart_migration.py
tests/test_desktop_api.py
tests/test_device_v2.py
tests/test_editor.py
tests/test_media_v2.py
tests/test_motion_art.py
tests/test_pair_store.py
tests/test_protocol.py
tests/test_render.py
tests/test_restore_sensors.py
tests/test_schema_visual.py
tests/test_season.py
tests/test_selfcheck.py
tests/test_studio.py
tests/test_templates.py
tests/test_theme_desktop.py
tests/test_theme_recycle.py
tests/test_theme_store.py
tests/test_usbfix.py
tests/test_watchdog.py
tools/abyss.py
tools/art_anime.py
tools/art_cinema.py
tools/art_motion.py
tools/art_museum.py
tools/art_pixel.py
tools/art_space.py
tools/bootstrap.py
tools/build.py
tools/make_icon_v2.py
tools/qa_check_editor.py
tools/qa_studio.py
tools/restore_sensors.py
tools/sensors.lock.json
tools/test_editor_js.mjs
tools/verify_public_tree.py
""".split())


def tracked() -> list[str]:
    raw = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z", "--cached"])
    return sorted(p for p in raw.decode("utf-8").split("\0") if p)


def check_path(path: str) -> list[str]:
    errors = []
    f = Path(path)
    if f.is_absolute() or ".." in f.parts:
        errors.append(f"unsafe path: {path}")
    if f.parts and f.parts[0] in FORBIDDEN_TOP:
        errors.append(f"local/build directory must not be tracked: {path}")
    if f.suffix.lower() in FORBIDDEN_SUFFIXES:
        errors.append(f"binary/private format must not be tracked: {path}")
    if f.name in {"pages.json", "library.json", "themes.json", "app.log"} or f.name.endswith(".bak"):
        errors.append(f"local state must not be tracked: {path}")
    return errors


def inventory(paths: list[str]) -> list[str]:
    errors: list[str] = []
    files = set(paths)
    for name in paths:
        errors.extend(check_path(name))
        file = ROOT / name
        if not file.is_file() or file.is_symlink():
            errors.append(f"not a regular tracked file: {name}")
        elif file.stat().st_size == 0:
            errors.append(f"empty file: {name}")
        elif file.stat().st_size > 95_000_000:
            errors.append(f"larger than expected media limit: {name}")
    for name in REQUIRED_DOCS:
        if name not in files:
            errors.append(f"missing required public file: {name}")
    expected_media: set[str] = set()
    for theme in MOTION:
        base = "src/web/abyss" if theme == "tide" else "src/web/collection"
        for slot in ("square", "tall"):
            expected_media |= {f"{base}/{theme}-{slot}.mp4", f"{base}/{theme}-{slot}.jpg"}
    for slot in ("square", "tall"):
        expected_media |= {f"src/web/nocturne/nocturne-{slot}.jpg", f"src/web/nocturne/{slot}.json"}
    actual_media = {p for p in files if p.startswith("src/web/") and Path(p).suffix.lower() in {".mp4", ".jpg", ".jpeg", ".webp", ".gif", ".png", ".json"}}
    for name in sorted(expected_media - actual_media):
        errors.append(f"missing ready theme asset: {name}")
    for name in sorted(actual_media - expected_media):
        errors.append(f"unreviewed media in public tree: {name}")
    for name in sorted(files - actual_media - ALLOWED_NON_MEDIA):
        errors.append(f"unreviewed file in public tree: {name}")
    for name in sorted(ALLOWED_NON_MEDIA - files):
        errors.append(f"approved public file missing: {name}")
    for name in sorted(p for p in files if p.endswith("/__init__.py") or "__pycache__" in p):
        errors.append(f"generated cache in public tree: {name}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", help="also reject unstaged changes and untracked files")
    args = parser.parse_args(argv)
    paths = tracked()
    errors = inventory(paths)
    if args.staged:
        unstaged = subprocess.run(["git", "-C", str(ROOT), "diff", "--quiet"]).returncode
        if unstaged != 0:
            errors.append("tracked files have unstaged changes; stage the exact release tree first")
        status = subprocess.check_output(["git", "-C", str(ROOT), "status", "--porcelain"], text=True, encoding="utf-8")
        untracked = [line[3:] for line in status.splitlines() if line.startswith("?? ")]
        if untracked:
            errors.append("untracked files present: " + ", ".join(untracked[:8]))
    if errors:
        print("Public tree check FAILED:")
        for error in errors:
            print("  -", error)
        return 1
    media = [p for p in paths if p.startswith("src/web/") and Path(p).suffix.lower() in {".mp4", ".jpg", ".json"}]
    counts = {ext: sum(Path(p).suffix.lower() == ext for p in media) for ext in (".mp4", ".jpg", ".json")}
    total = sum((ROOT / p).stat().st_size for p in paths)
    print(f"Public tree OK: {len(paths)} files, {total / 1_000_000:.1f} MB; media {counts}; {len(MOTION)} animated pairs + nocturne layout.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
