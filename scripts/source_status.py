"""Source registry and durable fetch telemetry for the public status page."""

from __future__ import annotations

import fcntl
import json
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, unquote_plus, urlparse

from apify_pool import apify_allocation, pool_status, recommended_interval_hours
from chumei_lib import INBOX_DIR, ROOT, read_sources_csv, stories_enabled


LEDGER_PATH = ROOT / "state" / "source_fetch_ledger.json"
USAGE_PATH = ROOT / "state" / "api_usage.jsonl"
HISTORY_LIMIT = 20
APIFY_CONSUMER_OPERATIONS = {
    "facebook": "facebook actor batch",
    "story": "instagram story actor",
    "instagram": "instagram profile actor",
}
SNAPSHOT_MAX_AGE_HOURS = 9.0  # Three missed publication cycles.


CURRENT_LEDGER_BACKENDS = {
    "Instagram public": {"Instagram public", "Instagram public web", "Apify Instagram"},
    "Instagram Stories": {"Apify Stories", "Story viewer"},
}


def _active(row: dict) -> bool:
    return row.get("active", "true").strip().lower() not in {"false", "link"}


def _slug(value: str) -> str:
    raw = value.strip()
    if raw.startswith(("http://", "https://")):
        parsed = urlparse(raw)
        parts = [unquote(part) for part in parsed.path.split("/") if part]
        if parts and parts[0].lower() == "profile.php":
            raw = parse_qs(parsed.query).get("id", [""])[0]
        elif parts and parts[0].lower() == "groups" and len(parts) > 1:
            raw = "groups-" + parts[1]
        elif parts and parts[0].lower() in {"people", "p", "pages"} and len(parts) > 1:
            raw = parts[-1]
        elif parts:
            raw = parts[0]
    return re.sub(r"[^A-Za-z0-9._-]+", "_", raw.strip("/@ ")).lower().strip("_") or "facebook_page"


def source_registry(*, facebook_interval_hours: float = 168.0, include_stories: bool | None = None) -> list[dict]:
    """Return every independently scheduled source, with stable public ids."""
    sources: list[dict] = []
    if include_stories is None:
        include_stories = stories_enabled()
    for row in read_sources_csv("ig_accounts.csv"):
        if not _active(row):
            continue
        username = row["username"].strip().lstrip("@")
        common = {
            "name": row.get("name") or username,
            "username": username,
            "platform": "Instagram",
            "school": row.get("school") or "other",
        }
        sources.append({
            **common, "id": f"instagram:{username}", "sourceId": f"ig_{username}",
            "kind": "instagram_profile", "backend": "Instagram public",
            "kindLabel": "貼文",
            "targetIntervalHours": 168.0,
        })
        if not include_stories:
            continue
        sources.append({
            **common, "id": f"story:{username}", "sourceId": f"ig_{username}",
            "kind": "instagram_story", "backend": "Instagram Stories",
            "kindLabel": "限時動態",
            "targetIntervalHours": 168.0,
        })
    for row in read_sources_csv("fb_pages.csv"):
        if not _active(row):
            continue
        page = row["page"].strip()
        slug = _slug(page)
        sources.append({
            "id": f"facebook:{slug}", "sourceId": f"fb_{slug}",
            "name": row.get("name") or slug, "username": slug,
            "platform": "Facebook", "kind": "facebook", "backend": "Apify",
            "kindLabel": "粉專貼文",
            "school": row.get("school") or "other", "targetIntervalHours": facebook_interval_hours,
        })
    for row in read_sources_csv("social_accounts.csv"):
        if not _active(row) or row.get("platform") not in {"threads", "x"}:
            continue
        platform = row["platform"].strip()
        username = row["username"].strip().lstrip("@")
        sources.append({
            "id": f"{platform}:{username}", "sourceId": f"{platform}_{username}",
            "name": row.get("name") or username, "username": username,
            "platform": "Threads" if platform == "threads" else "X",
            "kind": platform, "backend": "RSSHub",
            "kindLabel": "公開貼文",
            "school": row.get("school") or "other", "targetIntervalHours": 20.0,
        })
    for row in read_sources_csv("bulletin_sources.csv"):
        source_id = row.get("source_id", "").strip()
        kind = row.get("type", "").strip()
        if not source_id or kind not in {"infonews_category", "nycu_open_data", "rpage_list", "wp_api", "api"}:
            continue
        backend = {
            "infonews_category": "NYCU InfoNews",
            "nycu_open_data": "NYCU Open Data",
            "rpage_list": "NTHU RPage",
            "wp_api": "WordPress API",
            "api": "JSON API",
        }[kind]
        sources.append({
            "id": f"bulletin:{source_id}", "sourceId": source_id,
            "name": row.get("name") or source_id, "username": source_id,
            "platform": "校園公告", "kind": kind, "backend": backend,
            "kindLabel": "公告",
            "school": row.get("school") or "other", "targetIntervalHours": 3.0,
        })
    # NYCU LIFE is a first-class API fetch but is not duplicated in bulletin_sources.csv.
    if not any(s["sourceId"] == "nycu_life_api" for s in sources):
        sources.append({
            "id": "bulletin:nycu_life_api", "sourceId": "nycu_life_api",
            "name": "NYCU LIFE 活動 API", "username": "nycu_life_api",
            "platform": "校園公告", "kind": "nycu_life", "backend": "JSON API",
            "kindLabel": "活動 API",
            "school": "nycu", "targetIntervalHours": 3.0,
        })
    return sources


