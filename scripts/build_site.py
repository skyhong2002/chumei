"""組站：extraction + NYCU LIFE 結構化活動 → site/data、site/api、site/feeds、詳情頁、sitemap。"""

import csv
import hashlib
import html
import io
import json
import re
import sys
from collections import Counter
from datetime import datetime, date, timedelta, timezone
from difflib import SequenceMatcher
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urljoin, urlparse, urlsplit

import requests

from chumei_lib import stories_enabled, load_env, now_iso, read_sources_csv, ROOT, TZ_TAIPEI
from event_categories import CAT_SLUG, normalize_event_category
from free_meals import meal_evidence
from event_time import (event_end, event_has_not_ended, event_discovery_time,
                        first_valid_evidence_time, validated_evidence_time)
from data_quality import (missing_venue, apply_quality_reviews, event_quality_issues,
                          build_quality_report, write_quality_report)
from event_curation import merge_reviewed_events, is_period_event, write_merged_event_pages

from public_contacts import minimize_contacts, public_text
from site_paths import build_site_dir
from post_media import cached_post_media, save_post_media

SITE = build_site_dir()
BASE_URL = "https://chumei.observe.tw"
EXTRACT_DIR = ROOT / "state" / "extraction"
POSTER_DIR = SITE / "assets" / "posters"
POST_IMG_DIR = SITE / "assets" / "posts"
FEED_LIMIT = 300          # 河道最多保留幾則最近貼文
FEED_STALE_DAYS = 14      # 收錄落差超過這個天數的舊文不搭收錄序，回歸發文時間排序
FEED_TEXT_LIMIT = 2000    # 貼文全文上限（超過才截斷）
FEED_FOLD_CHARS = 220     # 超過這個字數就先摺疊、附「顯示全文」
VERSIONED_ASSETS = ("tokens.css", "site.css", "app.js")

SCHOOL_LABEL = {"nthu": "清大", "nycu": "陽明交大", "both": "清大×交大", "external": "校外"}
CAMPUS_LABEL = {
    "nthu-main": "清大校本部", "nthu-nanda": "清大南大校區",
    "nycu-guangfu": "交大光復校區", "nycu-boai": "交大博愛校區",
    "nycu-yangming": "陽明校區", "online": "線上", "other": "其他地點",
}
ORG_LABEL = {"official": "校方", "department": "系所", "club": "社團", "external": "校外單位"}
CAMPUS_GEO = {
    "nthu-main": (24.7929, 120.9937),
    "nthu-nanda": (24.7934, 120.9647),
    "nycu-guangfu": (24.7874, 120.9972),
    "nycu-boai": (24.7977, 120.9819),
    "nycu-yangming": (25.12256, 121.51296),
}


def public_extractions(path, held=None):
    from chumei_lib import legacy_report_urls
    legacy = legacy_report_urls() if path.stem == "user_submission" else set()
    for pid, rec in json.loads(path.read_text()).items():
        if pid in legacy and rec.get("submission_note_excluded") is not True:
            if held is not None:
                held.update(e["id"] for e in rec.get("events", []))
            continue
        yield pid, rec


def load_events(now=None, *, held=None):
    now = now if now is not None else now_iso()
    events = []
    nl = ROOT / "state" / "nycu_life_activities.json"
    if nl.exists():
        nl_events = json.loads(nl.read_text())
        # first_seen 用 seen-state 的首次收錄時間，否則貼文時間每次 build 都會被蓋成現在
        seen_path = ROOT / "state" / "seen" / "nycu-life-api.json"
        seen = json.loads(seen_path.read_text()) if seen_path.exists() else {}
        for ev in nl_events:
            pid = (ev.get("source") or {}).get("post_id")
            ts = seen.get(f"nycu_life_api\t{pid}")
            ev["first_seen"] = first_valid_evidence_time((
                ev.get("first_seen"), ev.get("first_seen_at"), ts,
            ), now)
        events += nl_events
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        for pid, rec in public_extractions(path, held):
            for ev in rec.get("events", []):
                ev["first_seen"] = first_valid_evidence_time((
                    ev.get("first_seen"), ev.get("first_seen_at"),
                    rec.get("first_seen"), rec.get("ts"),
                ), now)
                # 同貼文的例行時段（社課），Telegram 推播時附一行
                if rec.get("recurrings"):
                    ev["post_recurrings"] = [
                        {k: r.get(k) for k in ("title", "weekday", "time", "venue")}
                        for r in rec["recurrings"]]
                events.append(ev)
    return [normalize_event_category(e) for e in events]


WEEKDAY_ZH = "一二三四五六日"


def recurring_label(r):
    lab = f"每週{WEEKDAY_ZH[r['weekday'] - 1]} {r['time']} {r['title']}"
    return lab + (f"（{r['venue']}）" if r.get("venue") else "")


def load_recurrings():
    """例行時段（定期社課）：sid → 去重後清單。半年內有貼文重申才算數，避免陳年資訊誤導。"""
    cutoff = (datetime.now(TZ_TAIPEI) - timedelta(days=180)).isoformat()
    best = {}  # (sid, weekday, time) → recurring（取最新一次宣告）
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        for pid, rec in public_extractions(path):
            for r in rec.get("recurrings", []):
                minimize_contacts(r)
                ts = rec.get("ts") or ""
                if ts < cutoff:
                    continue
                sid = (r.get("source") or {}).get("source_id") or path.stem
                key = (sid, r["weekday"], r["time"])
                if ts > best.get(key, ({}, ""))[1]:
                    best[key] = ({**r, "sid": sid, "seen": ts}, ts)
    by_sid = {}
    for (sid, _, _), (r, _) in sorted(best.items()):
        by_sid.setdefault(sid, []).append(r)
    return by_sid


def apply_overrides(events):
    by_id = {e["id"]: e for e in events}
    for row in read_sources_csv("event_overrides.csv"):
        ev = by_id.get(row["event_id"])
        if not ev:
            continue
        field, value = row["field"], row["value"]
        if value in ("", "null"):
            value = None
        if field == "status" and value == "rejected":
            ev["status"] = "rejected"
        elif field in ev or field in ("start_at", "end_at", "campus", "venue", "title", "category", "school", "source_timezone"):
            ev[field] = value
            if ev.get("status") == "review":
                ev["status"] = "published"
    return [normalize_event_category(e) for e in events if e.get("status") != "rejected"]


def norm_title(t):
    return re.sub(r"[\W_]+", "", (t or "").lower())


def _bigrams(s):
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) > 1 else {s}


def _similar(a, b):
    """正規化標題相似：包含關係或 bigram Jaccard ≥ 0.6。
    短字串（≤5 字）只差一字 Jaccard 也會壓線過（羽球／網球夏令營），改要求完全相等。"""
    if not a or not b:
        return False
    if min(len(a), len(b)) <= 5:
        return a == b
    if a in b or b in a:
        return True
    ba, bb = _bigrams(a), _bigrams(b)
    return len(ba & bb) / max(1, len(ba | bb)) >= 0.6


def _title_overlap(a, b):
    A, B = _bigrams(norm_title(a)), _bigrams(norm_title(b))
    return len(A & B) / max(1, len(A | B))


def _post_key(e):
    src = e["source"]
    return (src["source_id"], src["post_id"])


def _post_keys(e):
    """活動涵蓋的所有貼文（主來源＋已併入的轉貼）。"""
    return {_post_key(e)} | {(p.get("source_id"), p.get("post_id")) for p in e.get("alt_posts", [])}


def _source_ids(e):
    return {sid for sid, _ in _post_keys(e)}


@lru_cache(maxsize=1)
def _post_norm_texts():
    """(source_id, post_id) → 正規化貼文原文。太短的貼文比對不可靠（「本週社課照常」
    兩篇不相干的也會高度相似），直接不納入。"""
    from chumei_lib import iter_inbox
    out = {}
    for it in iter_inbox():
        t = _feed_norm_text(it.get("text"))
        if len(t) >= 40:
            out[(it["source_id"], it["post_id"])] = t
    return out


def dedupe(events):
    def meal_slot(event):
        return (event.get("start_at"), event.get("end_at"), bool(event.get("all_day")),
                event.get("campus"), event.get("venue"))

    slots_by_post = {_post_key(e): meal_slot(e) for e in events}
    events = merge_reviewed_events(events)
    def score(e):
        plat = {"api": 3, "bulletin": 1}.get(e["source"]["platform"], 0)
        return plat + e["extraction"]["confidence"] + (1 if e.get("venue") else 0) + (0 if e.get("all_day") else 1)

    # 第一階段：標題前綴＋日期完全相同
    groups = {}
    for e in events:
        day = (e.get("start_at") or "")[:10]
        groups.setdefault((norm_title(e["title"])[:24], day), []).append(e)
    # 併進來的標題要留著：後面幾階段拿代表標題比對會漏掉「A≁B、B≈C」的鏈狀重複
    alt_titles = {}

    def absorb(keep, dup_e):
        """dup_e 併入 keep：原始貼文完整記錄進 alt_posts（顯示用），網址進 alt_sources（相容舊 API）。"""
        keep.setdefault("alt_posts", []).append(dup_e["source"])
        keep["alt_posts"] += dup_e.get("alt_posts", [])
        keep["alt_sources"] = [p.get("url") for p in keep["alt_posts"] if p.get("url")]
        if dup_e.get("merged_event_ids"):
            keep["merged_event_ids"] = sorted(set(keep.get("merged_event_ids", []) + [dup_e["id"]] + dup_e["merged_event_ids"]))
        alt_titles.setdefault(keep["id"], []).append(dup_e["title"])
        alt_titles[keep["id"]] += alt_titles.pop(dup_e["id"], [])

    def titles_of(e):
        return [e["title"], *alt_titles.get(e["id"], [])]

    def merge_bucket(grp, matches):
        """桶內合併。兩條規則貫穿所有階段：
        1. 同一篇貼文抽出的多場活動（三個投票所、四條縱走路線、羽球／桌球社課）
           是抽取器刻意拆開的不同場次，永遠不互相合併；
        2. 一篇貼文對上另一篇同內容貼文時，各場依標題相似度一一配對，
           不會整批壓成一場（代表事件吸走一篇貼文後就不再吃它的其他場次）。
        """
        kept = []
        for e in sorted(grp, key=score, reverse=True):
            cands = [k for k in kept if not (_post_keys(k) & _post_keys(e)) and matches(k, e)]
            if cands:
                dup = max(cands, key=lambda k: _title_overlap(k["title"], e["title"]))
                absorb(dup, e)
                if e.get("school") != dup.get("school"):
                    dup["school"] = "both"  # 跨校轉發＝兩校聯合
            else:
                kept.append(e)
        return kept

    stage1 = []
    for grp in groups.values():
        stage1 += merge_bucket(grp, lambda k, e: True)

    # 第一階段半：跨平台同文貼文（IG／Threads／FB 重貼、兩社合體貼文）抽出的活動是同一場。
    # 標題由 LLM 各自生成，同一篇貼文兩邊可以寫成「投資銀行實務工作坊」與「Investment
    # Banking Workshop」，比標題永遠救不回來；改比貼文原文，同時段的活動一一配對。
    # 一篇貼文列多場次時（同時段的四齣戲）依標題相似度配對，不整批併成一場；
    # 同一篇貼文自己抽出的多場永不互相合併。
    texts = _post_norm_texts()

    def twin_post(k, e):
        return _feed_same_post(texts.get(_post_key(e)), texts.get(_post_key(k)))

    slots = {}
    for e in stage1:
        slots.setdefault(((e.get("start_at") or "")[:16], bool(e.get("all_day"))), []).append(e)
    twinned = []
    for grp in slots.values():
        twinned += merge_bucket(grp, twin_post)

    # 第二階段：同一天、標題相似（同活動多貼文/轉發）。
    # 跨平台轉發常見「社名＋活動名」vs「活動名」——剝掉主辦名後核心相同也視為同活動。
    def title_core(e):
        """回傳（剝掉主辦名的核心標題, 是否真的剝到）。"""
        t, stripped = norm_title(e["title"]), False
        # 用 dict.fromkeys 而不是 set：set 的走訪順序受 hash 隨機化影響，
        # 同一份輸入每次 build 會剝出不同的核心標題，去重結果跟著飄。
        for cand in dict.fromkeys([norm_title(e.get("organizer") or ""), _norm_org(e.get("organizer") or "")]):
            if cand and len(cand) >= 3 and cand in t and len(t) - len(cand) >= 3:
                t, stripped = t.replace(cand, ""), True
        return t, stripped

    def same_core(k, e):
        (ck, sk), (ce, se) = title_core(k), title_core(e)
        if not ck or ck != ce:
            return False
        # 兩邊各自剝掉不同的主辦名，剩下的共同核心是「社團博覽會攤位」這種泛稱——
        # 不同社團在同一場博覽會各自擺攤，是不同活動。
        return not (sk and se and _norm_org(k.get("organizer") or "") != _norm_org(e.get("organizer") or ""))

    # 同帳號連發多篇貼文宣傳同一場活動，標題每次寫法不同（「工工新生北區茶會」vs
    # 「工業工程與管理學系北區新生茶會」）會低於相似門檻；改用「同帳號＋不同貼文＋
    # 開始時間到分相同＋地點相容」判定，標題只需沾到邊（≥2 個共同 bigram）。
    def same_slot(k, e):
        if k.get("all_day") or e.get("all_day") or k.get("start_at") != e.get("start_at"):
            return False
        if _post_keys(k) & _post_keys(e):
            return False  # 同一篇貼文抽出的多場次（同時段的四齣戲）本來就是不同活動
        va, vb = norm_title(k.get("venue")), norm_title(e.get("venue"))
        venue_ok = bool(va and vb and (va in vb or vb in va or _similar(va, vb)))
        pairs = [(norm_title(a), norm_title(b)) for a in titles_of(k) for b in titles_of(e)]
        if _source_ids(k) & _source_ids(e):
            for ta, tb in pairs:
                ba, bb = _bigrams(ta), _bigrams(tb)
                if len(ba & bb) < 2:
                    continue
                if va and vb:
                    return venue_ok
                # 缺地點佐證時提高標題門檻：只共享尾綴（「游泳／羽球夏令營」）不算同活動
                if len(ba & bb) / max(1, len(ba | bb)) >= 0.4:
                    return True
            return False
        # 跨帳號（主辦與轉發單位各自發文、副標改寫）要更硬的證據：
        # 起訖時間全等＋地點相容＋標題共同前綴夠長（系列名，如「台灣矽谷解密：」）。
        # 前綴不能太短，免得「社團博覽會Ａ社攤位」「社團博覽會Ｂ社攤位」這類同場不同攤被誤併。
        if not venue_ok or k.get("end_at") != e.get("end_at"):
            return False
        return any(next((i for i, (x, y) in enumerate(zip(ta, tb)) if x != y), min(len(ta), len(tb))) >= 6
                   for ta, tb in pairs)

    def similar_titles(k, e):
        """代表標題用完整相似度（含包含關係）；併進來的標題只認 bigram 相似度——
        轉貼常留下沒有主辦前綴的通用寫法（「北區新生茶會」），拿它做「包含即相似」
        會把材料系的茶會接到數學系的茶會上。"""
        if _similar(norm_title(k["title"]), norm_title(e["title"])):
            return True
        return any(min(len(a), len(b)) > 5 and _title_overlap(a, b) >= 0.6
                   for a in map(norm_title, titles_of(k)) for b in map(norm_title, titles_of(e)))

    def same_event(k, e):
        return similar_titles(k, e) or same_core(k, e) or same_slot(k, e)

    by_day = {}
    for e in twinned:
        by_day.setdefault((e.get("start_at") or "")[:10], []).append(e)
    out = []
    for grp in by_day.values():
        out += merge_bucket(grp, same_event)
    for event in out:
        # Title/date deduplication is looser than evidence for a specific meal.
        # Suppress contradictory announcements regardless of discovery order.
        sources = [event["source"], *event.get("alt_posts", [])]
        event.pop("free_meal", None)
        conflict = any(p.get("free_meal") is False for p in sources)
        for post in sources:
            offered = post.pop("free_meal", None)
            key = post.get("source_id"), post.get("post_id")
            same_session = post is event["source"] or (
                not missing_venue(event) and slots_by_post.get(key) == meal_slot(event))
            if offered and not conflict and same_session:
                event["free_meal"] = post["free_meal"] = True
    return out


def load_venues():
    rows = read_sources_csv("venues.csv")
    for r in rows:
        r["aliases"] = [a.strip() for a in (r.get("aliases") or "").replace("；", ";").split(";") if a.strip()]
    return rows


# 明確的校外場館、非本站校區所在縣市優先於名錄和抽取結果。
# LIFE 會在場地前加上來源的校區欄。多地點記錄保留原判斷。
_OFF_CAMPUS = re.compile(
    r"衛武營|那羅(?:部落|泰雅文苑)|[台臺]北市(?!北投區)[\u4e00-\u9fff]{2}區|新竹縣|高雄市|桃園市|[臺台][中南]市|基隆市|新北市|"
    r"嘉義[市縣]|苗栗縣|彰化縣|南投縣|雲林縣|屏東縣|宜蘭縣|花蓮縣|[臺台]東縣|澎湖縣|金門縣|連江縣")
_LIFE_PREFIX = re.compile(r"^(?:陽明|光復|博愛)\s+")
_LOCAL_CITY = re.compile(r"[臺台]北市|新竹市")
_PARTNER = re.compile(r"[（(]\s*(?:與|和|由)[^()（）;；]*?(?:合辦|協辦|主辦)\s*[）)]")
_UNMAPPED_CAMPUS = re.compile(r"(?:六家|歸仁)校區")
_VAGUE_LOCAL = re.compile(r"(?:新竹市|[台臺]北市)(?:[\u4e00-\u9fff]{1,3}區)?\s*(?:活動中心|體育館|圖書館)?")
_CAMPUS_ADDRESSES = {
    "nthu-main": re.compile(r"新竹市(?:東區)?光復路二段101號"),
    "nycu-guangfu": re.compile(r"新竹市(?:東區)?大學路1001號"),
    "nycu-yangming": re.compile(r"[臺台]北市(?:北投區)?立農街二段155號"),
}


def _unmapped_location(venue):
    return (_UNMAPPED_CAMPUS.search(venue) or _VAGUE_LOCAL.fullmatch(_LIFE_PREFIX.sub("", venue))
            or re.search(r"號\s*(?:之\s*\d+\s*)?(?:旁|附近|對面)", venue))


def off_campus_venue(venue, campus):
    venue = _PARTNER.sub("", venue)
    depth = 0
    for char in venue:
        if char in "(（":
            depth += 1
        elif char in ")）":
            depth = max(0, depth - 1)
        elif not depth and char in ";；":
            return False
    city = _LOCAL_CITY.search(venue)
    return bool(_OFF_CAMPUS.search(venue) or
                (city and campus in CAL_CITY and city.group().replace("台", "臺") != CAL_CITY[campus]))


# 校區判定規則（依序，先命中先贏）：
#   1. 場地字串明講校區：陽明校區／YM Campus／山下 → 陽明；光復校區／Guangfu／交大校區 → 光復；博愛校區 → 博愛。
#   2. 主辦單位在名錄裡有校區（陽明分會、陽明○○社、交大○○系學會⋯）：
#      陽明單位 → 一律陽明（活動中心、體育館、大禮堂兩校區都有，抽取器常猜成光復）；
#      交大單位 → 只在抽取器沒判斷出校區時補成光復。
#   3. 線上／校外（online／other）不動；其餘維持抽取器的判斷。
_VENUE_YANGMING = re.compile(r"陽明\s*校區|YM\s*Campus|Yangming|山下", re.I)
_VENUE_GUANGFU = re.compile(r"光復\s*校區|Guangfu|交大\s*校區|^光復\b", re.I)
_VENUE_BOAI = re.compile(r"博愛\s*校區|Boai", re.I)


def infer_campus(events, sid_to_entry):
    """回傳 (改動數, 明細)；明細供 build log 追蹤。"""
    changed = []
    for e in events:
        before = e.get("campus")
        if before == "online":
            continue
        venue = _PARTNER.sub("", e.get("venue") or "").strip()
        after = before
        address = next((key for key, pattern in _CAMPUS_ADDRESSES.items() if pattern.search(venue)), None)
        unmapped = _UNMAPPED_CAMPUS.search(venue)
        if unmapped or _LOCAL_CITY.fullmatch(venue):
            e.pop("geo", None)
            after = None
        elif address and not re.search(r"附近|對面|[;；]|號\s*(?:旁|之)", venue):
            after = address
        elif before == "other" or e.get("school") not in ("nycu", "both"):
            pass
        elif _VENUE_YANGMING.search(venue):
            after = "nycu-yangming"
        elif _VENUE_GUANGFU.search(venue):
            after = "nycu-guangfu"
        elif _VENUE_BOAI.search(venue):
            after = "nycu-boai"
        else:
            ent = sid_to_entry.get((e.get("source") or {}).get("source_id")) or {}
            org_campus = ent.get("campus")
            if org_campus == "yangming":
                after = "nycu-yangming"
            elif org_campus == "guangfu" and not before:
                after = "nycu-guangfu"
        if not unmapped and off_campus_venue(venue, after):
            after = "other"
            e["venue"] = _LIFE_PREFIX.sub("", e["venue"].strip())
        elif _unmapped_location(venue):
            after = None
        if after != before:
            e["campus"] = after
            changed.append((e["id"], before, after, e.get("title", "")[:24]))
    return changed


def attach_geo(events, venues):
    """venue 字串 → 建築座標；無精確場館時退回校區約略位置。"""
    def match(venue, cands):
        hits = []
        for v in cands:
            for key in [v["name"], *v["aliases"]]:
                if len(key) >= 2 and key in venue:
                    hits.append((len(key), v))
                    break
        if not hits:
            return None
        top = max(h[0] for h in hits)
        best = [v for l, v in hits if l == top]
        # 不同校區同名建築（體育館、活動中心⋯）無法裁決時放棄，寧缺勿錯
        if len({v["campus"] for v in best}) > 1:
            return None
        return best[0]

    n = 0
    for e in events:
        venue = _PARTNER.sub("", e.get("venue") or "").strip()
        if _unmapped_location(venue):
            e.pop("geo", None)
            continue
        venue = venue.replace("浩然圖書館", "浩然圖書資訊中心")
        if missing_venue(e):
            venue = ""
            e.pop("geo", None)  # Never retain a precise marker for an unknown venue.
        campus = e.get("campus")
        if campus == "online":
            continue
        hit = None
        if venue and campus in CAMPUS_GEO:
            # 已知實體校區時只能在該校區內配對。同名場館在不同學校／校區很常見，
            # 缺少本校區登錄時寧可退回校區中心，也不能被另一校區唯一登錄的泛稱帶走。
            hit = match(venue, [v for v in venues if v["campus"] == campus])
        elif venue:
            candidates = venues
            if off_campus_venue(venue, campus) or _LOCAL_CITY.search(venue):
                # 城市相符時保留校名或明確館名，不拿泛稱猜校區。
                candidates = [v for v in venues if v["campus"] == "other" or (
                    not off_campus_venue(venue, v["campus"]) and
                    any(key in venue and re.search("清大|清華大學|交大|交通大學|陽明大學|旺宏館|浩然圖書資訊中心", key)
                        for key in [v["name"], *v["aliases"]]))]
                e.pop("geo", None)  # External pins must still pass the query checks below.
            hit = match(venue, candidates)
            if hit and hit["campus"] in CAMPUS_LABEL and hit["campus"] != "online":
                e["campus"] = hit["campus"]
        if hit:
            e["geo"] = {"lat": float(hit["lat"]), "lng": float(hit["lng"]), "name": hit["name"]}
            n += 1
            continue

        # 未寫教室的 ICT 訓練以官方主要基地工程一館標示為約略位置。
        if not venue and "ICT創創工坊" in (e.get("organizer") or ""):
            base = next((v for v in venues if v["campus"] == "nycu-guangfu" and v["name"] == "工程一館"), None)
            if base:
                e["geo"] = {"lat": float(base["lat"]), "lng": float(base["lng"]),
                            "name": "ICT 創創工坊（工程一館約略位置）", "approximate": True}
                n += 1
                continue

        # 活動確定屬於某實體校區但未公告教室時，仍讓地圖可見，並明確標示精度。
        campus = e.get("campus")
        if campus in CAMPUS_GEO:
            lat, lng = CAMPUS_GEO[campus]
            label = CAMPUS_LABEL[campus]
            e["geo"] = {"lat": lat, "lng": lng, "name": f"{label}（約略位置）", "approximate": True}
            n += 1
    return n


