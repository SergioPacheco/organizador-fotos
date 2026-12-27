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
    """)
    operation_columns = {row[1] for row in connection.execute("PRAGMA table_info(operations)")}
    if "action_id" not in operation_columns:
        connection.execute("ALTER TABLE operations ADD COLUMN action_id TEXT")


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
        row = connection.execute("SELECT original_path FROM photos WHERE path = ?", (relative,)).fetchone()
        original = row[0] if row else relative
        connection.execute("""
            INSERT INTO photos(path, original_path, filename, capture_date, gps_lat, gps_lon, width, height, size, mtime, indexed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
                filename=excluded.filename,
                capture_date=excluded.capture_date,
                gps_lat=excluded.gps_lat,
                gps_lon=excluded.gps_lon,
                width=excluded.width,
                height=excluded.height,
                size=excluded.size,
                mtime=excluded.mtime,
                indexed_at=excluded.indexed_at
        """, (relative, original, path.name, date, latitude, longitude, width, height, stat.st_size, stat.st_mtime, now))
        indexed += 1
    placeholders = ",".join("?" * len(seen)) if seen else "''"
    connection.execute(f"DELETE FROM photos WHERE path NOT IN ({placeholders}) AND path NOT LIKE '99-Lixeira/%'", tuple(seen))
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
