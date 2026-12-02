"""Prepare the mounted SQLite volume, then run without root privileges."""
import os
import stat
import sys
from pathlib import Path

UID = GID = 10001
DATA_DIR = Path('/app/data')


def prepare_volume(directory, filename):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchown(fd, UID, GID)
        os.fchmod(fd, 0o700)
        for name in (filename, filename + '-journal', filename + '-wal', filename + '-shm'):
            try:
                file_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            except FileNotFoundError:
                continue
            try:
                info = os.fstat(file_fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise RuntimeError('Unexpected SQLite file type or link count')
                os.fchown(file_fd, UID, GID)
                os.fchmod(file_fd, 0o600)
            finally:
                os.close(file_fd)
    finally:
        os.close(fd)


def main():
    path = Path(os.environ.get('DB_PATH', '/app/data/bot.sqlite3'))
    if path.parent != DATA_DIR or path.name in ('', '.', '..'):
        raise SystemExit('DB_PATH must name a file directly inside /app/data')
    if os.geteuid() == 0:
        prepare_volume(DATA_DIR, path.name)
        os.setgroups([])
        os.setgid(GID)
        os.setuid(UID)
    if os.geteuid() != UID or os.getegid() != GID:
        raise SystemExit('Expected runtime UID/GID 10001')
    os.umask(0o077)
    if not os.access(DATA_DIR, os.W_OK | os.X_OK):
        raise SystemExit('SQLite volume is not writable by UID 10001')
    if len(sys.argv) < 2:
        raise SystemExit('Missing application command')
    print('SQLite volume ready; running as UID 10001', flush=True)
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == '__main__':
    main()