GEOCODE_CACHE = ROOT / "data" / "sources" / "geocode.json"
_GEO_UNKNOWN = re.compile(r"未公布|未定|待定|線上|另行通知|TBA", re.I)
_GEO_ADDR = re.compile(
    r"(?:[台臺]北市|新北市|桃園市|[台臺]中市|[台臺]南市|高雄市|基隆市|新竹[市縣]|嘉義[市縣]|"
    r"苗栗縣|彰化縣|南投縣|雲林縣|屏東縣|宜蘭縣|花蓮縣|[台臺]東縣)[^，,；;（）()]*?[路街][^，,；;（）()]*")


# 店名式查詢的門檻：泛稱（社辦、重訓室、體育館…）丟給 Nominatim 會亂配到全台同名地點
_GEO_PLACEY = re.compile(r"[市縣]|[台臺][北中南]|高雄|桃園|新竹|基隆|店|館|空間|餐酒|餐廳|咖啡|cafe|廣場|園區", re.I)


def _geo_queries(venue):
    """依序嘗試的查詢：完整地址 → 去門牌號的路段 → 店名（需含場所詞）。"""
    venue = _PARTNER.sub("", venue).strip()
    if _unmapped_location(venue):
        return []
    qs = []
    m = _GEO_ADDR.search(venue)
    if m:
        addr = m.group(0)
        qs.append(addr)
        street = re.sub(r"[\d\s]+[-之\d\s]*號.*$", "", addr).strip()  # 台灣門牌 Nominatim 常查無，退回路段（含「302 號」空格寫法）
        if street != addr and len(street) >= 6:
            qs.append(street)
    name = re.sub(r"[（(].*?[）)]", "", venue).strip()
    name = re.split(r"[｜|，,；;]", name)[0].strip()
    if ((_LOCAL_CITY.search(venue) and not _LOCAL_CITY.search(name)) or
            (off_campus_venue(venue, "other") and not off_campus_venue(name, "other"))):
        return qs  # 不把「公共圖書館（高雄市鳳山區）」截成全台同名的「公共圖書館」
    if len(name) >= 4 and _GEO_PLACEY.search(name):
        qs.append(name)
    return qs


def geocode_external(events):
    """校外場地（campus=other/未知）用 Nominatim 補座標；結果快取避免重打。

    新生茶會季常見台北/台中/台南店家，很多 venue 直接附地址——
    這些不該被歸為「無法定位」。命中寫 external 標記；查無結果的
    七天後才會重試一次。
    """
    import time as _time

    try:
        cache = json.loads(GEOCODE_CACHE.read_text())
    except Exception:
        cache = {}
    changed = False
    n = 0
    for e in events:
        if e.get("geo"):
            continue
        venue = (e.get("venue") or "").strip()
        if not venue or e.get("campus") not in (None, "", "other"):
            continue
        if _GEO_UNKNOWN.search(venue):
            continue
        ent = cache.get(venue)
        stale_miss = ent and ent.get("lat") is None and _time.time() - ent.get("t", 0) > 7 * 86400
        if ent is None or stale_miss:
            if load_env().get("CHUMEI_BUILD_OFFLINE") == "1":
                continue
            hit = None
            used_q = None
            failed = False
            for q in _geo_queries(venue):
                try:
                    r = requests.get(
                        "https://nominatim.openstreetmap.org/search",
                        params={"format": "json", "limit": 1, "countrycodes": "tw", "q": q},
                        headers={"User-Agent": "chumei.observe.tw geocoder"},
                        timeout=10,
                    )
                    r.raise_for_status()
                    res = r.json()
                    _time.sleep(1.1)  # Nominatim 禮貌頻率
                    if res:
                        hit = (float(res[0]["lat"]), float(res[0]["lon"]))
                        used_q = q
                        break
                except Exception:
                    failed = True
                    break
            if failed:
                continue  # 網路失敗不寫快取，下輪 build 再試
            cache[venue] = {"lat": hit and hit[0], "lng": hit and hit[1], "q": used_q, "t": int(_time.time())}
            changed = True
            ent = cache[venue]
        if (ent and ent.get("lat") and (_LOCAL_CITY.search(venue) or _unmapped_location(venue)
                or off_campus_venue(venue, "other")) and ent.get("q") not in _geo_queries(venue)):
            continue  # 舊快取可能只用了泛稱
        if ent and ent.get("lat"):
            name = re.sub(r"[（(].*?[）)]", "", venue).strip() or venue
            e["geo"] = {"lat": ent["lat"], "lng": ent["lng"], "name": name, "external": True}
            n += 1
    if changed:
        GEOCODE_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    return n


def attach_reg_status(events):
    """參加方式雙軸：
    e["reg"] ∈ required（需事先報名）| free（自由入場）| None（未註明）
    e["fee"] ∈ paid | free | None —— 從 LLM 抽的 price 與內文推導。"""
    import re as _re
    FREE_KW = ("免報名", "自由入場", "自由參加", "無需報名", "不須報名", "不需報名", "免費入場")
    NEED_KW = ("報名連結", "報名表", "報名網址", "報名截止", "請報名", "須報名", "需報名", "填寫表單", "購票", "售票")
    PAID_RE = _re.compile(r"(?:報名費|入場費|門票|票價|收費)[^。\n]{0,10}?(?:NT\$|\$)?\s*\d+\s*元?|購票|售票")
    BENEFIT_RE = _re.compile(r"(?:補助|獎金|首獎|貳獎|參獎|獎品|回饋|折抵|抵用)[^。\n]{0,12}?\d+\s*元")
    n_reg = n_fee = 0
    for e in events:
        text = (e.get("summary") or "") + (e.get("description") or "")
        rr = e.get("registration_required")
        if rr is True:
            e["reg"] = "required"
        elif rr is False:
            e["reg"] = "free"
        elif any(k in text for k in FREE_KW):
            e["reg"] = "free"
        elif e.get("registration_url") or e.get("registration_deadline") or any(k in text for k in NEED_KW):
            e["reg"] = "required"
        else:
            e["reg"] = None

        price = (e.get("price") or "").strip()
        # 補助/獎金的金額是給你錢，不是收費——先剔除再判斷
        fee_text = BENEFIT_RE.sub("", text)
        if price:
            e["fee"] = "free" if ("免費" in price or price.lower() == "free") else "paid"
        elif "免費" in text:
            e["fee"] = "free"
        elif PAID_RE.search(fee_text):
            e["fee"] = "paid"
        else:
            e["fee"] = None
        n_reg += bool(e["reg"])
        n_fee += bool(e["fee"])
    print(f"reg status: {n_reg}/{len(events)} | fee status: {n_fee}/{len(events)}")


POSTER_FAILURES = ROOT / "state" / "poster_failures.json"
# Candidate images that failed (expired signed CDN links, non-images, tiny images)
# are not requested again on every build: ~400 past events kept re-fetching dead
# Instagram/Facebook URLs eight times a day. Upcoming events retry sooner.
POSTER_RETRY_SECONDS = 7 * 86400
POSTER_RETRY_UPCOMING_SECONDS = 6 * 3600


def cache_posters(events):
    """保留原始海報；失效或缺圖時再從原始活動頁找公開主圖。"""
    import time as _time
    from PIL import Image
    from fetch_infonews import HttpClient, parse_detail, _RelaxedAdapter
    from render_source_covers import cached_source_cover

    class DiscoveryParser(HTMLParser):
        VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

        def __init__(self, page_url):
            super().__init__(convert_charrefs=True)
            self.page_url = page_url
            self.meta_images = []
            self.descriptions = []
            self.content_images = []
            self.content_depth = 0

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "meta":
                key = (attrs.get("property") or attrs.get("name") or "").lower()
                content = attrs.get("content") or ""
                if key in ("og:image", "og:image:url", "twitter:image") and content:
                    self.meta_images.append(urljoin(self.page_url, html.unescape(content)))
                elif key == "description" and content:
                    self.descriptions.append(content)
            classes = set((attrs.get("class") or "").split())
            if tag == "div" and ("meditor" in classes or attrs.get("id") == "changeWidh"):
                self.content_depth = 1
            elif self.content_depth and tag not in self.VOID_TAGS:
                self.content_depth += 1
            if self.content_depth and tag == "img" and attrs.get("src"):
                self.content_images.append(urljoin(self.page_url, html.unescape(attrs["src"])))

        def handle_endtag(self, tag):
            if self.content_depth and tag not in self.VOID_TAGS:
                self.content_depth -= 1

    def discover(source_url):
        if not source_url or load_env().get("CHUMEI_BUILD_OFFLINE") == "1":
            return []
        try:
            page = HttpClient(delay=0, timeout=25).get_text(source_url)
            parser = DiscoveryParser(source_url)
            parser.feed(page)
            candidates = list(parser.meta_images)
            if "infonews.nycu.edu.tw" in urlparse(source_url).netloc:
                candidates.extend(parse_detail(page, source_url)[1])
            candidates.extend(parser.content_images)
            for desc in parser.descriptions:
                for raw in re.findall(r'<img\b[^>]+src=["\']([^"\']+)', html.unescape(desc), re.I):
                    candidates.append(urljoin(source_url, html.unescape(raw)))
            out = []
            for candidate in candidates:
                low = candidate.lower()
                if any(token in low for token in ("favicon", "logo", "clear.gif", "fonts.gstatic.com")):
                    continue
                if candidate not in out:
                    out.append(candidate)
            return out
        except Exception as ex:
            print(f"  cover discovery fail {source_url}: {str(ex)[:80]}", file=sys.stderr)
            return []

    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (chumei.observe.tw)"})
    session.mount("https://", _RelaxedAdapter())
    source_cache = {}
    offline = load_env().get("CHUMEI_BUILD_OFFLINE") == "1"
    now = _time.time()
    try:
        failures = json.loads(POSTER_FAILURES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        failures = {}
    failures = {url: at for url, at in failures.items() if now - at < POSTER_RETRY_SECONDS}
    loaded_failures = dict(failures)

    def save_candidate(url, dest, retry_seconds):
        if offline or now - failures.get(url, 0) < retry_seconds:
            return False
        if fetch_candidate(url, dest):
            failures.pop(url, None)
            return True
        failures[url] = now
        return False

    def fetch_candidate(url, dest):
        try:
            r = session.get(html.unescape(url), timeout=25)
            r.raise_for_status()
            if not r.headers.get("content-type", "").startswith("image/") or len(r.content) <= 2000:
                return False
            image = Image.open(io.BytesIO(r.content)).convert("RGB")
            if min(image.size) < 250 or max(image.size) < 400:
                return False
            image.thumbnail((1200, 1200))
            image.save(dest, "JPEG", quality=84, optimize=True)
            return True
        except Exception:
            return False

    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    for e in events:
        url = e.get("poster_image")
        dest = POSTER_DIR / f"{e['id']}.jpg"
        if dest.exists():
            e["poster_image"] = f"/assets/posters/{e['id']}.jpg"
            e["image_kind"] = "source"
            e["cover_image"] = e["poster_image"]
            continue

        candidates = []
        if url and not url.startswith("/assets/posters/"):
            candidates.append(url)
        source_url = (e.get("source") or {}).get("url")
        source_shot_cached = cached_source_cover(source_url)
        if e.get("start_at", "")[:10] >= today and source_url and not source_shot_cached:
            if source_url not in source_cache:
                source_cache[source_url] = discover(source_url)
            candidates.extend(source_cache[source_url])
        retry_seconds = POSTER_RETRY_UPCOMING_SECONDS if e.get("start_at", "")[:10] >= today else POSTER_RETRY_SECONDS
        for candidate in dict.fromkeys(candidates):
            if save_candidate(candidate, dest, retry_seconds):
                break
        if dest.exists():
            e["poster_image"] = f"/assets/posters/{e['id']}.jpg"
            e["image_kind"] = "source"
            e["cover_image"] = e["poster_image"]
        else:
            e["poster_image"] = None
            e["image_kind"] = "illustration"
            e["cover_image"] = "/assets/fallback/event-cover.webp"

    if not offline and failures != loaded_failures:
        POSTER_FAILURES.parent.mkdir(parents=True, exist_ok=True)
        tmp = POSTER_FAILURES.with_suffix(".tmp")
        tmp.write_text(json.dumps(failures, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(POSTER_FAILURES)


def esc(s):
    return html.escape(str(s or ""), quote=True)


def fmt_dt(iso, all_day=False):
    if not iso:
        return ""
    try:
        d = datetime.fromisoformat(iso)
        if not all_day and d.tzinfo is not None:
            d = d.astimezone(TZ_TAIPEI)
    except ValueError:
        return iso
    wd = "一二三四五六日"[d.weekday()]
    base = f"{d.year}/{d.month}/{d.day}（{wd}）"
    if all_day or (d.hour, d.minute) == (0, 0):
        return base
    return f"{base} {d:%H:%M}"


# 活動頁給讀者看的「資料待確認」說法；/quality/ 清單仍用維護者的原始訊息
READER_QUALITY_TEXT = {
    "missing_geo": "還沒有地圖位置，請以原公告的地點為準",
    "approximate_geo": "地圖只標出大概位置，實際會場請看原公告",
    "extraction_review": "這則活動的資訊還在核對中，請以原公告為準",
    "unverified_time": "日期或時間還在確認中，暫時不提供加入行事曆",
}


def fmt_range(start, end, all_day=False):
    """活動頁的時間：同一天只寫一次日期（2026/11/19（四） 18:00–21:00）。"""
    first, last = fmt_dt(start, all_day), fmt_dt(end, all_day)
    if not last or last == first:
        return first
    if first[:-6] == last[:-6] and len(first) > 6 and first[-6] == " " and last[-6] == " ":
        return f"{first}–{last[-5:]}"
    return f"{first} – {last}"


def ics_escape(s):
    return str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


ICS_TZ_BLOCK = (
    "BEGIN:VTIMEZONE\r\nTZID:Asia/Taipei\r\nX-LIC-LOCATION:Asia/Taipei\r\n"
    "BEGIN:STANDARD\r\nTZOFFSETFROM:+0800\r\nTZOFFSETTO:+0800\r\nTZNAME:CST\r\n"
    "DTSTART:19700101T000000\r\nEND:STANDARD\r\nEND:VTIMEZONE"
)


def _ics_stamp(iso):
    """ISO 時間 → ICS UTC 戳記（DTSTAMP／CREATED／LAST-MODIFIED 用）。"""
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone(timedelta(hours=8)))
    return d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def ics_calendar(body, name, description="", url="", color="#5B4BDB"):
    """完整的 VCALENDAR 外殼：RFC 7986 NAME/DESCRIPTION/URL/COLOR、Apple／Google 的 X-WR-*、
    VTIMEZONE（DTSTART 用 TZID 時必備）、REFRESH-INTERVAL。"""
    modified = max(re.findall(r"(?m)^LAST-MODIFIED:(\d{8}T\d{6}Z)\r?$", body), default="")
    head = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//chumei//observe.tw//ZH",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        f"NAME:{ics_escape(name)}", f"X-WR-CALNAME:{ics_escape(name)}",
        f"DESCRIPTION:{ics_escape(description)}" if description else None,
        f"X-WR-CALDESC:{ics_escape(description)}" if description else None,
        "TIMEZONE-ID:Asia/Taipei", "X-WR-TIMEZONE:Asia/Taipei",
        f"URL:{url}" if url else None,
        f"SOURCE;VALUE=URI:{url}" if url else None,
        f"COLOR:{color}" if color else None,
        f"X-APPLE-CALENDAR-COLOR:{color}" if color else None,
        "REFRESH-INTERVAL;VALUE=DURATION:PT3H", "X-PUBLISHED-TTL:PT3H",
        f"LAST-MODIFIED:{modified}" if modified else None,
        ICS_TZ_BLOCK,
    ]
    return "\r\n".join(l for l in head if l) + "\r\n" + (body + "\r\n" if body else "") + "END:VCALENDAR\r\n"


def event_ics(e, now=None):
    uid = f"{e['id']}@chumei.observe.tw"
    now = now or datetime.now(TZ_TAIPEI)
    created = _ics_stamp(event_discovery_time(e, now))
    modified = _ics_stamp(e.get("updated_at")) or created
    # DTSTAMP is required by RFC 5545. A legacy event without observation
    # evidence uses its stable start only here, never as CREATED/publication.
    stamp = created or _ics_stamp(e.get("start_at"))
    lines = ["BEGIN:VEVENT", f"UID:{uid}",
             f"DTSTAMP:{stamp}",
             f"CREATED:{created}" if created else None,
             f"LAST-MODIFIED:{modified}" if modified else None,
             "STATUS:CONFIRMED", "TRANSP:TRANSPARENT"]
    try:
        st = datetime.fromisoformat(e["start_at"])
    except (TypeError, ValueError):
        return ""
    if e.get("all_day"):
        lines.append(f"DTSTART;VALUE=DATE:{st:%Y%m%d}")
        if e.get("end_at"):
            try:
                from datetime import timedelta
                en = datetime.fromisoformat(e["end_at"]) + timedelta(days=1)  # ICS 全日 DTEND 為 exclusive
                lines.append(f"DTEND;VALUE=DATE:{en:%Y%m%d}")
            except ValueError:
                pass
    else:
        if st.tzinfo is None:
            st = st.replace(tzinfo=TZ_TAIPEI)  # Legacy local records; new extraction validates the source zone.
        st = st.astimezone(TZ_TAIPEI)
        lines.append(f"DTSTART;TZID=Asia/Taipei:{st:%Y%m%dT%H%M%S}")
        if e.get("end_at"):
            try:
                en = datetime.fromisoformat(e["end_at"])
                if en.tzinfo is None:
                    en = en.replace(tzinfo=TZ_TAIPEI)
                en = en.astimezone(TZ_TAIPEI)
                lines.append(f"DTEND;TZID=Asia/Taipei:{en:%Y%m%dT%H%M%S}")
            except ValueError:
                pass
    loc = calendar_location(e)
    lines += [
        f"SUMMARY:{ics_escape(e['title'])}",
        f"DESCRIPTION:{ics_escape(calendar_details(e))}",
        f"LOCATION:{ics_escape(loc)}" if loc else None,
        f"CATEGORIES:{ics_escape(e.get('category'))}" if e.get("category") else None,
        f"URL:{BASE_URL}/event/{e['id']}/",
        "END:VEVENT",
    ]
    return "\r\n".join(l for l in lines if l)


def write_event_ics(path, e, now=None):
    """單場活動的 .ics（活動頁「加入行事曆」用）；時間讀不出來就不產生。"""
    body = event_ics(e, now)
    if body:
        path.write_text(ics_calendar(body, e["title"], url=f"{BASE_URL}/event/{e['id']}/"))


def write_ics(path, events, name, now=None):
    now = now or datetime.now(TZ_TAIPEI)
    body = "\r\n".join(filter(None, (event_ics(e, now) for e in events if event_has_not_ended(e, now))))
    path.write_text(ics_calendar(body, name, "竹梅活動觀測站彙整清大與陽明交大的公開活動。",
                                 f"{BASE_URL}/subscribe/"))


def write_rss(path, events, title, now=None):
    now = now or datetime.now(TZ_TAIPEI)
    items = []
    for e in events[:80]:
        link = f"{BASE_URL}/event/{e['id']}/"
        desc = esc(f"{fmt_dt(e.get('start_at'), e.get('all_day'))}｜{join_loc(e, ' ')}｜{e.get('organizer')}\n{e.get('summary')}")
        try:
            observed = event_discovery_time(e, now)
            pub = datetime.fromisoformat(observed).strftime("%a, %d %b %Y %H:%M:%S %z")
        except (TypeError, ValueError):
            pub = ""
        items.append(
            f"<item><title>{esc(e['title'])}</title><link>{link}</link>"
            f"<guid isPermaLink=\"true\">{link}</guid>"
            + (f"<pubDate>{pub}</pubDate>" if pub else "")
            + f"<description>{desc}</description></item>"
        )
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<title>{esc(title)}</title><link>{BASE_URL}/</link>"
        f"<description>竹梅｜清大×交大校園活動觀測站</description><language>zh-tw</language>"
        + "".join(items) + "</channel></rss>"
    )


SHARED_FOOTER = """<footer class="site-footer">
  <div class="footer-intro">
    <a class="footer-brand" href="/" aria-label="竹梅活動觀測站首頁"><span class="brand-chu">竹</span><span class="brand-mei">梅</span><span>活動觀測站</span></a>
    <p>彙整清大、陽明交大公開活動資訊；時間、地點與報名方式以主辦單位公告為準。</p>
  </div>
  <nav class="footer-nav" aria-label="頁尾導覽">
    <section><h2>瀏覽</h2><a href="/">最新</a><a href="/events/">活動</a><a href="/calendar/">日曆</a><a href="/stories/">限動</a></section>
    <section><h2>使用</h2><a href="/notify/">App 通知</a><a href="/submit/">回報活動</a><a href="/subscribe/">訂閱管道</a></section>
    <section><h2>資訊</h2><a href="/source/">資料來源</a><a href="/status/">系統狀態</a><a href="/about/">關於竹梅</a></section>
    <section><h2>帳號</h2><a href="/account/" data-account-link><span data-account-label>登入／帳號</span></a></section>
  </nav>
</footer>"""

SHARED_FAB = '<a class="fab" href="/notify/" aria-label="App 通知"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12.5 17h-8.5a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6a2 2 0 1 1 4 0a7 7 0 0 1 4 6v1.5"/><path d="M9 17v1a3 3 0 0 0 4.5 2.6"/><path d="M16 19h6"/><path d="M19 16v6"/></svg></a>'


