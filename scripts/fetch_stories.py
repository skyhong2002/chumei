"""Display and media lifecycle shared by public Story collectors."""

import json
from datetime import datetime, timedelta, timezone

from chumei_lib import ROOT, now_iso

STORIES_STATE = ROOT / "state" / "stories.json"
MEDIA_DIR = ROOT / "site" / "assets" / "stories"
OUT = ROOT / "site" / "data" / "stories.json"
STORY_DISPLAY_HOURS = 48
STORY_MEDIA_GRACE_HOURS = 24


def story_lifecycle(taken_at, now):
    """Return (live|archived|expired, display expiry) for a saved story."""
    taken = datetime.fromisoformat(taken_at)
    expires = taken + timedelta(hours=STORY_DISPLAY_HOURS)
    if expires > now:
        return "live", expires
    if expires < now - timedelta(hours=STORY_MEDIA_GRACE_HOURS):
        return "expired", expires
    return "archived", expires


def refresh_story_output(state=None, now=None):
    """Migrate expiry, prune media, and regenerate the public story payload."""
    state = (json.loads(STORIES_STATE.read_text()) if STORIES_STATE.exists() else {}) if state is None else state
    now = datetime.now(timezone.utc) if now is None else now
    live, expired = {}, []
    for key, story in state.items():
        lifecycle, expires = story_lifecycle(story["taken_at"], now)
        # This also migrates items saved with the former 24-hour display time.
        story["expires_at"] = expires.isoformat(timespec="seconds")
        if lifecycle == "live":
            live[key] = story
        elif lifecycle == "expired":
            expired.append(key)
    for key in expired:
        media = state[key].get("media")
        if media:
            (ROOT / "site" / media.lstrip("/")).unlink(missing_ok=True)
        state.pop(key)

    STORIES_STATE.parent.mkdir(parents=True, exist_ok=True)
    STORIES_STATE.write_text(json.dumps(state, ensure_ascii=False, indent=0))
    from chumei_lib import AVATAR_DIR
    for story in live.values():
        if not story.get("avatar"):
            candidate = AVATAR_DIR / f"ig_{story['username']}.jpg"
            if candidate.exists():
                story["avatar"] = f"/assets/avatars/ig_{story['username']}.jpg"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "generated_at": now_iso(),
        "stories": sorted(live.values(), key=lambda story: story["taken_at"], reverse=True),
    }, ensure_ascii=False))
    return len(live), len(expired), state
