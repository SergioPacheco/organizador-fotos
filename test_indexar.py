import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from PIL import Image

import indexar


class IndexReconciliationTest(unittest.TestCase):
    def test_move_preserves_photo_id_and_album_membership(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original_root = indexar.ROOT
            indexar.ROOT = root
            try:
                photo = root / "2024" / "foto.jpg"
                photo.parent.mkdir(parents=True)
                Image.new("RGB", (8, 8), "red").save(photo)
                db_path = root / "catalogo.sqlite3"
                with sqlite3.connect(db_path) as db:
                    indexar.init_db(db)
                    indexar.scan(db)
                    photo_id = db.execute("SELECT id FROM photos WHERE path = ?", ("2024/foto.jpg",)).fetchone()[0]
                    now = datetime.now().isoformat(timespec="seconds")
                    db.execute("INSERT INTO albums(title, created_at, updated_at) VALUES (?, ?, ?)", ("Viagem", now, now))
                    album_id = db.execute("SELECT id FROM albums WHERE title = ?", ("Viagem",)).fetchone()[0]
                    db.execute("INSERT INTO album_photos VALUES (?, ?, ?, ?)", (album_id, photo_id, 0, now))
                    db.commit()

                    moved = root / "2024" / "renomeada.jpg"
                    photo.rename(moved)
                    indexar.scan(db)

                    row = db.execute("SELECT id, path FROM photos WHERE id = ?", (photo_id,)).fetchone()
                    self.assertEqual((photo_id, "2024/renomeada.jpg"), tuple(row))
                    self.assertEqual(1, db.execute("SELECT COUNT(*) FROM album_photos WHERE photo_id = ?", (photo_id,)).fetchone()[0])

                    moved.unlink()
                    indexar.scan(db)
                    self.assertIsNone(db.execute("SELECT id FROM photos WHERE id = ?", (photo_id,)).fetchone())
                    self.assertEqual(0, db.execute("SELECT COUNT(*) FROM album_photos WHERE photo_id = ?", (photo_id,)).fetchone()[0])
            finally:
                indexar.ROOT = original_root


if __name__ == "__main__":
    unittest.main()