def page_shell(title, desc, content, og_image=None, canonical=None, robots=None):
    og_img = og_image or f"{BASE_URL}/assets/og-default.png"
    canonical = (canonical or BASE_URL + "/").split("?", 1)[0].split("#", 1)[0]
    robots_meta = f'<meta name="robots" content="{robots}">\n' if robots else ""
    return f"""<!doctype html>
<html lang="zh-Hant-TW" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{canonical}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:image" content="{og_img}">
<meta property="og:url" content="{canonical}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="竹梅活動觀測站">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{og_img}">
{robots_meta}<link rel="icon" type="image/png" sizes="32x32" href="/assets/brand/logo-mark-32.png"><link rel="icon" type="image/png" sizes="64x64" href="/assets/brand/logo-mark-64.png"><link rel="apple-touch-icon" sizes="180x180" href="/assets/brand/logo-square-180.png">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#000000">
<meta name="apple-mobile-web-app-title" content="竹梅">
<link rel="stylesheet" href="/assets/tokens.css">
<link rel="stylesheet" href="/assets/site.css">
<link rel="alternate" type="application/rss+xml" title="竹梅活動 RSS" href="/feeds/all.xml">
<script>try{{var t=localStorage.getItem('theme');if(t)document.documentElement.dataset.theme=t}}catch(e){{}}</script>
</head>
<body>
<header class="site-header">
  <a class="brand" href="/" aria-label="竹梅活動觀測站"><span class="brand-chu">竹</span><span class="brand-mei">梅</span><span class="brand-sub">活動觀測站</span></a>
  <nav class="site-nav" aria-label="主導覽">
    <a class="nav-item" href="/"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l-2 0l9 -9l9 9l-2 0"/><path d="M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-7"/><path d="M9 21v-6a2 2 0 0 1 2 -2h2a2 2 0 0 1 2 2v6"/></svg><span class="nav-label">最新</span></a>
    <a class="nav-item" href="/events/"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l0 2"/><path d="M15 11l0 2"/><path d="M15 17l0 2"/><path d="M5 5h14a2 2 0 0 1 2 2v3a2 2 0 0 0 0 4v3a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-3a2 2 0 0 0 0 -4v-3a2 2 0 0 1 2 -2"/></svg><span class="nav-label">活動</span></a>
    <a class="nav-item" href="/calendar/"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 5m0 2a2 2 0 0 1 2 -2h12a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2z"/><path d="M16 3l0 4"/><path d="M8 3l0 4"/><path d="M4 11l16 0"/><path d="M8 15h2v2h-2z"/></svg><span class="nav-label">日曆</span></a>
    <a class="nav-item" href="/stories/"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8.56 3.69a9 9 0 0 0 -2.92 1.95"/><path d="M3.69 8.56a9 9 0 0 0 -.69 3.44"/><path d="M3.69 15.44a9 9 0 0 0 1.95 2.92"/><path d="M8.56 20.31a9 9 0 0 0 3.44 .69"/><path d="M15.44 20.31a9 9 0 0 0 2.92 -1.95"/><path d="M20.31 15.44a9 9 0 0 0 .69 -3.44"/><path d="M20.31 8.56a9 9 0 0 0 -1.95 -2.92"/><path d="M15.44 3.69a9 9 0 0 0 -3.44 -.69"/></svg><span class="nav-label">限動</span></a>
    <details class="nav-more">
      <summary class="nav-item" aria-label="更多選單"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6l16 0"/><path d="M4 12l16 0"/><path d="M4 18l16 0"/></svg><span class="nav-label">更多</span></summary>
      <div class="nav-more-menu">
        <a href="/notify/">App 通知</a>
        <a href="/subscribe/">訂閱管道</a>
        <a href="/source/">資料來源</a>
        <a href="/status/">系統狀態</a>
        <a href="/submit/">回報活動</a>
        <a href="/contribute/">貢獻</a>
        <a href="/account/">登入／帳號</a>
        <a href="/about/">關於竹梅</a>
        <button id="theme-toggle">切換深淺色</button>
      </div>
    </details>
  </nav>
</header>
<main>
{content}
</main>
{SHARED_FOOTER}
{SHARED_FAB}
<script src="/assets/app.js"></script>
</body>
</html>"""


def canonicalize_shared_shell():
    """Keep static shells aligned; the Threads-style homepage has no footer."""
    footer_re = re.compile(r'<footer class="site-footer">.*?</footer>', re.S)
    # 連同前面的換行一起移除，否則每次建站都會在 </script> 與 </body> 之間多留一行空白。
    fab_re = re.compile(r'\n*<a class="fab"[^>]*>.*?</a>', re.S)
    changed = 0
    for path in SITE.rglob("*.html"):
        src = path.read_text(encoding="utf-8")
        if 'class="site-header"' not in src or "</main>" not in src:
            continue
        if path == SITE / "index.html":
            out = footer_re.sub("", src, count=1)
        elif footer_re.search(src):
            out = footer_re.sub(SHARED_FOOTER, src, count=1)
        else:
            out = src.replace("</main>", f"</main>\n{SHARED_FOOTER}", 1)
        out = fab_re.sub("", out)
        out = re.sub(r"\n*</body>", lambda _: f"\n{SHARED_FAB}\n</body>", out, count=1)
        if out != src:
            path.write_text(out, encoding="utf-8")
            changed += 1
    print(f"shared shell: {changed} HTML files normalized")


def version_static_assets():
    """替 HTML 內的核心 CSS/JS 加內容版本，避免手機沿用舊手勢程式。"""
    versions = {}
    for name in VERSIONED_ASSETS:
        path = SITE / "assets" / name
        versions[name] = hashlib.sha256(path.read_bytes()).hexdigest()[:12]

    pattern = re.compile(
        r"/assets/(tokens\.css|site\.css|app\.js)(?:\?v=[0-9a-f]+)?"
    )
    changed = 0
    for path in SITE.rglob("*.html"):
        source = path.read_text()
        rendered = pattern.sub(
            lambda match: f"/assets/{match.group(1)}?v={versions[match.group(1)]}",
            source,
        )
        if rendered != source:
            path.write_text(rendered)
            changed += 1
    print(f"asset versions: {changed} HTML files updated")


def join_loc(e, sep=" ・ "):
    parts = [CAMPUS_LABEL.get(e.get("campus") or "", ""), e.get("venue") or ""]
    parts = [p for p in parts if p]
    if len(parts) == 2 and (parts[1] == parts[0] or parts[0] in parts[1]):
        parts = parts[1:]
    return sep.join(parts)


CAL_CITY = {
    "nthu-main": "新竹市", "nthu-nanda": "新竹市",
    "nycu-guangfu": "新竹市", "nycu-boai": "新竹市", "nycu-yangming": "臺北市",
}


