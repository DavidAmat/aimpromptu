"""Where the sound assets are, and the check that they are the expected files.

The piano samples, the rooms and the reference passages are big and live outside git, in one folder
(``AITU_SOUND_DIR``; ``compose.yaml`` sets ``/home/app/sound``, the host copy is
``/mnt/ssd2/aimpromptu/home/sound``). The renderer ``sfizz_render`` is a binary of the image
(``AITU_SFIZZ_RENDER`` names another one, for a test on the host).

``assets.json`` lists every file with its size and SHA-256, in the format of ``ocr/models.json``.
:func:`check` compares the files with it: sizes first (fast, and a missing file is said at once),
then the SHA-256 of each file once per state of the file (path, size and modification time).

``python -m aitu_backend.sound.assets --write-manifest`` writes ``assets.json`` from the folder.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import threading
from pathlib import Path

__all__ = [
    "MANIFEST",
    "SoundAssetsError",
    "available",
    "check",
    "reference_dir",
    "room_path",
    "sfizz_binary",
    "sfz_path",
    "sound_dir",
    "write_manifest",
]

MANIFEST = Path(__file__).with_name("assets.json")
#: The sample set: its folder, and the file the renderer plays (relative to the sound folder).
SAMPLES = "accurate-salamander-6.3"
SFZ = f"{SAMPLES}/sfz_live/Accurate-SalamanderGrandPiano_flat.Recommended.sfz"
#: What the manifest covers: whole folders, as the sfz file points at the samples by relative path.
MANIFEST_FOLDERS = (f"{SAMPLES}/48khz24bit", f"{SAMPLES}/sfz_live", "rooms", "reference-passages")

_lock = threading.Lock()
#: The states ``(path, size, mtime)`` whose SHA-256 matched already.
_checked: set[tuple[str, int, int]] = set()


class SoundAssetsError(RuntimeError):
    """The sound files or the renderer cannot be used. The message says what to do, in plain words."""


def sound_dir() -> Path:
    """The folder of the sound assets: ``AITU_SOUND_DIR``, else ``~/sound``."""
    own = os.environ.get("AITU_SOUND_DIR", "").strip()
    return Path(own).expanduser() if own else Path.home() / "sound"


def sfizz_binary() -> Path | None:
    """The renderer: ``AITU_SFIZZ_RENDER``, else ``sfizz_render`` on the path; ``None`` if neither is there."""
    own = os.environ.get("AITU_SFIZZ_RENDER", "").strip()
    if own:
        return Path(own).expanduser()
    found = shutil.which("sfizz_render")
    return Path(found) if found else None


def sfz_path() -> Path:
    """The sfz file of the piano the renderer plays."""
    return sound_dir() / SFZ


def room_path(year: int) -> Path:
    """The impulse response of the MAESTRO hall of ``year``."""
    return sound_dir() / "rooms" / f"maestro-{year}.wav"


def reference_dir() -> Path:
    """The folder of the reference passages (real fragments, their MIDI and their descriptions)."""
    return sound_dir() / "reference-passages"


def available() -> bool:
    """Whether the renderer and the sfz file are there (the files are not checked: see :func:`check`)."""
    binary = sfizz_binary()
    return binary is not None and binary.is_file() and sfz_path().is_file()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _listed() -> list[dict]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]


def check(*, hashes: bool = True) -> Path:
    """The sound folder once every file of ``assets.json`` is there with its size and SHA-256.

    Sizes are compared first, so a missing or short file is said quickly; the SHA-256 of a file is
    computed once per state of the file (path, size, modification time). Raises
    :class:`SoundAssetsError` with a plain message.
    """
    where = sound_dir()
    if not where.is_dir():
        raise SoundAssetsError(
            f"The piano sound has no files: {where} is not a folder. Set AITU_SOUND_DIR to the folder "
            "of the sound assets (compose.yaml sets /home/app/sound)."
        )
    try:
        files = _listed()
    except (OSError, ValueError, KeyError) as exc:
        raise SoundAssetsError(f"The list of sound files {MANIFEST} cannot be read: {exc}") from exc
    states: list[tuple[Path, dict, os.stat_result]] = []
    for entry in files:
        path = where / entry["path"]
        try:
            stat = path.stat()
        except OSError as exc:
            raise SoundAssetsError(
                f"The sound file {path} is missing: copy the sound folder again."
            ) from exc
        if stat.st_size != entry["bytes"]:
            raise SoundAssetsError(
                f"The sound file {path} is not the expected file (its size differs): copy it again."
            )
        states.append((path, entry, stat))
    if hashes:
        for path, entry, stat in states:
            state = (str(path), stat.st_size, stat.st_mtime_ns)
            with _lock:
                known = state in _checked
            if known:
                continue
            if _sha256(path) != entry["sha256"]:
                raise SoundAssetsError(
                    f"The sound file {path} is not the expected file (its content differs): copy it again."
                )
            with _lock:
                _checked.add(state)
    return where


def write_manifest(where: Path | None = None) -> int:
    """Write ``assets.json`` from the files of ``where`` (default :func:`sound_dir`); the file count."""
    where = where or sound_dir()
    paths: list[Path] = []
    for folder in MANIFEST_FOLDERS:
        root = where / folder
        if not root.is_dir():
            raise SoundAssetsError(f"{root} is not a folder: nothing to list.")
        paths.extend(sorted(p for p in root.rglob("*") if p.is_file()))
    files = [
        {
            "path": path.relative_to(where).as_posix(),
            "bytes": path.stat().st_size,
            "sha256": _sha256(path),
        }
        for path in paths
    ]
    if not any(entry["path"] == SFZ for entry in files):
        raise SoundAssetsError(f"The sfz file {where / SFZ} is not there.")
    MANIFEST.write_text(json.dumps({"files": files}, indent=1) + "\n", encoding="utf-8")
    return len(files)


def main() -> None:
    parser = argparse.ArgumentParser(description="The sound assets of the piano.")
    parser.add_argument("--write-manifest", action="store_true", help="write assets.json")
    parser.add_argument("--check", action="store_true", help="check the files against assets.json")
    args = parser.parse_args()
    if args.write_manifest:
        print(f"{write_manifest()} files listed in {MANIFEST}")
    if args.check:
        print(f"{check()} matches {MANIFEST}")


if __name__ == "__main__":
    main()
