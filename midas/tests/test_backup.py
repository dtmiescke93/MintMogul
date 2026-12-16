import sqlite3
import tarfile

from midas import backup


def test_snapshot_rotates_and_bundles(tmp_path):
    src = tmp_path / "midas.db"
    with sqlite3.connect(src) as c:
        c.execute("CREATE TABLE t(x)")
        c.execute("INSERT INTO t VALUES (1)")
    out = tmp_path / "backups"
    for i in range(9):
        (out).mkdir(exist_ok=True)
        (out / f"midas-2000010{i}-0000.db.gz").write_bytes(b"old")
    r = backup.snapshot(dbs=[src], out_dir=out)
    assert len(r["files"]) == 1 and len(list(out.glob("midas-*.db.gz"))) == backup.KEEP
    with tarfile.open(out / "latest.tar.gz") as t:
        assert t.getnames() == r["files"]