def _one_line(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def calendar_location(e):
    """日曆的地點欄：逗號分隔（Google／Apple 才定位得到），必要時補校區與城市。"""
    venue = " ".join((e.get("venue") or "").split())
    campus_key = e.get("campus") or ""
    if campus_key == "online":
        return venue or "線上"
    # 場地本身已是完整地址就別再加東西
    if venue and any(token in venue for token in ("市", "縣", "路", "街", "號")):
        return venue
    campus = CAMPUS_LABEL.get(campus_key, "") if campus_key not in ("", "other") else ""
    if venue and campus:
        if campus in venue:
            campus = ""      # 場地字串已含校區（「交大光復校區 圖書館」）
        elif venue in campus or venue.endswith("校區"):
            venue = ""       # 「交大校區」這種泛稱，校區標籤更精確
    parts = [p for p in (venue, campus) if p]
    city = CAL_CITY.get(campus_key, "")
    if city and city not in "".join(parts):
        parts.append(city)
    return ", ".join(dict.fromkeys(parts))


def calendar_details(e):
    """日曆的說明欄：內文摘要＋主辦／報名／費用＋活動頁與原始貼文。"""
    lines = []
    text = e.get("description") or e.get("summary") or ""
    if text:
        lines += [_one_line(text, 800), ""]
    if e.get("organizer"):
        lines.append(f"主辦：{_one_line(e['organizer'], 120)}")
    fee = e.get("fee")
    if e.get("price"):
        lines.append(f"費用：{_one_line(e['price'], 80)}")
    elif fee == "free":
        lines.append("費用：免費")
    if e.get("reg") == "free":
        lines.append("報名：自由入場")
    if e.get("registration_url"):
        lines.append(f"報名：{e['registration_url']}")
    if e.get("registration_deadline"):
        lines.append(f"報名截止：{e['registration_deadline'][:10]}")
    src_url = (e.get("source") or {}).get("url")
    if src_url:
        lines.append(f"原始貼文：{src_url}")
    lines += ["", f"活動頁：{BASE_URL}/event/{e['id']}/",
              "（竹梅活動觀測站自動彙整，內容以主辦單位公告為準）"]
    return "\n".join(lines).strip()


@lru_cache(maxsize=None)
def _related_title(t):
    """Normalize titles for recommendations without treating school/year boilerplate as similarity."""
    t = norm_title(t).replace("社博", "社團博覽會")
    for boilerplate in ("國立陽明交通大學", "陽明交通大學", "陽明交大", "國立清華大學", "清華大學", "清大", "交大"):
        t = t.replace(norm_title(boilerplate), "")
    return re.sub(r"\d+", "", t)


# related_events compares every event with every other one, so the per-string work
# below is memoized: each title, venue and start time is processed once per build.
_related_venue = lru_cache(maxsize=None)(norm_title)
_related_start = lru_cache(maxsize=None)(datetime.fromisoformat)


@lru_cache(maxsize=None)
def _related_pairs(t):
    return frozenset(_bigrams(t))


@lru_cache(maxsize=None)
def _related_grams(t, n):
    return frozenset(t[i:i + n] for i in range(len(t) - n + 1))


def _longest_match_at_least(a, b, n):
    """SequenceMatcher(None, a, b).find_longest_match().size >= n, without the O(len²) scan.

    Two strings share a run of n characters exactly when their n-gram sets intersect.
    SequenceMatcher's autojunk changes its answer once b has 200+ characters, so those
    rare titles still go through it."""
    if len(b) >= 200:
        return SequenceMatcher(None, a, b).find_longest_match().size >= n
    return not _related_grams(a, n).isdisjoint(_related_grams(b, n))


def related_events(event, events, limit=8):
    """Conservative event recommendations with a short, user-visible relation reason."""
    try:
        base_dt = _related_start(event["start_at"])
    except (KeyError, TypeError, ValueError):
        return []
    base_title = _related_title(event.get("title"))
    base_venue = _related_venue(event.get("venue"))
    base_org = event.get("org_id")
    ranked = []
    for candidate in events:
        if candidate.get("id") == event.get("id"):
            continue
        if base_org is not None and candidate.get("org_id") == base_org:
            continue  # already represented by the existing "more from this organizer" section
        try:
            candidate_dt = _related_start(candidate["start_at"])
        except (KeyError, TypeError, ValueError):
            continue
        day_gap = abs((candidate_dt.date() - base_dt.date()).days)
        if day_gap > 45:
            continue

        candidate_title = _related_title(candidate.get("title"))
        if not base_title or not candidate_title:
            continue
        shares_4 = _longest_match_at_least(base_title, candidate_title, 4)
        shares_6 = shares_4 and _longest_match_at_least(base_title, candidate_title, 6)
        base_pairs, candidate_pairs = _related_pairs(base_title), _related_pairs(candidate_title)
        title_jaccard = len(base_pairs & candidate_pairs) / max(1, len(base_pairs | candidate_pairs))
        title_related = shares_4 or title_jaccard >= 0.35

        candidate_venue = _related_venue(candidate.get("venue"))
        same_venue = bool(
            base_venue and candidate_venue
            and (base_venue in candidate_venue or candidate_venue in base_venue or _similar(base_venue, candidate_venue))
        )
        same_day = day_gap == 0
        if not title_related and not (same_day and same_venue):
            continue

        score = 6 if shares_6 else 4 if shares_4 else 2
        if same_day:
            score += 3
        elif day_gap <= 7:
            score += 1
        if event.get("campus") and event.get("campus") == candidate.get("campus"):
            score += 2
        if event.get("start_at") == candidate.get("start_at"):
            score += 3
        elif same_day and abs((candidate_dt - base_dt).total_seconds()) <= 2 * 3600:
            score += 1
        if same_venue:
            score += 2
        if event.get("category") and event.get("category") == candidate.get("category"):
            score += 1
        if score < 8:
            continue

        shared_social_expo = "社團博覽會" in base_title and "社團博覽會" in candidate_title
        if shared_social_expo and same_day and event.get("campus") == candidate.get("campus"):
            reason = "同場社博"
        elif same_day and same_venue:
            reason = "同日同地點"
        elif event.get("start_at") == candidate.get("start_at"):
            reason = "同時段"
        else:
            reason = "相似系列"
        ranked.append((score, abs((candidate_dt - base_dt).total_seconds()), candidate["start_at"], candidate, reason))

    ranked.sort(key=lambda row: (-row[0], row[1], row[2], row[3].get("title") or ""))
    picked = [(candidate, reason) for _, _, _, candidate, reason in ranked[:limit]]
    # 還能參加的排前面；同組內維持相關程度順序
    now = datetime.now(TZ_TAIPEI)
    return sorted(picked, key=lambda pair: not event_has_not_ended(pair[0], now))


# 社群貼文常拿罕用字當裝飾（𓂃𓂃꙳），一般裝置沒有字型，只會顯示成方框
_UNRENDERABLE_DECOR = re.compile("[\U00013000-\U0001345F\uA66F-\uA67F\U0001D100-\U0001D1FF]+")


def display_text(text):
    return public_text(_UNRENDERABLE_DECOR.sub("", text or ""))


def link_handle(url):
    """社群網址的帳號名稱：https://www.facebook.com/NCTUBG → NCTUBG。"""
    parts = urlsplit(url or "")
    first = next((p for p in parts.path.split("/") if p), "")
    if first == "profile.php":
        first = dict(parse_qsl(parts.query)).get("id", "")
    handle = re.sub(r"-\d{6,}$", "", unquote(first).lstrip("@"))  # 去掉 Facebook 網址尾端的數字 ID
    return handle if len(handle) <= 20 else handle[:19] + "…"


def heading_markup(title, page_heading):
    """活動頁 H1：活動名稱為主，日期（與同名場次的時間、地點）是較小的第二行。
    文字內容仍等於 page_heading，搜尋引擎與螢幕閱讀器讀到的標題不變。"""
    suffix = page_heading[len(title):] if page_heading.startswith(title) else ""
    if not suffix.startswith("｜"):
        return esc(page_heading)
    return (esc(title) + '<span class="h1-sub"><span class="sr-only">｜</span>'
            + esc(suffix[1:]) + "</span>")


_URL_RE = re.compile(r"https?://[^\s<>\"'（）「」【】，。、；！？]+")


def linkify(text):
    """Escape plain text and turn bare http(s) URLs into links (description paragraphs)."""
    out, last = [], 0
    for m in _URL_RE.finditer(text):
        url = m.group(0).rstrip(".,;:!?)")
        out.append(esc(text[last:m.start()]))
        out.append(f'<a href="{esc(url)}" rel="noopener nofollow" target="_blank">{esc(url)}</a>')
        last = m.start() + len(url)
    out.append(esc(text[last:]))
    return "".join(out)


def detail_page(e, org=None, org_sections=(), alt_posts=(), related=(), with_time=False):
    st, en = e.get("start_at"), e.get("end_at")
    if not e.get("all_day"):
        def local_time(value):
            try:
                dt = datetime.fromisoformat(value)
                return dt.astimezone(TZ_TAIPEI).isoformat() if dt.tzinfo else value
            except (TypeError, ValueError):
                return value
        st, en = local_time(st), local_time(en)
    loc = join_loc(e)
    gcal = ""
    try:
        d1 = datetime.fromisoformat(st)
        if e.get("all_day"):
            # Google 的全日結束日是 exclusive，單日活動要 +1 天才會落在當天
            last = datetime.fromisoformat(en) if en else d1
            dates = f"{d1:%Y%m%d}/{last + timedelta(days=1):%Y%m%d}"
        else:
            # 沒有結束時間就預設 1 小時，零長度的行程在日曆上很難讀
            d2 = datetime.fromisoformat(en) if en else d1 + timedelta(hours=1)
            if d1.tzinfo is None:
                d1 = d1.replace(tzinfo=TZ_TAIPEI)
            if d2.tzinfo is None:
                d2 = d2.replace(tzinfo=TZ_TAIPEI)
            d1, d2 = d1.astimezone(TZ_TAIPEI), d2.astimezone(TZ_TAIPEI)
            dates = f"{d1:%Y%m%dT%H%M%S}/{d2:%Y%m%dT%H%M%S}"
        gcal = ("https://calendar.google.com/calendar/render?action=TEMPLATE&text=" + requests.utils.quote(e["title"])
                + f"&dates={dates}&ctz=Asia/Taipei&location=" + requests.utils.quote(calendar_location(e))
                + "&details=" + requests.utils.quote(calendar_details(e)))
    except (TypeError, ValueError):
        pass

    date_match = re.match(r"(\d{4})-(\d{2})-(\d{2})", st or "")
    if date_match:
        year, month, day = (int(part) for part in date_match.groups())
        date_label = f"{year} 年 {month} 月 {day} 日"
        # 同一天同名的多場次（上午場／下午場各一頁）光靠日期分不出來，補上開始時間
        if with_time and not e.get("all_day") and len(st or "") >= 16:
            date_label += f" {st[11:16]}"
    else:
        date_label = "日期待確認"
    page_heading = f"{e['title']}｜{date_label}"
    # 同名同日的場次也可能同時在不同場地舉辦；保留各活動網址，以地點辨識。
    if with_time and loc:
        page_heading += f"｜{loc}"
    preview_parts = [
        f"{date_label}「{e['title']}」",
        # 地點放在主辦名稱之前，避免較長的主辦名稱把場次差異截掉。
        loc,
        e.get("organizer") or (org[1] if org else ""),
        e.get("summary") or e.get("description") or "查看活動時間、地點與原始公告。",
    ]
    preview_desc = _one_line("。".join(part.strip("。") for part in preview_parts if part), 180)

    organizer = (e.get("organizer") or "").strip()
    organizer_differs = bool(org and organizer and organizer != org[1] and organizer not in org[1]
                             and (e.get("source") or {}).get("platform") in ("api", "bulletin"))
    follow_noun = "來源" if organizer_differs else "主辦"
    host_kind = (org[2] if org and len(org) > 2 else "") or ORG_LABEL.get(e.get("organizer_type"), "")
    rows = [
        ("時間", fmt_range(st, en, e.get("all_day")) + ("（原公告未註明時間）" if len(st or "") >= 10 and (e.get("all_day") or st[11:16] in ("", "00:00")) and (en or st)[:10] == st[:10] else "")),
        ("地點", esc(loc) if loc else (f'<a href="{esc(alt_posts[0]["url"])}" rel="noopener" target="_blank">詳見原始貼文\u00a0↗</a>' if alt_posts else "詳見原始貼文")),
        # 收錄單位是公告平台（如 NYCU LIFE 活動系統）時，主辦寫實際的辦理單位，平台另列「收錄自」
        ("主辦", (f"{esc(organizer)}（{ORG_LABEL.get(e.get('organizer_type'), '')}）" if organizer_differs else
                 f'<a href="/org/{org[0]}/">{esc(org[1])}</a>' + (f'（{esc(host_kind)}）' if host_kind else "")
                 if org else f"{esc(e.get('organizer'))}（{ORG_LABEL.get(e.get('organizer_type'), '')}）")),
        ("收錄自", f'<a href="/org/{org[0]}/">{esc(org[1])}</a>' if organizer_differs else None),
        # 類型已寫在標題上方的標籤；報名與費用合成一列，手機上少捲一段才到報名按鈕
        ("報名與費用", "・".join(x for x in (
            {"required": "需事先報名", "free": "自由入場，免報名"}.get(e.get("reg")),
            e.get("price") or {"free": "免費", "paid": "需付費（金額見原文）"}.get(e.get("fee"))) if x)),
        ("報名截止", fmt_dt(e.get("registration_deadline"))),
        ("原始貼文", "、".join(
            f'<a href="{esc(p["url"])}" rel="noopener" target="_blank">{esc(p["label"])}\u00a0↗</a>'
            for p in alt_posts) or None),
    ]
    location_note = ('<small class="meta-note">地圖標示為校區約略位置，實際會場請查看原始公告。</small>'
                     if (e.get("geo") or {}).get("approximate") else "")
    meta_html = "".join(
        f"<div class='meta-row'><dt>{esc(k)}</dt><dd>{v if k in ('地點', '主辦', '收錄自', '原始貼文') else esc(v)}{location_note if k == '地點' else ''}</dd></div>"
        for k, v in rows if v)
    needs_review = bool(e["extraction"].get("needs_review"))
    # Approximate coordinates are explained beside the location; they are not a
    # missing-field warning and should not turn an otherwise complete event into
    # a review card.
    display_issues = [i for i in event_quality_issues(e) if i["code"] != "approximate_geo"]
    # 需要讀者留意的事合併成一張提示：由來一句、缺漏逐點、更正入口。
    review = ""
    if needs_review or display_issues:
        review = ('<aside class="review-note"><strong>資料待確認</strong>'
                  + ('<p>這則活動由 AI 從公開貼文擷取，出發前請再看一次原始貼文。</p>' if needs_review else "")
                  + ("<ul>" + "".join(f'<li>{esc(READER_QUALITY_TEXT.get(i["code"], i["message"]))}</li>' for i in display_issues
                                      if not (needs_review and i["code"] == "extraction_review")) + "</ul>")
                  + '<a href="/quality/">知道正確資訊？告訴我們 →</a></aside>').replace("<ul></ul>", "")
    if e.get("poster_image"):
        poster = f'<img class="detail-poster" src="{esc(e["poster_image"])}" alt="{esc(e["title"])} 活動海報">'
    elif e.get("image_kind") == "source_screenshot":
        cover = esc(e.get("cover_image"))
        school_class = esc(e.get("school") or "other")
        category = esc(e.get("category") or "活動")
        poster = (f'<div class="detail-source-cover source-cover source-cover-{school_class}" role="img" '
                  f'aria-label="{esc(e["title"])} 原始公告網頁截圖">'
                  f'<div class="source-cover-shot"><img src="{cover}" alt=""></div>'
                  f'<div class="source-cover-caption"><span>原始網頁截圖 · {category}</span>'
                  f'<strong>{esc(e["title"])}</strong></div></div>')
    else:
        school_class = esc(e.get("school") or "other")
        category = esc(e.get("category") or "其他")
        cover = esc(e.get("cover_image") or "/assets/fallback/event-cover.webp")
        poster = (f'<div class="detail-event-cover event-cover event-cover-{school_class}" role="img" '
                  f'aria-label="{category}活動示意封面">'
                  f'<img class="event-cover-bg" src="{cover}" alt="">'
                  '<div class="event-cover-content"><span class="event-cover-kicker">竹梅活動</span>'
                  f'<strong>{category}</strong><span class="event-cover-note">示意封面</span></div></div>')
    map_action_label = "查看約略位置（非實際會場）" if (e.get("geo") or {}).get("approximate") else "在地圖上看"
    primary_actions = "".join(filter(None, [
        f'<a class="btn btn-primary detail-register" href="{esc(e["registration_url"])}" rel="noopener">報名／活動頁</a>' if e.get("registration_url") else None,
        (f'<details class="btn-menu detail-gcal"><summary class="btn">加入行事曆</summary><div class="btn-menu-list">'
         f'<a href="{gcal}" rel="noopener">Google 日曆</a>'
         f'<a href="/event/{e["id"]}/event.ics">Apple 行事曆、Outlook</a></div></details>') if gcal else None,
        # 原始貼文統一列在資訊列（含帳號／平台／日期），不另設按鈕
        (f'<button class="btn going-btn going-btn-label" data-event-id="{e["id"]}" '
         f'data-event-title="{esc(e["title"])}" aria-pressed="false" '
         f'aria-label="我會去：{esc(e["title"])}" title="我會去：{esc(e["title"])}">'
         '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
         'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
         '<path d="M15 5l0 2"/><path d="M15 11l0 2"/><path d="M15 17l0 2"/><path d="M5 5h14a2 2 0 0 1 2 2v3a2 2 0 0 0 0 4v3a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-3a2 2 0 0 0 0 -4v-3a2 2 0 0 1 2 -2"/></svg>'
         '<span class="gb-go">我會去</span><span class="gb-going">已加入</span>'
         '<span class="going-count" hidden></span></button>'),
    ]))
    secondary_actions = "".join(filter(None, [
        (f'<a class="btn" href="https://www.google.com/maps?q={e["geo"]["lat"]},{e["geo"]["lng"]}" rel="noopener"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 11a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"/><path d="M17.657 16.657l-4.243 4.243a2 2 0 0 1 -2.827 0l-4.244 -4.243a8 8 0 1 1 11.314 0z"/></svg>{map_action_label}</a>'
         if e.get("geo") else None),
        f'<button class="btn btn-share" data-url="{BASE_URL}/event/{e["id"]}/" data-title="{esc(e["title"])}">{FEED_ICON["send"]}<span>分享</span></button>',
        (f'<button class="btn heart-btn heart-btn-label" data-org-id="{org[0]}" data-org-name="{esc(org[1])}" '
         f'aria-pressed="false" aria-label="追蹤{follow_noun}：{esc(org[1])}" title="追蹤{follow_noun}：{esc(org[1])}">{FEED_ICON["heart"]}'
         f'<span class="hb-follow">追蹤{follow_noun}</span><span class="hb-following">追蹤中</span></button>') if org else None,
    ]))
    # 主要動作（報名、加入日曆、我會去）一列；地圖、分享、追蹤降為較輕的次要列
    actions = (f'<div class="actions-primary">{primary_actions}</div>'
               f'<div class="actions-secondary">{secondary_actions}</div>')
    jsonld = json.dumps({
        "@context": "https://schema.org", "@type": "Event",
        "name": e["title"], "startDate": st, "endDate": en,
        "eventStatus": "https://schema.org/EventScheduled",
        "location": {"@type": "Place", "name": loc or "見活動資訊"},
        "organizer": {"@type": "Organization", "name": e.get("organizer")},
        "description": e.get("summary"),
        "image": (BASE_URL + e["poster_image"]) if e.get("poster_image") else None,
        "url": f"{BASE_URL}/event/{e['id']}/",
        "sameAs": [p["url"] for p in alt_posts] or None,
    }, ensure_ascii=False)
    school = e.get("school") or "other"
    # 摘要只是描述的開頭時（公告常見），不重複顯示同一段文字
    summary, description = (e.get("summary") or "").strip(), (e.get("description") or "").strip()
    squash = lambda text: re.sub(r"\s+", "", text)
    lede_html = ("" if not summary or squash(description).startswith(squash(summary).rstrip("…")[:40])
                 else f'<p class="lede">{esc(summary)}</p>')
    more_sections = f"""{(f'<section class="related-events"><h2>可能相關的活動</h2>'
      f'<p class="src-desc">依標題、日期、時間、校區與場地自動整理，實際關係以主辦單位公告為準。</p>'
      f'<ul class="org-evs">'
      + ''.join(f'<li class="org-ev related-event"><a href="/event/{candidate["id"]}/" data-start="{esc(candidate["start_at"])}" data-end="{esc(candidate.get("end_at") or "")}" data-all-day="{int(bool(candidate.get("all_day")))}">'
                f'<span class="org-ev-date">{event_when(candidate)}</span>'
                f'<span class="related-event-title">{esc(candidate["title"])}</span>'
                f'<span class="related-event-reason">{esc(reason)}</span></a></li>'
                for candidate, reason in related)
      + '</ul></section>') if related else ''}
    {''.join(
      (f'<section class="org-more"><h2>來自 <a href="/org/{oid}/">{esc(oname)}</a> 的更多活動</h2><ul class="org-evs">'
       + "".join(f'<li class="org-ev"><a href="/event/{s2["id"]}/" data-start="{esc(s2["start_at"])}" data-end="{esc(s2.get("end_at") or "")}" data-all-day="{int(bool(s2.get("all_day")))}"><span class="org-ev-date">{event_when(s2)}</span>{esc(s2["title"])}</a></li>' for s2 in sibs)
       + f'</ul><p class="src-desc"><a href="/org/{oid}/">查看 {esc(oname)} 的完整頁面 →</a></p></section>')
      if sibs else
      (f'<section class="org-more"><h2>來自 <a href="/org/{oid}/">{esc(oname)}</a> 的更多活動</h2>'
       f'<p class="src-desc">這是目前收錄自該單位的唯一活動。<a href="/org/{oid}/">查看 {esc(oname)} 的完整頁面 →</a></p></section>')
      for oid, oname, sibs in org_sections)}"""
    timing = "".join(f' data-{key}="{esc(str(value))}"' for key, value in
                     (("start", st), ("end", en), ("all-day", "1" if e.get("all_day") else "")) if value)
    content = f"""<article class="detail"{timing}>
<div class="detail-grid">
  <div class="detail-media">{poster}</div>
  <div class="detail-body">
    <p class="chips"><span class="chip chip-{school}">{SCHOOL_LABEL.get(school, school)}</span>
    <span class="chip">{esc(e.get('category'))}</span></p>
    <h1>{heading_markup(e['title'], page_heading)}</h1>
    {lede_html}
    {review}
    <dl class="meta">{meta_html}</dl>
    <div class="actions">{actions}</div>
    <div class="desc">{''.join(f'<p>{linkify(p)}</p>' for p in (e.get('description') or '').split(chr(10)) if p.strip())}</div>
  </div>
</div>
{f'<div class="detail-more">{more_sections}</div>' if more_sections.strip() else ''}
<script type="application/ld+json">{jsonld}</script>
</article>"""
    return page_shell(
        f"{page_heading}｜竹梅活動觀測站", preview_desc, content,
        og_image=(BASE_URL + e["poster_image"]) if e.get("poster_image") else None,
        canonical=f"{BASE_URL}/event/{e['id']}/",
    )


def refresh_legacy_event_seo(current_ids, held_urls=(), held_ids=()):
    """保留舊活動網址，同時讓未再由目前資料重建的頁面符合最新 SEO 契約。"""
    event_root = SITE / "event"
    if not event_root.exists():
        return 0

    def replace_meta(source, attr, key, content):
        rendered = f'<meta {attr}="{key}" content="{esc(content)}">'
        pattern = re.compile(
            rf'<meta\s+{attr}=["\']{re.escape(key)}["\'][^>]*>', re.I
        )
        if pattern.search(source):
            return pattern.sub(rendered, source, count=1)
        return source.replace("</head>", rendered + "\n</head>", 1)

    masked = set(held_ids) - current_ids
    redirects = {}
    changed = 0
    for path in sorted(event_root.glob("*/index.html")):
        event_id = path.parent.name
        if event_id in current_ids:
            continue
        source = path.read_text()
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', source, re.S)
        if not match:
            target = re.search(r'<meta http-equiv="refresh" content="0;url=/event/(evt_[0-9a-f]{12})/">', source)
            if target:
                redirects.setdefault(target[1], []).append(path.parent)
            continue
        try:
            structured = json.loads(match.group(1))
        except json.JSONDecodeError:
            try:
                structured = json.loads(html.unescape(match.group(1)))
            except json.JSONDecodeError:
                continue

        # Deduplication may already have dropped this ID from all snapshots.
        if held_urls and any(url in held_urls for url in structured.get("sameAs") or []):
            mask_report_page(path.parent)
            masked.add(event_id)
            continue

        title = str(structured.get("name") or "歷史活動").strip()
        start = str(structured.get("startDate") or "")
        date_match = re.match(r"(\d{4})-(\d{2})-(\d{2})", start)
        if date_match:
            year, month, day = (int(part) for part in date_match.groups())
            date_label = f"{year} 年 {month} 月 {day} 日"
        else:
            date_label = "日期待確認"
        page_heading = f"{title}｜{date_label}｜歷史頁 {event_id.removeprefix('evt_')}"
        organizer = structured.get("organizer") or {}
        location = structured.get("location") or {}
        preview_desc = _one_line("。".join(filter(None, [
            f"{date_label}「{title}」",
            str(organizer.get("name") or "").strip(),
            str(location.get("name") or "").strip(),
            str(structured.get("description") or "查看歷史活動資訊與原始公告。").strip("。"),
            f"竹梅歷史活動頁 {event_id}",
        ])), 180)
        canonical = f"{BASE_URL}/event/{event_id}/"
        page_title = f"{page_heading}｜竹梅活動觀測站"

        source = re.sub(r"<title>.*?</title>", f"<title>{esc(page_title)}</title>", source, count=1, flags=re.S)
        h1_pattern = re.compile(r"(<h1(?:\s[^>]*)?>).*?(</h1>)", re.S)
        if h1_pattern.search(source):
            source = h1_pattern.sub(
                lambda match: match.group(1) + heading_markup(title, page_heading) + match.group(2),
                source,
                count=1,
            )
        else:
            # 早期產物曾因 regex replacement 的數字反向引用損壞開頭標籤；就地修復舊頁。
            source = re.sub(
                r'(<p class="chips">.*?</p>)\s*.*?</h1>',
                lambda match: match.group(1) + "\n    <h1>" + esc(page_heading) + "</h1>",
                source,
                count=1,
                flags=re.S,
            )
        canonical_tag = f'<link rel="canonical" href="{canonical}">'
        canonical_pattern = re.compile(r'<link\s+rel=["\']canonical["\'][^>]*>', re.I)
        if canonical_pattern.search(source):
            source = canonical_pattern.sub(canonical_tag, source, count=1)
        else:
            source = source.replace("</head>", canonical_tag + "\n</head>", 1)
        source = replace_meta(source, "name", "description", preview_desc)
        # 目前資料已不再產生這場活動（重新抽取換了 ID、或已被剔除），內容不再維護；
        # 舊連結照常可開，但不讓它和現行活動頁競爭收錄。
        source = replace_meta(source, "name", "robots", "noindex,follow")
        source = replace_meta(source, "property", "og:title", page_title)
        source = replace_meta(source, "property", "og:description", preview_desc)
        source = replace_meta(source, "property", "og:url", canonical)
        source = replace_meta(source, "property", "og:type", "website")
        source = replace_meta(source, "property", "og:site_name", "竹梅活動觀測站")
        source = replace_meta(source, "name", "twitter:card", "summary_large_image")
        source = replace_meta(source, "name", "twitter:title", page_title)
        source = replace_meta(source, "name", "twitter:description", preview_desc)
        og_image = re.search(r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']+)', source, re.I)
        image_url = og_image.group(1) if og_image else f"{BASE_URL}/assets/og-default.png"
        source = replace_meta(source, "property", "og:image", image_url)
        source = replace_meta(source, "name", "twitter:image", image_url)
        path.write_text(source)
        changed += 1
    # Old merge redirects also contain the target's title and social metadata.
    while masked:
        for directory in redirects.pop(masked.pop(), []):
            mask_report_page(directory)
            masked.add(directory.name)
    print(f"legacy event SEO: {changed} pages refreshed")
    return changed


def _norm_org(s):
    import unicodedata
    raw = re.sub(r"[（(].*?[)）]", "", unicodedata.normalize("NFKC", s or ""))
    out = re.sub(r"國立|清華大學|陽明交通大學|清大|交大|陽明|NTHU|NYCU|學生|大學", "", raw, flags=re.I)
    out = re.sub(r"[\W_]+", "", out.lower())
    if not out:  # 全稱剝完變空（如「國立清華大學」）→ 退回原名比對
        out = re.sub(r"[\W_]+", "", raw.lower())
    return out


def _org_campus(text):
    """從名稱/備註推斷 NYCU 校區：yangming / guangfu / None。
    「陽明交大／陽明交通大學」是全校前綴，先剝除再判斷；兩關鍵字都在時取先出現者。"""
    t = (text or "")
    for whole in ("國立陽明交通大學", "陽明交通大學", "陽明交大"):
        t = t.replace(whole, "")
    i_ym = t.find("陽明")
    cands = [i for i in (t.find("交大"), t.find("交通"), t.find("光復"), t.lower().find("nctu")) if i != -1]
    i_gf = min(cands) if cands else -1
    if i_ym != -1 and (i_gf == -1 or i_ym < i_gf):
        return "yangming"
    if i_gf != -1:
        return "guangfu"
    return None


BRAND_NAME_RE = re.compile(r"^(?:NYCU|NCTU|NTHU)\s+[A-Za-z]")


def org_display_name(name, school, campus=None):
    """依名錄校別產生一致的公開名稱，避免同名單位無法辨識。

    NYCU 的學生組織以校區區分「交大／陽明」；校區不明的校級單位使用
    「陽明交大」。原始名稱會由 build_sources_data 保存在 base_name。
    """
    raw = str(name or "").strip()
    if not raw or school not in {"nthu", "nycu", "both"}:
        return raw
    if BRAND_NAME_RE.match(raw):  # 英文品牌名（NYCU LIFE）：縮寫是名稱本體，不轉中文前綴
        return raw
    if school == "nycu":
        prefix = "陽明" if campus == "yangming" else "交大" if campus == "guangfu" else "陽明交大"
        pattern = r"^(?:(?:國立)?(?:陽明交通大學|交通大學|陽明大學)|陽明交大|交大|陽明|NYCU|NCTU)\s*"
    elif school == "nthu":
        prefix = "清大"
        pattern = r"^(?:(?:國立)?清華大學|清大|NTHU)\s*"
    else:
        prefix = "清交"
        pattern = r"^(?:清大(?:×|x|X|與|、)?交大|清交|清大×交大)\s*"
    body = re.sub(pattern, "", raw, count=1, flags=re.I).strip()
    return prefix + body


def story_display_name(name):
    """限動卡片已用外圈顏色表示校別，畫面名稱不再重複學校前綴。"""
    raw = str(name or "").strip()
    if not raw:
        return raw
    pattern = (r"^(?:(?:國立)?(?:陽明交通大學|陽明大學|交通大學|清華大學)|"
               r"陽明交大|清大|交大|NYCU|NCTU|NTHU)[\s・｜|／/-]*")
    body = re.sub(pattern, "", raw, count=1, flags=re.I).strip()
    return body or raw


def _org_sim(a, b):
    if not a or not b:
        return 0
    if a == b:
        return 1.1  # 完全同名優先於包含關係（口琴社 vs 竹韻口琴社是不同社）
    if len(a) >= 3 and len(b) >= 3 and (a in b or b in a):
        return 1
    A, B = _bigrams(a), _bigrams(b)
    return len(A & B) / max(1, len(A | B))


def post_time_details(post, now, structured=None):
    """Resolve compatibility time and provenance without changing stored records.

    NYCU LIFE's legacy posted_at is startAt, even after that start has passed.
    Only its explicit, timezone-bearing published_at proves publication. Other
    adapters retain their posted_at contract unless marked as discovery/unknown.
    """
    structured = structured or {}
    nycu = any(p.get("_nycu_publication") or p.get("source_id") == "nycu_life_api"
               or p.get("raw_source") == "nycu-life-api"
               for p in (structured, post))

    def valid(raw, require_zone=False):
        return validated_evidence_time(raw, now, require_zone=require_zone)

    # Structured fetched_at changes on refresh. Only the append-only inbox's
    # original fetched_at can stand in for discovery when first_seen is absent.
    discovery = first_valid_evidence_time((
        structured.get("first_seen"), structured.get("first_seen_at"),
        post.get("first_seen"), post.get("first_seen_at"),
        structured.get("posted_at") if structured.get("publication_time_basis") == "first_seen" else None,
        post.get("posted_at") if post.get("publication_time_basis") == "first_seen" else None,
        post.get("fetched_at"),
    ), now)
    published = ""
    for record in (structured, post):
        # The index's normalized projection cannot prove an original timezone.
        # Recheck raw candidates now that inbox/duplicate identity is available.
        candidates = record.get("_published_at_candidates", (record.get("published_at"),))
        published = next((stamp for raw in candidates
                          if (stamp := valid(raw, require_zone=nycu))), "")
        if not published and not nycu and record.get("publication_time_basis") not in ("first_seen", "unknown"):
            published = valid(record.get("posted_at"))
        if published:
            break
    return {"posted_at": published or discovery, "published_at": published or None,
            "publication_time_basis": "source" if published else "first_seen" if discovery else "unknown",
            "first_seen": discovery}


def post_publication_time(post, now, structured=None):
    """Source/org display time: publication, then stable discovery, never now."""
    return post_time_details(post, now, structured)["posted_at"]


def event_post_records(events, now):
    """Validate before merging evidence; event fields belong to the primary post."""
    records = {}
    time_fields = {"first_seen", "first_seen_at", "published_at", "posted_at", "publication_time_basis",
                   "_published_at_candidates", "_nycu_publication"}
    for event in events:
        primary = event.get("source") or {}
        for src in [primary] + event.get("alt_posts", []):
            key = (src.get("source_id"), src.get("post_id"))
            record = dict(src)
            owner = event if src is primary else {}
            # Resolve aliases and fallback candidates independently, before any
            # raw source value can discard valid event evidence (or vice versa).
            record["first_seen"] = first_valid_evidence_time((
                src.get("first_seen"), src.get("first_seen_at"),
                owner.get("first_seen"), owner.get("first_seen_at"),
            ), now)
            nycu = src.get("source_id") == "nycu_life_api" or src.get("raw_source") == "nycu-life-api"
            record["published_at"] = next((stamp for raw in (
                src.get("published_at"), owner.get("published_at"),
            ) if (stamp := validated_evidence_time(raw, now, require_zone=nycu))), "")
            if src is primary and not record.get("publication_time_basis"):
                record["publication_time_basis"] = event.get("publication_time_basis")
            times = post_time_details({}, now, record)
            previous = records.setdefault(key, {})
            for field, value in record.items():
                if field not in time_fields and not previous.get(field) and value is not None:
                    previous[field] = value
            # Validate without inventing zone evidence or discarding later
            # aware candidates. Adapter identity may arrive in another row or
            # only in the inbox; preserve it even if raw_source metadata differs.
            previous.setdefault("_published_at_candidates", []).extend(raw for raw in (
                src.get("published_at"), owner.get("published_at"),
            ) if validated_evidence_time(raw, now))
            previous["_nycu_publication"] = previous.get("_nycu_publication", False) or nycu
            # Keep explicit publication separate from legacy publication so a
            # later explicit duplicate still beats an earlier legacy posted_at.
            # Validate legacy evidence with its own basis, never another row's.
            candidates = {
                "published_at": record["published_at"],
                "posted_at": validated_evidence_time(src.get("posted_at"), now)
                if not nycu and record.get("publication_time_basis") not in ("first_seen", "unknown") else "",
                "first_seen": times["first_seen"],
            }
            for field, value in candidates.items():
                previous[field] = first_valid_evidence_time((previous.get(field), value), now)
    # Preserve raw explicit versus legacy publication until the consumer also
    # knows the inbox adapter identity. Structured fetched_at is metadata only.
    return records


def attach_source_post_times(events):
    """Attach effective posted_at plus explicit basis, preserving source evidence."""
    from chumei_lib import iter_inbox
    inbox = {(p["source_id"], p["post_id"]): p for p in iter_inbox()}
    now = now_iso()
    records = event_post_records(events, now)
    counts = Counter(_post_key(e) for e in events)
    for event in events:
        # Derive this from the original announcement, including previously cached events.
        # A multi-event post does not establish which session includes food.
        key = _post_key(event)
        event.pop("free_meal", None)
        src = event["source"]
        src.pop("free_meal", None)
        # NYCU LIFE refreshes the structured original, but its inbox copy is append-only.
        text = ("\n".join([event.get("title") or "", event.get("description") or ""])
                if key[0] == "nycu_life_api" else inbox.get(key, {}).get("text"))
        evidence = meal_evidence(text, src.get("url"))
        if evidence is False or (evidence and counts[key] == 1 and not event.get("post_recurrings")):
            src["free_meal"] = evidence
            if evidence:
                event["free_meal"] = True
        for src in [event.get("source") or {}] + event.get("alt_posts", []):
            key = (src.get("source_id"), src.get("post_id"))
            src.update(post_time_details(inbox.get(key, {}), now, records.get(key)))


def build_sources_data(events):
    """全機構名錄 site/data/sources.json：官方名冊為底＋監測帳號＋公告來源，含未收錄單位。"""
    seen = {}  # sid → 活動 id 集合（跨帳號合併的活動歸戶到每個來源；同帳號多貼文只算一次）
    for e in events:
        for src in [e["source"]] + e.get("alt_posts", []):
            seen.setdefault(src["source_id"], set()).add(e["id"])
    counts = {sid: len(ids) for sid, ids in seen.items()}

    # 各 source_id 最近一篇貼文/公告時間（inbox 掃描）
    from chumei_lib import iter_inbox
    now = now_iso()
    latest = {}
    records = event_post_records(events, now)
    inbox = {(p["source_id"], p["post_id"]): p for p in iter_inbox()}
    for key in records.keys() | inbox.keys():
        sid = key[0]
        ts = post_publication_time(inbox.get(key, {}), now, records.get(key))
        if ts > latest.get(sid, ""):
            latest[sid] = ts

    # 穩定公開 ID：對照表持久化，新條目往後編號，永不重發
    id_path = ROOT / "data" / "sources" / "directory_ids.json"
    id_map = json.loads(id_path.read_text()) if id_path.exists() else {}

    entries = []
    # 1. 官方名冊打底
    for school, fname in (("nthu", "club_roster_nthu.csv"), ("nycu", "club_roster_nycu.csv")):
        for r in read_sources_csv(fname):
            cat = r["category"]
            kind = "gov" if ("自治" in cat or "學生會" in cat) else "club"
            notes = r.get("notes") or ""
            campus = None
            if school == "nycu":
                i_ym, i_gf = notes.find("陽明"), notes.find("光復")
                if i_gf != -1 and (i_ym == -1 or i_gf < i_ym):
                    campus = "guangfu"
                elif i_ym != -1:
                    campus = "yangming"
                else:
                    campus = _org_campus(r["club_name"])
            entries.append({
                "name": r["club_name"], "school": school, "kind": kind,
                # 名冊分冊尾碼（學術性B、體育性A⋯）對訪客沒意義，顯示前去掉
                "category": re.sub(r"(?<=性)[AB]$", "", re.sub(r"社團$", "", cat)), "campus": campus,
                "links": [], "events": 0, "roster": True,
            })
    # 正名：官方名冊的通用名（口琴社）換成社團的專屬名（揚鳴口琴社）
    for ov in read_sources_csv("org_overrides.csv"):
        for e in entries:
            if (e["school"] == ov["school"] and e["name"] == ov["roster_name"]
                    and (e.get("campus") or "") == (ov.get("campus") or "")):
                e["name"] = ov["display_name"]
                break

    norms = [_norm_org(e["name"]) for e in entries]

    def attach(name, school, org_type, platform, url, label, sid, note=None, fallback_kind=None,
               exact_match=False):
        n = _norm_org(name)
        src_campus = _org_campus(name) if school == "nycu" else None
        brand = bool(BRAND_NAME_RE.match(name))
        best_i, best = -1, 0.55
        for i, e in enumerate(entries):
            if e["school"] != school:
                continue
            # Reviewed ambiguous names (a center vs its volunteer club, for
            # example) must not be merged solely by substring similarity.
            if exact_match and n != norms[i]:
                continue
            # 陽明與交通的社團是兩套系統：兩邊校區皆已知且不同 → 不配對
            if school == "nycu" and src_campus and e.get("campus") and e["campus"] != src_campus:
                continue
            v = _org_sim(n, norms[i])
            # 英文品牌名只認完全同名：NYCU LIFE（團隊）≠ NYCU LIFE 活動系統（平台）
            if v < 1.1 and (brand or BRAND_NAME_RE.match(e["name"])):
                continue
            if v and src_campus and e.get("campus") == src_campus:
                v += 0.05  # 校區吻合優先
            if v > best:
                best_i, best = i, v
        if best_i == -1:
            kind = fallback_kind or {"official": "unit", "department": "dept", "club": "club", "external": "ext"}.get(org_type, "club")
            entries.append({"name": name, "school": school, "kind": kind, "category": None,
                            "campus": src_campus, "links": [], "events": 0, "roster": False})
            norms.append(_norm_org(name))
            best_i = len(entries) - 1
        e = entries[best_i]
        e["links"].append({"platform": platform, "url": url, "label": label,
                           "events": counts.get(sid, 0)})
        e.setdefault("sids", []).append(sid)
        e["events"] += counts.get(sid, 0)
        ts = latest.get(sid)
        if ts and ts > (e.get("updated") or ""):
            e["updated"] = ts

    for r in read_sources_csv("ig_accounts.csv"):
        if r.get("active", "true").lower() == "false":
            continue
        u = r["username"].strip().lstrip("@")
        attach(r["name"], r.get("school") or "other", r.get("org_type"), "instagram",
               f"https://www.instagram.com/{u}/", f"@{u}", f"ig_{u}")
    from fetch_facebook import page_slug
    for r in read_sources_csv("fb_pages.csv"):
        if r.get("active", "true").lower() == "false":
            continue
        page = r["page"].strip()
        url = page if page.startswith("http") else f"https://www.facebook.com/{page}"
        attach(r["name"], r.get("school") or "other", r.get("org_type"), "facebook",
               url, "Facebook", f"fb_{page_slug(page)}",
               exact_match=r.get("directory_match") == "exact")
    for r in read_sources_csv("social_accounts.csv"):
        if r.get("active", "true").lower() == "false" or r["platform"] != "website":
            continue
        url = r["username"].strip()
        from urllib.parse import urlparse as _up
        host = _up(url).netloc or url
        attach(r["name"], r.get("school") or "other", r.get("org_type"), "website",
               url, host, f"web_{host}")
    SOCIAL_URL = {"threads": "https://www.threads.com/@{u}", "x": "https://x.com/{u}"}
    for r in read_sources_csv("social_accounts.csv"):
        if r.get("active", "true").lower() == "false" or r["platform"] not in SOCIAL_URL:
            continue
        u = r["username"].strip().lstrip("@")
        attach(r["name"], r.get("school") or "other", r.get("org_type"), r["platform"],
               SOCIAL_URL[r["platform"]].format(u=u), f"@{u}", f"{r['platform']}_{u}")

    # 3. 公告系統／官方 API：先嘗試歸戶到既有單位（如藝文中心官網→藝文中心），配不到才獨立
    for r in read_sources_csv("bulletin_sources.csv"):
        attach(r["name"], r["school"], "official", "bulletin", r["url"], "公告頁",
               r["source_id"], fallback_kind="bulletin")

    entries.sort(key=lambda e: (-e["events"], -len(e["links"]), e["name"]))
    next_id = max(id_map.values(), default=0) + 1
    claimed_legacy = set()
    for e in sorted(entries, key=lambda x: (not x["roster"], x["name"])):
        key = f"{e['school']}|{e.get('campus') or ''}|{e['name']}"
        if key not in id_map:
            legacy = f"{e['school']}|{e['name']}"
            if legacy in id_map and legacy not in claimed_legacy:
                id_map[key] = id_map[legacy]
                claimed_legacy.add(legacy)
            else:
                id_map[key] = next_id
                next_id += 1
        e["id"] = id_map[key]
    id_path.write_text(json.dumps(id_map, ensure_ascii=False, indent=0))

    # 例行時段（定期社課）：掛到單位條目，同單位多帳號重申的同一時段只留一筆
    rec_by_sid = load_recurrings()
    n_sched = 0
    for e in entries:
        slots = {}
        for sid in e.get("sids", []):
            for r in rec_by_sid.get(sid, []):
                slots.setdefault((r["weekday"], r["time"]), r)
        if slots:
            e["schedule"] = [
                {"title": r["title"], "weekday": r["weekday"], "time": r["time"],
                 "venue": r["venue"], "note": r.get("note"),
                 "url": (r.get("source") or {}).get("url")}
                for r in sorted(slots.values(), key=lambda r: (r["weekday"], r["time"]))]
            n_sched += 1
    if n_sched:
        print(f"recurring schedules: {n_sched} orgs")

    # 頭貼：IG/Threads/X 由 fetcher 從 RSSHub channel image 存；FB 用 graph 公開頭貼端點補
    from chumei_lib import save_avatar, AVATAR_DIR
    for e in entries:
        keys = e.get("sids", [])
        for k in keys:
            if k.startswith("fb_"):
                save_avatar(k, f"https://graph.facebook.com/{k[3:]}/picture?type=large", max_age_days=30)
        # 優先序：IG > Threads > FB > X
        for prefix in ("ig_", "threads_", "fb_", "x_"):
            hit = next((k for k in keys if k.startswith(prefix) and (AVATAR_DIR / f"{k}.jpg").exists()), None)
            if hit:
                e["avatar"] = f"/assets/avatars/{hit}.jpg"
                break
    n_av = sum(1 for e in entries if e.get("avatar"))
    print(f"avatars: {n_av}/{sum(1 for e in entries if e['links'])} covered entries")
    # ID 與來源歸戶使用原始名稱；配對完成後才統一公開顯示名稱。
    renamed = 0
    for e in entries:
        base_name = e["name"]
        display_name = org_display_name(base_name, e["school"], e.get("campus"))
        e["base_name"] = base_name
        if display_name != base_name:
            e["name"] = display_name
            renamed += 1
    expected_prefix = {
        ("nthu", None): "清大",
        ("nycu", "guangfu"): "交大",
        ("nycu", "yangming"): "陽明",
        ("nycu", None): "陽明交大",
        ("both", None): "清交",
    }
    bad = [e for e in entries
           if expected_prefix.get((e["school"], e.get("campus")))
           and not e["name"].startswith(expected_prefix[(e["school"], e.get("campus"))])
           and not BRAND_NAME_RE.match(e["name"])]
    duplicate_names = {name for name, n in Counter(e["name"] for e in entries).items() if n > 1}
    if bad or duplicate_names:
        raise ValueError(f"organization display-name audit failed: bad={len(bad)}, duplicates={sorted(duplicate_names)}")
    print(f"organization display names: {renamed}/{len(entries)} prefixed or normalized")
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    (SITE / "data" / "sources.json").write_text(json.dumps({
        "generated_at": now_iso(), "entries": entries,
    }, ensure_ascii=False))
    covered = sum(1 for e in entries if e["links"])
    print(f"sources: {len(entries)} entries, {covered} covered, "
          f"{sum(1 for e in entries if e['roster'] and not e['links'])} roster-uncovered")
    return entries


KIND_LABEL = {"club": "社團", "gov": "自治組織", "dept": "系所", "unit": "校方單位",
              "bulletin": "公告系統", "ext": "校外"}


ORG_API_SCHEMA_VERSION = 1
ORG_API_ITEM_LIMIT = 12       # 每個單位公開幾則最新貼文
ORG_API_SCAN_LIMIT = 60       # 合併跨平台重複貼文前最多看幾則
ORG_API_YEAR_ARCHIVES = {465}  # 竹韻官網需要近一年的公開貼文存檔
ORG_API_TITLE_LIMIT = 120
ORG_API_EXCERPT_LIMIT = 280
ORG_MEDIA_FETCH_DAYS = 7  # 舊貼文使用已保存的附件，並由來源再次抓取時補齊
ORG_API_PLATFORM = {"instagram": "Instagram", "facebook": "Facebook", "threads": "Threads", "x": "X"}
# 同一篇貼在多個平台時，連到哪一個
ORG_API_PLATFORM_RANK = {"instagram": 0, "threads": 1, "facebook": 2, "x": 3}


def _org_api_clip(text, limit):
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _org_api_text(post):
    text = display_text(post.get("text")).replace("\u200b", "").strip()
    return "" if text in FEED_PLACEHOLDER_TEXTS else text


def _org_api_media(members, media_for):
    """Use the first platform copy with images and the first with videos."""
    attachments = {}
    for post in members:
        media = media_for(post)
        for kind in ("image", "video"):
            if kind not in attachments:
                matches = [item for item in media if item["type"] == kind]
                if matches:
                    attachments[kind] = matches
    return [{**item, "url": BASE_URL + item["url"]}
            for matches in attachments.values() for item in matches]


def org_api_items(ordered, post_time, media_for, *, since=None):
    """單位最新貼文（新到舊）；同一篇在 IG／FB／Threads 各貼一次只算一則。"""
    groups = []
    candidates = ordered if since is not None else ordered[:ORG_API_SCAN_LIMIT]
    for post in candidates:
        url = str(post.get("url") or "")
        text = _org_api_text(post)
        published = _iso_dt(post_time(post))
        if post.get("platform") not in ORG_API_PLATFORM or not url.startswith("https://") or not published:
            continue
        if since is not None and published < since:
            continue
        if not text and not media_for(post):
            continue
        norm = _feed_norm_text(post.get("text")) if text else ""
        group = next((g for g in groups if norm and _feed_same_post(norm, g["norm"])), None)
        if group:
            group["members"].append(post)
        elif since is not None or len(groups) < ORG_API_ITEM_LIMIT:
            groups.append({"norm": norm, "members": [post]})
    items = []
    for group in groups:
        members = sorted(group["members"], key=lambda p: ORG_API_PLATFORM_RANK.get(p["platform"], 9))
        lead = members[0]
        text = _org_api_text(lead)
        title = next((line.strip() for line in text.splitlines() if line.strip()), "")
        item = {
            "id": f'{lead["source_id"]}:{lead["post_id"]}',
            "title": _org_api_clip(title, ORG_API_TITLE_LIMIT),
            "excerpt": _org_api_clip(text, ORG_API_EXCERPT_LIMIT),
            "url": lead["url"],
            "platform": ORG_API_PLATFORM[lead["platform"]],
            "publishedAt": _iso_dt(post_time(lead)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        media = _org_api_media(members, media_for)
        if media:
            item["media"] = media
            if not title:
                item["title"] = "影片貼文" if any(entry["type"] == "video" for entry in media) else "圖片貼文"
            image = next((entry for entry in media if entry["type"] == "image"
                          and "width" in entry), None)
            if image:
                item["image"] = {key: image[key] for key in ("url", "width", "height")}
        alternates = [{"platform": ORG_API_PLATFORM[p["platform"]], "url": p["url"]} for p in members[1:]]
        if alternates:
            item["alternates"] = alternates
        items.append(item)
    return sorted(items, key=lambda item: item["publishedAt"], reverse=True)


def write_org_api(ent, items, generated_at):
    """/api/org/<id>.json：給單位自己的網站嵌入最新貼文（跨網域讀取由前端 proxy 開放）。"""
    path = SITE / "api" / "org" / f'{ent["id"]}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "schemaVersion": ORG_API_SCHEMA_VERSION,
        "generatedAt": generated_at,
        "org": {"id": ent["id"], "name": ent["name"], "pageUrl": f'{BASE_URL}/org/{ent["id"]}/'},
        "items": items,
    }, ensure_ascii=False, indent=1) + "\n")


