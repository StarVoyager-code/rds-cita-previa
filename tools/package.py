#!/usr/bin/env python3
"""Build the submission archive, and prove it runs.

    python tools/package.py            # build dist/<name>.zip
    python tools/package.py --verify   # build, then extract and actually run it

What goes in: the source, the docs, the tests, the tools.
What never goes in: `data/` (the database and the HMAC key), `.git/`, caches,
the two internal working notes (`BRIEF.md`, `MENSAJE-EQUIPO.md`), and the
defense-only material (`presentacion/`, `assets/`, `contrib/` and their
generators): the report is already delivered, so the software archive stays
clean. The defense material remains in the repository, outside the ZIP.

`--verify` is the part that matters. A green test suite in the working copy
proves nothing about the archive: the extracted copy is what the reviewer
unzips, and it has no `.git`, no database and no secret. So the verifier
extracts it to a throwaway directory, seeds it, runs the self-test and the full
suite, and only then calls it packaged.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

# Directories that never travel: runtime state, version control, tool caches,
# and the defense-only material (decks, screenshots, template, contribution scripts).
EXCLUDED_DIRS = {
    ".git",
    "data",
    "dist",
    "__pycache__",
    ".venv",
    "venv",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "presentacion",
    "assets",
    "contrib",
}

# Files that never travel. The two .md files are internal: one is the
# assignment brief written for an agent session, the other is coordination chat.
# The tool scripts below only generate defense material, not the application.
EXCLUDED_FILES = {
    "BRIEF.md",
    "MENSAJE-EQUIPO.md",
    ".secret",
    "Thumbs.db",
    "desktop.ini",
    "make_deck.py",
    "make_template_deck.py",
    "style_deck.py",
    "make_guion_mano.py",
    "capture_screenshots.mjs",
}

EXCLUDED_SUFFIXES = (".pyc", ".pyo", ".sqlite", ".sqlite-wal", ".sqlite-shm", ".log")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _collect() -> list[Path]:
    files: list[Path] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in relative.parts[:-1]):
            continue
        if relative.name in EXCLUDED_FILES or path.suffix in EXCLUDED_SUFFIXES:
            continue
        files.append(path)
    return files


def _source_date_epoch() -> int | None:
    import os

    raw = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _git(*args: str) -> str:
    git = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
    try:
        result = subprocess.run(
            [git, *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def _build(files: list[Path], target: Path) -> tuple[int, list[tuple[str, int, str]]]:
    manifest: list[tuple[str, int, str]] = []
    # A build timestamp makes every zip differ byte for byte. When the exact
    # bytes matter (recording a hash in the submission), set SOURCE_DATE_EPOCH
    # and the archive becomes reproducible: same tree, same bytes.
    epoch = _source_date_epoch()
    when = dt.datetime.fromtimestamp(epoch) if epoch is not None else dt.datetime.now()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        build_info = [
            f"name: {target.stem}",
            f"built: {when.isoformat(timespec='seconds')}",
            f"commit: {_git('rev-parse', 'HEAD') or '(not a git checkout)'}",
            f"branch: {_git('rev-parse', '--abbrev-ref', 'HEAD') or '-'}",
            f"files: {len(files)}",
        ]
        archive.writestr("BUILD.txt", "\n".join(build_info) + "\n")

        for path in files:
            arcname = path.relative_to(ROOT).as_posix()
            archive.write(path, arcname)
            manifest.append((arcname, path.stat().st_size, _sha256(path)))

    return len(files), manifest


def _forbidden_inside(target: Path) -> list[str]:
    """Re-read the archive and assert nothing sensitive slipped in."""
    found: list[str] = []
    with zipfile.ZipFile(target) as archive:
        for name in archive.namelist():
            parts = name.split("/")
            if any(part in EXCLUDED_DIRS for part in parts[:-1]):
                found.append(name)
            elif parts[-1] in EXCLUDED_FILES or name.endswith(EXCLUDED_SUFFIXES):
                found.append(name)
    return found


def _verify(target: Path) -> int:
    """Extract the archive somewhere disposable and make it prove itself."""
    workdir = ROOT / "data" / "_package_check"
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)

    print(f"  extracting into {workdir.relative_to(ROOT)} ...")
    with zipfile.ZipFile(target) as archive:
        archive.extractall(workdir)

    python = sys.executable
    steps = [
        ("seed", [python, "seed.py", "--reset"]),
        ("selftest", [python, "-m", "app", "--selftest"]),
        ("suite", [python, "-m", "unittest", "discover", "-s", "tests", "-t", "."]),
        ("gate", [python, "-m", "contracts.check"]),
    ]
    failed = 0
    for label, command in steps:
        result = subprocess.run(
            command, cwd=workdir, capture_output=True, text=True, timeout=300, check=False
        )
        ok = result.returncode == 0
        print(f"  {label:<9} {'ok' if ok else 'FAILED'}")
        if not ok:
            failed += 1
            tail = (result.stdout + result.stderr).strip().splitlines()[-12:]
            for line in tail:
                print(f"      {line}")

    shutil.rmtree(workdir, ignore_errors=True)
    return failed


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, OSError):  # pragma: no cover
        pass

    parser = argparse.ArgumentParser(description="Build the submission archive.")
    parser.add_argument("--out", default=str(DIST), help="output directory (default: dist/)")
    parser.add_argument("--name", default="", help="archive base name (default: rds-cita-previa)")
    parser.add_argument("--verify", action="store_true", help="extract and run the archive")
    args = parser.parse_args(argv)

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    stamp = dt.date.today().strftime("%Y%m%d")
    name = args.name or f"rds-cita-previa-{stamp}"
    target = outdir / f"{name}.zip"

    files = _collect()
    if not files:
        print("nothing to package: the file collector returned no files")
        return 1

    print(f"Packaging {len(files)} files -> {target}")
    count, manifest = _build(files, target)

    problems = _forbidden_inside(target)
    if problems:
        print("  REFUSING: sensitive paths inside the archive:")
        for name_ in problems[:10]:
            print(f"    {name_}")
        target.unlink(missing_ok=True)
        return 1
    print("  excluded on purpose: data/ .git/ caches BRIEF.md MENSAJE-EQUIPO.md")
    print("  excluded defense material: presentacion/ assets/ contrib/ and its generator tools")

    manifest_path = outdir / f"{name}-MANIFEST.txt"
    with manifest_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(f"# {target.name}\n# sha256  bytes  path\n")
        for arcname, size, digest in manifest:
            handle.write(f"{digest}  {size:>9}  {arcname}\n")
        handle.write(f"\n{count} files\n")

    archive_size = target.stat().st_size
    print(f"  archive : {archive_size:,} bytes ({archive_size / 1024 / 1024:.2f} MiB)")
    print(f"  contents: {sum(size for _, size, _ in manifest):,} bytes uncompressed")
    print(f"  sha256  : {_sha256(target)}")
    print(f"  manifest: {manifest_path.name}")

    essentials = {"app/__main__.py", "seed.py", "README.md", "PRIVACY.md", "HANDOVER.md"}
    missing = essentials - {arcname for arcname, _, _ in manifest}
    if missing:
        print(f"  WARNING: essentials missing from the archive: {sorted(missing)}")
        return 1

    if not args.verify:
        print("\nBuilt. Re-run with --verify to extract it and run it for real.")
        return 0

    print("\nVerifying the archive (this is what the reviewer will unzip):")
    failed = _verify(target)
    if failed:
        print(f"\nVERDICT: FAILED - {failed} step(s) broke in the extracted copy.")
        return 1
    print("\nVERDICT: the extracted archive seeds, self-tests, passes the gate and")
    print("passes the full suite on its own.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