@contextmanager
def _locked_json(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            data = json.loads(path.read_text()) if path.exists() else {"version": 1, "sources": {}}
        except (OSError, ValueError):
            data = {"version": 1, "sources": {}}
        yield data
        tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def record_fetch(source_key: str, *, backend: str, ok: bool, items: int = 0,
                 error: object = "", attempted_at: float | None = None) -> None:
    ts = float(attempted_at or time.time())
    with _locked_json(LEDGER_PATH) as data:
        entry = data.setdefault("sources", {}).setdefault(source_key, {})
        entry["lastAttempt"] = ts
        entry["backend"] = backend
        entry["lastItems"] = max(0, int(items or 0))
        if ok:
            entry["lastSuccess"] = ts
            entry["lastError"] = ""
            entry["consecutiveFailures"] = 0
            entry["consecutiveEmptySuccesses"] = (
                int(entry.get("consecutiveEmptySuccesses", 0)) + 1 if not items else 0
            )
            history = [float(value) for value in entry.get("successHistory", [])]
            if not history or abs(history[-1] - ts) > 1:
                history.append(ts)
            entry["successHistory"] = history[-HISTORY_LIMIT:]
        else:
            entry["lastError"] = str(error)[:300]
            entry["consecutiveFailures"] = int(entry.get("consecutiveFailures", 0)) + 1


def record_api_call(service: str, *, operation: str, source_count: int = 1,
                    request_count: int = 1, ok: bool = True,
                    cost_usd: float | None = None) -> None:
    USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "ts": time.time(), "service": service, "operation": operation,
        "sourceCount": max(0, int(source_count)),
        "requestCount": max(0, int(request_count)), "ok": bool(ok),
    }
    if cost_usd is not None:
        row["costUsd"] = float(cost_usd)
    with USAGE_PATH.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def load_ledger() -> dict:
    try:
        return json.loads(LEDGER_PATH.read_text()).get("sources", {})
    except (OSError, ValueError, TypeError):
        return {}


def _inbox_last_success() -> dict[str, float]:
    latest: dict[str, float] = {}
    if not INBOX_DIR.exists():
        return latest
    for path in INBOX_DIR.glob("*.jsonl"):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for raw in lines:
            try:
                row = json.loads(raw)
                value = datetime.fromisoformat(str(row.get("fetched_at", "")).replace("Z", "+00:00")).timestamp()
                source_id = str(row.get("source_id") or "")
                if source_id:
                    latest[source_id] = max(latest.get(source_id, 0), value)
            except (ValueError, TypeError, json.JSONDecodeError):
                continue
    return latest


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError, TypeError):
        return {}