def org_pages(entries, events):
    """每個名錄條目一頁 /org/<id>/：頭貼、連結、該單位的活動與收錄貼文。"""
    by_sid = {}
    for e in events:
        for src in [e["source"]] + e.get("alt_posts", []):  # 跨帳號合併的活動歸戶到每個來源單位
            by_sid.setdefault(src["source_id"], []).append(e)
    # 收錄貼文（含沒抽出活動的），各來源合流
    from chumei_lib import iter_inbox
    now_text = now_iso()
    records = event_post_records(events, now_text)
    posts_by_sid, ev_per_post = {}, {}
    for it in iter_inbox():
        posts_by_sid.setdefault(it["source_id"], []).append(it)
    for e in events:
        for src in [e["source"]] + e.get("alt_posts", []):
            k = (src["source_id"], src["post_id"])
            ev_per_post[k] = ev_per_post.get(k, 0) + 1
    now = datetime.now(TZ_TAIPEI)
    from search_discovery import SITEMAP_RECENT_DAYS
    recent_cutoff = now - timedelta(days=SITEMAP_RECENT_DAYS)
    from time import monotonic
    media_deadline = monotonic() + 120
    post_media_by_key = {}

    def media_for(post):
        key = (post["source_id"], post["post_id"])
        if key not in post_media_by_key:
            fetched = _iso_dt(post.get("fetched_at"))
            if fetched and (now - fetched).days < ORG_MEDIA_FETCH_DAYS:
                save_post_media(key[0], post, directory=POST_IMG_DIR, deadline=media_deadline)
            post_media_by_key[key] = post_attachments(*key)
        return post_media_by_key[key]

    PLAT = {"instagram": "Instagram", "facebook": "Facebook", "threads": "Threads",
            "x": "X", "bulletin": "公告頁", "website": "官網", "api": "NYCU LIFE"}
    for ent in entries:
        evs = [e for sid in ent.get("sids", []) for e in by_sid.get(sid, [])]
        for l in ent["links"]:
            if l["platform"] == "bulletin":
                evs += by_sid.get(next((s for s in ent.get("sids", [])), ""), [])
        evs = list({e["id"]: e for e in evs}.values())
        upcoming = sorted([e for e in evs if event_has_not_ended(e, now)], key=lambda e: e["start_at"])
        # 過往活動至少列最近 20 場，並涵蓋 sitemap 收錄範圍內結束的每一場，讓它們都有站內連結。
        past = sorted([e for e in evs if not event_has_not_ended(e, now)], key=lambda e: e["start_at"], reverse=True)
        past = [e for i, e in enumerate(past) if i < 20 or (event_end(e) and event_end(e) >= recent_cutoff)]

        def ev_row(e, going=False):
            # Keep the rendered date stable across builds; location remains on a second line.
            when = event_when(e)
            where = place_label(e)
            return (f'<li class="org-ev"><a href="/event/{e["id"]}/">'
                    f'<span class="org-ev-date">{esc(when)}</span>'
                    f'<span class="org-ev-main"><span class="org-ev-title">{esc(e["title"])}</span>'
                    + (f'<span class="org-ev-where">{esc(where)}</span>' if where else '')
                    + '</span></a>' + (going_btn(e, "org-ev-going") if going else "") + '</li>')

        avatar = (f'<img class="org-avatar" src="{esc(ent["avatar"])}" alt="">' if ent.get("avatar")
                  else '<span class="org-avatar src-avatar-fallback av-' + esc(ent["school"]) + '">'
                       + esc((ent["name"] or "？")[len(ent["name"]) > 2 and ent["name"][:2] in ("清大", "交大", "陽明") and 2 or 0]) + "</span>")
        follow_btn = (f'<button class="btn heart-btn heart-btn-label" data-org-id="{ent["id"]}" '
                      f'data-org-name="{esc(ent["name"])}" aria-pressed="false" '
                      f'aria-label="追蹤主辦：{esc(ent["name"])}" title="追蹤主辦：{esc(ent["name"])}">{FEED_ICON["heart"]}'
                      f'<span class="hb-follow">追蹤</span>'
                      f'<span class="hb-following">追蹤中</span></button>')
        per_platform = Counter(l["platform"] for l in ent["links"])
        links = follow_btn + "".join(
            f'<a class="btn" href="{esc(l["url"])}" rel="noopener">{PLAT.get(l["platform"], l["platform"])}'
            # 同平台有兩個帳號時，加上帳號名稱區分
            + (f' <span class="btn-sub">{esc(link_handle(l["url"]))}</span>' if per_platform[l["platform"]] > 1 and link_handle(l["url"]) else "")
            + '</a>'
            for l in ent["links"])
        campus_chip = ""
        if ent.get("campus") in ("yangming", "guangfu"):
            campus_chip = f'<span class="chip chip-campus">{"陽明" if ent["campus"] == "yangming" else "交大"}校區</span>'
        chips = (f'<span class="chip chip-{esc(ent["school"])}">{SCHOOL_LABEL.get(ent["school"], "其他")}</span>'
                 + campus_chip +
                 f'<span class="chip">{KIND_LABEL.get(ent["kind"], "")}</span>'
                 + (f'<span class="chip">{esc(ent["category"])}</span>' if ent.get("category") else ""))
        body = [f'<article class="org-page"><div class="org-head">{avatar}<div class="org-head-main">'
                f'<h1>{esc(ent["name"])}</h1><p class="chips">{chips}</p>'
                f'<div class="actions org-links">{links}</div></div></div>']
        left, right = [], []
        if not ent["links"]:
            left.append('<p class="review-note">這個單位還沒有被竹梅收錄——如果你知道它的公開社群帳號，'
                        '歡迎到<a href="/about/">回報管道</a>告訴我們。</p>')
        if ent.get("schedule"):
            def sched_row(r):
                lab = f'每週{WEEKDAY_ZH[r["weekday"] - 1]} {r["time"]}'
                inner = (f'<span class="org-ev-date">{lab}</span>{esc(r["title"])}'
                         f'<span class="org-sched-venue">{esc(r["venue"])}</span>')
                if r.get("url"):
                    inner = f'<a href="{esc(r["url"])}" rel="noopener">{inner}</a>'
                return f'<li class="org-ev org-sched-row">{inner}</li>'
            left.append('<h2>例行時段</h2><ul class="org-evs">'
                        + "".join(sched_row(r) for r in ent["schedule"])
                        + '</ul><p class="src-desc">依社團近期公開貼文整理，實際時間以社團公告為準。</p>')
        if upcoming:
            # 有跨日活動時標題才提「進行中」；只看活動本身的起訖，不隨建站時刻改變。
            heading = "進行中與即將舉行" if any(spans_days(e) for e in upcoming) else "即將舉行"
            left.append(f'<h2>{heading}（{len(upcoming)}）</h2><ul class="org-evs">'
                        + "".join(ev_row(e, going=True) for e in upcoming) + "</ul>")
        if past:
            # 全部留在頁面裡（站內連結與搜尋收錄不變），較舊的收合起來
            left.append('<h2>過往活動</h2><ul class="org-evs">' + "".join(ev_row(e) for e in past[:8]) + "</ul>"
                        + (f'<details class="org-more-past"><summary>再看 {len(past) - 8} 場過往活動</summary><ul class="org-evs">'
                           + "".join(ev_row(e) for e in past[8:]) + "</ul></details>" if len(past) > 8 else ""))
        if not evs and ent["links"]:
            left.append('<div class="empty-state"><p class="empty-state-title">還沒有收錄到這個單位的活動</p>'
                        '<p class="empty-state-body">竹梅會持續整理它的公開帳號；有新活動時會列在這裡。'
                        '如果你看到它的活動沒被收錄，可以把貼文連結回報給我們。</p>'
                        '<a class="btn" href="/submit/">回報活動</a></div>')

        # 收錄貼文：各來源合流、含沒抽出活動的，最新在前
        posts = {(p["source_id"], p["post_id"]): p
                 for sid in ent.get("sids", []) for p in posts_by_sid.get(sid, [])}

        def post_key(p):
            return post_publication_time(p, now_text, records.get((p["source_id"], p["post_id"])))
        ordered = sorted(posts.values(), key=post_key, reverse=True)
        archive_since = _iso_dt(now_text) - timedelta(days=365) if ent["id"] in ORG_API_YEAR_ARCHIVES else None
        write_org_api(ent, org_api_items(ordered, post_key, media_for, since=archive_since), now_text)
        if posts:
            shown = ordered[:30]

            PLAT_S = {"instagram": "IG", "facebook": "FB", "threads": "Threads", "x": "X",
                      "bulletin": "公告", "website": "官網", "api": "LIFE"}

            def post_row(p):
                media = media_for(p)
                snippet = _org_api_text(p)
                if not snippet:
                    snippet = ("影片貼文" if any(item["type"] == "video" for item in media)
                               else "圖片貼文" if media else "（無文字）")
                snippet = _org_api_clip(snippet, 60)
                d8 = post_key(p)[:10]
                d_lab = f"{int(d8[5:7])}/{int(d8[8:10])}" if len(d8) == 10 else "—"
                n_ev = ev_per_post.get((p["source_id"], p["post_id"]), 0)
                inner = (f'<span class="org-ev-date org-post-date">{d_lab}'
                         f'<span class="org-post-plat">{PLAT_S.get(p.get("platform"), p.get("platform") or "")}</span></span>'
                         f'<span class="org-post-txt">{esc(snippet)}</span>'
                         + (f'<span class="org-post-ev">{n_ev} 場</span>' if n_ev else ""))
                if p.get("url"):
                    inner = f'<a href="{esc(p["url"])}" rel="noopener">{inner}</a>'
                else:
                    inner = f'<span class="org-post-static">{inner}</span>'
                return f'<li class="org-ev org-post">{inner}{render_post_media(media)}</li>'

            more = f"，顯示最近 {len(shown)} 則" if len(ordered) > len(shown) else ""
            right.append(f'<h2>收錄貼文（{len(ordered)} 則{more}）</h2><ul class="org-evs">'
                        + "".join(post_row(p) for p in shown) + "</ul>")
        # 右欄頂端：單位的收錄概況，讓雙欄在貼文少時也不失衡
        stats = [("收錄活動", f"{len(evs)} 場"), ("即將舉行", f"{len(upcoming)} 場"),
                 ("公開帳號", f"{len(ent['links'])} 個")]
        if ent.get("updated"):
            u = _iso_dt(ent["updated"])
            if u:
                u = u.astimezone(TZ_TAIPEI)
                stats.append(("最近更新", f"{u.year}/{u.month}/{u.day}"))
        stats_html = ('<dl class="org-stats">' + "".join(
            f'<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>' for k, v in stats) + "</dl>")
        # 沒有活動的單位：空狀態已經說明，不再排一列「0 場」的統計卡
        if evs:
            right.insert(0, stats_html)
        body.append('<div class="org-cols"><div class="org-col">' + "".join(left) + '</div>'
                    + (f'<div class="org-col org-col-posts">{"".join(right)}</div>' if right else '') + '</div>')
        body.append('<p class="src-desc"><a href="/source/">← 回資料來源名錄</a></p></article>')
        d = SITE / "org" / str(ent["id"])
        d.mkdir(parents=True, exist_ok=True)
        # 沒有活動也沒有例行時段的單位頁只剩名稱與外連，保留給使用者追蹤，但不送搜尋引擎收錄。
        (d / "index.html").write_text(page_shell(
            f"{ent['name']}｜竹梅活動觀測站",
            f"{ent['name']}的公開帳號與活動記錄。",
            "\n".join(body), canonical=f"{BASE_URL}/org/{ent['id']}/",
            robots=None if evs or ent.get("schedule") else "noindex,follow"))
    # 清掉已不存在的舊單位頁（條目合併/改名後）
    valid = {str(ent["id"]) for ent in entries}
    import shutil
    org_root = SITE / "org"
    if org_root.exists():
        for d in org_root.iterdir():
            if d.is_dir() and d.name not in valid:
                shutil.rmtree(d)
    api_root = SITE / "api" / "org"
    if api_root.exists():
        for f in api_root.glob("*.json"):
            if f.stem not in valid:
                f.unlink()
    print(f"org pages: {len(entries)}")
    return [ent["id"] for ent in entries]


