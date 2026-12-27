from __future__ import annotations

from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import mimetypes
import os
import re
import shutil
import sqlite3
import tempfile
import urllib.parse
import uuid

from PIL import Image, ImageOps

APP = Path(__file__).resolve().parent
ROOT = APP.parent
DB = APP / "catalogo.sqlite3"
STATIC = APP / "static"
THUMBS = APP / "thumbnails"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".rw2", ".cr2", ".nef", ".arw", ".dng"}


def connection():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db


def safe_relative(value: str) -> Path:
    path = (ROOT / value).resolve()
    if path != ROOT and ROOT not in path.parents:
        raise ValueError("caminho fora da biblioteca")
    return path


def safe_album(value: str) -> str:
    value = re.sub(r"[^\w\- ]+", "", value, flags=re.UNICODE).strip()
    value = re.sub(r"\s+", "-", value)
    if not value or value in {".", ".."}:
        raise ValueError("álbum inválido")
    return value[:120]


def safe_album_title(value: str) -> str:
    title = re.sub(r"[\\x00-\\x1f\\x7f]", "", str(value)).strip()
    if not title:
        raise ValueError("título do álbum inválido")
    return title[:120]


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def unique_target(directory: Path, filename: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    if not target.exists():
        return target
    stem, suffix = target.stem, target.suffix
    index = 2
    while True:
        candidate = directory / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def thumbnail_path(photo_id: int, source: Path) -> Path:
    target = THUMBS / f"{photo_id}.jpg"
    if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
        return target
    THUMBS.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail((420, 320))
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        image.save(target, "JPEG", quality=82, optimize=True)
    return target


def row_data(row, albums=None):
    return {
        "id": row["id"],
        "path": row["path"],
        "filename": row["filename"],
        "capture_date": row["capture_date"],
        "gps": bool(row["gps_lat"] is not None and row["gps_lon"] is not None),
        "width": row["width"],
        "height": row["height"],
        "size": row["size"],
        "version": int(row["mtime"] * 1000),
        "albums": albums or [],
        "thumbnail": f"/media/{row['id']}?thumb=1&v={int(row['mtime'] * 1000)}",
    }




def albums_by_photo(db, photo_ids):
    if not photo_ids:
        return {}
    placeholders = ",".join("?" for _ in photo_ids)
    rows = db.execute(
        f"SELECT ap.photo_id, a.id, a.title FROM album_photos ap JOIN albums a ON a.id = ap.album_id WHERE ap.photo_id IN ({placeholders}) ORDER BY a.title COLLATE NOCASE",
        tuple(photo_ids),
    ).fetchall()
    result = {}
    for row in rows:
        result.setdefault(row["photo_id"], []).append({"id": row["id"], "title": row["title"]})
    return result


class Handler(BaseHTTPRequestHandler):
    server_version = "OrganizadorFotos/1.0"

    def log_message(self, format, *args):
        pass

    def send_json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            return self.serve_static("index.html")
        if parsed.path.startswith("/static/"):
            return self.serve_static(parsed.path.removeprefix("/static/"))
        if parsed.path == "/api/photos":
            return self.api_photos(urllib.parse.parse_qs(parsed.query))
        if parsed.path == "/api/albums":
            return self.api_albums()
        if parsed.path.startswith("/api/albums/"):
            return self.api_album_detail(parsed.path.removeprefix("/api/albums/"))
        if parsed.path == "/api/folders":
            return self.api_folders()
        if parsed.path == "/api/stats":
            return self.api_stats()
        if parsed.path.startswith("/media/"):
            return self.serve_media(parsed.path.removeprefix("/media/"), urllib.parse.parse_qs(parsed.query))
        self.send_json({"error": "não encontrado"}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        try:
            if self.path == "/api/albums":
                return self.api_album_create(self.read_json())
            if self.path == "/api/albums/undo":
                return self.api_album_undo()
            if self.path.startswith("/api/albums/") and self.path.endswith("/photos"):
                album_id = self.path.removeprefix("/api/albums/").removesuffix("/photos").strip("/")
                return self.api_album_add_photos(album_id, self.read_json())
            if self.path == "/api/delete":
                return self.api_delete(self.read_json())
            if self.path == "/api/rotate":
                return self.api_rotate(self.read_json())
            if self.path == "/api/folder/create":
                return self.api_folder_create(self.read_json())
            if self.path == "/api/folder/rename":
                return self.api_folder_rename(self.read_json())
            if self.path == "/api/folder/move":
                return self.api_folder_move(self.read_json())
            if self.path == "/api/folder/delete":
                return self.api_folder_delete(self.read_json())
            if self.path == "/api/undo":
                return self.api_undo(self.read_json())
            if self.path == "/api/scan":
                from indexar import init_db, scan
                with connection() as db:
                    init_db(db)
                    count = scan(db)
                return self.send_json({"indexed": count})
        except (ValueError, FileNotFoundError) as error:
            return self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except Exception as error:
            return self.send_json({"error": f"erro interno: {error}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        self.send_json({"error": "não encontrado"}, HTTPStatus.NOT_FOUND)

    def do_PATCH(self):
        try:
            if self.path.startswith("/api/albums/") and self.path.endswith("/photos/order"):
                album_id = self.path.removeprefix("/api/albums/").removesuffix("/photos/order").strip("/")
                return self.api_album_reorder(album_id, self.read_json())
            if self.path.startswith("/api/albums/") and self.path.endswith("/cover"):
                album_id = self.path.removeprefix("/api/albums/").removesuffix("/cover").strip("/")
                return self.api_album_cover(album_id, self.read_json())
            if self.path.startswith("/api/albums/"):
                album_id = self.path.removeprefix("/api/albums/").strip("/")
                return self.api_album_update(album_id, self.read_json())
        except (ValueError, FileNotFoundError) as error:
            return self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except Exception as error:
            return self.send_json({"error": f"erro interno: {error}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        self.send_json({"error": "não encontrado"}, HTTPStatus.NOT_FOUND)

    def do_DELETE(self):
        try:
            if self.path.startswith("/api/albums/") and self.path.endswith("/photos"):
                album_id = self.path.removeprefix("/api/albums/").removesuffix("/photos").strip("/")
                return self.api_album_remove_photos(album_id, self.read_json())
            if self.path.startswith("/api/albums/"):
                album_id = self.path.removeprefix("/api/albums/").strip("/")
                return self.api_album_delete(album_id)
        except (ValueError, FileNotFoundError) as error:
            return self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except Exception as error:
            return self.send_json({"error": f"erro interno: {error}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        self.send_json({"error": "não encontrado"}, HTTPStatus.NOT_FOUND)

    def serve_static(self, relative):
        path = (STATIC / relative).resolve()
        if path != STATIC and STATIC not in path.parents or not path.is_file():
            return self.send_json({"error": "não encontrado"}, HTTPStatus.NOT_FOUND)
        content = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def serve_media(self, raw_id, query):
        try:
            photo_id = int(raw_id)
        except ValueError:
            return self.send_json({"error": "id inválido"}, HTTPStatus.BAD_REQUEST)
        with connection() as db:
            row = db.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
        if not row:
            return self.send_json({"error": "foto não encontrada"}, HTTPStatus.NOT_FOUND)
        source = safe_relative(row["path"])
        if not source.is_file():
            return self.send_json({"error": "arquivo não encontrado"}, HTTPStatus.NOT_FOUND)
        try:
            media = thumbnail_path(photo_id, source) if query.get("thumb") == ["1"] else source
            content_type = "image/jpeg" if query.get("thumb") == ["1"] else mimetypes.guess_type(source.name)[0] or "application/octet-stream"
            content = media.read_bytes()
        except Exception as error:
            return self.send_json({"error": f"não foi possível abrir a imagem: {error}"}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        self.send_response(HTTPStatus.OK)
        self.send_header("Cache-Control", "public, max-age=86400")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def api_photos(self, params):
        limit = min(max(int(params.get("limit", [60])[0]), 1), 200)
        offset = max(int(params.get("offset", [0])[0]), 0)
        query = params.get("q", [""])[0].strip()
        status = params.get("status", ["all"])[0]
        album_status = params.get("album_status", ["all"])[0]
        album = params.get("album", [""])[0]
        folder = params.get("folder", [""])[0]
        clauses, values = ["path NOT LIKE '99-Lixeira/%'"], []
        if query:
            clauses.append("(filename LIKE ? ESCAPE '\\' OR path LIKE ? ESCAPE '\\' OR original_path LIKE ? ESCAPE '\\')")
            pattern = f"%{escape_like(query)}%"
            values.extend([pattern, pattern, pattern])
        if status == "dated":
            clauses.append("capture_date IS NOT NULL")
        elif status == "undated":
            clauses.append("capture_date IS NULL")
        if album_status == "with-album":
            clauses.append("EXISTS (SELECT 1 FROM album_photos WHERE album_photos.photo_id = photos.id)")
        elif album_status == "without-album":
            clauses.append("NOT EXISTS (SELECT 1 FROM album_photos WHERE album_photos.photo_id = photos.id)")
        if album:
            try:
                album_id = int(album)
            except ValueError:
                album_id = None
            if album_id:
                clauses.append("id IN (SELECT photo_id FROM album_photos WHERE album_id = ?)")
                values.append(album_id)
            else:
                clauses.append("id IN (SELECT ap.photo_id FROM album_photos ap JOIN albums a ON a.id = ap.album_id WHERE a.title = ?)")
                values.append(album)
        if folder:
            relative = Path(folder)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("filtro de pasta inválido")
            prefix = "/".join(relative.parts)
            escaped_prefix = escape_like(prefix)
            clauses.append("(path = ? OR path LIKE ? ESCAPE '\\')")
            values.extend([prefix, f"{escaped_prefix}/%"])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with connection() as db:
            rows = db.execute(f"SELECT * FROM photos {where} ORDER BY COALESCE(capture_date, '9999') DESC, path LIMIT ? OFFSET ?", (*values, limit, offset)).fetchall()
            total = db.execute(f"SELECT COUNT(*) FROM photos {where}", values).fetchone()[0]
            memberships = albums_by_photo(db, [row["id"] for row in rows])
        self.send_json({"items": [row_data(row, memberships.get(row["id"], [])) for row in rows], "total": total, "offset": offset, "limit": limit})

    def album_id(self, value):
        try:
            album_id = int(value)
        except (TypeError, ValueError):
            raise ValueError("álbum inválido")
        if album_id <= 0:
            raise ValueError("álbum inválido")
        return album_id

    def album_state(self, db, album_id):
        album = db.execute("SELECT * FROM albums WHERE id = ?", (album_id,)).fetchone()
        if not album:
            return {"exists": False}
        photos = db.execute("SELECT photo_id FROM album_photos WHERE album_id = ? ORDER BY position, photo_id", (album_id,)).fetchall()
        return {
            "exists": True,
            "id": album["id"],
            "title": album["title"],
            "cover_photo_id": album["cover_photo_id"],
            "created_at": album["created_at"],
            "updated_at": album["updated_at"],
            "photo_ids": [row[0] for row in photos],
        }

    def record_album_state(self, db, album_id, action_id):
        state = self.album_state(db, album_id)
        db.execute(
            "INSERT INTO album_operations(action_id, album_id, state_json, created_at) VALUES (?, ?, ?, ?)",
            (action_id, album_id, json.dumps(state, ensure_ascii=False), datetime.now().isoformat(timespec="seconds")),
        )

    def album_data(self, db, album):
        count = db.execute(
            "SELECT COUNT(*) FROM album_photos ap JOIN photos p ON p.id = ap.photo_id "
            "WHERE ap.album_id = ? AND p.path NOT LIKE '99-Lixeira/%'",
            (album["id"],),
        ).fetchone()[0]
        cover = None
        if album["cover_photo_id"]:
            cover = db.execute(
                "SELECT p.* FROM photos p JOIN album_photos ap ON ap.photo_id = p.id "
                "WHERE ap.album_id = ? AND p.id = ? AND p.path NOT LIKE '99-Lixeira/%'",
                (album["id"], album["cover_photo_id"]),
            ).fetchone()
        if not cover:
            cover = db.execute(
                "SELECT p.* FROM photos p JOIN album_photos ap ON ap.photo_id = p.id "
                "WHERE ap.album_id = ? AND p.path NOT LIKE '99-Lixeira/%' ORDER BY ap.position LIMIT 1",
                (album["id"],),
            ).fetchone()
        return {
            "id": album["id"],
            "title": album["title"],
            "name": album["title"],
            "count": count,
            "cover_photo_id": cover["id"] if cover else None,
            "cover_thumbnail": row_data(cover)["thumbnail"] if cover else None,
            "created_at": album["created_at"],
            "updated_at": album["updated_at"],
        }

    def api_albums(self):
        with connection() as db:
            albums = db.execute("SELECT * FROM albums ORDER BY title COLLATE NOCASE").fetchall()
            self.send_json([self.album_data(db, album) for album in albums])

    def api_album_detail(self, raw_id):
        album_id = self.album_id(raw_id)
        with connection() as db:
            album = db.execute("SELECT * FROM albums WHERE id = ?", (album_id,)).fetchone()
            if not album:
                raise ValueError("álbum não encontrado")
            photos = db.execute(
                "SELECT p.* FROM photos p JOIN album_photos ap ON ap.photo_id = p.id "
                "WHERE ap.album_id = ? AND p.path NOT LIKE '99-Lixeira/%' ORDER BY ap.position, p.id",
                (album_id,),
            ).fetchall()
            memberships = albums_by_photo(db, [photo["id"] for photo in photos])
            self.send_json({"album": self.album_data(db, album), "items": [row_data(photo, memberships.get(photo["id"], [])) for photo in photos]})

    def api_album_create(self, payload):
        title = safe_album_title(payload.get("title", ""))
        photo_ids = [int(value) for value in payload.get("photo_ids", [])]
        action_id = uuid.uuid4().hex
        now = datetime.now().isoformat(timespec="seconds")
        with connection() as db:
            if db.execute("SELECT 1 FROM albums WHERE title = ?", (title,)).fetchone():
                raise ValueError("o álbum já existe")
            db.execute("INSERT INTO albums(title, created_at, updated_at) VALUES (?, ?, ?)", (title, now, now))
            album_id = db.execute("SELECT id FROM albums WHERE title = ?", (title,)).fetchone()[0]
            db.execute("INSERT INTO album_operations(action_id, album_id, state_json, created_at) VALUES (?, ?, ?, ?)", (action_id, album_id, json.dumps({"exists": False, "id": album_id}), now))
            self.add_album_photos(db, album_id, photo_ids, now)
            self.update_album_timestamp(db, album_id, now)
            album = db.execute("SELECT * FROM albums WHERE id = ?", (album_id,)).fetchone()
            db.commit()
            self.send_json({"album": self.album_data(db, album), "action_id": action_id})

    def add_album_photos(self, db, album_id, photo_ids, now):
        existing = {row[0] for row in db.execute("SELECT photo_id FROM album_photos WHERE album_id = ?", (album_id,)).fetchall()}
        position = db.execute("SELECT COALESCE(MAX(position), -1) FROM album_photos WHERE album_id = ?", (album_id,)).fetchone()[0] + 1
        for photo_id in dict.fromkeys(photo_ids):
            if photo_id in existing:
                continue
            photo = db.execute("SELECT id FROM photos WHERE id = ? AND path NOT LIKE '99-Lixeira/%'", (photo_id,)).fetchone()
            if not photo:
                continue
            db.execute("INSERT INTO album_photos(album_id, photo_id, position, added_at) VALUES (?, ?, ?, ?)", (album_id, photo_id, position, now))
            position += 1

    def update_album_timestamp(self, db, album_id, timestamp):
        db.execute("UPDATE albums SET updated_at = ? WHERE id = ?", (timestamp, album_id))

    def api_album_add_photos(self, raw_id, payload):
        album_id = self.album_id(raw_id)
        photo_ids = [int(value) for value in payload.get("photo_ids", [])]
        action_id = uuid.uuid4().hex
        now = datetime.now().isoformat(timespec="seconds")
        with connection() as db:
            if not db.execute("SELECT 1 FROM albums WHERE id = ?", (album_id,)).fetchone():
                raise ValueError("álbum não encontrado")
            self.record_album_state(db, album_id, action_id)
            self.add_album_photos(db, album_id, photo_ids, now)
            self.update_album_timestamp(db, album_id, now)
            db.commit()
            self.send_json({"added": photo_ids, "action_id": action_id})

    def api_album_remove_photos(self, raw_id, payload):
        album_id = self.album_id(raw_id)
        photo_ids = [int(value) for value in payload.get("photo_ids", [])]
        action_id = uuid.uuid4().hex
        now = datetime.now().isoformat(timespec="seconds")
        with connection() as db:
            album = db.execute("SELECT * FROM albums WHERE id = ?", (album_id,)).fetchone()
            if not album:
                raise ValueError("álbum não encontrado")
            self.record_album_state(db, album_id, action_id)
            db.executemany("DELETE FROM album_photos WHERE album_id = ? AND photo_id = ?", ((album_id, photo_id) for photo_id in photo_ids))
            remaining = db.execute("SELECT photo_id FROM album_photos WHERE album_id = ? ORDER BY position LIMIT 1", (album_id,)).fetchone()
            if album["cover_photo_id"] in photo_ids:
                db.execute("UPDATE albums SET cover_photo_id = ? WHERE id = ?", (remaining[0] if remaining else None, album_id))
            self.update_album_timestamp(db, album_id, now)
            db.commit()
            self.send_json({"removed": photo_ids, "action_id": action_id})

    def api_album_update(self, raw_id, payload):
        album_id = self.album_id(raw_id)
        title = safe_album_title(payload.get("title", ""))
        action_id = uuid.uuid4().hex
        now = datetime.now().isoformat(timespec="seconds")
        with connection() as db:
            if not db.execute("SELECT 1 FROM albums WHERE id = ?", (album_id,)).fetchone():
                raise ValueError("álbum não encontrado")
            if db.execute("SELECT 1 FROM albums WHERE title = ? AND id <> ?", (title, album_id)).fetchone():
                raise ValueError("o álbum já existe")
            self.record_album_state(db, album_id, action_id)
            db.execute("UPDATE albums SET title = ?, updated_at = ? WHERE id = ?", (title, now, album_id))
            db.commit()
            self.send_json({"updated": True, "action_id": action_id})

    def api_album_cover(self, raw_id, payload):
        album_id = self.album_id(raw_id)
        photo_id = int(payload.get("photo_id"))
        action_id = uuid.uuid4().hex
        now = datetime.now().isoformat(timespec="seconds")
        with connection() as db:
            if not db.execute("SELECT 1 FROM albums WHERE id = ?", (album_id,)).fetchone():
                raise ValueError("álbum não encontrado")
            if not db.execute("SELECT 1 FROM album_photos WHERE album_id = ? AND photo_id = ?", (album_id, photo_id)).fetchone():
                raise ValueError("a foto não pertence ao álbum")
            self.record_album_state(db, album_id, action_id)
            db.execute("UPDATE albums SET cover_photo_id = ?, updated_at = ? WHERE id = ?", (photo_id, now, album_id))
            db.commit()
            self.send_json({"updated": True, "action_id": action_id})

    def api_album_reorder(self, raw_id, payload):
        album_id = self.album_id(raw_id)
        photo_ids = [int(value) for value in payload.get("photo_ids", [])]
        action_id = uuid.uuid4().hex
        now = datetime.now().isoformat(timespec="seconds")
        with connection() as db:
            if not db.execute("SELECT 1 FROM albums WHERE id = ?", (album_id,)).fetchone():
                raise ValueError("álbum não encontrado")
            current = [row[0] for row in db.execute("SELECT photo_id FROM album_photos WHERE album_id = ? ORDER BY position, photo_id", (album_id,)).fetchall()]
            if "photo_id" in payload:
                photo_id = int(payload["photo_id"])
                before_id = payload.get("before_id")
                if photo_id not in current or (before_id is not None and int(before_id) not in current):
                    raise ValueError("a foto não pertence ao álbum")
                current.remove(photo_id)
                if before_id is None:
                    current.append(photo_id)
                else:
                    current.insert(current.index(int(before_id)), photo_id)
            elif len(current) != len(photo_ids) or set(current) != set(photo_ids):
                raise ValueError("a ordenação do álbum está desatualizada")
            self.record_album_state(db, album_id, action_id)
            for position, photo_id in enumerate(current):
                db.execute("UPDATE album_photos SET position = ? WHERE album_id = ? AND photo_id = ?", (position, album_id, photo_id))
            self.update_album_timestamp(db, album_id, now)
            db.commit()
            self.send_json({"updated": True, "action_id": action_id})

    def api_album_delete(self, raw_id):
        album_id = self.album_id(raw_id)
        action_id = uuid.uuid4().hex
        with connection() as db:
            if not db.execute("SELECT 1 FROM albums WHERE id = ?", (album_id,)).fetchone():
                raise ValueError("álbum não encontrado")
            self.record_album_state(db, album_id, action_id)
            db.execute("DELETE FROM album_photos WHERE album_id = ?", (album_id,))
            db.execute("DELETE FROM albums WHERE id = ?", (album_id,))
            db.commit()
            self.send_json({"deleted": True, "action_id": action_id})

    def restore_album_state(self, db, state):
        album_id = state["id"]
        db.execute("DELETE FROM album_photos WHERE album_id = ?", (album_id,))
        db.execute("DELETE FROM albums WHERE id = ?", (album_id,))
        if not state.get("exists"):
            return
        db.execute(
            "INSERT INTO albums(id, title, cover_photo_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (album_id, state["title"], state["cover_photo_id"], state["created_at"], state["updated_at"]),
        )
        now = datetime.now().isoformat(timespec="seconds")
        for position, photo_id in enumerate(state["photo_ids"]):
            db.execute("INSERT INTO album_photos(album_id, photo_id, position, added_at) VALUES (?, ?, ?, ?)", (album_id, photo_id, position, now))

    def api_album_undo(self):
        with connection() as db:
            operation = db.execute("SELECT * FROM album_operations ORDER BY id DESC LIMIT 1").fetchone()
            if not operation:
                raise ValueError("nenhuma alteração de álbum para desfazer")
            self.restore_album_state(db, json.loads(operation["state_json"]))
            db.execute("DELETE FROM album_operations WHERE id = ?", (operation["id"],))
            db.commit()
            self.send_json({"undone": True, "album_id": operation["album_id"]})

    def api_folders(self):
        nodes = {"": {"name": "Pictures", "target": "", "count": 0, "children": {}}}

        def ensure_folder(parts):
            parent = nodes[""]
            current = []
            for part in parts:
                current.append(part)
                target = "/".join(current)
                if target not in nodes:
                    nodes[target] = {"name": part, "target": target, "count": 0, "children": {}}
                parent["children"][part] = nodes[target]
                parent = nodes[target]
            return parent

        with connection() as db:
            paths = db.execute("SELECT path FROM photos WHERE path NOT LIKE '99-Lixeira/%'").fetchall()
        for row in paths:
            parts = Path(row["path"]).parts
            if not parts:
                continue
            nodes[""]["count"] += 1
            parent = ensure_folder(parts[:-1])
            current = []
            for part in parts[:-1]:
                current.append(part)
                nodes["/".join(current)]["count"] += 1

        album_root = ROOT / "02-Albuns-tematicos"
        if album_root.is_dir():
            for directory in album_root.iterdir():
                if directory.is_dir():
                    ensure_folder(("02-Albuns-tematicos", directory.name))

        def serialize(node):
            children = [serialize(child) for child in sorted(node["children"].values(), key=lambda item: item["name"].casefold())]
            return {"name": node["name"], "target": node["target"], "count": node["count"], "children": children}
        self.send_json(serialize(nodes[""]))

    def api_stats(self):
        with connection() as db:
            total, dated, gps = db.execute("SELECT COUNT(*), SUM(capture_date IS NOT NULL), SUM(gps_lat IS NOT NULL AND gps_lon IS NOT NULL) FROM photos WHERE path NOT LIKE '99-Lixeira/%'").fetchone()
        self.send_json({"total": total, "dated": dated or 0, "gps": gps or 0})

    def target_folder(self, value: str) -> Path:
        relative = Path(value)
        if not relative.parts or relative.is_absolute() or ".." in relative.parts:
            raise ValueError("pasta de destino inválida")
        if relative.parts[0] in {"organizador-fotos", "_Duplicados"}:
            raise ValueError("pasta protegida")
        target = safe_relative(str(relative))
        if target.exists() and target.is_dir():
            return target
        if relative.parts[0] == "02-Albuns-tematicos" and len(relative.parts) == 2:
            return target
        raise ValueError("pasta de destino inexistente")

    def move_ids(self, ids, target_dir):
        if not ids:
            raise ValueError("selecione ao menos uma foto")
        action_id = uuid.uuid4().hex
        moved = []
        try:
            with connection() as db:
                rows = []
                for photo_id in ids:
                    row = db.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
                    if not row:
                        continue
                    source = safe_relative(row["path"])
                    if not source.is_file():
                        continue
                    rows.append((photo_id, row, source))
                if not rows:
                    raise ValueError("nenhuma foto disponível para movimentar")
                for photo_id, row, source in rows:
                    target = unique_target(target_dir, source.name)
                    shutil.move(str(source), str(target))
                    old_path, new_path = row["path"], str(target.relative_to(ROOT))
                    moved.append((source, target))
                    db.execute("UPDATE photos SET path = ?, filename = ?, mtime = ? WHERE id = ?", (new_path, target.name, target.stat().st_mtime, photo_id))
                    db.execute(
                        "INSERT INTO operations(action_id, photo_id, old_path, new_path, created_at) VALUES (?, ?, ?, ?, ?)",
                        (action_id, photo_id, old_path, new_path, datetime.now().isoformat(timespec="seconds")),
                    )
                db.commit()
        except Exception:
            for source, target in reversed(moved):
                if target.is_file() and not source.exists():
                    shutil.move(str(target), str(source))
            raise
        return [{"id": photo_id, "path": str(target.relative_to(ROOT))} for (photo_id, _, _), (_, target) in zip(rows, moved)], action_id

    def api_move(self, payload):
        ids = [int(value) for value in payload.get("ids", [])]
        target = payload.get("target")
        if target:
            target_dir = self.target_folder(target)
        else:
            album = safe_album(payload.get("album", ""))
            target_dir = ROOT / "02-Albuns-tematicos" / album
        results, action_id = self.move_ids(ids, target_dir)
        self.send_json({"moved": results, "action_id": action_id})

    def api_delete(self, payload):
        ids = [int(value) for value in payload.get("ids", [])]
        results, action_id = self.move_ids(ids, ROOT / "99-Lixeira")
        self.send_json({"deleted": results, "reversible": True, "action_id": action_id})

    def folder_source(self, value: str) -> Path:
        source = self.target_folder(value)
        relative = source.relative_to(ROOT)
        if not source.is_dir() or not relative.parts:
            raise ValueError("pasta de origem inválida")
        if relative.parts[0] in {"organizador-fotos", "_Duplicados"}:
            raise ValueError("pasta protegida")
        return source

    def update_folder_prefix(self, db, old_path: str, new_path: str):
        escaped_old_path = escape_like(old_path)
        rows = db.execute("SELECT id, path, original_path FROM photos WHERE path = ? OR path LIKE ? ESCAPE '\\'", (old_path, f"{escaped_old_path}/%")).fetchall()
        for row in rows:
            new_photo_path = new_path + row["path"][len(old_path):]
            original = row["original_path"]
            if original == old_path or original.startswith(f"{old_path}/"):
                original = new_path + original[len(old_path):]
            db.execute("UPDATE photos SET path = ?, original_path = ? WHERE id = ?", (new_photo_path, original, row["id"]))
        operations = db.execute(
            "SELECT id, old_path, new_path FROM operations "
            "WHERE old_path = ? OR old_path LIKE ? ESCAPE '\\' "
            "OR new_path = ? OR new_path LIKE ? ESCAPE '\\'",
            (old_path, f"{escaped_old_path}/%", old_path, f"{escaped_old_path}/%"),
        ).fetchall()
        for operation in operations:
            old_operation = operation["old_path"]
            new_operation = operation["new_path"]
            if old_operation == old_path or old_operation.startswith(f"{old_path}/"):
                old_operation = new_path + old_operation[len(old_path):]
            if new_operation == old_path or new_operation.startswith(f"{old_path}/"):
                new_operation = new_path + new_operation[len(old_path):]
            db.execute("UPDATE operations SET old_path = ?, new_path = ? WHERE id = ?", (old_operation, new_operation, operation["id"]))

    def move_folder_and_update(self, source, target, old_path, new_path):
        shutil.move(str(source), str(target))
        try:
            with connection() as db:
                self.update_folder_prefix(db, old_path, new_path)
                db.commit()
        except Exception:
            if target.exists() and not source.exists():
                shutil.move(str(target), str(source))
            raise

    def api_folder_create(self, payload):
        parent = self.target_folder(payload.get("parent", "02-Albuns-tematicos"))
        name = safe_album(payload.get("name", ""))
        target = parent / name
        if target.exists():
            raise ValueError("a pasta já existe")
        target.mkdir(parents=True)
        self.send_json({"created": str(target.relative_to(ROOT))})

    def api_folder_rename(self, payload):
        source = self.folder_source(payload.get("source", ""))
        name = safe_album(payload.get("name", ""))
        target = source.parent / name
        if target.exists():
            raise ValueError("a pasta já existe")
        old_path = str(source.relative_to(ROOT))
        new_path = str(target.relative_to(ROOT))
        self.move_folder_and_update(source, target, old_path, new_path)
        self.send_json({"renamed": new_path})

    def api_folder_move(self, payload):
        source = self.folder_source(payload.get("source", ""))
        parent = self.target_folder(payload.get("parent", ""))
        if source == parent or source in parent.parents:
            raise ValueError("não é possível mover uma pasta para dentro dela mesma")
        target = parent / source.name
        if target.exists():
            raise ValueError("a pasta já existe no destino")
        old_path = str(source.relative_to(ROOT))
        new_path = str(target.relative_to(ROOT))
        self.move_folder_and_update(source, target, old_path, new_path)
        self.send_json({"moved": new_path})

    def api_folder_delete(self, payload):
        source = self.folder_source(payload.get("source", ""))
        target_parent = ROOT / "99-Lixeira" / "Pastas"
        target = unique_target(target_parent, source.name)
        old_path = str(source.relative_to(ROOT))
        new_path = str(target.relative_to(ROOT))
        self.move_folder_and_update(source, target, old_path, new_path)
        self.send_json({"deleted": new_path, "reversible": True})

    def api_rotate(self, payload):
        photo_id = int(payload.get("id"))
        degrees = int(payload.get("degrees"))
        if degrees not in {-90, 90, 180}:
            raise ValueError("rotação deve ser -90, 90 ou 180 graus")
        with connection() as db:
            row = db.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
            if not row:
                raise ValueError("foto não encontrada")
            source = safe_relative(row["path"])
            if not source.is_file():
                raise ValueError("arquivo não encontrado")
            if source.suffix.casefold() not in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}:
                raise ValueError("formato não suportado para rotação")
            backup_dir = APP / "backups-rotacao"
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / f"{photo_id}-{source.name}"
            if not backup.exists():
                shutil.copy2(source, backup)
            with Image.open(source) as image:
                if getattr(image, "n_frames", 1) > 1:
                    raise ValueError("imagem animada não pode ser rotacionada por esta tela")
                rotated = ImageOps.exif_transpose(image).rotate(degrees, expand=True)
                exif = rotated.getexif()
                exif[274] = 1
                suffix = source.suffix.casefold()
                save_kwargs = {"exif": exif.tobytes()}
                if suffix in {".jpg", ".jpeg"}:
                    if rotated.mode not in {"RGB", "L"}:
                        rotated = rotated.convert("RGB")
                    save_kwargs.update({"quality": 95, "optimize": True})
                with tempfile.NamedTemporaryFile(dir=source.parent, suffix=source.suffix, delete=False) as temporary:
                    temporary_path = Path(temporary.name)
                try:
                    rotated.save(temporary_path, format=image.format or suffix.lstrip("."), **save_kwargs)
                    os.replace(temporary_path, source)
                finally:
                    if temporary_path.exists():
                        temporary_path.unlink()
            stat = source.stat()
            db.execute("UPDATE photos SET width = ?, height = ?, size = ?, mtime = ? WHERE id = ?", (rotated.width, rotated.height, stat.st_size, stat.st_mtime, photo_id))
            db.execute("INSERT INTO rotations(photo_id, backup_path, degrees, created_at) VALUES (?, ?, ?, ?)", (photo_id, str(backup.relative_to(ROOT)), degrees, datetime.now().isoformat(timespec="seconds")))
            db.commit()
        thumb = THUMBS / f"{photo_id}.jpg"
        if thumb.exists():
            thumb.unlink()
        self.send_json({"rotated": True, "id": photo_id, "degrees": degrees, "version": int(stat.st_mtime * 1000)})

    def api_undo(self, payload):
        action_id = payload.get("action_id")
        moved = []
        try:
            with connection() as db:
                if action_id:
                    operations = db.execute("SELECT * FROM operations WHERE action_id = ? ORDER BY id DESC", (action_id,)).fetchall()
                else:
                    latest = db.execute("SELECT action_id FROM operations ORDER BY id DESC LIMIT 1").fetchone()
                    if latest and latest["action_id"]:
                        operations = db.execute("SELECT * FROM operations WHERE action_id = ? ORDER BY id DESC", (latest["action_id"],)).fetchall()
                    else:
                        operation = db.execute("SELECT * FROM operations ORDER BY id DESC LIMIT 1").fetchone()
                        operations = [operation] if operation else []
                if not operations:
                    raise ValueError("nenhuma movimentação para desfazer")
                for operation in operations:
                    current = safe_relative(operation["new_path"])
                    original = safe_relative(operation["old_path"])
                    if not current.is_file():
                        raise ValueError("arquivo da movimentação não encontrado")
                    if original.exists():
                        raise ValueError("o caminho original já está ocupado")
                    moved.append((current, original))
                for current, original in moved:
                    original.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(current), str(original))
                for operation in operations:
                    original = safe_relative(operation["old_path"])
                    db.execute("UPDATE photos SET path = ?, filename = ?, mtime = ? WHERE id = ?", (operation["old_path"], original.name, original.stat().st_mtime, operation["photo_id"]))
                    db.execute("DELETE FROM operations WHERE id = ?", (operation["id"],))
                db.commit()
        except Exception:
            for current, original in reversed(moved):
                if original.is_file() and not current.exists():
                    shutil.move(str(original), str(current))
            raise
        self.send_json({"undone": len(operations), "ids": [operation["photo_id"] for operation in operations]})


def main():
    from indexar import init_db, migrate_legacy_albums
    APP.mkdir(parents=True, exist_ok=True)
    new_db = not DB.exists()
    with connection() as db:
        init_db(db)
        if new_db:
            from indexar import scan
            scan(db)
        else:
            migrate_legacy_albums(db)
            db.commit()
    port = int(os.environ.get("PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Organizador de fotos: http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
