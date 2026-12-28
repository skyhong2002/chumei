"""Conservative, source-only meal evidence. Missing means unknown, independent of admission."""

import re

from safe_outbound import UnsafeURL, parse_public_url

_MEAL = r"(?:便當|餐盒|餐點|午餐|晚餐|早餐|午膳|晚膳)"
_OFFER = re.compile(
    rf"免費供餐|免費(?:提供|供應|附贈){_MEAL}|(?:提供|供應|附贈|享有|即享|備有)免費{_MEAL}|"
    rf"{_MEAL}(?:完全)?免費|^免費{_MEAL}[。！!]?$")
_AMOUNT = r"(?:[1-9１-９]\d*(?:[.,．]\d+)?|[一二三四五六七八九十百千兩]+)"
_PRICE = rf"(?:(?:NTD?|新[台臺]幣)?[$＄]{_AMOUNT}|(?:NTD?|新[台臺]幣){_AMOUNT}|{_AMOUNT}(?:元|塊|圓))"
_CORRECTION = re.compile(
    rf"(?:{_MEAL}|供餐|餐費|每[份盒餐]).{{0,16}}{_PRICE}|{_PRICE}(?:/|／)?(?:份|盒|{_MEAL})|"
    rf"(?:{_MEAL}|供餐|餐費).{{0,10}}(?:自費|自理|取消|改為|停止|另購|付費|加價|另計|售罄|已滿|額滿|收費|加購|另收|需付|不免費|非免費|需費|另付)|"
    rf"(?:取消|不再|暫停|停止|不|未|無|自備|沒有|改為自費).{{0,8}}(?:{_MEAL}|供餐)", re.I)
_MULTIPLE = re.compile(r"每[週周月日]|隔週|定期|另辦|另有|[首次末各上下前後多]場|場次|[上下]午場|"
                       r"(?:最後|最前|共|分|第|其中|僅限|前|後)[一二三四五六七八九十兩\d]+個?場|[兩二三四五六七八九十2-9]個?場")
_UNCERTAIN = re.compile(
    r"主題|討論|(?<!供)應該?|希望|爭取|提案|如何|政策|倡議|議題|研究|為何|題目|講題|專題|"
    r"不|未|無|沒|取消|改為|停止|暫停|已結束|停止供應|並非|非免費|"
    r"補助|申請|教學|自費|付費|加購|另購|售罄|額滿|是否|[?？]|嗎|去年|上次|抽獎|抽出|有機會|自理|另計|加價")


def meal_evidence(text, url):
    """True for an offer, False for an explicit conflict, None if inconclusive."""
    text = re.sub(r"([:：])\s*\n\s*", r"\1", text or "")
    compact = re.sub(r"[ \t　]+", "", text)
    # A comma may introduce the meal price. A separate admission fee is independent.
    clauses = re.split(r"[。！!；;\r\n]|[，,（(](?=入場|門票|報名|參加費|活動費|學費|票價)", compact)
    if any(_CORRECTION.search(clause) for clause in clauses):
        return False
    if _MULTIPLE.search(compact):
        return None
    try:
        parse_public_url(url)
    except UnsafeURL:
        return None
    for sentence in re.split(r"[。！!；;\r\n]", compact):
        if _OFFER.search(sentence) and not _UNCERTAIN.search(sentence):
            return True
    return None