def _average_interval(history: list) -> float | None:
    values = sorted({float(value) for value in history if isinstance(value, (int, float))})
    if len(values) < 2:
        return None
    return sum(b - a for a, b in zip(values, values[1:])) / (len(values) - 1) / 3600


def _current_ledger_entry(source: dict, entry: dict) -> dict:
    """Drop stale failure state after a collector backend migration.

    A previous provider's success still says something useful about content
    freshness, but its attempts, errors, and failure streak must not make the
    replacement provider look broken before it has been tried.
    """
    recorded = str(entry.get("backend") or "")
    compatible = CURRENT_LEDGER_BACKENDS.get(source.get("backend"), {source.get("backend")})
    if not recorded or recorded in compatible:
        return entry
    return {
        key: entry[key]
        for key in ("lastSuccess", "successHistory", "lastItems")
        if key in entry
    }


def _usage_rows() -> list[dict]:
    rows: list[dict] = []
    try:
        for line in USAGE_PATH.read_text(encoding="utf-8").splitlines()[-10000:]:
            rows.append(json.loads(line))
    except (OSError, ValueError):
        pass
    return rows


def apify_spend_summary(apify: dict, *, now: float) -> dict:
    """Today's equal-share allocation plus what each consumer spent in 30 days."""
    allocation = apify_allocation(apify, now=now)
    since = now - 30 * 86400
    for consumer, operation in APIFY_CONSUMER_OPERATIONS.items():
        allocation["consumers"][consumer]["spent30dUsd"] = round(sum(
            float(row.get("costUsd") or 0) for row in _usage_rows()
            if row.get("service") == "Apify" and row.get("operation") == operation
            and float(row.get("ts") or 0) >= since
        ), 6)
    return allocation


def api_usage_summary(now: float | None = None) -> dict:
    now = float(now or time.time())
    rows = _usage_rows()
    out = {}
    for service in ("Instagram public web", "Apify Instagram", "RSSHub", "Threads public logged-out", "Instaloader", "Apify"):
        selected = [r for r in rows if r.get("service") == service]
        out[service] = {
            "requests24h": sum(int(r.get("requestCount", 0)) for r in selected if r.get("ts", 0) >= now - 86400),
            "requests30d": sum(int(r.get("requestCount", 0)) for r in selected if r.get("ts", 0) >= now - 30 * 86400),
            "sources24h": sum(int(r.get("sourceCount", 0)) for r in selected if r.get("ts", 0) >= now - 86400),
            "errors24h": sum(1 for r in selected if r.get("ts", 0) >= now - 86400 and not r.get("ok", True)),
            "cost30dUsd": round(sum(float(r.get("costUsd", 0)) for r in selected if r.get("ts", 0) >= now - 30 * 86400), 6),
        }
    return out


def error_category(error: str) -> str | None:
    """Classify observed failures, without inferring that quota has recovered."""
    text = error.lower()
    if not text:
        return None
    if any(marker in text for marker in ("reserve", "user_daily_exhausted", "quota", "credit", "budget")):
        return "quota_wait"
    if any(marker in text for marker in ("not found", "not_found", "does not exist", "doesn't exist", "usernotfound",
                                         "private:", "restricted profile")):
        return "account_unavailable"
    return "fetch_error"


def public_error(error: str) -> str:
    """Keep credential-related upstream responses out of public snapshots."""
    # Upstream errors can quote a URL, a header or an encoded query parameter.
    if re.search(r"token|authorization|api[\s_-]*key|password|bearer\s+|cookie(?:\\?['\"])?\s*[:=]",
                 unquote_plus(error), re.IGNORECASE):
        return "上游服務認證失敗，請檢查伺服器憑證設定。"
    return error


