"""Nightly database snapshots, kept on the server's disk (last 7 days).

Uses SQLite's online backup (safe while MIDAS is running), gzips each copy, and writes
/data/backups/latest.tar.gz, which the backup-offsite workflow copies off the server (encrypted).
"""
import gzip
import os
import shutil
import sqlite3
import tarfile
import time
from pathlib import Path

KEEP = 7


def _dbs():
    root = Path(os.environ.get("MINTMOGUL_DATA", "/data"))
    midas = Path(os.environ.get("MIDAS_DATA") or root / "midas")
    return [p for p in (midas / "midas.db", root / "mintmogul.db") if p.is_file()], root / "backups"


def snapshot(db=None, dbs=None, out_dir=None):
    found, default_out = _dbs()
    dbs, out = dbs or found, Path(out_dir or default_out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    made = []
    for src in dbs:
        tmp = out / f"{src.stem}-{stamp}.db"
        with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as s, sqlite3.connect(tmp) as d:
            s.backup(d)
        with open(tmp, "rb") as f, gzip.open(f"{tmp}.gz", "wb") as g:
            shutil.copyfileobj(f, g)
        tmp.unlink()
        made.append(Path(f"{tmp}.gz"))
    if made:
        with tarfile.open(out / "latest.tar.gz.part", "w:gz") as t:
            for m in made:
                t.add(m, arcname=m.name)
        os.replace(out / "latest.tar.gz.part", out / "latest.tar.gz")
    for stem in {m.name.split("-")[0] for m in made}:          # keep the newest KEEP per database
        old = sorted(out.glob(f"{stem}-*.db.gz"))[:-KEEP]
        for o in old:
            o.unlink()
    if db is not None:
        db.set_setting("last_backup", {"ts": time.time(), "files": [m.name for m in made]})
    return {"files": [m.name for m in made], "dir": str(out)}
