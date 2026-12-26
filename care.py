"""Local integrity, metadata, retention, replication and status. Never connects to SMB."""

import hashlib
import ipaddress
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

DAY = 86400
MIRROR = Path("/mirror")
DEFAULTS = dict(
    prune=False,
    days=30,
    daily=365,
    mirror=False,
    stale=48,
    free=10,
    macro=0,
    eosPort=8000,
    wait=45,
    feedback="",
    feedbackPort=9000,
)
lock = threading.RLock()
running = set()
readers = {}


def init(q):
    q(
        "CREATE TABLE IF NOT EXISTS care(id INTEGER PRIMARY KEY, options TEXT DEFAULT '{}', report TEXT DEFAULT '{}', created REAL)"
    )
    q("""CREATE TABLE IF NOT EXISTS marks(bid INTEGER, path TEXT, version TEXT,
       showId INTEGER, label TEXT, note TEXT, pinned INTEGER, PRIMARY KEY(bid,path,version))""")
    q(
        "CREATE TABLE IF NOT EXISTS links(bid INTEGER, path TEXT, showId INTEGER, PRIMARY KEY(bid,path))"
    )
    q(
        "CREATE TABLE IF NOT EXISTS subscriptions(endpoint TEXT PRIMARY KEY, payload TEXT)"
    )


def options(q, bid):
    q("INSERT OR IGNORE INTO care(id,created) VALUES(?,?)", (bid, time.time()))
    row = q("SELECT * FROM care WHERE id=?", (bid,))[0]
    return (
        DEFAULTS | json.loads(row["options"]),
        json.loads(row["report"]),
        row["created"],
    )


def configure(q, bid, d):
    opts = options(q, bid)[0]
    for name, lo, hi in [
        ("days", 1, 3650),
        ("daily", 1, 36500),
        ("stale", 0, 87600),
        ("free", 1, 95),
        ("macro", 0, 99999),
        ("eosPort", 1024, 65535),
        ("feedbackPort", 1024, 65535),
        ("wait", 5, 300),
    ]:
        value = int(str(d.get(name, opts[name])))
        if not lo <= value <= hi:
            raise ValueError(name)
        opts[name] = value
    if opts["daily"] < opts["days"]:
        raise ValueError("daily")
    for k in ("prune", "mirror"):
        if k in d:
            if not isinstance(d[k], bool):
                raise ValueError(k)
            opts[k] = d[k]
    if "feedback" in d:
        host = d["feedback"].strip()
        if host and not local_ip(host):
            raise ValueError("feedback")
        opts["feedback"] = host
    if (opts["prune"] or opts["macro"]) and d.get("confirm") is not True:
        raise ValueError("confirm")
    with lock:
        q("UPDATE care SET options=? WHERE id=?", (json.dumps(opts), bid))
    return opts


def local_ip(host):
    ip = ipaddress.IPv4Address(host)
    return any(
        ip in ipaddress.ip_network(n)
        for n in ("10.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12")
    )


def annotate(q, bid, d, entries):
    path, version = d["path"], d["version"]
    if not any(r["path"] == path and r["version"] == version for r in entries):
        raise ValueError("file")
    show = int(str(d.get("showId", 0)))
    label, note = d.get("label", "").strip(), d.get("note", "").strip()
    if show < 0 or show > 2147483647 or len(label) > 100 or len(note) > 2000:
        raise ValueError("metadata")
    with lock:
        if d.get("link") is True:
            q("UPDATE marks SET showId=NULL WHERE bid=? AND path=?", (bid, path))
            q("REPLACE INTO links VALUES(?,?,?)", (bid, path, show))
        q(
            "REPLACE INTO marks VALUES(?,?,?,?,?,?,?)",
            (
                bid,
                path,
                version,
                None if d.get("link") else show,
                label,
                note,
                int(d.get("pinned") is True),
            ),
        )


def enrich(q, bid, entries):
    marks = {
        (r["path"], r["version"]): r
        for r in q("SELECT * FROM marks WHERE bid=?", (bid,))
    }
    links = {
        r["path"]: r["showId"] for r in q("SELECT * FROM links WHERE bid=?", (bid,))
    }
    for r in entries:
        m = marks.get((r["path"], r["version"]), {})
        r.update(
            label=m.get("label", ""),
            note=m.get("note", ""),
            pinned=bool(m.get("pinned")),
            linked=links.get(r["path"], 0),
            showId=m.get("showId")
            if m.get("showId") is not None
            else links.get(r["path"], 0),
        )
    return entries


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def validate(directory, name):
    marker = directory / ".sha256sum"
    expected = marker.read_text().split(" ", 1)[0]
    target = directory / "files" / name
    if (
        target.is_symlink()
        or marker.is_symlink()
        or not re.fullmatch("[a-f0-9]{64}", expected)
        or digest(target) != expected
    ):
        raise ValueError("checksum")
    return expected


