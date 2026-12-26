"""Minimize personal contact details in human-readable public event and post text."""
import re
from urllib.parse import unquote

NOTICE = "詳見主辦單位頁面"
# Do not rewrite machine identifiers, dates or organizer profile URLs as prose.
_CONTACT = re.compile(
    r"(?:參加者|參加人員|參與者|出席者|報名者|學員|學生)名單\s*[:：][^。；;\n]+"
    r"|(?<!\d)(?:09|\+886[ -]?(?:\(0\))?9)\d{2}[ .-]?\d{3}[ .-]?\d{3}(?!\d)"
    r"|(?:電話|聯絡人?|手機|tel)\s*[:：]?\s*\(?0\d{1,2}\)?[ -]?\d{3,4}[ -]?\d{4}(?!\d)"
    r"|[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}"
    r"|(?:https?://)?line\.me/(?:R/)?ti/p/(?:~|%7e)[a-z0-9._-]+"
    r"|(?<![a-z0-9])line(?:[ \t]*id[ \t]*[:：=]?|[ \t]*[:：=])[ \t]*(?!https?://|line\.me/)@?[a-z0-9._-]+"
    r"|(?<![/a-z0-9._-])@[a-z0-9_][a-z0-9_.-]*",
    re.I)


_FOLD = str.maketrans("０１２３４５６７８９－–—‑＋　", "0123456789----+ ")


def public_text(text):
    if not text:
        return text
    text = text.replace("\u200b", "")
    # Match on a one-to-one translation; preserve typography outside each span.
    parts, start = [], 0
    for match in _CONTACT.finditer(text.translate(_FOLD)):
        parts.extend((text[start:match.start()], NOTICE))
        start = match.end()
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
