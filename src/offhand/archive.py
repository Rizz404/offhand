"""Unpack a submitted archive without trusting anything inside it."""

import re
import stat
import tarfile
import zipfile
import zlib

SUFFIXES = (".tar.gz", ".tgz", ".zip")
MAX_FILES = 2000
MAX_BYTES = 200 * 1024 * 1024
# Checked only above RATIO_FLOOR, because small text files compress very well.
MAX_RATIO = 100
RATIO_FLOOR = 10 * 1024 * 1024
WINDOWS_NAMES = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)


class Rejected(Exception):
    pass


def is_archive(name):
    return name.lower().endswith(SUFFIXES)


def stem(name):
    suffix = next(s for s in SUFFIXES if name.lower().endswith(s))
    return name[: -len(suffix)] or "archive"


def _members(path, name):
    """Yield (name, size, read) for every file."""
    if name.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                if stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG):
                    raise Rejected(f"contains a link or special file: {info.filename}")
                encrypted = info.flag_bits & 1
                yield info.filename, info.file_size, None if encrypted else lambda: archive.read(info)
    else:
        with tarfile.open(path, "r:gz") as archive:
            for info in archive:
                if info.isdir():
                    continue
                if not info.isfile():
                    raise Rejected(f"contains a link or special file: {info.name}")
                yield info.name, info.size, lambda: archive.extractfile(info).read()


def _safe_parts(name):
    path = name.replace("\\", "/")
    parts = [part for part in path.split("/") if part not in ("", ".")]
    if path.startswith("/") or ".." in parts or (parts and re.fullmatch(r"[A-Za-z]:", parts[0])):
        raise Rejected(f"contains an unsafe path: {name}")
    safe = []
    for part in parts:
        # Results are pulled to Windows too, so the names must be valid there.
        part = re.sub(r'[<>:"|?*\x00-\x1f]', "_", part).rstrip(" .") or "_"
        safe.append("_" + part if WINDOWS_NAMES.fullmatch(part) else part)
    return safe


def extract(path, name, destination, ignored_folders):
    """Write the files under destination and return the skipped entries."""
    skipped, ignored, count, total = [], set(), 0, 0
    limit = max(RATIO_FLOOR, MAX_RATIO * path.stat().st_size)
    top = destination.name
    try:
        for member, size, read in _members(path, name):
            count += 1
            total += size
            if count > MAX_FILES:
                raise Rejected(f"has more than {MAX_FILES} files")
            if total > MAX_BYTES:
                raise Rejected(f"unpacks to more than {MAX_BYTES // 1024 // 1024} MB")
            if total > limit:
                raise Rejected(f"has a compression ratio above {MAX_RATIO}")
            parts = _safe_parts(member)
            if not parts or parts[0] == "__MACOSX" or parts[-1] == ".DS_Store":
                continue
            entry = "/".join([top, *parts])
            folder = next((i for i, part in enumerate(parts[:-1]) if part in ignored_folders), None)
            if folder is not None:
                ignored.add("/".join([top, *parts[: folder + 1]]))
            elif is_archive(parts[-1]):
                skipped.append({"name": entry, "reason": "nested archive"})
            elif read is None:
                skipped.append({"name": entry, "reason": "encrypted"})
            else:
                target = destination.joinpath(*parts)
                number = 1
                while target.exists():
                    number += 1
                    target = target.with_name(f"{number}-{parts[-1]}")
                data = read()
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                except OSError:
                    skipped.append({"name": entry, "reason": "cannot write the file"})
    except (zipfile.BadZipFile, tarfile.TarError, zlib.error, EOFError, NotImplementedError, OSError) as error:
        raise Rejected(f"cannot be read as an archive ({type(error).__name__})") from None
    return skipped + [{"name": folder, "reason": "ignored folder"} for folder in sorted(ignored)]