def replicate(source, bid, r, expected):
    if not (MIRROR / ".eos-mirror").is_file():
        raise OSError("Missing mirror marker")
    target = MIRROR / str(bid) / r["path"] / r["version"]
    if not target.resolve().is_relative_to(MIRROR.resolve()):
        raise OSError("Invalid destination")
    name = Path(r["path"]).name
    if target.exists():
        if validate(target, name) != expected:
            raise ValueError("mirror")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        folder = Path(tmp)
        (folder / "files").mkdir()
        for f in (Path("files") / name, Path(".sha256sum")):
            shutil.copy2(source / f, folder / f)
        if validate(folder, name) != expected:
            raise ValueError("mirror")
        os.rename(folder, target)


def candidates(entries, opts, now):
    # Age is counted from the backup, not the console's file timestamp.
    seen, days = set(), set()
    for r in sorted(entries, key=lambda x: x["saved"], reverse=True):
        path = r["path"]
        day = (path, int(r["saved"] // DAY))
        age = (now - r["saved"]) / DAY
        keep = (
            path not in seen
            or r.get("pinned")
            or age < opts["days"]
            or (age < opts["daily"] and day not in days)
        )
        seen.add(path)
        days.add(day)
        if not keep:
            yield r


def summary(entries):
    return dict(
        lastNew=max((r["saved"] for r in entries), default=0),
        count=len(entries),
        size=sum(x["size"] for x in entries),
        latest=next((x["path"] for x in entries if x["show"]), ""),
    )


audit_locks = {}


def audit(q, bid, base, inventory, prune=False):
    with audit_locks.setdefault(bid, threading.Lock()):
        return _audit(q, bid, base, inventory, prune)


def _audit(q, bid, base, inventory, prune):
    opts, old, _ = options(q, bid)
    entries = inventory(bid)
    root = base / str(bid)
    known = {(root / r["path"] / r["version"]) for r in entries}
    # Detect incomplete versions even if inventory omitted them.
    incomplete = {
        p.parent
        for name in (".sha256sum", "files")
        for p in root.rglob(name)
        if re.fullmatch(r"\d+-\d+", p.parent.name) and p.parent not in known
    }
    bad = len(incomplete)
    mirror_ok = True
    for r in entries:
        folder = base / str(bid) / r["path"] / r["version"]
        try:
            expected = validate(folder, Path(r["path"]).name)
        except (OSError, ValueError):
            bad += 1
            continue
        if opts["mirror"] and mirror_ok:
            try:
                replicate(folder, bid, r, expected)
            except (OSError, ValueError):
                logging.exception("Mirror failed for board %s", bid)
                mirror_ok = False
    removed = 0
    with lock:
        if (
            prune
            and opts["prune"]
            and not bad
            and mirror_ok
            and not readers.get(0)
            and not readers.get(bid)
            and opts == options(q, bid)[0]
        ):
            for r in candidates(enrich(q, bid, entries), opts, time.time()):
                folder = base / str(bid) / r["path"] / r["version"]
                if not folder.resolve().is_relative_to((base / str(bid)).resolve()):
                    continue
                (folder / "files" / Path(r["path"]).name).unlink()
                (folder / ".sha256sum").unlink()
                (folder / "files").rmdir()
                folder.rmdir()
                q(
                    "DELETE FROM marks WHERE bid=? AND path=? AND version=?",
                    (bid, r["path"], r["version"]),
                )
                removed += 1
    report = dict(
        summary(inventory(bid) if removed else entries),
        verified=time.time(),
        bad=bad,
        mirrorOK=mirror_ok,
        mirrored=time.time()
        if opts["mirror"] and mirror_ok and not bad
        else old.get("mirrored", 0),
        removed=removed,
        maintenance=time.time() if prune else old.get("maintenance", 0),
    )
    q("UPDATE care SET report=? WHERE id=?", (json.dumps(report), bid))
    return report


def alerts(board, opts, report, created, disk):
    out = []
    if board["state"] in ("partial", "error"):
        out.append("Afritun mistókst að hluta eða öllu leyti")
    if report.get("bad"):
        out.append("Sannprófun mistókst")
    if opts["mirror"] and not report.get("mirrorOK", True):
        out.append("Aukaafrit mistókst")
    if (
        opts["stale"]
        and time.time() - (report.get("lastNew") or created) > opts["stale"] * 3600
    ):
        out.append("Engin ný afrit innan tímamarka")
    if disk.free * 100 < disk.total * opts["free"]:
        out.append("Lítið diskpláss")
    return out


def feedback(board, opts, state):
    if not opts["feedback"]:
        return
    from pythonosc.udp_client import SimpleUDPClient

    address = "/autosave/status/" + str(board["alias"] or board["id"])
    try:
        with SimpleUDPClient(opts["feedback"], opts["feedbackPort"]) as client:
            client.send_message(
                address,
                {"busy": 1, "ok": 2, "partial": 3, "error": 3, "stale": 4}.get(
                    state, 0
                ),
            )
            client.send_message(address + "/last", int(board["success"]))
    except OSError:
        logging.warning("OSC feedback failed for board %s", board["id"])
