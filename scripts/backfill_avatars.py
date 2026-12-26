"""頭貼回填：RSSHub/graph 沒帶到的單位，用其他管道補。

- IG：由公開貼文排程更新，不在這裡另行抓取。
- FB：slug 尾端有數字粉專 ID 的（如 -ym-tennis-100316179065253），改用數字 ID 打 graph。
- website：抓首頁 og:image 或 apple-touch-icon / favicon。
"""

import json
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from chumei_lib import AVATAR_DIR, ROOT, save_avatar


def missing_sids():
    d = json.loads((ROOT / "site" / "data" / "sources.json").read_text())
    out = []
    for e in d["entries"]:
        if not e.get("links") or e.get("avatar"):
            continue
        out.extend(e.get("sids", []))
    return [s for s in out if not (AVATAR_DIR / f"{s}.jpg").exists()]


def backfill_fb(slugs):
    for slug in slugs:
        m = re.search(r"(\d{9,})$", slug)
        target = m.group(1) if m else slug
        ok = save_avatar(f"fb_{slug}", f"https://graph.facebook.com/{target}/picture?type=large", max_age_days=0)
        print(f"  fb {slug} (via {target}): {'ok' if ok else 'fail'}")
        time.sleep(1)


def backfill_web(hosts):
    for host in hosts:
        try:
            r = requests.get(f"https://{host}/", timeout=20,
                             headers={"User-Agent": "Mozilla/5.0 (chumei.observe.tw)"})
            html = r.text
            cand = (re.search(r'property="og:image"\s+content="([^"]+)"', html)
                    or re.search(r'content="([^"]+)"\s+property="og:image"', html)
                    or re.search(r'rel="apple-touch-icon[^"]*"\s+href="([^"]+)"', html)
                    or re.search(r'rel="(?:shortcut )?icon"\s+href="([^"]+)"', html))
            if not cand:
                print(f"  web {host}: no icon found")
                continue
            from urllib.parse import urljoin
            ok = save_avatar(f"web_{host}", urljoin(f"https://{host}/", cand.group(1)), max_age_days=0)
            print(f"  web {host}: {'ok' if ok else 'fail'}")
        except Exception as e:
            print(f"  web {host}: FAIL {str(e)[:80]}", file=sys.stderr)


def main():
    sids = missing_sids()
    fbs = [s[3:] for s in sids if s.startswith("fb_")]
    webs = [s[4:] for s in sids if s.startswith("web_")]
    print(f"missing: fb={len(fbs)} web={len(webs)}")
    backfill_fb(fbs)
    backfill_web(webs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