def coverage_summary(rows: list[dict], *, now: float) -> dict:
    """Freshness is based on successful fetches, never on the retry schedule."""
    def recent(row, hours):
        success = row.get("lastSuccess")
        return isinstance(success, (int, float)) and 0 <= now - success <= hours * 3600

    total = len(rows)
    missed = sum(bool(row.get("missedTarget")) for row in rows)
    return {
        "sources": total,
        "success24h": sum(recent(row, 24) for row in rows),
        "success7d": sum(recent(row, 168) for row in rows),
        "neverSucceeded": sum(not row.get("lastSuccess") for row in rows),
        "missedTarget": missed,
        "missedTargetPercent": round(100 * missed / total, 1) if total else 0,
        "overdueTwoIntervals": sum(bool(row.get("overdueTwoIntervals")) for row in rows),
        "quotaWait": sum(row.get("errorCategory") == "quota_wait" for row in rows),
        "accountUnavailable": sum(row.get("errorCategory") == "account_unavailable" for row in rows),
        "fetchErrors": sum(row.get("errorCategory") == "fetch_error" for row in rows),
        "emptySuccessStreaks": sum(row.get("consecutiveEmptySuccesses", 0) >= 3 for row in rows),
        "storyTargetsOver24h": sum(row.get("kind") == "instagram_story" and row.get("targetIntervalHours", 0) > 24 for row in rows),
    }


def assess_health(payload: dict, *, now: float | None = None,
                  max_age_hours: float = SNAPSHOT_MAX_AGE_HOURS) -> dict:
    """Read-only monitor result. A successful pipeline is not source health."""
    now = time.time() if now is None else now
    issues = []
    try:
        generated = datetime.fromisoformat(payload["generatedAt"].replace("Z", "+00:00")).timestamp()
        age = (now - generated) / 3600
        if age < -0.1 or age > max_age_hours:
            issues.append("snapshot_stale")
    except (KeyError, ValueError, TypeError, AttributeError):
        age = None
        issues.append("snapshot_invalid")
    rows = payload.get("sources", [])
    # Re-evaluate source ages at monitor time, not just snapshot time.
    missed = sum(not isinstance(r.get("lastSuccess"), (int, float)) or
                 not 0 <= now - r["lastSuccess"] <= float(r.get("targetIntervalHours", 0)) * 3600 for r in rows)
    if not rows:
        issues.append("sources_missing")
    if missed:
        issues.append("source_targets_missed")
    if any(r.get("status") in {"blocked", "error"} for r in rows):
        issues.append("source_failures_or_limits")
    if any(r.get("consecutiveEmptySuccesses", 0) >= 3 for r in rows):
        issues.append("repeated_empty_fetches")
    pipeline = payload.get("pipeline", {})
    if not pipeline.get("lastCompletedRun", pipeline.get("lastRun")):
        issues.append("pipeline_completion_unknown")
    else:
        try:
            completed = datetime.fromisoformat(str(pipeline.get("lastCompletedRun", pipeline.get("lastRun"))).replace("Z", "+00:00")).timestamp()
            if not 0 <= now - completed <= max_age_hours * 3600:
                issues.append("pipeline_completion_stale")
        except ValueError:
            issues.append("pipeline_completion_invalid")
    if any(value is False for value in pipeline.get("lastResults", {}).values()):
        issues.append("pipeline_step_failed")
    return {"status": "degraded" if issues else "ok", "issues": issues,
            "snapshotAgeHours": round(age, 2) if age is not None else None,
            "missedTargetsNow": missed}


