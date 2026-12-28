"""Keep public post attachments available after their CDN URLs expire."""

import hashlib
import io
import re
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageOps
from urllib3.exceptions import HTTPError

from safe_outbound import get
from site_paths import build_site_dir

MAX_IMAGES = 20
MAX_VIDEOS = 10
RETRY_SECONDS = 86400


def public_urls(values):
    return list(dict.fromkeys(url for url in values
                              if isinstance(url, str) and url.startswith(("https://", "http://"))))


def instagram_media(node):
    rows = node.get("carousel_media") or [node]
    images, videos = [], []
    for row in rows:
        candidates = (row.get("image_versions2") or {}).get("candidates") or []
        versions = row.get("video_versions") or []
        images.append((candidates[0].get("url") if candidates else None) or row.get("display_uri"))
        videos.append(versions[0].get("url") if versions else None)
    return {"images": public_urls(images), "videos": public_urls(videos)}


def post_stem(source_id, post_id):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{source_id}__{post_id}")[:150]


def _asset_path(directory, stem, kind, index):
    suffix = "" if index == 0 else f"__{index}"
    return directory / f"{stem}{suffix}.{'jpg' if kind == 'image' else 'mp4'}"


def _download(directory, stem, kind, index, url, timeout):
    dest = _asset_path(directory, stem, kind, index)
    if dest.is_file():
        return
    directory.mkdir(parents=True, exist_ok=True)
    miss = dest.with_suffix(f"{dest.suffix}.miss")
    digest = hashlib.sha256(url.encode()).hexdigest()
    try:
        if time.time() - miss.stat().st_mtime < RETRY_SECONDS and miss.read_text() == digest:
            return
    except FileNotFoundError:
        pass
    response_limit = 8_000_000 if kind == "image" else 32_000_000
    try:
        response = get(url, timeout=timeout, max_bytes=response_limit, connect_fallback=True,
                       headers={"User-Agent": "Mozilla/5.0 (chumei.observe.tw)"})
        response.raise_for_status()
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as output:
            tmp = Path(output.name)
            try:
                if kind == "image":
                    with Image.open(io.BytesIO(response.content)) as original:
                        image = ImageOps.exif_transpose(original).convert("RGB")
                        image.thumbnail((1600, 1600))
                        image.save(output, "JPEG", quality=84, optimize=True)
                else:
                    if response.content[4:8] != b"ftyp":
                        raise ValueError("Expected an MP4 video")
                    output.write(response.content)
                output.close()
                tmp.replace(dest)
            finally:
                tmp.unlink(missing_ok=True)
    except (OSError, ValueError, HTTPError, Image.DecompressionBombError):
        miss.write_text(digest)
    else:
        miss.unlink(missing_ok=True)


def save_post_media(source_id, post, *, directory=None, deadline=None):
    # Local import keeps the shared inbox utilities independent at import time.
    from chumei_lib import links_only, load_env
    if links_only() or load_env().get("CHUMEI_BUILD_OFFLINE") == "1":
        return
    directory = directory if directory is not None else build_site_dir() / "assets" / "posts"
    stem = post_stem(source_id, post["post_id"])
    images = public_urls([*(post.get("images") or []), post.get("image_url")])
    videos = public_urls([*(post.get("videos") or []), post.get("video_url")])
    for kind, urls, limit in (("image", images, MAX_IMAGES), ("video", videos, MAX_VIDEOS)):
        for index, url in enumerate(urls[:limit]):
            timeout = 8 if deadline is None else min(8, deadline - time.monotonic())
            if timeout <= 0:
                return
            _download(directory, stem, kind, index, url, timeout)


def cached_post_media(directory, source_id, post_id):
    stem = post_stem(source_id, post_id)
    result = []
    for kind, limit in (("image", MAX_IMAGES), ("video", MAX_VIDEOS)):
        for index in range(limit):
            path = _asset_path(directory, stem, kind, index)
            if path.is_file():
                result.append({"type": kind, "url": f"/assets/posts/{path.name}"})
    return result