def source_page(events, entries):
    """/source/：首批表格預渲染（SSR），無 JS 時仍顯示完整名錄；app.js 讀 sources.json 後原地重繪加上篩選排序。"""
    content = f"""<section class="hero"><h1>資料來源名錄</h1>
<p class="src-count-line"><span id="src-count" aria-live="polite">共收錄 {len(entries)} 個單位。</span></p>
<p>以兩校 114 學年度官方社團名冊為底，加上竹梅監測中的公告與社群帳號。還沒有公開帳號的單位也列出；知道它們的 IG／FB，歡迎<a href="/submit/">回報給我們</a>。</p></section>
<section class="filters" aria-label="名錄篩選">
  <label class="search-hit filter-search"><input id="search" type="search" placeholder="搜尋社團、單位…" aria-label="搜尋名錄"></label>
  <div class="filter-row"><span class="label">學校</span><span id="sf-school" class="fgroup"></span></div>
  <div class="filter-row"><span class="label">狀態</span><span id="sf-status" class="fgroup"></span></div>
  <div class="filter-row"><span class="label">類型</span><span id="sf-kind" class="fgroup"></span></div>
  <div class="filter-row"><span class="label">標籤</span><span id="sf-tag" class="fgroup"></span></div>
  <div class="filter-row"><span class="label">平台</span><span id="sf-platform" class="fgroup"></span></div>
</section>
<div id="source-table" class="src-table" aria-label="機構名錄">{source_table_html(entries)}</div>"""
    d = SITE / "source"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page_shell(
        "資料來源與機構名錄｜竹梅活動觀測站",
        "清大×交大全部社團與單位的名錄：竹梅監測中的公告系統、IG、FB、Threads、X 帳號，以及尚未收錄的單位。",
        content, canonical=f"{BASE_URL}/source/"))
    return org_pages(entries, events)


def post_campus(directory_entry, events):
    """Return the NYCU campus used to split the homepage feed.

    A source directory assignment is stronger than an event venue: a Guangfu
    club holding an event at Yangming is still a Guangfu-campus organization.
    School-wide sources fall back to the event campus when it is unambiguous.
    """
    directory_entry = directory_entry or {}
    campus = directory_entry.get("campus")
    if campus in {"guangfu", "yangming"}:
        return campus

    observed = set()
    for event in events:
        event_campus = event.get("campus")
        if event_campus == "nycu-yangming":
            observed.add("yangming")
        elif event_campus in {"nycu-guangfu", "nycu-boai"}:
            observed.add("guangfu")
    if len(observed) == 1:
        return observed.pop()

    inferred = _org_campus(directory_entry.get("base_name") or directory_entry.get("name") or "")
    return inferred if inferred in {"guangfu", "yangming"} else None


def local_image_size(image):
    """本地圖片的 (寬, 高)：河道 <img> 帶 width/height，瀏覽器在圖片載入前就能預留版位，
    慢速網路下不會等圖片一張張進來把貼文往下推。遠端或讀不到的回 None。"""
    if not image or not image.startswith("/"):
        return None
    try:
        from PIL import Image
        with Image.open(SITE / image.lstrip("/")) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return None


def post_attachments(sid, pid):
    media = cached_post_media(POST_IMG_DIR, sid, pid)
    for item in media:
        if item["type"] == "image" and (size := local_image_size(item["url"])):
            item["width"], item["height"] = size
    return media


def cache_post_image(sid, pid, url):
    if not url:
        return None
    save_post_media(sid, {"post_id": pid, "images": [url]}, directory=POST_IMG_DIR)
    return next((item["url"] for item in cached_post_media(POST_IMG_DIR, sid, pid)
                 if item["type"] == "image"), None)


FEED_PLACEHOLDER_TEXTS = {"（純圖片貼文，內容見海報）"}


def _feed_norm_text(text):
    """去掉 @帳號、#標籤、網址與標點後的純文字，用來比對跨平台重複貼文。"""
    t = re.sub(r"https?://\S+|[@#]\S+", " ", text or "")
    return re.sub(r"\W+", "", t).casefold()


def _feed_same_post(a, b):
    if not a or not b:
        return False
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) >= 40 and short[:120] in long_:
        return True
    return SequenceMatcher(None, a[:400], b[:400]).ratio() > 0.85


def build_posts_data(events, sid_to_entry=None):
    """貼文河道 site/data/posts.json：追蹤來源的最近貼文（有抽出活動就附上活動）。"""
    from chumei_lib import iter_inbox, AVATAR_DIR
    groups = {}
    for e in events:
        src = e["source"]
        groups.setdefault((src["source_id"], src["post_id"]), []).append(e)
    now = now_iso()
    records = event_post_records(events, now)

    inbox = {}
    for it in iter_inbox():
        inbox[(it["source_id"], it["post_id"])] = it
    # 結構化來源（NYCU LIFE API 等）沒有貼文原文，用活動本身補一則
    for key, evs in groups.items():
        if key not in inbox:
            lead = evs[0]
            inbox[key] = {"source_name": lead.get("organizer"), "platform": lead["source"]["platform"],
                          "school": lead.get("school"), "org_type": lead.get("organizer_type"),
                          "url": lead["source"].get("url"),
                          "text": lead.get("summary") or ""}
    times = {key: post_time_details(it, now, records.get(key)) for key, it in inbox.items()}

    def post_time(key):
        return times[key]["posted_at"]

    def discovery_time(key):
        """收錄時間：滾動抓取下貼文常在發文後數小時～數天才進系統，
        按發文時間排會讓新收錄沉底、置頂永遠不動；按收錄時間排，每輪抓到的都浮上來。"""
        return times[key]["first_seen"] or post_time(key)

    def feed_rank(key):
        """河道排序鍵：收錄序，但收錄落差超過 FEED_STALE_DAYS 的舊文（掃新帳號
        時撈到的多年前貼文）不搭收錄序霸榜，回歸發文時間自然沉底。"""
        posted, disc = post_time(key), discovery_time(key)
        posted_dt, disc_dt = _iso_dt(posted), _iso_dt(disc)
        if posted_dt and disc_dt and (disc_dt - posted_dt).total_seconds() > FEED_STALE_DAYS * 86400:
            return posted
        return disc

    # 只保留追蹤名錄裡的來源（名錄外的帳號不進河道），依收錄序取最近 FEED_LIMIT 則
    keys = [k for k in inbox if (sid_to_entry or {}).get(k[0]) or k in groups]
    keys.sort(key=feed_rank, reverse=True)
    keys = keys[:FEED_LIMIT * 2]

    posts = []
    for key in keys:
        it = inbox[key]
        evs = groups.get(key) or []
        sid, pid = key
        directory_entry = (sid_to_entry or {}).get(sid) or {}
        lead = evs[0] if evs else {}
        avatar = None
        for prefix in ("ig_", "threads_", "fb_", "x_"):
            if sid.startswith(prefix) and (AVATAR_DIR / f"{sid}.jpg").exists():
                avatar = f"/assets/avatars/{sid}.jpg"
                break
        media = post_attachments(sid, pid)
        image = next((item["url"] for item in media if item["type"] == "image"), None)
        if not image:
            own = (it.get("images") or [None])[0] or it.get("image_url")
            if own:
                image = cache_post_image(sid, pid, own)
            if not image and (own or it.get("platform") == "api"):
                image = next((e.get("poster_image") for e in evs if e.get("poster_image")), None)
            media = post_attachments(sid, pid)
        image_size = local_image_size(image)
        # 保留段落換行；壓掉行內多餘空白與過多空行
        text = re.sub(r"[ \t]+", " ", display_text(it.get("text")))
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if text in FEED_PLACEHOLDER_TEXTS:
            text = ""  # 抓取器的占位字串：有圖就只放圖
        if not text and not image and not media and not evs:
            continue   # 沒字、沒圖、沒活動＝沒東西可看
        # 公告的日期欄常是未來的展示起始日；貼文時間以「首次收錄」為準，不讓未來日期霸榜
        posted = post_time(key)
        posted_dt, fetched_dt = _iso_dt(posted), _iso_dt(it.get("fetched_at"))
        if not evs and posted_dt and fetched_dt and abs((posted_dt - fetched_dt).total_seconds()) < 120:
            continue   # 發文時間其實是抓取時間（來源沒給日期），排不出先後就不放
        discovered = discovery_time(key)
        discovered_dt = _iso_dt(discovered)
        # 發文後 2 天～FEED_STALE_DAYS 內才收錄的貼文會因收錄序排在前面：
        # 標「新收錄」說明它為什麼在這（更舊的已回歸發文序沉底，不用標）。
        # 每輪 build 重算：收錄超過 24h 就不再「新」，自動拔標。
        gap = (discovered_dt - posted_dt).total_seconds() if posted_dt and discovered_dt else 0
        fresh_pickup = discovered_dt and (_iso_dt(now) - discovered_dt).total_seconds() <= 24 * 3600
        late = bool(fresh_pickup and 48 * 3600 < gap <= FEED_STALE_DAYS * 86400)
        post_school = it.get("school") or lead.get("school")
        posts.append({
            "source_id": sid, "post_id": pid,
            "source_name": public_text(directory_entry.get("name") or it.get("source_name")), "platform": it.get("platform"),
            "school": post_school,
            "campus": post_campus(directory_entry, evs) if post_school == "nycu" else None,
            "url": it.get("url"), "posted_at": posted, "fetched_at": discovered,
            "published_at": times[key]["published_at"],
            "publication_time_basis": times[key]["publication_time_basis"],
            "first_seen": times[key]["first_seen"],
            "profile_url": profile_url(sid, it.get("platform"), directory_entry),
            **({"late": True} if late else {}),
            "org_type": it.get("org_type") or lead.get("organizer_type"),
            "text": text[:FEED_TEXT_LIMIT] + ("…" if len(text) > FEED_TEXT_LIMIT else ""),
            "image": image, "media": media, "avatar": avatar,
            **({"image_w": image_size[0], "image_h": image_size[1]} if image_size else {}),
            "org_id": (sid_to_entry.get(sid) or {}).get("id") if sid_to_entry else None,
            "events": sorted(({"id": e["id"], "title": e["title"], "start_at": e["start_at"],
                               "all_day": e.get("all_day"), "campus": e.get("campus"),
                               "category": e.get("category"),
                               "venue": e.get("venue")} for e in evs), key=lambda x: x["start_at"]),
        })
    # posts 依 keys（feed_rank 序）建構，順序即排序；不再重排
    # 同一單位在 IG／Threads／FB 貼同一篇：只留最新的一則
    kept_by_org, deduped = {}, []
    for post in posts:
        org_key = post.get("org_id") or post["source_id"]
        original = inbox[(post["source_id"], post["post_id"])].get("text") or ""
        norm = _feed_norm_text(original[:FEED_TEXT_LIMIT]) if post["text"] else ""
        if norm and any(_feed_same_post(norm, prev) for prev in kept_by_org.get(org_key, [])):
            continue
        if norm:
            kept_by_org.setdefault(org_key, []).append(norm)
        deduped.append(post)
    posts = deduped[:FEED_LIMIT]
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    (SITE / "data" / "posts.json").write_text(json.dumps(
        {"generated_at": now_iso(), "posts": posts,
         "labels": {"school": SCHOOL_LABEL, "campus": CAMPUS_LABEL}}, ensure_ascii=False))
    print(f"posts: {len(posts)} posts in feed ({sum(1 for p in posts if p['events'])} with events)")
    return posts


# ---- 首頁河道 SSR ----
# markup 須與 site/assets/app.js 的 row()/evChip() 逐字一致：app.js 載入 posts.json 後
# 會整段重繪，兩邊一致才不會閃動；改其中一邊記得同步另一邊。
FEED_SVG_OPEN = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                 'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">')
FEED_ICON = {
    "cal": FEED_SVG_OPEN + '<path d="M4 5m0 2a2 2 0 0 1 2 -2h12a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2z"/><path d="M16 3l0 4"/><path d="M8 3l0 4"/><path d="M4 11l16 0"/><path d="M8 15h2v2h-2z"/></svg>',
    "send": FEED_SVG_OPEN + '<path d="M10 14l11 -11"/><path d="M21 3l-6.5 18a.55 .55 0 0 1 -1 0l-3.5 -7l-7 -3.5a.55 .55 0 0 1 0 -1l18 -6.5"/></svg>',
    "ext": FEED_SVG_OPEN + '<path d="M12 6h-6a2 2 0 0 0 -2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-6"/><path d="M11 13l9 -9"/><path d="M15 4h5v5"/></svg>',
    "heart": FEED_SVG_OPEN + '<path d="M10 5a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3a4 4 0 0 0 2 3h-16a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6"/><path d="M9 17v1a3 3 0 0 0 6 0v-1"/></svg>',
    "ticket": FEED_SVG_OPEN + '<path d="M15 5l0 2"/><path d="M15 11l0 2"/><path d="M15 17l0 2"/><path d="M5 5h14a2 2 0 0 1 2 2v3a2 2 0 0 0 0 4v3a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-3a2 2 0 0 0 0 -4v-3a2 2 0 0 1 2 -2"/></svg>',
}


def heart_btn(org_id, org_name, extra_class=""):
    """追蹤愛心：狀態由 app.js 依 push-prefs 的 orgs 同步。"""
    return (f'<button class="heart-btn{" " + extra_class if extra_class else ""}" '
            f'data-org-id="{org_id}" data-org-name="{esc(org_name)}" '
            f'aria-pressed="false" aria-label="追蹤主辦：{esc(org_name)}" '
            f'title="追蹤主辦：{esc(org_name)}">{FEED_ICON["heart"]}</button>')
FEED_PLAT = {"instagram": "IG", "facebook": "FB", "threads": "Threads", "x": "X", "bulletin": "公告", "api": "官方"}
# 貼文右上角的平台標誌（Simple Icons，CC0）。公告頁與官方 API 沒有品牌，用訂閱源符號。
FEED_PLAT_ICON = {
    "instagram": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077"/></svg>',
    "facebook": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z"/></svg>',
    "threads": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M18.263 11.097c-.03-3.486-1.92-5.586-5.111-5.586-2.13 0-3.922.963-4.863 2.499l2.062 1.438c.535-.843 1.272-1.543 2.628-1.543 1.528 0 2.318.85 2.544 2.431a15 15 0 0 0-2.236-.173c-4.125 0-6.068 1.867-6.068 4.336s1.943 3.99 4.804 3.99c3.139 0 5.013-2.115 5.781-4.735.798.361 1.348 1.204 1.348 2.47 0 3.387-3.907 5.232-7.22 5.232-4.885 0-8.077-3.207-8.077-8.424 0-6.392 4.223-10.487 9.9-10.487 3.808 0 5.69 1.671 6.97 3.914l2.108-1.475C21.44 2.078 18.331 0 13.663 0 6.227 0 1.168 5.277 1.168 12.934c0 7 4.953 11.066 10.856 11.066 4.878 0 9.809-2.846 9.809-7.716 0-2.545-1.46-4.231-3.569-5.187m-6.33 4.855c-1.077 0-2.026-.512-2.026-1.453 0-1.483 1.822-1.934 3.606-1.934.678 0 1.34.045 1.927.173-.422 1.927-1.671 3.215-3.508 3.214Z"/></svg>',
    "x": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M14.234 10.162 22.977 0h-2.072l-7.591 8.824L7.251 0H.258l9.168 13.343L.258 24H2.33l8.016-9.318L16.749 24h6.993zm-2.837 3.299-.929-1.329L3.076 1.56h3.182l5.965 8.532.929 1.329 7.754 11.09h-3.182z"/></svg>',
    "bulletin": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M19.199 24C19.199 13.467 10.533 4.8 0 4.8V0c13.165 0 24 10.835 24 24h-4.801zM3.291 17.415c1.814 0 3.293 1.479 3.293 3.295 0 1.813-1.485 3.29-3.301 3.29C1.47 24 0 22.526 0 20.71s1.475-3.294 3.291-3.295zM15.909 24h-4.665c0-6.169-5.075-11.245-11.244-11.245V8.09c8.727 0 15.909 7.184 15.909 15.91z"/></svg>',
}
FEED_PLAT_ICON["api"] = FEED_PLAT_ICON["bulletin"]
# 拉丁字前留一個空格：「陽明游泳社的 Instagram 主頁」
FEED_PLAT_PAGE = {"instagram": " Instagram 主頁", "facebook": " Facebook 粉專", "threads": " Threads 主頁",
                  "x": " X 主頁", "bulletin": "公告頁", "api": "官方網站"}
PROFILE_URL = {"ig": "https://www.instagram.com/{u}/", "fb": "https://www.facebook.com/{u}",
               "threads": "https://www.threads.com/@{u}", "x": "https://x.com/{u}"}


def profile_url(sid, platform, entry):
    """來源帳號的主頁：名錄裡對應 source_id 的連結（attach 時 links 與 sids 同步 append，
    索引對齊）；名錄沒有的社群帳號從 source_id 推回。"""
    for link_sid, link in zip((entry or {}).get("sids", []), (entry or {}).get("links", [])):
        if link_sid == sid and link.get("url"):
            if platform == "api":
                u = urlparse(link["url"])  # 名錄記的是 API 端點，給人看的是站台首頁
                return f"{u.scheme}://{u.netloc}/"
            return link["url"]
    prefix, _, handle = sid.partition("_")
    tmpl = PROFILE_URL.get(prefix)
    return tmpl.format(u=handle) if tmpl and handle else None


def _iso_dt(s):
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=TZ_TAIPEI)