def method_summaries(rows: list[dict]) -> list[dict]:
    """Aggregate independently scheduled sources by their public fetch method."""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(str(row.get("backend") or "其他"), []).append(row)
    result = []
    for backend, members in groups.items():
        intervals = sorted({float(row["targetIntervalHours"]) for row in members
                            if isinstance(row.get("targetIntervalHours"), (int, float))})
        attempts = [float(row["lastAttempt"]) for row in members
                    if isinstance(row.get("lastAttempt"), (int, float))]
        next_runs = [float(row["nextDue"]) for row in members
                     if isinstance(row.get("nextDue"), (int, float))]
        result.append({
            "backend": backend,
            "sources": len(members),
            "fresh": sum(row.get("status") == "ok" for row in members),
            "due": sum(row.get("status") == "due" for row in members),
            "errors": sum(row.get("status") == "error" for row in members),
            "blocked": sum(bool(row.get("blockedReason")) for row in members),
            "targetIntervalHours": intervals[0] if len(intervals) == 1 else None,
            "targetIntervalsHours": intervals,
            "lastAttempt": max(attempts) if attempts else None,
            "nextDue": min(next_runs) if next_runs else None,
        })
    return sorted(result, key=lambda row: (-row["sources"], row["backend"]))


def detect_incidents(*, now: float, profile_schedule: dict, story_schedule: dict,
                     apify: dict, facebook_interval_hours: float, rows: list[dict]) -> list[dict]:
    """進行中事件：純機器判定（排程冷卻、額度配速），不靠人工開關。"""
    incidents = []
    ig_cd = float(profile_schedule.get("global_cooldown_until") or 0)
    st_cd = float(story_schedule.get("global_cooldown_until") or 0)
    profile_public = any(
        row.get("kind") == "instagram_profile" and row.get("backend") == "Instagram public"
        for row in rows
    )
    # 兩邊同時冷卻或錯誤帶登入失效特徵 → 不是普通限流，是共用 session 死了
    session_dead = (ig_cd > now and st_cd > now) or any(
        marker in str(row.get("lastError") or "").lower()
        for row in rows if str(row.get("kind", "")).startswith("instagram")
        for marker in ("require_login", "not authenticated"))
    session_hint = "錯誤特徵指向共用登入（session）失效，需要人工更新登入後才會恢復。" if session_dead else ""
    if ig_cd > now:
        streak = max(1, int(profile_schedule.get("rate_limit_streak") or 0))
        detail = (
            f"Instagram 拒絕了不登入的公開網頁請求，整批抓取暫停（第 {streak} 次退避）；"
            "這條路徑不會使用任何人的 IG 帳號。"
            if profile_public else
            f"Instagram 拒絕了共用登入的請求，整批抓取暫停（第 {streak} 次退避）；"
            f"期間 IG 貼文與頭貼不會更新。{session_hint}"
        )
        incidents.append({
            "id": "ig-posts-cooldown", "severity": "major", "until": ig_cd,
            "title": "Instagram 貼文抓取暫停中",
            "detail": detail})
    if st_cd > now:
        streak = max(1, int(story_schedule.get("rate_limit_streak") or 0))
        incidents.append({
            "id": "ig-stories-cooldown", "severity": "major", "until": st_cd,
            "title": "Instagram 限時動態抓取暫停中",
            "detail": f"限時動態批次被 Instagram 擋下（第 {streak} 次退避）。{session_hint}"})
    if apify.get("exhausted"):
        incidents.append({
            "id": "apify-quota-exhausted", "severity": "major", "until": apify.get("cycleEnd"),
            "title": "Apify 共用爬取額度已用完",
            "detail": "Facebook 貼文、Instagram 限時動態與 IG 貼文備援暫停使用 Apify，"
                      "待免費額度重置後恢復。"})
    elif facebook_interval_hours >= 48:
        remaining = float(apify.get("remainingUsd") or 0)
        incidents.append({
            "id": "apify-slow-pacing", "severity": "minor", "until": None,
            "title": "Apify 共用額度節流中",
            "detail": f"為了讓剩餘 Apify 額度（US${remaining:.2f}）撐到重置日，每天只花平均分攤的額度，"
                      "並由 Facebook 粉專、Instagram 限時動態與 Instagram 貼文備援平分；"
                      f"依目前額度，Facebook 每個粉專約每 {facebook_interval_hours / 24:.1f} 天輪抓一次，"
                      "Instagram 貼文的抓取間隔也會依額度等比例拉長；額度重置或增加後會自動縮短。"})
    return incidents


