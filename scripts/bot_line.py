"""LINE 查詢 bot — 官方帳號 webhook，只用免費的 Reply API（不主動推播、零訊息費）。

對外：Caddy 把 https://chumei.observe.tw/line/webhook 反代到 127.0.0.1:8322。
排程：launchd deploy/tw.observe.chumei.bot-line.plist 常駐。
需要 .env（LINE Developers → channel → Basic settings）：
  CHUMEI_LINE_CHANNEL_ID=...
  CHUMEI_LINE_CHANNEL_SECRET=...
access token 走 stateless 端點（15 分鐘效期）用 ID+secret 現領現用，不存長期金鑰。
LINE 後台：webhook URL 填 https://chumei.observe.tw/line/webhook、Use webhook 開；
回應設定的「聊天」「歡迎訊息」「自動回應訊息」都要關，不然罐頭訊息會跟 bot 搶話。
"""

import base64
import hashlib
import hmac
import json
import time

import requests
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

import bot_core
from chumei_lib import load_env

PORT = 8322
REPLY_URL = "https://api.line.me/v2/bot/message/reply"
TOKEN_URL = "https://api.line.me/oauth2/v3/token"

_env = load_env()
CHANNEL_ID = _env.get("CHUMEI_LINE_CHANNEL_ID", "").strip()
CHANNEL_SECRET = _env.get("CHUMEI_LINE_CHANNEL_SECRET", "").strip()

_token = {"value": None, "expires": 0.0}


def access_token():
    """Stateless channel access token，過期前 60 秒自動換新。"""
    if time.monotonic() < _token["expires"] - 60:
        return _token["value"]
    r = requests.post(TOKEN_URL, timeout=15, data={
        "grant_type": "client_credentials",
        "client_id": CHANNEL_ID,
        "client_secret": CHANNEL_SECRET,
    })
    r.raise_for_status()
    data = r.json()
    _token["value"] = data["access_token"]
    _token["expires"] = time.monotonic() + data.get("expires_in", 900)
    return _token["value"]

WELCOME = (
    "歡迎！這裡是竹梅活動觀測站。\n\n" + bot_core.HELP_TEXT + "\n\n也可以直接點下面的按鈕。"
)


def render(reply):
    """bot_core.answer() 結果 → LINE 純文字（不支援 markdown，網址自動變連結）。"""
    if reply["kind"] != "events":
        return reply["text"]
    lines = [reply["title"]]
    for day, events in bot_core.by_day(reply["events"]):
        lines += ["", f"【{day}】"]
        for i, e in enumerate(events):
            if i:
                lines.append("")
            lines.append(f"{e['time'] or '未註明時間'} {e['title']}")
            lines.append("｜".join(x for x in (e["where"], e["organizer"]) if x))
            lines.append(e["url"])
    if reply["more"]:
        lines += ["", f"還有 {reply['more']} 場，完整清單：", reply["footer"]]
    return "\n".join(lines)


def _text(text, **style):
    return {"type": "text", "text": text, "wrap": True, **style}


def flex(reply):
    """活動清單的 Flex 訊息：整列可點，不必把網址攤在訊息裡。其他種類回 None（用純文字）。"""
    if reply["kind"] != "events":
        return None
    rows = [_text(reply["title"], weight="bold", size="lg")]
    for day, events in bot_core.by_day(reply["events"]):
        rows += [{"type": "separator", "margin": "lg"}, _text(day, weight="bold", size="sm", color="#0045F2", margin="lg")]
        for e in events:
            detail = "｜".join(x for x in (e["where"], e["organizer"]) if x)
            rows.append({
                "type": "box", "layout": "horizontal", "spacing": "md", "margin": "md",
                "action": {"type": "uri", "label": "看活動", "uri": e["url"]},
                "contents": [
                    _text(e["time"] or "未註明", size="sm", weight="bold", flex=0),
                    {"type": "box", "layout": "vertical", "flex": 1,
                     "contents": [_text(e["title"], size="md", weight="bold", maxLines=2)]
                     + ([_text(detail, size="xs", color="#5B6478", maxLines=2)] if detail else [])},
                ],
            })
    label = f"看全部 {len(reply['events']) + reply['more']} 場" if reply["more"] else "在網站看清單"
    return {
        "type": "flex",
        "altText": render(reply)[:400],
        "contents": {
            "type": "bubble", "size": "giga",
            "body": {"type": "box", "layout": "vertical", "contents": rows},
            "footer": {"type": "box", "layout": "vertical", "contents": [
                {"type": "button", "style": "primary", "color": "#0045F2",
                 "action": {"type": "uri", "label": label, "uri": reply["footer"]}}]},
        },
    }


# 每則回覆下方的快速回覆列（點按代打字，仍走免費 Reply API）
QUICK_REPLY = {"items": [
    {"type": "action", "action": {"type": "message", "label": w, "text": w}}
    for w in ("今天", "明天", "這週末", "下週", "演講", "展覽", "市集", "清大", "交大", "說明")
]}


def send_reply(reply_token, text, rich=None):
    """rich（Flex）被 LINE 拒絕時改送純文字，不讓使用者收不到回覆。"""
    for message in filter(None, (rich, {"type": "text", "text": text[:4900]})):
        r = requests.post(REPLY_URL, timeout=15,
                          headers={"Authorization": f"Bearer {access_token()}"},
                          json={"replyToken": reply_token, "messages": [{**message, "quickReply": QUICK_REPLY}]})
        if r.status_code == 200:
            return
        print(f"bot_line: {message['type']} reply failed {r.status_code}: {r.text[:200]}", flush=True)
        if r.status_code != 400:  # 只有格式被拒才值得換一種格式再送
            return


def valid_signature(body, signature):
    mac = hmac.new(CHANNEL_SECRET.encode(), body, hashlib.sha256)
    return hmac.compare_digest(base64.b64encode(mac.digest()).decode(), signature or "")


async def webhook(request):
    body = await request.body()
    if not valid_signature(body, request.headers.get("X-Line-Signature")):
        return PlainTextResponse("bad signature", status_code=403)
    for ev in json.loads(body).get("events", []):
        token = ev.get("replyToken")
        if not token:
            continue
        try:
            if ev.get("type") == "follow":
                send_reply(token, WELCOME)
            elif (ev.get("type") == "message"
                  and (ev.get("message") or {}).get("type") == "text"
                  and (ev.get("source") or {}).get("type") == "user"):
                reply = bot_core.answer(ev["message"]["text"])
                send_reply(token, render(reply), flex(reply))
        except Exception as exc:
            print(f"bot_line: handle failed: {exc}", flush=True)
    return PlainTextResponse("ok")


app = Starlette(routes=[Route("/line/webhook", webhook, methods=["POST"])])

if __name__ == "__main__":
    import uvicorn
    if not (CHANNEL_ID and CHANNEL_SECRET):
        raise SystemExit("CHUMEI_LINE_CHANNEL_ID / CHUMEI_LINE_CHANNEL_SECRET 未設定")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
