"""The case of the day on Telegram.

A learner links a Telegram chat with a one-time code from the web app (`/start <code>` to the bot); from then on the bot can send the case of the day (when an outside
scheduler calls the cron address) and takes the answer from the buttons under the message. The learner can pause (`/stop`) or unlink at any time; nothing is sent to a chat that
was not linked by its owner. Only the chat id is stored. The Telegram call is isolated in `api_call` so that tests (and a deployment without a token) never touch the network.
"""

from __future__ import annotations

import logging
import secrets
from datetime import date, timedelta

import httpx
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api import daily
from app.core.config import settings
from app.core.security import utcnow
from app.db.models import DailyAnswer, Profile, TelegramLink, TelegramLinkCode, User
from app.services import translate

logger = logging.getLogger("anatova.telegram")
CODE_MINUTES = 15
STEM_LIMIT = 3000

TEXTS = {
    "en": {
        "help": "I send you the ANATOVA case of the day. Open the web app, go to Case of the day and press Link Telegram, then send me the code here.", "linked": "Linked. I will send you the case of the day. /today now, /streak, /stop to pause.",
        "bad_code": "This code is not valid any more. Make a new one in the web app.", "stopped": "Paused. Send /resume to get the case of the day again.", "resumed": "Resumed.", "not_linked": "This chat is not linked yet. Open Case of the day in the web app and press Link Telegram.",
        "today": "Case of the day", "answered": "You have already answered today's case.", "right": "Correct", "wrong": "Not quite", "right_is": "The right answer is", "streak": "Day streak", "best": "Best", "tomorrow": "See you tomorrow.",
        "closed": "This case is from another day.",
    },
    "ar": {
        "help": "أرسل لك حالة اليوم من أناتوفا. افتح التطبيق على الويب، ثم حالة اليوم، واضغط ربط تليجرام، وأرسل لي الكود هنا.", "linked": "تم الربط. سأرسل لك حالة اليوم. /today الآن، و/streak، و/stop للإيقاف المؤقت.",
        "bad_code": "هذا الكود لم يعد صالحاً. أنشئ كوداً جديداً من التطبيق.", "stopped": "تم الإيقاف المؤقت. أرسل /resume لتستقبل حالة اليوم من جديد.", "resumed": "تم الاستئناف.", "not_linked": "هذه المحادثة غير مربوطة بعد. افتح حالة اليوم في التطبيق واضغط ربط تليجرام.",
        "today": "حالة اليوم", "answered": "أجبت عن حالة اليوم من قبل.", "right": "صحيح", "wrong": "ليس تماماً", "right_is": "الإجابة الصحيحة هي", "streak": "أيام متتالية", "best": "الأفضل", "tomorrow": "إلى اللقاء غداً.",
        "closed": "هذه الحالة من يوم آخر.",
    },
    "ru": {
        "help": "Я присылаю случай дня из ANATOVA. Откройте веб-приложение, раздел «Случай дня», нажмите «Привязать Telegram» и отправьте мне код.", "linked": "Привязано. Я буду присылать случай дня. /today сейчас, /streak, /stop — пауза.",
        "bad_code": "Этот код больше не действует. Создайте новый в веб-приложении.", "stopped": "Пауза. Отправьте /resume, чтобы снова получать случай дня.", "resumed": "Возобновлено.", "not_linked": "Этот чат ещё не привязан. Откройте «Случай дня» в веб-приложении и нажмите «Привязать Telegram».",
        "today": "Случай дня", "answered": "Вы уже ответили на сегодняшний случай.", "right": "Верно", "wrong": "Не совсем", "right_is": "Правильный ответ", "streak": "Дней подряд", "best": "Лучшая", "tomorrow": "До завтра.",
        "closed": "Этот случай из другого дня.",
    },
    "de": {
        "help": "Ich sende Ihnen den ANATOVA-Fall des Tages. Öffnen Sie die Web-App, den Fall des Tages, tippen Sie auf Telegram verknüpfen und senden Sie mir den Code.", "linked": "Verknüpft. Ich sende Ihnen den Fall des Tages. /today jetzt, /streak, /stop zum Pausieren.",
        "bad_code": "Dieser Code gilt nicht mehr. Erzeugen Sie in der Web-App einen neuen.", "stopped": "Pausiert. Mit /resume erhalten Sie den Fall des Tages wieder.", "resumed": "Fortgesetzt.", "not_linked": "Dieser Chat ist noch nicht verknüpft. Öffnen Sie den Fall des Tages in der Web-App und tippen Sie auf Telegram verknüpfen.",
        "today": "Fall des Tages", "answered": "Sie haben den heutigen Fall schon beantwortet.", "right": "Richtig", "wrong": "Nicht ganz", "right_is": "Die richtige Antwort ist", "streak": "Tage in Folge", "best": "Beste", "tomorrow": "Bis morgen.",
        "closed": "Dieser Fall ist von einem anderen Tag.",
    },
}