def _feed_ago(iso, now):
    dt = _iso_dt(iso)
    if dt is None:
        return ""
    h = max(0.0, (now - dt).total_seconds()) / 3600
    if h < 1:
        return f"{max(1, round(h * 60))} 分鐘前"
    if h < 24:
        return f"{round(h)} 小時前"
    days = int(h // 24)
    if days < 7:
        return f"{days} 天前"
    if days < 30:
        return f"{days // 7} 週前"
    d = dt.astimezone(TZ_TAIPEI)
    prefix = f"{d.year}/" if d.year != now.astimezone(TZ_TAIPEI).year else ""
    return f"{prefix}{d.month}/{d.day}"


def _feed_ev_chip(e):
    esc = html.escape
    d = _iso_dt(e["start_at"]).astimezone(TZ_TAIPEI)
    when = (f"{d.month}/{d.day}（{'日一二三四五六'[(d.weekday() + 1) % 7]}）"
            + ("" if e.get("all_day") else f" {d.hour:02d}:{d.minute:02d}"))
    where = f'<span class="feed-ev-where">{esc(e["venue"])}</span>' if e.get("venue") else ""
    return (f'<div class="feed-ev-row"><a class="feed-ev" data-id="{esc(e["id"])}" href="/event/{e["id"]}/">'
            f'<span class="feed-ev-date"><span class="feed-ev-kicker">活動</span>{esc(when)}</span>'
            f'<span class="feed-ev-title">{esc(e["title"])}</span>{where}</a>'
            f'<button class="going-btn feed-ev-going" data-event-id="{esc(e["id"])}" '
            f'data-event-title="{esc(e["title"])}" aria-pressed="false" '
            f'aria-label="我會去：{esc(e["title"])}" title="我會去：{esc(e["title"])}">{FEED_ICON["ticket"]}'
            '<span class="sr-only going-state-label">我會去</span><span class="going-count" hidden></span></button></div>')


def _feed_school_label(post):
    if post.get("school") == "nycu":
        if post.get("campus") == "guangfu":
            return "交大"
        if post.get("campus") == "yangming":
            return "陽明"
    return SCHOOL_LABEL.get(post.get("school") or "", "")


def render_post_media(media):
    tags = []
    for item in media:
        url = esc(item["url"])
        if item["type"] == "video":
            tags.append(f'<video class="post-attachment" src="{url}" controls playsinline preload="none" '
                        f'aria-label="貼文影片"><a href="{url}">開啟影片</a></video>')
        else:
            size = (f' width="{item["width"]}" height="{item["height"]}"'
                    if item.get("width") and item.get("height") else "")
            tags.append(f'<img class="post-attachment" src="{url}" alt="貼文圖片"{size} loading="lazy" decoding="async">')
    return '<div class="post-media">' + "".join(tags) + "</div>" if tags else ""


def feed_img(p):
    if p.get("media"):
        return render_post_media(p["media"])
    size = f' width="{p["image_w"]}" height="{p["image_h"]}"' if p.get("image_w") and p.get("image_h") else ""
    return f'<img class="feed-img" src="{esc(p["image"])}" alt=""{size} loading="lazy">' if p.get("image") else ""


def feed_plat_badge(p):
    """右上角的平台標誌：一眼看出貼文來自 IG／FB／Threads／X 還是公告頁，點了到來源帳號主頁
    （原文連結在下方動作列已經有了）。"""
    esc = html.escape
    plat = p.get("platform") or ""
    icon = FEED_PLAT_ICON.get(plat)
    if not icon:
        return ""
    page = FEED_PLAT_PAGE.get(plat, plat)
    label = f'{p.get("source_name") or ""}的{page}'
    href = p.get("profile_url")
    if not href:
        return f'<span class="feed-plat" title="{esc(page.strip())}">{icon}</span>'
    return (f'<a class="feed-plat" href="{esc(href)}" target="_blank" rel="noopener" '
            f'title="{esc(label)}" aria-label="{esc(label)}">{icon}</a>')


def feed_text_html(p):
    """貼文第一行夠短時當標題（粗體）；和下方活動卡同名時不重複。app.js feedTextHtml() 同構。"""
    text = p.get("text") or ""
    lead, _, rest = text.partition("\n")
    lead = lead.strip()
    if not rest.strip() or not 2 < len(lead) <= 44:
        return esc(text)
    if p.get("events") and lead == (p["events"][0].get("title") or "").strip():
        return esc(rest.strip())
    return f'<strong class="feed-lead">{esc(lead)}</strong>{esc(rest.strip())}'


def _feed_row(p, now):
    esc = html.escape
    if p.get("avatar"):
        avatar = f'<img class="feed-avatar" src="{esc(p["avatar"])}" alt="">'
    else:
        initial = re.sub(r"^(清大|交大|陽明|國立)", "", p.get("source_name") or "？")[:1]
        avatar = f'<span class="feed-avatar src-avatar-fallback av-{esc(p.get("school") or "")}">{esc(initial)}</span>'
    org_href = f'/org/{p["org_id"]}/' if p.get("org_id") else None
    avatar_el = (f'<a class="feed-org-link" href="{org_href}" aria-label="{esc(p.get("source_name") or "")} 的單位頁">{avatar}</a>'
                 if org_href else avatar)
    school_label = _feed_school_label(p)
    menu = feed_plat_badge(p)
    name = (f'<a class="feed-org-link" href="{org_href}">{esc(p.get("source_name") or "")}</a>'
            if org_href else esc(p.get("source_name") or ""))
    head = ('<div class="feed-head">'
            f'<strong class="feed-name">{name}</strong>' +
            (f'<span class="feed-topic"><span class="sep">›</span>{esc(school_label)}</span>' if school_label else "") +
            f'<span class="feed-time">{esc(_feed_ago(p.get("posted_at"), now))}'
            + ('<span class="feed-late">・新收錄</span>' if p.get("late") else "") + f'</span>{menu}</div>')
    long_text = len(p.get("text") or "") > FEED_FOLD_CHARS
    body = ((f'<p class="feed-text{" is-long" if long_text else ""}">{feed_text_html(p)}</p>' if p.get("text") else "") +
            ('<button class="feed-text-toggle" type="button">顯示全文</button>' if long_text else "") +
            feed_img(p))
    evs = ('<div class="feed-evs">' + "".join(_feed_ev_chip(e) for e in p["events"]) + "</div>") if p["events"] else ""
    ev0 = p["events"][0] if p["events"] else None
    share_url = f'{BASE_URL}/event/{ev0["id"]}/' if ev0 else (p.get("url") or BASE_URL)
    share_title = ev0["title"] if ev0 else (p.get("source_name") or "竹梅活動觀測站")
    actions = ('<div class="feed-actions">' +
               (heart_btn(p["org_id"], p.get("source_name") or "", "feed-action") if p.get("org_id") else "") +
               f'<button class="feed-action btn-share" data-url="{esc(share_url)}" data-title="{esc(share_title)}" title="分享">{FEED_ICON["send"]}</button>' +
               (f'<a class="feed-action" href="{esc(p["url"])}" target="_blank" rel="noopener" title="開啟原文">{FEED_ICON["ext"]}</a>' if p.get("url") else "") +
               "</div>")
    return f'<article class="feed-post">{avatar_el}<div class="feed-content">{head}{evs}{body}{actions}</div></article>'


def _inject_ssr(path, marker, body):
    start, end = f"<!-- {marker} -->", f"<!-- /{marker} -->"
    src = path.read_text()
    if start not in src or end not in src:
        print(f"prerender: {path} 缺 {marker} 標記，略過")
        return
    head, _, rest = src.partition(start)
    _, _, tail = rest.partition(end)
    path.write_text(head + start + body + end + tail)


# ---- 首頁 SSR：與 app.js initFeed 的 render()/colHtml() 同構 ----
# 慢速網路下 app.js 可能好幾秒後才跑；首屏就要長得跟 JS 畫完一樣，JS 接手時原地重繪、不跳版。
FEED_SCHOOL_L = {"all": "全部", "nycu-guangfu": "交大", "nthu": "清大", "nycu-yangming": "陽明"}
FEED_DEFAULT_COLS = ["nycu-guangfu", "nthu", "nycu-yangming"]
FEED_KIND_OPTS = [("all", "全部貼文"), ("events", "僅活動貼文")]
FEED_FOLLOW_OPTS = [("all", "所有單位"), ("on", "已追蹤單位")]
FEED_SCHOOL_OPTS = [("all", "全部"), ("nycu-guangfu", "交大"), ("nthu", "清大"), ("nycu-yangming", "陽明")]
FEED_PLAT_OPTS = [("all", "全部"), ("instagram", "IG"), ("facebook", "FB"), ("threads", "Threads"), ("bulletin", "公告")]
FEED_ORG_OPTS = [("all", "全部主辦"), ("official", "校方"), ("department", "系所"), ("club", "社團"), ("external", "校外")]
FEED_CARET = FEED_SVG_OPEN + '<path d="M6 9l6 6l6 -6"/></svg>'
FEED_ADD_RIVER = (FEED_SVG_OPEN + '<path d="M4 5a2 2 0 0 1 2 -2h9a2 2 0 0 1 2 2v14a2 2 0 0 1 -2 2h-9a2 2 0 0 1 -2 -2z"/>'
                  '<path d="M9 3v18"/><path d="M14 12h6"/><path d="M17 9v6"/></svg>')


def feed_post_school(p):
    """app.js postSchool()：交大貼文依校區分到 nycu-guangfu／nycu-yangming，分不出的回 nycu。"""
    if p.get("school") != "nycu":
        return p.get("school")
    if p.get("campus") in ("yangming", "guangfu"):
        return f"nycu-{p['campus']}"
    seen_ym = any(e.get("campus") == "nycu-yangming" for e in p.get("events") or [])
    seen_gf = any(e.get("campus") in ("nycu-guangfu", "nycu-boai") for e in p.get("events") or [])
    if seen_ym and not seen_gf:
        return "nycu-yangming"
    if seen_gf and not seen_ym:
        return "nycu-guangfu"
    name = p.get("source_name") or ""
    if re.match(r"^陽明(?!交大)", name):
        return "nycu-yangming"
    if re.match(r"^交大|^NCTU", name, re.I):
        return "nycu-guangfu"
    return "nycu"


def feed_school_buckets(posts, schools=FEED_DEFAULT_COLS):
    """app.js computeBuckets()：校別欄各收自己校區的貼文；跨校（both）貼文輪流分配、只出現一次。"""
    buckets = [[] for _ in schools]
    rr = 0
    for p in posts:
        if p.get("school") == "both":
            buckets[rr % len(schools)].append(p)
            rr += 1
            continue
        ps = feed_post_school(p)
        for i, school in enumerate(schools):
            if ps == school or (ps == "nycu" and school.startswith("nycu-")):
                buckets[i].append(p)
    return buckets


def _feed_menu_row(label, key, opts, cur="all"):
    chips = "".join(f'<button class="fchip" data-ck="{key}" data-cv="{v}" aria-pressed="{"true" if v == cur else "false"}">'
                    f'<span class="fchip-label">{html.escape(t)}</span></button>' for v, t in opts)
    return f'<div class="filter-row"><span class="label">{label}</span><span class="fgroup">{chips}</span></div>'


def _feed_col_menu(school, source_idx, cat_opts):
    inner = ('<input class="cf-q" type="search" placeholder="搜尋貼文、社團…" aria-label="搜尋這一欄" value="">'
             + _feed_menu_row("貼文", "kind", FEED_KIND_OPTS)
             + _feed_menu_row("單位", "follow", FEED_FOLLOW_OPTS)
             + (_feed_menu_row("學校", "school", FEED_SCHOOL_OPTS, school) if source_idx >= 0 else "")
             + _feed_menu_row("平台", "platform", FEED_PLAT_OPTS)
             + _feed_menu_row("類型", "cat", cat_opts)
             + _feed_menu_row("主辦", "org", FEED_ORG_OPTS))
    remove = '<button class="col-remove">移除這一欄</button>' if source_idx >= 0 else ""
    return f'<div class="col-picker-menu col-menu-filters">{inner}{remove}</div>'


def feed_col_html(i, school, rows, source_idx, cat_opts, more):
    if school == "all":
        label, dot = "貼文", "all"
    else:
        label, dot = FEED_SCHOOL_L[school], ("nycu" if school.startswith("nycu-") else school)
    picker = (f'<details class="col-picker"><summary aria-label="這一欄的內容與篩選">'
              f'<span class="feed-col-dot dot-{dot}"></span><h2>{label}</h2><span class="caret">{FEED_CARET}</span></summary>'
              f'{_feed_col_menu(school, source_idx, cat_opts)}</details>')
    body = "".join(rows) or '<p class="empty">沒有符合的貼文。</p>'
    if more:
        body += '<button class="fchip feed-more">載入更多</button>'
    return (f'<section class="feed-col" data-idx="{i}" data-source-idx="{source_idx}">'
            f'<header class="feed-col-head">{picker}</header><div class="col-body">{body}</div></section>')


def feed_deck_add_html():
    return ('<details class="deck-add"><summary aria-label="新增河道">' + FEED_ADD_RIVER + '</summary>'
            '<div class="addcol-menu"><div class="addcol-title">新增河道</div>'
            '<button data-add="feed"><span class="feed-col-dot dot-all"></span>貼文</button>'
            '<button data-add="events"><span class="feed-col-dot dot-events"></span>即將活動</button>'
            '<button data-add="stories"><span class="feed-col-dot dot-stories"></span>限時動態</button></div></details>')


def prerender_feed(posts, shown=30, deck_shown=12):
    """首頁 SSR：#post-feed 裡同時放桌機預設三欄 deck（.ssr-deck）與手機單欄（.ssr-pager），
    由 index.html 內的行內腳本依視窗寬度決定 .feed-wide／.feed-pager，CSS 只顯示對應的一份。
    欄是固定高度的捲動容器，SSR 每欄放 deck_shown 則就夠首屏；JS 載入 posts.json 後原地重繪接手。"""
    now = datetime.now(TZ_TAIPEI)
    cats = sorted({(e.get("category") or "其他") for p in posts for e in p["events"]})
    cat_opts = [("all", "全部類型")] + [(c, c) for c in cats]
    cols = []
    for i, (school, bucket) in enumerate(zip(FEED_DEFAULT_COLS, feed_school_buckets(posts))):
        rows = [_feed_row(p, now) for p in bucket[:deck_shown]]
        cols.append(feed_col_html(i, school, rows, i, cat_opts, more=len(bucket) > deck_shown))
    deck = (f'<div class="feed-cols ssr-deck has-deck-add" style="--ncols:{len(cols)}">'
            + "".join(cols) + feed_deck_add_html() + "</div>")
    rows = [_feed_row(p, now) for p in posts[:shown]]
    pager = ('<div class="feed-cols ssr-pager" style="--ncols:1">'
             + feed_col_html(0, "all", rows, -1, cat_opts, more=len(posts) > shown) + "</div>")
    if not posts:
        deck = pager = '<p class="empty">尚無貼文。</p>'
    _inject_ssr(SITE / "index.html", "ssr-feed", deck + pager)
    print(f"prerender: {min(shown, len(posts))} posts + {len(cols)}-col deck into index.html")


def prerender_story_strip():
    """首頁限動列 SSR（app.js initStories 的 strip markup）。沒 SSR 的話它會在 stories.json
    到了才冒出來，把整條河道往下推一截。"""
    esc = html.escape
    path = SITE / "data" / "stories.json"
    stories = (json.loads(path.read_text()).get("stories") if path.exists() else None) or []
    groups, order = {}, []
    for st in stories:
        if st["username"] not in groups:
            groups[st["username"]] = []
            order.append(st["username"])
        groups[st["username"]].append(st)
    items = []
    for u in order:
        g = groups[u]
        items.append(f'<button class="story-item" data-user="{esc(u)}" aria-label="{esc(g[0]["name"])} 的限時動態">'
                     f'<span class="story-ring ring-{esc(g[0]["school"])}"><img src="{esc(g[0]["media"])}" alt="">'
                     + (f'<span class="story-count">{len(g)}</span>' if len(g) > 1 else "")
                     + f'</span><span class="story-name">{esc(story_display_name(g[0]["name"]))}</span></button>')
    hidden = "" if items else " hidden"
    if not stories_enabled():
        hidden += " data-stories-disabled"
        home = SITE / "index.html"
        home.write_text(re.sub(r'<link [^>]*href="/data/stories.json"[^>]*>', "", home.read_text()))
    body = (f'<section id="story-strip" class="story-strip"{hidden} aria-label="社團限時動態">'
            + "".join(items) + "</section>")
    _inject_ssr(SITE / "index.html", "ssr-stories", body)
    print(f"prerender: {len(items)} story accounts into index.html")


def prerender_soon(events, shown=16):
    """首頁「接下來的活動」：近期定時活動的橫向小卡。app.js initSoon() 拿掉已結束的並改寫今天／明天，
    所以多備幾張，兩次建站之間也不會空掉。"""
    now = datetime.now(TZ_TAIPEI)
    rows = sorted((e for e in events if not is_period_event(e) and event_has_not_ended(e, now)
                   and _iso_dt(e["start_at"]).astimezone(TZ_TAIPEI).date() >= now.date()),
                  key=lambda e: (e["start_at"], e["title"]))[:shown]

    def card(e):
        start = _iso_dt(e["start_at"]).astimezone(TZ_TAIPEI)
        clock = clock_label(e, start)
        end = f' data-end="{esc(e["end_at"])}"' if e.get("end_at") else ""
        return (f'<a class="soon-card soon-{esc(e.get("school") or "other")}" href="/event/{e["id"]}/" data-start="{esc(e["start_at"])}"{end} data-all-day="{int(bool(e.get("all_day")))}">'
                f'<span class="soon-when"><b class="soon-day">{start.month}/{start.day}</b> {clock}</span>'
                f'<strong>{esc(e["title"])}</strong><span class="soon-where">{school_tag(e.get("school"))}{esc(place_label(e) or "地點見活動頁")}</span></a>')

    body = ('<section id="home-soon" class="home-soon" aria-labelledby="soon-heading"><header><h2 id="soon-heading">接下來的活動</h2>'
            '<nav aria-label="活動入口"><a href="/events/meals/">免費餐點</a><a href="/events/nthu/">清大</a><a href="/events/nycu/">陽明交大</a><a href="/events/talks/">演講</a>'
            '<a class="soon-all" href="/events/">看全部</a></nav></header>'
            f'<div class="soon-cards">{"".join(card(e) for e in rows)}</div></section>') if rows else ""
    _inject_ssr(SITE / "index.html", "ssr-soon", body)
    print(f"prerender: {len(rows)} upcoming events into index.html")


def _ev_when(e, with_weekday=True):
    if is_period_event(e):
        return period_label(e)
    d = _iso_dt(e["start_at"]).astimezone(TZ_TAIPEI)
    wd = f"（{'日一二三四五六'[(d.weekday() + 1) % 7]}）" if with_weekday else ""
    return f"{d.month}/{d.day}{wd}" + ("" if e.get("all_day") else f" {d.hour:02d}:{d.minute:02d}")


def place_label(e):
    """列表用的地點：有場地名稱時不再冠上「其他地點」，場地已含校區名時也不重複。"""
    campus, venue = CAMPUS_LABEL.get(e.get("campus") or "", ""), (e.get("venue") or "").strip()
    if venue and (e.get("campus") == "other" or venue.startswith(campus)):
        return venue
    return " ".join(x for x in (campus, venue) if x)


def clock_label(e, start):
    """app.js clockLabel()：只公告日期的活動寫「未註明時間」，不寫成半夜開始，也不猜是全天。"""
    return "未註明時間" if e.get("all_day") or (start.hour, start.minute) == (0, 0) else f"{start:%H:%M}"


def spans_days(e):
    start, end = _iso_dt(e["start_at"]), _iso_dt(e.get("end_at"))
    if not start or not end or end.date() <= start.date():
        return False
    return bool(e.get("all_day")) or (end.replace(tzinfo=end.tzinfo or TZ_TAIPEI) - start.replace(tzinfo=start.tzinfo or TZ_TAIPEI)) >= timedelta(days=1)


def event_when(e):
    """單位頁與「更多活動」的時間：為期一天以上的寫起訖日，免得看起來像已經過了的單日活動；
    只是跨過午夜的活動仍寫開始時刻。"""
    if spans_days(e):
        return f'{fmt_dt(e["start_at"], True)[:-3]}–{fmt_dt(e["end_at"], True)[5:-3]}'
    return fmt_dt(e["start_at"], e.get("all_day"))


def school_tag(school):
    """app.js schoolTag()：校別一律寫字，色條只是輔助。"""
    name = {"nthu": "清大", "nycu": "陽明交大", "both": "兩校", "external": "校外"}.get(school)
    return f'<span class="sch sch-{school}">{name}</span>' if name else ""


def _day_heading(day, today):
    """app.js dayHeading()：今天／明天加註，其餘寫日期與星期。"""
    label = f"{day.month}/{day.day}（{'日一二三四五六'[(day.weekday() + 1) % 7]}）"
    near = {0: "今天", 1: "明天"}.get((day - today).days) if today else None
    return f"<strong>{near}</strong> {label}" if near else f"<strong>{label}</strong>"


def event_day_groups(events, now, near=True):
    """定時活動依日期分組：[(標題 HTML, 該日活動)]；已開始且還沒結束的跨日活動歸在「進行中」。
    near=False 給不會由 app.js 重繪的頁面：不寫「今天／明天」，下次建站前過了午夜也不會寫錯。"""
    groups, order = {}, []
    for e in events:
        start, end = _iso_dt(e["start_at"]).astimezone(TZ_TAIPEI), _iso_dt(e.get("end_at"))
        ongoing = start.date() < now.date() and end is not None and end >= now
        key = "ongoing" if ongoing else start.date()
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(e)
    order.sort(key=lambda key: date.min if key == "ongoing" else key)  # 進行中排最前，其餘依日期
    return [("<strong>進行中</strong>" if key == "ongoing" else _day_heading(key, now.date() if near else None), groups[key]) for key in order]


def going_btn(e, extra_class):
    """「我會去」圖示按鈕；文字由 CSS 寫在圖示下方，狀態由 app.js 同步。"""
    return (f'<button class="going-btn {extra_class}" data-event-id="{esc(e["id"])}" data-event-title="{esc(e["title"])}" '
            f'aria-pressed="false" aria-label="我會去：{esc(e["title"])}" title="我會去：{esc(e["title"])}">{FEED_ICON["ticket"]}'
            '<span class="sr-only going-state-label">我會去</span><span class="going-count" hidden></span></button>')


def day_rows_html(events, now, near=True):
    """定時活動列：每天一個標題，列上只留時刻。"""
    return "".join(
        f'<h3 class="event-day">{heading}<span>{len(group)} 場</span></h3>'
        + "".join(_ev_list_row(e, group="ongoing" if "進行中" in heading else "day") for e in group)
        for heading, group in event_day_groups(events, now, near))


def _ev_list_row(e, group=None):
    """app.js initList 的 listRow()：/events/ 列表列。
    group="day"：日期已寫在分組標題，列上只留時刻；group="ongoing"：只寫到哪天結束。"""
    esc = html.escape
    where = place_label(e)
    sch = e.get("school")
    if e.get("poster_image"):
        thumb = f'<img class="evr-thumb" src="{esc(e["poster_image"])}" alt="" loading="lazy">'
    else:
        np = sch if sch in ("nthu", "nycu") else "other"
        thumb = (f'<span class="evr-thumb evr-thumb-txt np-{np}">'
                 + ("梅" if sch == "nthu" else "竹" if sch == "nycu" else "梅竹") + "</span>")
    reg, fee = e.get("reg"), e.get("fee")
    chips = (('<span class="chip chip-reg-req">需報名</span>' if reg == "required" else
              '<span class="chip chip-reg-free">自由入場</span>' if reg == "free" else "") +
             ('<span class="chip chip-fee-free">免費</span>' if fee == "free" else
              '<span class="chip chip-fee-paid">付費</span>' if fee == "paid" else "") +
             ('<span class="chip chip-review">待確認</span>' if (e.get("extraction") or {}).get("needs_review") else ""))
    start = _iso_dt(e["start_at"]).astimezone(TZ_TAIPEI)
    when = _ev_when(e)
    if group == "day":
        when = clock_label(e, start)
    elif group == "ongoing":
        when = "至 " + fmt_dt(e["end_at"], True)[5:]
    row_heart = (heart_btn(e["org_id"], e.get("org_name") or e.get("organizer") or "", "ev-row-heart")
                 if e.get("org_id") else "")
    return (f'<div class="ev-row-wrap">{going_btn(e, "ev-row-going")}{row_heart}'
            f'<a class="ev-row ev-row-{esc(sch or "")}" href="/event/{e["id"]}/">{thumb}'
            f'<span class="evr-main"><span class="evr-when"><span class="evr-date">{esc(when)}</span>{chips}</span>'
            f'<span class="evr-title">{esc(e["title"])}</span>'
            + (f'<span class="evr-meta">{esc(where)}</span>' if where else "")
            + f'<span class="evr-org">{school_tag(sch)}{esc(e.get("organizer") or "")}</span></span></a></div>')


def period_label(e):
    start, end = _iso_dt(e["start_at"]), _iso_dt(e["end_at"])
    return f"{start.month}/{start.day}–{end.month}/{end.day}"


def period_section(events):
    if not events:
        return ""
    return ('<section class="period-events" aria-label="期間活動"><h3>期間活動'
            f'<span class="cal-month-n">{len(events)} 場</span></h3>'
            + ''.join(f'<a class="agd-ev ev-{esc(e.get("school") or "")}" href="/event/{e["id"]}/">'
                      f'<span class="agd-when">{period_label(e)}</span><span class="agd-main">'
                      f'<span class="agd-title">{esc(e["title"])}</span></span></a>' for e in events) + '</section>')


def meal_rows(events, now):
    from safe_outbound import parse_public_url, UnsafeURL
    rows = []
    for e in events:
        if not e.get("free_meal") or not event_has_not_ended(e, now):
            continue
        sources = [e["source"], *e.get("alt_posts", [])]
        url = next((p.get("url") for p in sources if p.get("free_meal")), None)
        try:
            parse_public_url(url)
        except UnsafeURL:
            continue
        image = (f'<img src="{html.escape(e["poster_image"])}" alt="" loading="lazy">'
                 if e.get("poster_image") else "")
        rows.append(
            f'<article class="meal-row" data-expires="{event_end(e).isoformat()}">{image}<div>'
            f'<p>{html.escape(_ev_when(e))} · {html.escape(place_label(e) or "地點見公告")}</p>'
            f'<h2><a href="/event/{html.escape(e["id"])}/">{html.escape(e["title"])}</a></h2>'
            f'<p>{html.escape(e.get("organizer") or "主辦見公告")} · '
            f'<a href="{html.escape(url)}" rel="noopener">查看原始公告 ↗</a></p></div></article>')
    return "".join(rows)


def build_meals_page(events, now):
    from search_discovery import hub_links
    rows = meal_rows(events, now)
    path = "/events/meals/"
    title = "免費便當與餐點"
    desc = "只列原始公告明寫免費供餐的活動。活動本身可能收費，報名資格和餐點數量請看原始公告。"
    content = (f'<section class="hero"><h1>{title}</h1><p>{desc}</p>{hub_links("meals")}</section>'
               f'<section class="hub-list" aria-label="免費餐點活動">{rows}'
               f'<p id="meal-empty" class="empty"{" hidden" if rows else ""}>目前沒有明確提供免費餐點的活動。'
               '<a href="/events/">看全部活動</a></p></section>')
    target = SITE / "events/meals/index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page_shell(title + "｜竹梅活動觀測站", desc, content, canonical=BASE_URL + path))
    return path


def prerender_events(events):
    """/events/ SSR：預設篩選（未來 7 天）的列表列。JS 載入 events.json 後依裝置重繪。"""
    now = datetime.now(TZ_TAIPEI)
    range_end = now + timedelta(days=7)

    def in_default_range(e):
        t = _iso_dt(e["start_at"])
        if t is None:
            return False
        return event_has_not_ended(e, now) and t <= range_end

    rows = [e for e in events if in_default_range(e)]
    # 與 app.js 相同：未開始以開始時間排序，進行中則以截止時間排序。
    def sort_time(e):
        start = _iso_dt(e["start_at"])
        end = _iso_dt(e.get("end_at"))
        return end if end is not None and start <= now <= end else start

    rows.sort(key=lambda e: (sort_time(e), e["start_at"], e["title"]))
    timed, periods = [e for e in rows if not is_period_event(e)], [e for e in rows if is_period_event(e)]
    body = ((f'<h2 class="event-section-title">定時活動 · {len(timed)} 場</h2>' + day_rows_html(timed, now) if timed else "")
        + (f'<h2 class="event-section-title" id="period-events">期間活動 · {len(periods)} 場</h2>'
           + "".join(_ev_list_row(e) for e in periods) if periods else "")) or \
        ('<div class="empty-state"><p class="empty-state-title">沒有符合條件的活動</p>'
         '<p class="empty-state-body">試著放寬篩選，或把時間改成「全部」，也會列出已經結束的活動。</p>'
         '<a class="btn" href="/events/?time=all">看全部時間的活動</a></div>')
    _inject_ssr(SITE / "events" / "index.html", "ssr-events", body)
    print(f"prerender: {len(rows)} events (7d) into events/index.html")


def prerender_calendar(events, months_ahead=2):
    """/calendar/ SSR：本月起三個月的議程列表（app.js agendaMonthHtml 的手機版 markup）。
    桌機 JS 載入後會換成月曆格；無 JS／爬蟲拿到的是可讀的逐日清單。"""
    esc = html.escape
    now = datetime.now(TZ_TAIPEI)
    today = now.strftime("%Y-%m-%d")
    by_day = {}
    for e in events:
        if not is_period_event(e):
            by_day.setdefault((e.get("start_at") or "")[:10], []).append(e)

    out = []
    for off in range(0, months_ahead + 1):
        y = now.year + (now.month - 1 + off) // 12
        mo = (now.month - 1 + off) % 12 + 1
        days_in_month = ((date(y, mo, 1).replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)).day
        start_day = now.day if off == 0 else 1
        periods = [e for e in events if is_period_event(e)
                   and e["start_at"][:10] <= f"{y}-{mo:02d}-{days_in_month:02d}"
                   and e["end_at"][:10] >= f"{y}-{mo:02d}-{start_day:02d}"]
        month_total, body = 0, ""
        for day in range(start_day, days_in_month + 1):
            key = f"{y}-{mo:02d}-{day:02d}"
            day_events = by_day.get(key) or []
            if not day_events:
                continue
            month_total += len(day_events)
            wd = "日一二三四五六"[(date(y, mo, day).weekday() + 1) % 7]
            items = ""
            for e in day_events:
                d = _iso_dt(e["start_at"]).astimezone(TZ_TAIPEI)
                when = clock_label(e, d)
                where = " ".join(x for x in (CAMPUS_LABEL.get(e.get("campus") or ""), e.get("venue")) if x)
                items += (f'<a class="agd-ev ev-{esc(e.get("school") or "")}" href="/event/{e["id"]}/">'
                          f'<span class="agd-when">{esc(when)}</span>'
                          f'<span class="agd-main"><span class="agd-title">{esc(e["title"])}</span>'
                          + (f'<span class="agd-meta">{esc(where)}</span>' if where else "") + "</span></a>")
            body += (f'<div class="agd-day{" today" if key == today else ""}">'
                     f'<span class="agd-date">{mo}/{day}（{wd}）</span>{items}</div>')
        out.append(f'<section class="cal-month" id="cal-{y}-{mo}">'
                   f'<h2 class="cal-month-title">{y} 年 {mo} 月<span class="cal-month-n">{month_total + len(periods)} 場</span></h2>'
                   + (body or ('' if periods else '<p class="agd-empty">這個月（在目前篩選下）沒有活動。</p>'))
                   + period_section(periods) + "</section>")
    _inject_ssr(SITE / "calendar" / "index.html", "ssr-cal", "".join(out))
    print(f"prerender: {months_ahead + 1} months into calendar/index.html")


def prerender_stories():
    """/stories/ SSR：動態牆卡片（app.js initStories 的 wall markup）。"""
    esc = html.escape
    path = SITE / "data" / "stories.json"
    stories = json.loads(path.read_text()).get("stories") if path.exists() else []
    stories = stories or []
    now = datetime.now(TZ_TAIPEI)

    def ago(iso):
        dt = _iso_dt(iso)
        h = max(0.0, (now - dt).total_seconds() / 3600) if dt else 0
        return f"{round(h * 60)} 分鐘前" if h < 1 else f"{round(h)} 小時前"

    # 與 JS 相同：依帳號分組、組序取該帳號首次出現的順序
    groups, order = {}, []
    for s in stories:
        if s["username"] not in groups:
            groups[s["username"]] = []
            order.append(s["username"])
        groups[s["username"]].append(s)
    flat = [s for u in order for s in groups[u]]

    if not stories_enabled():
        body = ('<section class="hero" data-stories-disabled><h1>限時動態</h1>'
                '<p>這個版本不收錄限時動態。</p><a class="btn" href="/events/">瀏覽活動</a></section>')
        (SITE / "stories/index.html").write_text(page_shell(
            "限時動態｜竹梅活動觀測站", "這個版本不收錄限時動態。", body, canonical=BASE_URL + "/stories/", robots="noindex"))
        return
    if not flat:
        body = ('<div class="empty-state"><p class="empty-state-title">現在沒有限時動態</p>'
                '<p class="empty-state-body">限動發布 48 小時後就會下架，晚點再來看看；也可以先逛逛接下來的活動。</p>'
                '<a class="btn" href="/events/">瀏覽活動</a></div>')
    else:
        body = "".join(
            f'<button class="story-card" data-i="{i}">'
            f'<img src="{esc(s["media"])}" alt="{esc(s["name"])} 的限時動態" loading="lazy">'
            + ('<span class="sc-video">▶</span>' if s.get("is_video") else "") +
            '<span class="sc-meta">'
            + (f'<img class="sc-avatar" src="{esc(s["avatar"])}" alt="">' if s.get("avatar") else "") +
            f'<span class="sc-who"><strong>{esc(story_display_name(s["name"]))}</strong>{ago(s["taken_at"])}</span></span></button>'
            for i, s in enumerate(flat))
    _inject_ssr(SITE / "stories" / "index.html", "ssr-stories", body)
    print(f"prerender: {len(flat)} stories into stories/index.html")


def source_table_html(entries):
    """/source/ SSR：首批 60 筆與 noscript 完整名錄；追蹤數載入前暫以收錄活動數穩定排序。"""
    esc = html.escape
    now = datetime.now(TZ_TAIPEI)
    PLAT = {"instagram": "IG", "facebook": "FB", "threads": "Threads", "x": "X", "bulletin": "公告", "website": "官網"}

    def fmt_updated(iso):
        dt = _iso_dt(iso)
        if dt is None:
            return "—"
        days = (now - dt).total_seconds() / 86400
        if days < 1:
            return "今天"
        if days < 30:
            return f"{round(days)} 天前"
        d = dt.astimezone(TZ_TAIPEI)
        # 今年只寫月/日，往年寫完整年/月/日（手機欄寬放得下）
        return f"{d.month}/{d.day}" if d.year == now.astimezone(TZ_TAIPEI).year else f"{d.year}/{d.month}/{d.day}"

    PLAT_FULL = {"instagram": "Instagram", "facebook": "Facebook", "threads": "Threads", "x": "X",
                 "bulletin": "公告頁", "website": "官網"}

    def link_html(l, per_platform, n):
        short = PLAT.get(l["platform"], l["platform"])
        label = l.get("label") if l.get("label") not in (None, "", "Facebook", "公告頁", short) else link_handle(l["url"])
        full = PLAT_FULL.get(l["platform"], l["platform"]) + (" " + label if label else "")
        # 只列平台短名、一行排開；同平台多帳號加序號，完整帳號放 tooltip 與 aria-label
        return (f'<a class="src-link" href="{esc(l["url"])}" rel="noopener" target="_blank" title="{esc(full)}" aria-label="{esc(full)}">'
                + esc(short) + (f'<span class="src-link-n">（{n}）</span>' if per_platform[l["platform"]] > 1 and n > 1 else "") + "</a>")

    def row(e):
        per_platform = Counter(l["platform"] for l in e["links"])
        seen = Counter()

        def numbered(l):
            seen[l["platform"]] += 1
            return link_html(l, per_platform, seen[l["platform"]])
        links = "".join(numbered(l) for l in e["links"])
        links_html = links or '<span class="src-none">尚未找到公開帳號</span>'
        if e.get("avatar"):
            avatar = f'<img class="src-avatar src-c-ava" src="{esc(e["avatar"])}" alt="" loading="lazy">'
        else:
            initial = re.sub(r"^(清大|交大|陽明|國立)", "", e["name"])[:1] or "？"
            avatar = f'<span class="src-avatar src-c-ava src-avatar-fallback av-{esc(e["school"])}">{esc(initial)}</span>'
        m_label = ("清大" if e["school"] == "nthu"
                   else ("陽明" if e.get("campus") == "yangming" else "交大" if e.get("campus") == "guangfu" else "陽明交大")
                   if e["school"] == "nycu" else "其他")
        school_label = "清大" if e["school"] == "nthu" else "陽明交大" if e["school"] == "nycu" else "其他"
        return ('<div class="src-row' + ("" if e["links"] else " src-uncovered") + '">'
                f'<span class="src-id src-c-id" aria-label="名錄 ID {e["id"]}">#{e["id"]}</span>'
                f'<span class="src-c-name">{avatar}'
                f'<a class="src-name" href="/org/{e["id"]}/">{esc(e["name"])}</a>'
                f'<span class="chip chip-m chip-{esc(e["school"])}">{m_label}</span></span>'
                '<span class="chips src-c-chips">'
                f'<span class="chip chip-school chip-{esc(e["school"])}">{esc(school_label)}</span>'
                + (f'<span class="chip chip-campus">{"陽明" if e["campus"] == "yangming" else "交大"}</span>' if e.get("campus") else "")
                + f'<span class="chip chip-extra">{esc(KIND_LABEL.get(e["kind"], ""))}</span>'
                + (f'<span class="chip chip-extra">{esc(e["category"])}</span>' if e.get("category") else "")
                + "</span>"
                f'<div class="src-links">{links_html}</div>'
                f'<div class="src-upd" title="{esc(e.get("updated") or "")}">{fmt_updated(e.get("updated"))}</div>'
                f'<div class="src-ev">{str(e["events"]) + " 場" if e["events"] else "—"}</div>'
                + (f'<button class="heart-btn heart-btn-label src-c-follow" data-org-id="{e["id"]}" '
                   f'data-org-name="{esc(e["name"])}" aria-pressed="false" aria-label="追蹤主辦：{esc(e["name"])}" '
                   f'title="追蹤主辦：{esc(e["name"])}">'
                   f'{FEED_ICON["heart"]}<span class="hb-follow">追蹤</span>'
                   f'<span class="hb-following">追蹤中</span></button>') + "</div>")

    # 線條排序圖示：↕ 在 Apple Color Emoji 會變成 emoji 方塊
    sort_icon = {k: ('<svg class="sort-ico" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">'
                     f'<path d="{d}" fill="none" stroke="currentColor" stroke-width="1.5" '
                     'stroke-linecap="round" stroke-linejoin="round"/></svg>')
                 for k, d in (("both", "M3.5 4.5 6 2l2.5 2.5M3.5 7.5 6 10l2.5-2.5"), ("down", "M6 2v7.5M3 6.5l3 3 3-3"))}

    def th(key, label, extra_cls="", on=False, arrow="both"):
        cls = "src-th" + (f" {extra_cls}" if extra_cls else "") + (" src-th-on" if on else "")
        return f'<button class="{cls}" data-sort="{key}">{label}{sort_icon[arrow]}</button>'

    head = ('<div class="src-head">' + th("id", "ID") + th("name", "名稱", "src-th-left") +
            '<span class="src-th-plain">標籤</span><span class="src-th-plain src-th-links">連結</span>' +
            th("updated", "更新") + th("events", "收錄") +
            th("follow", "追蹤人數", "src-th-follow", on=True, arrow="down") + "</div>")
    # 公開追蹤數由 /auth/follows 動態載入；載入前沿用穩定的收錄數排序，JS 隨即重排。
    ordered = sorted(entries, key=lambda e: (-e["events"], -len(e["links"]), e["name"]))
    return head + "".join(row(e) for e in ordered[:60]) + (
        "<noscript>" + "".join(row(e) for e in ordered[60:]) + "</noscript>" if len(ordered) > 60 else "")


# Browser index: retain display/filter/search fields, fetch detail via its SSR URL.
EVENT_INDEX_FIELDS = (
    "id", "title", "start_at", "end_at", "all_day", "schedule_kind", "school",
    "campus", "category", "organizer", "organizer_type", "org_id", "org_name",
    "venue", "summary", "description", "reg", "fee", "price", "poster_image", "cover_image",
    "image_kind", "geo", "free_meal",
)


def browser_event_bundles(bundle, today=None):
    """Split at this month's start; ongoing multi-month events stay in the index."""
    month_start = (today or datetime.now(TZ_TAIPEI).date()).replace(day=1).isoformat()
    recent, archive = [], []
    for event in bundle["events"]:
        compact = {key: event[key] for key in EVENT_INDEX_FIELDS if key in event}
        if (event.get("extraction") or {}).get("needs_review"):
            compact["extraction"] = {"needs_review": True}
        # Compare instants in the site's timezone, including overseas events.
        end = event.get("end_at") or event.get("start_at") or ""
        try:
            parsed = datetime.fromisoformat(end.replace("Z", "+00:00"))
            end_day = parsed.replace(tzinfo=parsed.tzinfo or TZ_TAIPEI).astimezone(TZ_TAIPEI).date().isoformat()
        except ValueError:
            end_day = end[:10]
        (recent if end_day >= month_start else archive).append(compact)
    metadata = {"generated_at": bundle["generated_at"], "labels": bundle["labels"],
                "categories": sorted({e.get("category") or "其他" for e in bundle["events"]})}
    return ({**metadata, "events": recent, "archive_url": "/data/events-archive.json",
             "archive_count": len(archive), "coverage_start": month_start},
            {**metadata, "events": archive})


def write_browser_event_bundles(bundle):
    for name, data in zip(("events-index.json", "events-archive.json"), browser_event_bundles(bundle)):
        (SITE / "data" / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def mask_report_page(directory):
    eid = directory.name
    title = f"活動暫停顯示（{eid}）"
    (directory / "index.html").write_text(page_shell(
        title, title, f'<h1>{title}</h1><a href="/events/">瀏覽其他活動</a>',
        canonical=f"{BASE_URL}/event/{eid}/", robots="noindex"))
    write_ics(directory / "event.ics", [], title)


def mask_legacy_reports(held, current_ids):
    """A clean retry can drop old event IDs before this release is built."""
    from chumei_lib import legacy_report_urls
    legacy = legacy_report_urls()
    if legacy:
        # The source overlay may have replaced the previous release's bundle.
        for tree in (SITE, ROOT / "published/current"):
            for rel in ("data/events.json", "api/events.json"):
                path = tree / rel
                if not path.is_file():
                    continue
                for event in json.loads(path.read_text()).get("events", []):
                    src = event.get("source") or {}
                    if (src.get("source_id") == "user_submission" and src.get("post_id") in legacy
                            and (event.get("extraction") or {}).get("submission_note_excluded") is not True):
                        held.add(event["id"])
                        held.update(event.get("merged_event_ids", []))
    for eid in held - current_ids:
        if not re.fullmatch(r"evt_[0-9a-f]{12}", eid):
            raise ValueError("unexpected held event identifier")
        directory = SITE / "event" / eid
        if directory.is_dir():
            mask_report_page(directory)
    return {url for url in legacy.values() if url}


def main():
    if not stories_enabled() and (SITE.resolve() == (ROOT / "site").resolve() or
                                  (SITE / "assets/stories").exists() or (SITE / "data/stories.json").exists()):
        raise RuntimeError("Stories disabled; use publish_site.py to build an isolated release")
    held = set()
    events = load_events(held=held)
    # Read announcement evidence before editorial overrides and session merges.
    attach_source_post_times(events)
    events = apply_overrides(events)
    events = dedupe(events)
    quality_candidates = events
    apply_quality_reviews(quality_candidates, read_sources_csv("event_quality_reviews.csv"))
    # Cached extractions, structured feeds and editorial overrides bypass the prompt.
    for event in quality_candidates:
        minimize_contacts(event)
    events = [e for e in events if e.get("start_at")]
    for e in events:
        e["schedule_kind"] = "period" if is_period_event(e) else "scheduled"
    events.sort(key=lambda e: e["start_at"])
    cache_posters(events)
    from render_source_covers import attach_source_screenshots
    screenshot_limit = 0 if load_env().get("CHUMEI_BUILD_OFFLINE") == "1" else int(load_env().get("CHUMEI_SCREENSHOT_LIMIT", "20"))
    n_screenshots = attach_source_screenshots(events, limit=screenshot_limit)
    n_screenshot_events = sum(e.get("image_kind") == "source_screenshot" for e in events)
    print(f"source screenshots: {n_screenshots} created, {n_screenshot_events} events attached")
    attach_reg_status(events)

    # 名錄歸戶提前：活動 JSON 帶 org_id/org_name（前端追蹤靠它），校區判定也要先知道主辦單位在哪個校區
    entries = build_sources_data(events)
    sid_to_entry = {}
    for ent in entries:
        for sid in ent.get("sids", []):
            sid_to_entry[sid] = ent
    for e in events:
        ent = sid_to_entry.get((e.get("source") or {}).get("source_id"))
        if ent is not None:
            e["org_id"], e["org_name"] = ent["id"], ent["name"]
    campus_changes = infer_campus(events, sid_to_entry)
    print(f"campus: {len(campus_changes)} events re-assigned by venue/organizer rule")
    for eid, before, after, title in campus_changes[:20]:
        print(f"  {eid} {before} → {after}  {title}")

    venues = load_venues()
    n_geo = attach_geo(events, venues)
    print(f"geo: {n_geo}/{sum(1 for e in events if e.get('venue'))} venue-matched ({len(venues)} registry rows)")
    n_ext = geocode_external(events)
    print(f"geo-external: {n_ext} 校外場地 geocoded")

    build_now = datetime.now(TZ_TAIPEI)
    upcoming = [e for e in events if event_has_not_ended(e, build_now)]

    for d in ("data", "api", "feeds", "event"):
        (SITE / d).mkdir(parents=True, exist_ok=True)

    current_ids = {e["id"] for e in events}
    held_urls = mask_legacy_reports(held, current_ids)
    bundle = {"generated_at": now_iso(), "events": events,
              "labels": {"school": SCHOOL_LABEL, "campus": CAMPUS_LABEL, "org": ORG_LABEL}}
    write_quality_report(SITE, build_quality_report(quality_candidates, bundle["generated_at"], build_now), page_shell)
    write_browser_event_bundles(bundle)
    (SITE / "data" / "events.json").write_text(json.dumps(bundle, ensure_ascii=False))
    (SITE / "api" / "events.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=1))

    write_rss(SITE / "feeds" / "all.xml", list(reversed(events)), "竹梅活動觀測站")
    for sch in ("nthu", "nycu"):
        subset = [e for e in reversed(events) if e.get("school") in (sch, "both")]
        write_rss(SITE / "feeds" / f"{sch}.xml", subset, f"竹梅活動觀測站｜{SCHOOL_LABEL[sch]}")
        write_ics(SITE / "feeds" / f"{sch}.ics", [e for e in upcoming if e.get("school") in (sch, "both")], f"竹梅 {SCHOOL_LABEL[sch]}活動")
    write_ics(SITE / "feeds" / "all.ics", upcoming, "竹梅活動觀測站")

    # 自訂訂閱組合：學校 × （類型｜校區｜主辦）預產矩陣 → /feeds/c/
    ORG_SLUG = {"official": "official", "department": "dept", "club": "club", "external": "ext"}
    cdir = SITE / "feeds" / "c"
    cdir.mkdir(parents=True, exist_ok=True)
    combo_specs = {}
    for cat, slug in CAT_SLUG.items():
        combo_specs[f"cat-{slug}"] = ("類型 " + cat, lambda e, c=cat: (e.get("category") or "其他") == c)
    for campus in CAMPUS_LABEL:
        combo_specs[f"campus-{campus}"] = (CAMPUS_LABEL[campus], lambda e, c=campus: e.get("campus") == c)
    for org, slug in ORG_SLUG.items():
        combo_specs[f"org-{slug}"] = (ORG_LABEL[org], lambda e, o=org: e.get("organizer_type") == o)
    for sch in ("all", "nthu", "nycu"):
        sch_label = "清交" if sch == "all" else SCHOOL_LABEL[sch]
        def in_school(e, s2=sch):
            return s2 == "all" or e.get("school") in (s2, "both")
        for key, (label, pred) in combo_specs.items():
            subset_all = [e for e in events if in_school(e) and pred(e)]
            subset_up = [e for e in upcoming if in_school(e) and pred(e)]
            name = f"{sch}-{key}"
            title = f"竹梅｜{sch_label}・{label}"
            write_rss(cdir / f"{name}.xml", list(reversed(subset_all)), title)
            write_ics(cdir / f"{name}.ics", subset_up, title)
    print(f"combo feeds: {len(combo_specs) * 3} pairs")

    ent_events = {}
    for e in events:
        seen_ent = set()
        for src in [e["source"]] + e.get("alt_posts", []):
            ent = sid_to_entry.get(src.get("source_id"))
            if ent is not None and ent["id"] not in seen_ent:
                seen_ent.add(ent["id"])
                ent_events.setdefault(ent["id"], []).append(e)
    # 同名同日的場次以時間與校區／場地區分，不因標題碰撞而合併活動。
    same_day_twins = Counter((e["title"], (e.get("start_at") or "")[:10]) for e in events)
    for e in events:
        ent = sid_to_entry.get(e["source"]["source_id"])
        org = (ent["id"], ent["name"], "公告平台" if ent["kind"] == "bulletin" else KIND_LABEL.get(ent["kind"], "")) if ent else None
        # 每個來源單位（主來源優先）各一段「更多活動」
        org_sections, seen_ent = [], set()
        for src in [e["source"]] + e.get("alt_posts", []):
            ent2 = sid_to_entry.get(src.get("source_id"))
            if ent2 is None or ent2["id"] in seen_ent:
                continue
            seen_ent.add(ent2["id"])
            sibs = [x for x in ent_events.get(ent2["id"], []) if x["id"] != e["id"]]
            up = sorted([x for x in sibs if event_has_not_ended(x, build_now)], key=lambda x: x["start_at"])
            past = sorted([x for x in sibs if not event_has_not_ended(x, build_now)], key=lambda x: x["start_at"], reverse=True)
            org_sections.append((ent2["id"], ent2["name"], (up + past)[:4]))
        # 資訊列「原始貼文」＝這場活動的所有來源貼文（主來源＋合併掉的），依發文時間排序
        alt_posts = []
        for src in sorted([e["source"]] + e.get("alt_posts", []), key=lambda s2: s2.get("posted_at") or "9999"):
            if not src.get("url"):
                continue
            ent2 = sid_to_entry.get(src.get("source_id"))
            plat = FEED_PLAT.get(src.get("platform"), src.get("platform") or "")
            posted = _iso_dt(src.get("posted_at"))
            when = f"，{posted.astimezone(TZ_TAIPEI).month}/{posted.astimezone(TZ_TAIPEI).day}" if posted else ""
            alt_posts.append({"url": src["url"],
                              "label": (f'{ent2["name"]}（{plat}{when}）' if ent2 else plat + when.lstrip("，"))})
        d = SITE / "event" / e["id"]
        d.mkdir(parents=True, exist_ok=True)
        write_event_ics(d / "event.ics", e, build_now)
        related = related_events(e, events)
        (d / "index.html").write_text(detail_page(
            e, org=org, org_sections=org_sections, alt_posts=alt_posts, related=related,
            with_time=same_day_twins[(e["title"], (e.get("start_at") or "")[:10])] > 1))

    refresh_legacy_event_seo(current_ids, held_urls, held)
    write_merged_event_pages(events, SITE, BASE_URL)
    org_ids = source_page(events, entries)
    prerender_feed(build_posts_data(events, sid_to_entry))
    prerender_story_strip()
    prerender_soon(events)
    prerender_events(events)
    prerender_calendar(events)
    prerender_stories()
    from search_discovery import build_search_pages, write_search_sitemap
    hub_paths = build_search_pages(SITE, events, build_now, BASE_URL, page_shell, _ev_list_row,
                                   timed_rows=lambda rows: day_rows_html(rows, build_now, near=False))
    hub_paths.append(build_meals_page(events, build_now))
    canonicalize_shared_shell()
    version_static_assets()

    write_search_sitemap(SITE, events, org_ids or [], hub_paths, build_now, BASE_URL,
                         state_path=ROOT / "state" / "sitemap-state.json")

    n_review = sum(1 for e in events if e["extraction"].get("needs_review"))
    print(f"build: {len(events)} events ({len(upcoming)} upcoming, {n_review} needs_review)")


if __name__ == "__main__":
    sys.exit(main())