def apify_quota(refresh: bool = True) -> dict:
    """Return sanitized aggregate and per-account limits; tokens never leave the server."""
    return pool_status(refresh=refresh)


def crawl_schedule_snapshot(*, now: float | None = None) -> dict:
    """Estimate the next run from local schedules and already-verified pool quota."""
    from run_pipeline import instagram_batch_size

    now = time.time() if now is None else float(now)
    apify = pool_status(refresh=False, now=now)
    sources = source_registry()
    facebook_count = sum(source["kind"] == "facebook" for source in sources)
    facebook_interval = recommended_interval_hours(apify, source_count=facebook_count, now=now)
    schedules = {
        "instagram_profile": _read_json(ROOT / "state" / "instagram_public_profile_schedule.json"),
        "instagram_story": _read_json(ROOT / "state" / "instagram_apify_stories_schedule.json"),
    }
    for source in sources:
        if source["kind"] == "facebook":
            source["targetIntervalHours"] = facebook_interval
        elif source["kind"] in schedules:
            account = (schedules[source["kind"]].get("accounts") or {}).get(source["username"], {})
            if account.get("interval_hours"):
                source["targetIntervalHours"] = float(account["interval_hours"])
    return {
        "generatedAt": now, "sources": sources,
        "usableApifyAccounts": apify.get("usableAccountCount", 0),
        "instagramBatchSize": instagram_batch_size(apify),
    }