def enabled() -> bool:
    return bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_BOT_USERNAME and settings.TELEGRAM_WEBHOOK_SECRET)


def api_call(method: str, payload: dict) -> dict | None:
    """One call to the Telegram Bot API; None when it fails (never raises: a Telegram problem must not break a request)."""
    if not settings.TELEGRAM_BOT_TOKEN:
        return None
    try:
        r = httpx.post(f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}", json=payload, timeout=10.0)
        return r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError) as e:
        logger.warning("telegram %s failed: %s", method, type(e).__name__)
        return None


def _lang(db: Session, user_id: str) -> str:
    p = db.get(Profile, user_id)
    return p.language if p and p.language in TEXTS else "en"


def new_code(db: Session, user: User) -> str:
    db.execute(delete(TelegramLinkCode).where(TelegramLinkCode.user_id == user.id))
    code = secrets.token_urlsafe(8).replace("-", "x").replace("_", "y")[:10]
    db.add(TelegramLinkCode(code=code, user_id=user.id, expires_at=utcnow() + timedelta(minutes=CODE_MINUTES)))
    db.commit()
    return code


def _link_by_chat(db: Session, chat_id: str) -> TelegramLink | None:
    return db.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))


def _case_message(db: Session, user: User, lang: str) -> tuple[str, dict] | None:
    q = daily.question_of(db, daily.today())
    if not q:
        return None
    payload = {"stem": q.stem, "options": [{"key": o["key"], "text": o["text"]} for o in q.options]}
    if lang != "en":
        payload = translate.localize(payload, lang, runtime=False)  # stored translations only: no model call
    nl = chr(10)
    text = f"{TEXTS[lang]['today']} ({daily.today().isoformat()}){nl}{nl}{payload['stem'][:STEM_LIMIT]}{nl}{nl}" + nl.join(f"{o['key']}. {o['text']}" for o in payload["options"])
    day = daily.today().strftime("%Y%m%d")
    keyboard = {"inline_keyboard": [[{"text": o["key"], "callback_data": f"a:{day}:{o['key']}"} for o in q.options]]}
    return text, keyboard


def send_case(db: Session, user: User, chat_id: str) -> bool:
    lang = _lang(db, user.id)
    if db.scalar(select(DailyAnswer.id).where(DailyAnswer.user_id == user.id, DailyAnswer.day == daily.today())):
        api_call("sendMessage", {"chat_id": chat_id, "text": TEXTS[lang]["answered"]})
        return False
    msg = _case_message(db, user, lang)
    if not msg:
        return False
    api_call("sendMessage", {"chat_id": chat_id, "text": msg[0][:4000], "reply_markup": msg[1]})
    return True


def _say(chat_id: str, text: str) -> None:
    api_call("sendMessage", {"chat_id": chat_id, "text": text})


