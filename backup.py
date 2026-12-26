import hashlib
import logging
import ntpath
import os
from pathlib import Path
import stat
import tempfile
import time


def scan(fs, root, dest, previous, relative=Path(), errors=None):
    current = {}
    folder = ntpath.join(root, *relative.parts)
    for name in fs.listdir(folder):
        if name in (".", "..") or any(c in name for c in "/\\:"):
            continue
        key = relative / name
        source = ntpath.join(folder, name)
        try:
            info = fs.stat(source, follow_symlinks=False)
            if getattr(info, "st_file_attributes", 0) & 0x400:
                continue
            if stat.S_ISDIR(info.st_mode):
                current.update(scan(fs, root, dest, previous, key, errors))
                continue
            if not stat.S_ISREG(info.st_mode) or not info.st_size:
                continue
            signature = (info.st_size, info.st_mtime_ns)
            target = dest / key / f"{info.st_mtime_ns}-{info.st_size}"
            if target.exists():
                current[key] = signature
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                (Path(tmp) / "files").mkdir()
                output = Path(tmp) / "files" / name
                digest = hashlib.sha256()
                with fs.open_file(source, mode="rb", share_access="r") as reader, output.open("wb") as writer:
                    while chunk := reader.read(1024 * 1024):
                        digest.update(chunk)
                        writer.write(chunk)
                    writer.flush()
                    os.fsync(writer.fileno())
                after = fs.stat(source)
                if (after.st_size, after.st_mtime_ns) != signature or output.stat().st_size != info.st_size:
                    if errors is not None: errors.append(key)
                    continue
                Path(tmp, ".sha256sum").write_text(f"{digest.hexdigest()}  files/{name}\n")
                os.rename(tmp, target)
                logging.info("Saved %s", target / "files" / name)
            current[key] = signature
        except Exception:
            if errors is not None: errors.append(key)
            logging.exception("Failed to back up %s", key)
    return current