def build_status_payload(*, refresh_apify: bool = True, now: float | None = None) -> dict:
    now = float(now or time.time())
    ledger = load_ledger()
    inbox_latest = _inbox_last_success()
    pipeline = _read_json(ROOT / "state" / "pipeline.json")
    profile_schedule = _read_json(ROOT / "state" / "instagram_public_profile_schedule.json")
    story_schedule = _read_json(ROOT / "state" / "instagram_apify_stories_schedule.json")
    if not stories_enabled():
        story_schedule = {}
        (pipeline.get("last_results") or {}).pop("stories", None)
    facebook_schedule = _read_json(ROOT / "state" / "facebook_schedule.json")
    social_schedule = _read_json(ROOT / "state" / "social_schedule.json")
    apify = apify_quota(refresh=refresh_apify)
    facebook_count = sum(
        row.get("active", "true").strip().lower() not in {"false", "link"}
        for row in read_sources_csv("fb_pages.csv")
    )
    facebook_interval = recommended_interval_hours(apify, source_count=facebook_count, now=now)
    rows = []
    for source in source_registry(facebook_interval_hours=facebook_interval):
        entry = _current_ledger_entry(source, ledger.get(source["id"], {}))
        last_attempt = entry.get("lastAttempt")
        # Profile/feed inbox timestamps cannot prove that the independent story
        # endpoint was queried.  Stories only gain an exact success time from
        # their own telemetry going forward.
        last_success = entry.get("lastSuccess")
        if not last_success and source["kind"] != "instagram_story":
            last_success = inbox_latest.get(source["sourceId"])
        next_due = None
        instagram_cooldown = 0.0
        if source["kind"] in {"instagram_profile", "instagram_story"}:
            schedule = profile_schedule if source["kind"] == "instagram_profile" else story_schedule
            account = (schedule.get("accounts") or {}).get(source["username"], {})
            last_attempt = account.get("last_attempt") or last_attempt
            # A source absent from the replacement scheduler has not yet been
            # attempted by that scheduler, so it is due now even if an older
            # collector fetched the same content recently.
            next_due = account.get("next_eligible") if account else now
            if account.get("interval_hours"):
                source["targetIntervalHours"] = float(account["interval_hours"])
            cooldown = float(schedule.get("global_cooldown_until") or 0)
            instagram_cooldown = cooldown
            if cooldown > (next_due or 0):
                next_due = cooldown
        elif source["kind"] == "facebook":
            account = (facebook_schedule.get("accounts") or {}).get(source["username"], {})
            last_attempt = account.get("last_attempt") or last_attempt or pipeline.get("last_fb_run")
            next_due = account.get("next_eligible") or (
                (float(last_attempt) + facebook_interval * 3600) if last_attempt else now)
        elif source["kind"] in {"threads", "x"}:
            account = (social_schedule.get("accounts") or {}).get(f"{source['kind']}:{source['username']}", {})
            last_attempt = account.get("last_attempt") or last_attempt or pipeline.get("last_social_run")
            next_due = account.get("next_eligible") or (
                (float(last_attempt) + 20 * 3600) if last_attempt else now)
        else:
            try:
                pipeline_last = datetime.fromisoformat(str(pipeline.get("last_run", "")).replace("Z", "+00:00")).timestamp()
            except ValueError:
                pipeline_last = 0
            last_attempt = last_attempt or pipeline_last or None
            next_due = (float(last_attempt) + source["targetIntervalHours"] * 3600) if last_attempt else now
        if next_due is None:
            next_due = (float(last_success) + source["targetIntervalHours"] * 3600) if last_success else now
        error = str(entry.get("lastError") or "")
        blocked = ""
        if error and instagram_cooldown > now:
            blocked = "Instagram 公開來源冷卻中"
        elif source["kind"] == "facebook" and apify.get("exhausted"):
            blocked = "Apify 本期額度已用完"
        category = error_category(error)
        if category == "quota_wait":
            blocked = "等待免費額度／每日配額（上次嘗試受限）"
        if blocked and not category:
            category = "quota_wait" if "額度" in blocked else "fetch_error"
        age_hours = (now - float(last_success)) / 3600 if last_success else None
        missed = age_hours is None or not 0 <= age_hours <= source["targetIntervalHours"]
        state = "blocked" if blocked else ("error" if error else ("due" if next_due <= now or missed else "ok"))
        rows.append({
            **source, "lastAttempt": last_attempt, "lastSuccess": last_success,
            "nextDue": next_due, "averageIntervalHours": _average_interval(entry.get("successHistory", [])),
            "lastItems": int(entry.get("lastItems") or 0), "lastError": public_error(error),
            "consecutiveFailures": int(entry.get("consecutiveFailures") or 0),
            "status": state, "requestable": True, "blockedReason": blocked,
            "errorCategory": category, "successAgeHours": age_hours,
            "missedTarget": missed,
            "overdueTwoIntervals": age_hours is not None and age_hours > source["targetIntervalHours"] * 2,
            "consecutiveEmptySuccesses": int(entry.get("consecutiveEmptySuccesses") or 0),
        })
    counts = {
        "sources": len(rows), "due": sum(r["status"] == "due" for r in rows),
        "errors": sum(r["status"] == "error" for r in rows),
        "blocked": sum(r["status"] == "blocked" for r in rows),
        "fresh": sum(r["status"] == "ok" for r in rows),
    }
    usage = api_usage_summary(now)
    apify = {**apify, "allocation": apify_spend_summary(apify, now=now)}
    payload = {
        "generatedAt": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
        "snapshotMaxAgeHours": SNAPSHOT_MAX_AGE_HOURS,
        "pipeline": {"lastRun": pipeline.get("last_run"),
                     "lastCompletedRun": pipeline.get("last_run"),
                     "completionScope": "last completed cycle known before snapshot publication",
                     "lastResults": pipeline.get("last_results", {}),
                     "intervalHours": 3.0},
        "counts": counts, "apiUsage": usage, "apify": apify,
        "coverage": coverage_summary(rows, now=now),
        "coverageByKind": {kind: coverage_summary([r for r in rows if r["kind"] == kind], now=now)
                           for kind in sorted({r["kind"] for r in rows})},
        "incidents": detect_incidents(now=now, profile_schedule=profile_schedule,
                                      story_schedule=story_schedule, apify=apify,
                                      facebook_interval_hours=facebook_interval, rows=rows),
        "methods": method_summaries(rows),
        "sources": rows,
    }
    payload["health"] = assess_health(payload, now=now)
    return payload
