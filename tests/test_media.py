import io
import json
import subprocess

from PIL import Image

P = "/api/v1"


def test_portrait_and_edits(owner):
    stream = io.BytesIO()
    im = Image.new("RGB", (32, 18), "red")
    exif = Image.Exif()
    exif[274] = 6
    im.save(stream, "JPEG", exif=exif)
    asset = owner.post(
        P + "/assets", files={"file": ("test.jpg", stream.getvalue(), "image/jpeg")}
    ).json()
    assert (asset["width"], asset["height"]) == (18, 32)
    assert "private_path" not in asset
    preview = Image.open(
        io.BytesIO(owner.get(P + "/assets/" + asset["preview_id"] + "/preview").content)
    )
    assert preview.size == (18, 32) and not preview.getexif()
    ids = [a["id"] for a in owner.get(P + "/accounts").json()]
    draft = owner.post(
        P + "/drafts",
        json={
            "account_ids": ids,
            "asset_id": asset["id"],
            "brief": "Book a visit",
            "variant": "square",
        },
    ).json()
    assert draft["media"]["width"] == 1080 and draft["upscaled"]
    path = P + "/drafts/" + draft["id"]
    prep = owner.post(path + "/prepare", json={"version": 1, "account_ids": ids})
    assert prep.status_code == 202 and prep.json()["previews"][2]["route"] == "manual"
    assert owner.patch(path, json={"version": 2, "captions": {ids[0]: "Owner edit"}}).is_success
    later = owner.post(path + "/prepare", json={"version": 3, "account_ids": [ids[1]]}).json()
    assert later["previews"][0]["caption"] == "Owner edit"
    assert owner.patch(path, json={"version": 2}).status_code == 409


def test_rejected_and_private(owner):
    for bad in (b"MZ" + bytes(80), b"\0\0\0\x18ftypisom" + bytes(80)):
        assert (
            owner.post(P + "/assets", files={"file": ("valid.mp4", bad, "video/mp4")}).status_code
            == 422
        )
    assert owner.get(P + "/assets/random/preview").status_code == 404


def test_reupload_restores_missing_original_and_damaged_preview(owner, tmp_path):
    stream = io.BytesIO()
    Image.new("RGB", (12, 12), "blue").save(stream, "PNG")
    files = {"file": ("original.png", stream.getvalue(), "image/png")}
    first = owner.post(P + "/assets", files=files).json()
    url = P + "/assets/" + first["preview_id"] + "/preview"
    expected = owner.get(url).content
    (tmp_path / "media" / first["sha256"]).unlink()
    next((tmp_path / "media").iterdir()).write_bytes(b"corrupt fixture")
    restored = owner.post(P + "/assets", files=files).json()
    assert restored == first and owner.get(url).content == expected
    assert (tmp_path / "media" / first["sha256"]).read_bytes() == stream.getvalue()


def test_silent_clip(owner, tmp_path):
    video = tmp_path / "fixture.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=32x48:r=5:d=0.4",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        check=True,
    )
    result = owner.post(
        P + "/assets", files={"file": ("demo", video.read_bytes(), "application/octet-stream")}
    )
    assert result.status_code == 201, result.text
    asset = result.json()
    video.write_bytes(owner.get(P + "/assets/" + asset["preview_id"] + "/preview").content)
    streams = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(video)]
        )
    )["streams"]
    assert [s["codec_type"] for s in streams] == ["video"]
    assert (asset["width"], asset["height"], asset["duration_ms"]) == (32, 48, 400)
