"""Minimize personal contact details in human-readable public event and post text."""
from functools import cache
import re
from urllib.parse import unquote

NOTICE = "詳見主辦單位頁面"
# Do not rewrite machine identifiers, dates or organizer profile URLs as prose.
# Keep the original left boundaries. Folding ＩＧ or ／ into ASCII would
# mistake a following @handle for part of a word or a profile URL.
_ALPHA = "a-zａ-ｚ"
_ID = _ALPHA + "0-9._．＿-"
_LINE_LABEL = r"[lｌ][iｉ][nｎ][eｅ](?:[ \t]*[iｉ][dｄ][ \t]*[:：=＝]?|[ \t]*[:：=＝])"
_MOBILE = r"(?<!\d)(?:09|\+886[ -]?(?:\(0\))?9)\d{2}[ .-]?\d{3}[ .-]?\d{3}(?!\d)"
_EMAIL = fr"[{_ALPHA}0-9._%+．＿％-]+[@＠][{_ALPHA}0-9.．-]+[.．][{_ALPHA}]{{2,}}"
_CONTACT = re.compile(
    r"(?P<roster>(?:參加者|參加人員|參與者|出席者|報名者|學員|學生)名單\s*[:：][^。；;\n]+)"
    fr"|{_MOBILE}"
    r"|(?:電話|聯絡人?|手機|tel)\s*[:：]?\s*\(?0\d{1,2}\)?[ -]?\d{3,4}[ -]?\d{4}(?!\d)"
    fr"|{_EMAIL}"
    fr"|(?:https?://)?line\.me/(?:R/)?ti/p/(?:~|%7e)[{_ID}]+"
    fr"|(?<![{_ALPHA}0-9]){_LINE_LABEL}"
    fr"[ \t]*(?!https?://|line\.me/)(?:{_EMAIL}|{_MOBILE}(?![{_ALPHA}0-9_＿])"
    fr"(?P<mobile_tail>[.．-][{_ALPHA}][{_ID}]*(?<![.．-]))?|[@＠]?[{_ID}]+)"
    fr"|(?<![/a-z0-9._-])[@＠][{_ALPHA}0-9_＿][{_ID}]*",
    re.I)


_FOLD = str.maketrans("０１２３４５６７８９－–—‑＋　（）", "0123456789----+ ()")
_WIDTH = str.maketrans({c: c - 0xFEE0 for c in range(ord("Ａ"), ord("ｚ") + 1)})


@cache
def _club_names():
    """Resolve explicitly credited clubs to public names, never publish handles."""
    from chumei_lib import read_sources_csv
    names = set()
    for school, prefixes in (("nthu", ("", "清大")), ("nycu", ("", "陽明交大", "交大", "陽明"))):
        for row in read_sources_csv(f"club_roster_{school}.csv"):
            for prefix in prefixes:
                names.add((school, prefix + row["club_name"]))
    clubs = {}
    for row in read_sources_csv("ig_accounts.csv"):
        handle = (row.get("username") or "").lower()
        name = row.get("name") or ""
        # Even an inactive or unverified duplicate makes the attribution ambiguous.
        if (handle not in clubs and row.get("active") == "true" and row.get("org_type") == "club"
                and "使用者回報" not in (row.get("notes") or "")
                and (row.get("school"), name) in names and re.fullmatch(r"[一-鿿A-Za-z ()（）-]+", name)
                and not _CONTACT.search(name)):
            clubs[handle] = name
        else:
            clubs[handle] = NOTICE
    return clubs


def public_text(text):
    if not text:
        return text
    text = text.replace("\u200b", "")
    # Match on a one-to-one translation; preserve typography outside each span.
    parts, start = [], 0
    folded = text.translate(_FOLD)
    if re.fullmatch(r"[Ll]ine[ \t]+[Ii]deas?[ \t]+(?:[Ww]orkshop|[Ss]eminar|[Cc]onference)", folded.strip().translate(_WIDTH)):
        return text  # Standalone English title, never an ID inside contact instructions.
    while match := _CONTACT.search(folded, start):
        value = NOTICE
        token = match.group().lower()
        if token.startswith("@"):
            before = folded[:match.start()]
            if re.search(r"(?<!\w)(?:主辦|協辦|承辦)(?:單位)?[ \t]*[:：][ \t]*$", before):
                value = _club_names().get(token[1:], NOTICE)
            elif re.search(r"(?<!\w)地點[ \t]*[:：]?[ \t]*$", before) and re.match(
                    r"[ \t]+[一-鿿]{1,12}(?:廳|館|樓|教室)", folded[match.end():]):
                value = {"@nthu": "清大", "@nycu": "陽明交大"}.get(token, NOTICE)
        parts.extend((text[start:match.start()], value))
        start = match.end()
        # A phone-shaped LINE ID can also run into the next contact, date
        # or URL across an ASCII dot or hyphen.
        if match["roster"]:
            continue
        separators = "[.．-]" if match["mobile_tail"] else "．"
        for separator in re.finditer(separators, match.group()):
            after = match.start() + separator.end()
            following = _CONTACT.match(folded, after)
            if (following and following.end() > start) or re.match(r"https?://|line\.me/|\d{4}[-/]\d{1,2}[-/]\d{1,2}(?!\d)", folded[after:], re.I):
                parts.append(text[after - 1])
                start = after
                break
    return "".join(parts) + text[start:]


def minimize_contacts(record):
    # Older LIFE snapshots clipped the raw description before redaction.
    if ((record.get("source") or {}).get("source_id") == "nycu_life_api"
            and record.get("description") and record.get("summary") == record["description"][:120]):
        record["summary"] = public_text(record["description"])[:120]
    for key in ("title", "summary", "description", "venue", "organizer", "price", "note", "source_name"):
        if record.get(key):
            record[key] = public_text(record[key])
    link = record.get("registration_url")
    if link and (link.lower().startswith(("mailto:", "tel:")) or _CONTACT.search(unquote(link).translate(_FOLD))):
        record["registration_url"] = None
    for child in record.get("post_recurrings") or ():
        minimize_contacts(child)
    for review in (record.get("data_quality_review") or {}).values():
        minimize_contacts(review)
    return record
