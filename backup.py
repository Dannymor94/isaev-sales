"""Create or restore a consistent SQLite snapshot to a NEW file only.
Run restore with the bot stopped; never overwrite a mounted database.
"""
import argparse
import os
import sqlite3
from pathlib import Path


def snapshot(source, destination):
    source, destination = Path(source).resolve(strict=True), Path(destination).absolute()
    fd = os.open(destination,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    os.close(fd)
    try:
        src=sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)
        dst=sqlite3.connect(destination)
        try:
            if src.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
                raise RuntimeError('Source integrity check failed')
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                raise RuntimeError('Snapshot integrity check failed')
            if dst.execute('PRAGMA foreign_key_check').fetchone():
                raise RuntimeError('Snapshot foreign keys invalid')
        finally:
            dst.close()
            src.close()
    except Exception:
        destination.unlink(missing_ok=True)
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('destination')
    args=parser.parse_args()
    snapshot(args.source,args.destination)
    print('Verified SQLite snapshot created')
