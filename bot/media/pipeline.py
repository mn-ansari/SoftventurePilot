from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from typing import Any, BinaryIO

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from bot.core.db import connect, uid

SIZES = {
    "original": None,
    "square": (1080, 1080),
    "portrait": (1080, 1350),
    "vertical": (1080, 1920),
}
MAX_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(250 * 1024**2)))
MAX_PIXELS = int(os.getenv("MAX_MEDIA_PIXELS", "40000000"))
MAX_SECONDS = int(os.getenv("MAX_VIDEO_SECONDS", "180"))


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(args: list[str]) -> bytes:
    try:
        return subprocess.run(
            args, check=True, capture_output=True, timeout=180, stdin=subprocess.DEVNULL
        ).stdout
    except FileNotFoundError:
        raise HTTPException(503, "Install FFmpeg and FFprobe to prepare video.") from None
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise HTTPException(422, "Video decoding or rendering failed.") from None


def dimensions(width: int, height: int) -> None:
    if min(width, height) < 1 or width * height > MAX_PIXELS:
        raise HTTPException(422, "Image dimensions exceed the local limit.")


def inspect(path: Path) -> tuple[str, int, int, int | None]:
    with path.open("rb") as stream:
        signature = stream.read(16)
    if signature.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        try:
            with Image.open(path, formats=["JPEG", "PNG"]) as im:
                dimensions(*im.size)
                if getattr(im, "n_frames", 1) != 1:
                    raise HTTPException(422, "Choose a still JPEG or PNG.")
                im.verify()
            with Image.open(path) as im:
                oriented = ImageOps.exif_transpose(im)
                return Image.MIME[im.format or ""], *oriented.size, None
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise HTTPException(422, "Unreadable image.") from None
    if signature[4:8] != b"ftyp":
        raise HTTPException(422, "Choose a JPEG, PNG or MP4 file.")
    info = json.loads(
        run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    video = next(
        (
            s
            for s in info["streams"]
            if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if not video or video["codec_name"] not in {"h264", "mpeg4", "hevc", "av1"}:
        raise HTTPException(422, "Unsupported video codec or missing video stream.")
    try:
        width, height = int(video["width"]), int(video["height"])
        dimensions(width, height)
        duration = round(float(info["format"]["duration"]) * 1000)
        rotation = next(
            (int(s["rotation"]) for s in video.get("side_data_list", []) if "rotation" in s), 0
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        raise HTTPException(422, "Invalid video metadata.") from None
    if not 0 < duration <= MAX_SECONDS * 1000:
        raise HTTPException(422, "Video duration exceeds the local limit.")
    if rotation % 180:
        width, height = height, width
    return "video/mp4", width, height, duration


def render(source: Path, dest: Path, mime: str, variant: str) -> None:
    size = SIZES[variant]
    if mime.startswith("image/"):
        with Image.open(source) as im:
            rgba = ImageOps.exif_transpose(im).convert("RGBA")
            canvas = Image.new("RGB", rgba.size, "white")
            canvas.paste(rgba, mask=rgba.getchannel("A"))
            if size:
                canvas = ImageOps.pad(canvas, size, color="white")
            canvas.save(dest, format="JPEG", quality=92)
        return
    vf = "pad=ceil(iw/2)*2:ceil(ih/2)*2"
    if size:
        w, h = size
        vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-threads",
            "2",
            "-f",
            "mov",
            "-i",
            str(source),
            "-map",
            "0:V:0",
            "-map",
            "0:a:0?",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-vf",
            vf + ",setsar=1",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-t",
            str(MAX_SECONDS),
            "-movflags",
            "+faststart",
            "-f",
            "mp4",
            str(dest),
        ]
    )


def metadata(row: sqlite3.Row) -> dict[str, Any]:
    return {
        key: row[key]
        for key in ("id", "mime", "bytes", "width", "height", "duration_ms", "sha256", "variant")
    }


def persist(
    db: sqlite3.Connection,
    root: Path,
    path: Path,
    info: tuple[str, int, int, int | None],
    variant: str,
    original: str | None,
) -> sqlite3.Row:
    sha = digest(path)
    existing = db.execute(
        "SELECT * FROM assets WHERE sha256=? AND variant=? AND original_id IS ?",
        (sha, variant, original),
    ).fetchone()
    size = path.stat().st_size
    if size > MAX_BYTES:
        raise HTTPException(413, "Rendered media exceeds the file limit.")
    final = root / "media" / sha
    if not final.is_file() or digest(final) != sha:
        path.replace(final)
    if existing:
        return existing
    asset = uid()
    mime, width, height, duration = info
    db.execute(
        "INSERT INTO assets VALUES (?,?,?,?,?,?,?,?,?,?)",
        (asset, sha, sha, mime, size, width, height, duration, original, variant),
    )
    return db.execute("SELECT * FROM assets WHERE id=?", (asset,)).fetchone()


def reserve(root: Path) -> None:
    if shutil.disk_usage(root).free < 2 * MAX_BYTES:
        raise HTTPException(507, "Free disk space before preparing media.")


def receive(root: Path, stream: BinaryIO) -> dict[str, Any]:
    folder = root / "media"
    folder.mkdir(exist_ok=True)
    reserve(root)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        source = Path(temp) / "upload"
        with source.open("wb") as dest:
            while chunk := stream.read(1024**2):
                if dest.tell() + len(chunk) > MAX_BYTES:
                    raise HTTPException(413, "Upload exceeds the file limit.")
                dest.write(chunk)
        info = inspect(source)
        # Decode the full visual stream before retaining an original.
        output = Path(temp) / "preview"
        render(source, output, info[0], "original")
        rendered = inspect(output)
        with connect(root, write=True) as db:
            original = persist(db, root, source, info, "source", None)
            preview = persist(db, root, output, rendered, "original", original["id"])
            return {**metadata(original), "preview_id": preview["id"]}


def prepare_variant(root: Path, original_id: str, variant: str) -> dict[str, Any]:
    if variant not in SIZES:
        raise HTTPException(422, "Choose a supported preview size.")
    with connect(root) as db:
        source = db.execute(
            "SELECT * FROM assets WHERE id=? AND variant='source'", (original_id,)
        ).fetchone()
        if not source:
            raise HTTPException(404, "Original media unavailable.")
        row = db.execute(
            "SELECT * FROM assets WHERE original_id=? AND variant=?", (original_id, variant)
        ).fetchone()
        if row and (cached := root / "media" / row["private_path"]).is_file() and digest(cached) == row["sha256"]:
            return metadata(row)
    reserve(root)
    folder = root / "media"
    source_path = folder / source["private_path"]
    if not source_path.is_file() or digest(source_path) != source["sha256"]:
        raise HTTPException(409, "Original media changed. Upload the original again.")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        output = Path(temp) / "preview"
        render(source_path, output, source["mime"], variant)
        info = inspect(output)
        with connect(root, write=True) as db:
            return metadata(persist(db, root, output, info, variant, original_id))
