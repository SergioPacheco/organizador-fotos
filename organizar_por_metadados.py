from __future__ import annotations

from datetime import datetime
from pathlib import Path
import csv
import re
import shutil

from PIL import Image, ExifTags

ROOT = Path(__file__).resolve().parent.parent
DATE_ROOT = ROOT / "01-Mestre-por-data"
NO_DATE_ROOT = ROOT / "90-Sem-metadado"
APP_ROOT = ROOT / "organizador-fotos"
QUARANTINE = ROOT / "_Duplicados"
EXCLUDED = {"_Duplicados", "organizador-fotos", "99-Lixeira"}
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp",
    ".rw2", ".cr2", ".nef", ".arw", ".dng",
}
DATE_TAGS = (36867, 36868, 306)


def parse_date(exif) -> str | None:
    for tag in DATE_TAGS:
        value = exif.get(tag)
        if not value:
            continue
        try:
            return datetime.strptime(str(value)[:19], "%Y:%m:%d %H:%M:%S").strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def safe_name(value: str) -> str:
    return re.sub(r"[\\/:*?\"<>|]+", "_", value).strip() or "sem-nome"


def destination_for(source: Path, capture_date: str | None) -> Path:
    if capture_date:
        base = DATE_ROOT / capture_date[:4] / capture_date
    else:
        relative = source.relative_to(ROOT)
        source_group = safe_name(relative.parts[0] if relative.parts else "origem-desconhecida")
        base = NO_DATE_ROOT / source_group
    name = source.name
    if "Importados" in source.parts:
        source_parts = source.relative_to(ROOT).parts
        if len(source_parts) >= 3:
            name = safe_name("__".join(source_parts[-2:]))
    return base / name


def unique_target(target: Path) -> Path:
    if not target.exists():
        return target
    stem, suffix = target.stem, target.suffix
    index = 2
    while True:
        candidate = target.with_name(f"{stem} ({index}){suffix}")
        if not candidate.exists():
            return candidate
        index += 1


def main() -> None:
    candidates = [
        path for path in ROOT.rglob("*")
        if path.is_file()
        and path.suffix.casefold() in IMAGE_EXTENSIONS
        and not any(part in EXCLUDED for part in path.relative_to(ROOT).parts)
        and DATE_ROOT not in path.parents
        and NO_DATE_ROOT not in path.parents
    ]
    log_path = APP_ROOT / "organizacao.csv"
    APP_ROOT.mkdir(parents=True, exist_ok=True)
    moved = 0
    no_date = 0
    unreadable = 0
    with log_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["origem", "destino", "data_exif", "status"])
        writer.writeheader()
        for source in sorted(candidates):
            capture_date = None
            try:
                with Image.open(source) as image:
                    capture_date = parse_date(image.getexif())
            except Exception:
                unreadable += 1
            target = unique_target(destination_for(source, capture_date))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
            moved += 1
            if capture_date is None:
                no_date += 1
            writer.writerow({
                "origem": str(source.relative_to(ROOT)),
                "destino": str(target.relative_to(ROOT)),
                "data_exif": capture_date or "",
                "status": "sem-data" if capture_date is None else "organizado",
            })
    for directory in sorted(ROOT.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        if directory.is_dir() and directory not in {ROOT, APP_ROOT, QUARANTINE}:
            try:
                directory.rmdir()
            except OSError:
                pass
    print(f"imagens organizadas: {moved}")
    print(f"sem data EXIF: {no_date}")
    print(f"não lidas pelo Pillow: {unreadable}")
    print(f"log: {log_path}")


if __name__ == "__main__":
    main()
