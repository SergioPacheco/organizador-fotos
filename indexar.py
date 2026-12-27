from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sqlite3

from PIL import Image

APP = Path(__file__).resolve().parent
ROOT = APP.parent
DB = APP / "catalogo.sqlite3"
EXCLUDED = {"_Duplicados", "organizador-fotos", "99-Lixeira"}
EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".rw2", ".cr2", ".nef", ".arw", ".dng"}
DATE_TAGS = (36867, 36868, 306)


def capture_date(exif):
    for tag in DATE_TAGS:
        value = exif.get(tag)
        if not value:
            continue
        try:
            return datetime.strptime(str(value)[:19], "%Y:%m:%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    return None


def gps_value(exif):
    try:
        gps = exif.get_ifd(34853)
    except (AttributeError, KeyError):
        gps = exif.get(34853)
    if not gps:
        return None, None

    def decimal(value, reference):
        try:
            number = sum(float(part[0]) / float(part[1]) / (60 ** index) for index, part in enumerate(value))
            return -number if reference in ("S", "W") else number
        except (TypeError, ValueError, ZeroDivisionError):
            return None

    lat = decimal(gps.get(2), gps.get(1)) if gps.get(2) and gps.get(1) else None
    lon = decimal(gps.get(4), gps.get(3)) if gps.get(4) and gps.get(3) else None
    return lat, lon


def init_db(connection):
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS photos (
            id INTEGER PRIMARY KEY,
            path TEXT NOT NULL UNIQUE,
            file_id TEXT,
            original_path TEXT NOT NULL,
            filename TEXT NOT NULL,
            capture_date TEXT,
            gps_lat REAL,
            gps_lon REAL,
            width INTEGER,
            height INTEGER,
            size INTEGER NOT NULL,
            mtime REAL NOT NULL,
            indexed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS operations (
            id INTEGER PRIMARY KEY,
            photo_id INTEGER NOT NULL,
            action_id TEXT,
            old_path TEXT NOT NULL,
            new_path TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_photos_date ON photos(capture_date);
        CREATE INDEX IF NOT EXISTS idx_photos_filename ON photos(filename);
        CREATE TABLE IF NOT EXISTS rotations (
            id INTEGER PRIMARY KEY,
            photo_id INTEGER NOT NULL,
            backup_path TEXT NOT NULL,
            degrees INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS albums (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL UNIQUE,
            cover_photo_id INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS album_photos (
            album_id INTEGER NOT NULL,
            photo_id INTEGER NOT NULL,
            position INTEGER NOT NULL,
            added_at TEXT NOT NULL,
            PRIMARY KEY (album_id, photo_id)
        );
        CREATE TABLE IF NOT EXISTS album_operations (
            id INTEGER PRIMARY KEY,
            action_id TEXT NOT NULL,
            album_id INTEGER NOT NULL,
            state_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_album_photos_album ON album_photos(album_id, position);
        CREATE INDEX IF NOT EXISTS idx_album_photos_photo ON album_photos(photo_id);
    """)
    photo_columns = {row[1] for row in connection.execute("PRAGMA table_info(photos)")}
    if "file_id" not in photo_columns:
        connection.execute("ALTER TABLE photos ADD COLUMN file_id TEXT")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_photos_file_id ON photos(file_id)")
    operation_columns = {row[1] for row in connection.execute("PRAGMA table_info(operations)")}
    if "action_id" not in operation_columns:
        connection.execute("ALTER TABLE operations ADD COLUMN action_id TEXT")


def migrate_legacy_albums(connection):
    root = ROOT / "02-Albuns-tematicos"
    if not root.is_dir():
        return
    now = datetime.now().isoformat(timespec="seconds")
    for directory in sorted(path for path in root.iterdir() if path.is_dir()):
        title = directory.name
        connection.execute(
            "INSERT INTO albums(title, created_at, updated_at) VALUES (?, ?, ?) ON CONFLICT(title) DO NOTHING",
            (title, now, now),
        )
        album_id = connection.execute("SELECT id FROM albums WHERE title = ?", (title,)).fetchone()[0]
        rows = connection.execute(
            "SELECT id FROM photos WHERE path LIKE ? AND path NOT LIKE '99-Lixeira/%' ORDER BY capture_date, path",
            (f"02-Albuns-tematicos/{title}/%",),
        ).fetchall()
        for position, row in enumerate(rows):
            connection.execute(
                "INSERT OR IGNORE INTO album_photos(album_id, photo_id, position, added_at) VALUES (?, ?, ?, ?)",
                (album_id, row[0], position, now),
            )
        if rows:
            connection.execute(
                "UPDATE albums SET cover_photo_id = COALESCE(cover_photo_id, ?), updated_at = ? WHERE id = ?",
                (rows[0][0], now, album_id),
            )


def scan(connection):
    indexed = 0
    now = datetime.now().isoformat(timespec="seconds")
    seen = set()
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.casefold() not in EXTENSIONS:
            continue
        relative_parts = path.relative_to(ROOT).parts
        if relative_parts and relative_parts[0] in EXCLUDED:
            continue
        relative = str(path.relative_to(ROOT))
        seen.add(relative)
        stat = path.stat()
        date = latitude = longitude = width = height = None
        try:
            with Image.open(path) as image:
                width, height = image.size
                exif = image.getexif()
                date = capture_date(exif)
                latitude, longitude = gps_value(exif)
        except Exception:
            pass
        file_id = f"{stat.st_dev}:{stat.st_ino}"
        row = connection.execute(
            "SELECT id, path, original_path FROM photos WHERE path = ? OR file_id = ? ORDER BY CASE WHEN path = ? THEN 0 ELSE 1 END LIMIT 1",
            (relative, file_id, relative),
        ).fetchone()
        if row:
            connection.execute("""
                UPDATE photos SET path = ?, file_id = ?, filename = ?, capture_date = ?, gps_lat = ?, gps_lon = ?, width = ?, height = ?, size = ?, mtime = ?, indexed_at = ?
                WHERE id = ?
            """, (relative, file_id, path.name, date, latitude, longitude, width, height, stat.st_size, stat.st_mtime, now, row[0]))
        else:
            connection.execute("""
                INSERT INTO photos(path, file_id, original_path, filename, capture_date, gps_lat, gps_lon, width, height, size, mtime, indexed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (relative, file_id, relative, path.name, date, latitude, longitude, width, height, stat.st_size, stat.st_mtime, now))
        indexed += 1
    placeholders = ",".join("?" * len(seen)) if seen else "''"
    connection.execute(f"DELETE FROM photos WHERE path NOT IN ({placeholders}) AND path NOT LIKE '99-Lixeira/%'", tuple(seen))
    connection.execute("DELETE FROM album_photos WHERE photo_id NOT IN (SELECT id FROM photos)")
    connection.execute("UPDATE albums SET cover_photo_id = NULL WHERE cover_photo_id NOT IN (SELECT id FROM photos)")
    connection.commit()
    migrate_legacy_albums(connection)
    connection.commit()
    return indexed


def main():
    APP.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB) as connection:
        init_db(connection)
        print(f"imagens indexadas: {scan(connection)}")
        total, dated, gps = connection.execute("""
            SELECT COUNT(*), SUM(capture_date IS NOT NULL), SUM(gps_lat IS NOT NULL AND gps_lon IS NOT NULL) FROM photos
        """).fetchone()
        print(f"total={total} com-data={dated or 0} com-gps={gps or 0}")


if __name__ == "__main__":
    main()
