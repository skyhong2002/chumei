import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_site
import post_media


class PostMediaTests(unittest.TestCase):
    def test_links_mode_uses_illustrations_and_skips_downloads(self):
        import chumei_lib
        import render_source_covers
        event = dict(id="fixture", start_at="2099-01-01", poster_image="https://example.org/a.jpg",
                     source={"url": "https://infonews.nycu.edu.tw/post"})
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", CHUMEI_MEDIA_MODE="links",
                CHUMEI_BUILD_OFFLINE="0"), patch.object(post_media, "get", side_effect=AssertionError("download")) as get, \
             patch.object(build_site, "POSTER_DIR", Path(tmp)), patch("requests.get") as avatar, \
             patch.object(chumei_lib, "AVATAR_DIR", Path(tmp)), \
             patch.object(render_source_covers, "cached_source_cover", return_value="/old.webp"):
            (Path(tmp) / "fixture.jpg").write_bytes(b"old")
            post_media.save_post_media("club", {"post_id": "one", "images": [event["poster_image"]]},
                                       directory=Path(tmp))
            chumei_lib.save_avatar("club", "https://example.org/avatar")
            build_site.cache_posters([event])
            render_source_covers.attach_source_screenshots([event])
            get.assert_not_called()
            avatar.assert_not_called()
            self.assertFalse(chumei_lib.stories_enabled())
            self.assertIsNone(event["poster_image"])
            self.assertEqual(event["cover_image"], "/assets/fallback/event-cover.webp")

    def test_saved_attachments_render_in_org_html_api_and_feed(self):
        jpg = io.BytesIO()
        Image.new("RGB", (480, 640)).save(jpg, "JPEG")
        mp4_header = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"

        def response(url, **kwargs):
            assert kwargs["max_bytes"] >= len(jpg.getvalue())
            content = mp4_header if url.endswith(".mp4") else jpg.getvalue()
            if "expired" in url:
                content = b"expired"
            return Mock(content=content)

        source_id = "ig_nycu_harmonica"
        post = {
            "post_id": "carousel", "source_id": source_id, "platform": "instagram",
            "posted_at": "2026-09-22T14:00:00+08:00", "fetched_at": "2026-09-23T14:00:00+08:00",
            "text": "（純圖片貼文，內容見海報）", "url": "https://www.instagram.com/p/carousel/",
            "images": ["https://cdn.example/one.jpg", "https://cdn.example/expired.jpg",
                       "https://cdn.example/three.jpg", "https://cdn.example/one.jpg"],
            "videos": ["https://cdn.example/clip.mp4"],
        }
        org = {"id": 465, "name": "交大竹韻口琴社", "school": "nycu", "kind": "club",
               "links": [], "sids": [source_id]}
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp)
            cache = site / "assets/posts"
            with patch("chumei_lib.load_env", return_value={}),                  patch.object(post_media, "get", side_effect=response) as download:
                post_media.save_post_media(source_id, post, directory=cache)
                post_media.save_post_media(source_id, post, directory=cache)
            self.assertEqual(download.call_count, 4)
            self.assertFalse((cache / f"{source_id}__carousel__1.jpg").exists())

            # The inbox can predate attachment support. The published assets alone
            # are sufficient, and an offline build never visits the upstream CDN.
            old_post = {key: value for key, value in post.items() if key not in {"images", "videos"}}
            with patch.object(build_site, "SITE", site),                  patch.object(build_site, "POST_IMG_DIR", cache),                  patch("chumei_lib.iter_inbox", side_effect=lambda: iter([old_post])),                  patch.dict("os.environ", {"CHUMEI_BUILD_OFFLINE": "1"}),                  patch.object(post_media, "get", side_effect=AssertionError("offline")):
                build_site.org_pages([org], [])
                html = (site / "org/465/index.html").read_text()
                item, = json.loads((site / "api/org/465.json").read_text())["items"]
                feed = build_site.build_posts_data([], {source_id: org})
            self.assertEqual(html.count('<img class="post-attachment"'), 2)
            self.assertIn('<video class="post-attachment"', html)
            self.assertIn('controls playsinline preload="none"', html)
            self.assertEqual([entry["type"] for entry in item["media"]], ["image", "image", "video"])
            self.assertEqual(item["image"]["width"], 480)
            self.assertIn('<video class="post-attachment"', build_site.feed_img(feed[0]))
