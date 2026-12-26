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
    r"|(?<![a-z0-9])line(?:[ \t]*id[ \t]*[:：=]?|[ \t]*[:：=])[ \t]*@?[a-z0-9._-]+"
    r"|(?<![/a-z0-9._-])@[a-z0-9_][a-z0-9_.-]*",
    re.I)


def public_text(text):
    if not text:
        return text
    return _CONTACT.sub(NOTICE, text.replace("\u200b", ""))


def minimize_contacts(record):
    for key in ("title", "summary", "description", "venue", "organizer", "price", "note", "source_name"):
        if record.get(key):
            record[key] = public_text(record[key])
    link = record.get("registration_url")
    if link and (link.lower().startswith(("mailto:", "tel:")) or _CONTACT.search(unquote(link))):
        record["registration_url"] = None
    for child in record.get("post_recurrings") or ():
        minimize_contacts(child)
    for review in (record.get("data_quality_review") or {}).values():
        minimize_contacts(review)
    return record
