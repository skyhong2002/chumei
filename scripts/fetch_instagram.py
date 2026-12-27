"""Anonymous Instagram profile client shared with the public collector."""

import html
import json
import re
from datetime import datetime, timezone

import requests

from post_media import instagram_media
from chumei_lib import ROOT

PUBLIC_SCHEDULE_STATE = ROOT / "state" / "instagram_public_profile_schedule.json"
PUBLIC_APP_ID = "936619743392459"
PUBLIC_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)
# Logged-out PolarisProfilePostsQuery. Instagram rotates these ids with web
# releases; CHUMEI_IG_PROFILE_POSTS_DOC_ID overrides it without a deploy.
PROFILE_POSTS_DOC_ID = "9310670392322965"


def strip_html(s):
    s = re.sub(r"<br\s*/?>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def rsshub_error(response):
    """Turn RSSHub's HTML error page into a useful, stable exception."""
    if response.status_code < 400:
        return None
    match = re.search(
        r"Error Message:\s*<br\s*/?>\s*<code[^>]*>(.*?)</code>",
        response.text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    detail = strip_html(match.group(1)) if match else ""
    if detail:
        return RuntimeError(f"RSSHub: {detail} (HTTP {response.status_code})")
    return requests.HTTPError(
        f"RSSHub HTTP {response.status_code} for {response.url}", response=response
    )


class PublicWebClient:
    """Logged-out instagram.com client; needs no cookie or Instagram login.

    The profile page hands every anonymous visitor an LSD token plus
    ``csrftoken``/``mid`` cookies. With them, the web app's own profile-posts
    GraphQL query answers without an account. The older ``web_profile_info``
    API now answers logged-out server IPs with 401 ``require_login``.
    """

    def __init__(self, base, doc_id=None):
        self.base = base.rstrip("/")
        self.doc_id = doc_id or PROFILE_POSTS_DOC_ID
        self.session = requests.Session()
        self.session.headers["User-Agent"] = PUBLIC_USER_AGENT
        self.lsd = None

    def _bootstrap(self, username):
        response = self.session.get(
            f"{self.base}/{username}/",
            headers={"Accept": "text/html", "Accept-Language": "en"},
            timeout=(10, 30),
        )
        if response.status_code >= 400:
            raise requests.HTTPError(
                f"Instagram public web HTTP {response.status_code} for @{username} page",
                response=response,
            )
        match = re.search(r'"LSD",\[\],\{"token":"([^"]+)"', response.text)
        if not match or not self.session.cookies.get("csrftoken"):
            raise RuntimeError("Instagram public web page carried no anonymous LSD/csrf token")
        self.lsd = match.group(1)

    def fetch(self, username, limit):
        if self.lsd is None:
            self._bootstrap(username)
        variables = {
            "data": {
                "count": max(12, limit),
                "include_reel_media_seen_timestamp": True,
                "include_relationship_info": True,
                "latest_besties_reel_media": True,
                "latest_reel_media": True,
            },
            "username": username,
            "__relay_internal__pv__PolarisIsLoggedInrelayprovider": False,
            "__relay_internal__pv__PolarisShareSheetV3relayprovider": True,
        }
        response = self.session.post(
            f"{self.base}/graphql/query",
            data={"lsd": self.lsd, "doc_id": self.doc_id, "variables": json.dumps(variables)},
            headers={
                "Accept": "*/*",
                "Origin": self.base,
                "Referer": f"{self.base}/{username}/",
                "Sec-Fetch-Site": "same-origin",
                "X-CSRFToken": self.session.cookies.get("csrftoken", ""),
                "X-FB-LSD": self.lsd,
                "X-IG-App-ID": PUBLIC_APP_ID,
            },
            timeout=(10, 30),
        )
        if response.status_code >= 400:
            raise requests.HTTPError(
                f"Instagram public web HTTP {response.status_code} for @{username}: "
                f"{response.text[:120]}",
                response=response,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError(f"Instagram public web returned no JSON for @{username}") from exc
        connection = (payload.get("data") or {}).get("xdt_api__v1__feed__user_timeline_graphql_connection")
        if connection is None:
            errors = "; ".join(str(e.get("message")) for e in payload.get("errors") or [])
            raise RuntimeError(f"Instagram public web query failed for @{username}: {errors or 'no timeline'}")
        return parse_public_timeline(connection, limit)


def parse_public_timeline(connection, limit):
    nodes = [edge.get("node") or {} for edge in connection.get("edges") or []]
    unpinned = [node for node in nodes if not node.get("timeline_pinned_user_ids")]
    nodes = sorted(unpinned or nodes, key=lambda node: node.get("taken_at") or 0, reverse=True)
    posts = []
    for node in nodes[:limit]:
        code = node.get("code")
        if not code:
            continue
        caption = ((node.get("caption") or {}).get("text") or "").strip()
        posts.append({
            "post_id": code,
            "url": f"https://www.instagram.com/p/{code}/",
            "posted_at": datetime.fromtimestamp(
                node.get("taken_at") or 0, timezone.utc
            ).isoformat(timespec="seconds"),
            "text": caption or "（純圖片貼文，內容見海報）",
            **instagram_media(node),
        })
    user = next((node.get("user") for node in nodes if node.get("user")), None) or {}
    avatar = (user.get("hd_profile_pic_url_info") or {}).get("url") or user.get("profile_pic_url")
    return avatar, posts