def handle_update(db: Session, update: dict) -> None:
    """One update from Telegram: a message (/start <code>, /today, /streak, /stop, /resume) or a button press (the answer)."""
    cb = update.get("callback_query")
    if cb:
        return _handle_button(db, cb)
    msg = update.get("message") or {}
    chat_id = str((msg.get("chat") or {}).get("id") or "")
    text = (msg.get("text") or "").strip()
    if not chat_id or not text.startswith("/"):
        return
    cmd, _, arg = text.partition(" ")
    cmd = cmd.split("@")[0].lower()
    link = _link_by_chat(db, chat_id)
    if cmd == "/start":
        code = arg.strip()
        row = db.get(TelegramLinkCode, code) if code else None
        if not row or row.expires_at < utcnow():
            return _say(chat_id, TEXTS["en"]["bad_code"] if code else TEXTS["en"]["help"])
        uid = row.user_id
        user = db.get(User, uid)
        db.delete(row)
        if link:  # this chat was linked to someone else: it belongs to the new owner now
            db.delete(link)
            db.flush()
        existing = db.get(TelegramLink, uid)
        if existing:
            db.delete(existing)
            db.flush()
        db.add(TelegramLink(user_id=uid, chat_id=chat_id, notify=True))
        db.commit()
        return _say(chat_id, TEXTS[_lang(db, user.id)]["linked"] if user else TEXTS["en"]["bad_code"])
    if not link:
        return _say(chat_id, TEXTS["en"]["not_linked"])
    user = db.get(User, link.user_id)
    lang = _lang(db, link.user_id)
    if cmd == "/today" and user:
        send_case(db, user, chat_id)
    elif cmd == "/streak" and user:
        s = daily._state(db, user)
        _say(chat_id, f"{TEXTS[lang]['streak']}: {s['streak']} ({TEXTS[lang]['best']}: {s['best_streak']})")
    elif cmd in ("/stop", "/resume"):
        link.notify = cmd == "/resume"
        db.commit()
        _say(chat_id, TEXTS[lang]["resumed" if link.notify else "stopped"])
    else:
        _say(chat_id, TEXTS[lang]["linked"])


def _handle_button(db: Session, cb: dict) -> None:
    chat_id = str(((cb.get("message") or {}).get("chat") or {}).get("id") or "")
    message_id = (cb.get("message") or {}).get("message_id")
    link = _link_by_chat(db, chat_id) if chat_id else None
    parts = (cb.get("data") or "").split(":")
    api_call("answerCallbackQuery", {"callback_query_id": cb.get("id")})
    if not link or len(parts) != 3 or parts[0] != "a":
        return
    lang = _lang(db, link.user_id)
    user = db.get(User, link.user_id)
    if parts[1] != daily.today().strftime("%Y%m%d"):
        return _say(chat_id, TEXTS[lang]["closed"])
    try:
        res = daily.record(db, user, parts[2])
    except HTTPException as e:
        return _say(chat_id, TEXTS[lang]["answered"] if e.status_code == 409 else TEXTS[lang]["closed"])
    nl = chr(10)
    out = f"{TEXTS[lang]['right'] if res['correct'] else TEXTS[lang]['wrong']}"
    if not res["correct"]:
        out += f". {TEXTS[lang]['right_is']} {res['correct_key']}"
    if res.get("explanation"):
        out += f"{nl}{nl}{res['explanation'][:1500]}"
    out += f"{nl}{nl}{TEXTS[lang]['streak']}: {res['streak']}. {TEXTS[lang]['tomorrow']}"
    if message_id:
        api_call("editMessageReplyMarkup", {"chat_id": chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}})
    _say(chat_id, out)


def send_daily(db: Session, day: date | None = None) -> dict:
    """The push: the case of the day to every linked chat that wants it and has not answered today (once a day per chat)."""
    day = day or daily.today()
    sent = skipped = 0
    for link in list(db.scalars(select(TelegramLink).where(TelegramLink.notify.is_(True)))):
        if link.last_sent_day == day:
            skipped += 1
            continue
        user = db.get(User, link.user_id)
        link.last_sent_day = day
        db.commit()
        if user and user.is_active and send_case(db, user, link.chat_id):
            sent += 1
        else:
            skipped += 1
    return {"sent": sent, "skipped": skipped}
