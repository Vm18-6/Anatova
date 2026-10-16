"""The case of the day on Telegram: linking with a code, answering with a button, the daily push, and the secrets."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import delete, select

from app.api import daily as dl
from app.core.config import settings
from app.core.security import utcnow
from app.db.models import DailyAnswer, Question, TelegramLink, TelegramLinkCode
from app.services import telegram as tg
from tests.conftest import make_user


@pytest.fixture
def bot(monkeypatch, db):
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", "123:test-token")
    monkeypatch.setattr(settings, "TELEGRAM_BOT_USERNAME", "anatova_test_bot")
    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", "w" * 40)
    monkeypatch.setattr(settings, "TELEGRAM_CRON_SECRET", "c" * 40)
    calls: list[tuple[str, dict]] = []
    monkeypatch.setattr(tg, "api_call", lambda method, payload: (calls.append((method, payload)) or {"ok": True}))
    yield calls
    db.execute(delete(TelegramLink))
    db.execute(delete(TelegramLinkCode))
    db.execute(delete(DailyAnswer))
    db.commit()


def say(client, text, chat=111, secret="w" * 40, header=None):
    return client.post(f"/api/telegram/webhook/{secret}", headers={"X-Telegram-Bot-Api-Secret-Token": header if header is not None else secret},
                       json={"message": {"chat": {"id": chat}, "text": text}})


def press(client, data, chat=111, mid=5):
    return client.post(f"/api/telegram/webhook/{'w' * 40}", headers={"X-Telegram-Bot-Api-Secret-Token": "w" * 40}, json={"callback_query": {"id": "cb1", "data": data, "message": {"chat": {"id": chat}, "message_id": mid}}})


def link(client, user, chat=111):
    code = client.post("/api/telegram/link-code", headers=user["headers"]).json()["code"]
    say(client, f"/start {code}", chat=chat)
    return code


def texts(calls, method="sendMessage"):
    return [p["text"] for m, p in calls if m == method and "text" in p]


def test_the_feature_is_off_without_the_settings(client, student):
    assert client.get("/api/telegram/status", headers=student["headers"]).json() == {"enabled": False, "bot_username": "", "linked": False, "notify": False}
    assert client.post("/api/telegram/link-code", headers=student["headers"]).status_code == 404
    assert client.post("/api/telegram/webhook/anything", json={}).status_code == 404
    assert client.post("/api/telegram/cron/anything").status_code == 404


def test_a_learner_links_a_chat_with_a_one_time_code(client, student, bot, db):
    r = client.post("/api/telegram/link-code", headers=student["headers"]).json()
    assert r["url"] == f"https://t.me/anatova_test_bot?start={r['code']}" and r["expires_in_minutes"] == 15
    say(client, f"/start {r['code']}")
    assert db.get(TelegramLink, student["id"]).chat_id == "111"
    assert any("Linked" in t for t in texts(bot))
    assert client.get("/api/telegram/status", headers=student["headers"]).json() == {"enabled": True, "bot_username": "anatova_test_bot", "linked": True, "notify": True}
    say(client, f"/start {r['code']}", chat=222)  # the code was used up
    assert db.get(TelegramLink, student["id"]).chat_id == "111" and any("not valid" in t for t in texts(bot))


def test_an_expired_or_unknown_code_does_not_link(client, student, bot, db):
    say(client, "/start nope123")
    assert db.scalar(select(TelegramLink)) is None
    code = client.post("/api/telegram/link-code", headers=student["headers"]).json()["code"]
    db.get(TelegramLinkCode, code).expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    say(client, f"/start {code}")
    assert db.get(TelegramLink, student["id"]) is None


def test_the_webhook_and_the_cron_need_the_secrets(client, bot):
    assert say(client, "/today", secret="x" * 40).status_code == 404
    assert say(client, "/today", header="wrong").status_code == 404  # the header must match too
    assert client.post("/api/telegram/cron/" + "x" * 40).status_code == 404
    assert client.post("/api/telegram/cron/" + "c" * 40).status_code == 200


def test_today_sends_the_case_with_buttons_and_a_button_press_records_the_answer(client, student, bot, db):
    link(client, student)
    bot.clear()
    say(client, "/today")
    method, payload = next((m, p) for m, p in bot if m == "sendMessage" and "reply_markup" in p)
    buttons = payload["reply_markup"]["inline_keyboard"][0]
    q = dl.question_of(db, dl.today())
    assert len(buttons) == len(q.options) and buttons[0]["callback_data"].startswith("a:") and "A. " in payload["text"]
    wrong = next(k for k in "ABCDE" if k != q.correct_key and any(o["key"] == k for o in q.options))
    bot.clear()
    press(client, f"a:{dl.today().strftime('%Y%m%d')}:{wrong}")
    row = db.scalar(select(DailyAnswer).where(DailyAnswer.user_id == student["id"]))
    assert row and row.is_correct is False and row.selected_key == wrong
    out = texts(bot)[-1]
    assert "Not quite" in out and q.correct_key in out and "Day streak: 1" in out
    assert any(m == "editMessageReplyMarkup" for m, _ in bot) and any(m == "answerCallbackQuery" for m, _ in bot)
    bot.clear()
    press(client, f"a:{dl.today().strftime('%Y%m%d')}:{q.correct_key}")  # a second press does nothing new
    assert db.scalar(select(DailyAnswer).where(DailyAnswer.user_id == student["id"])).selected_key == wrong and "already answered" in texts(bot)[-1]
    say(client, "/today")
    assert "already answered" in texts(bot)[-1]
    press(client, "a:20200101:A")
    assert "another day" in texts(bot)[-1]


def test_stop_and_resume_and_streak(client, student, bot, db):
    link(client, student)
    say(client, "/stop")
    assert db.get(TelegramLink, student["id"]).notify is False and tg.send_daily(db) == {"sent": 0, "skipped": 0}
    say(client, "/resume")
    assert db.get(TelegramLink, student["id"]).notify is True
    say(client, "/streak")
    assert "Day streak: 0" in texts(bot)[-1]


def test_a_chat_that_is_not_linked_gets_instructions_and_nothing_else(client, bot, db):
    say(client, "/today", chat=999)
    assert "not linked" in texts(bot)[-1]
    press(client, f"a:{dl.today().strftime('%Y%m%d')}:A", chat=999)
    assert db.scalar(select(DailyAnswer)) is None


def test_the_daily_push_goes_once_a_day_to_linked_chats_that_want_it_and_have_not_answered(client, student, bot, db):
    other = make_user(client, "FREE")
    link(client, student, chat=111)
    link(client, other, chat=222)
    db.add(DailyAnswer(user_id=other["id"], day=dl.today(), question_id=db.scalar(select(Question.id)), selected_key="A", is_correct=True))
    db.commit()
    bot.clear()
    r = client.post("/api/telegram/cron/" + "c" * 40).json()
    assert r == {"sent": 1, "skipped": 1}
    assert [p["chat_id"] for m, p in bot if m == "sendMessage" and "reply_markup" in p] == ["111"]
    bot.clear()
    assert client.post("/api/telegram/cron/" + "c" * 40).json() == {"sent": 0, "skipped": 2}  # once a day
    assert bot == []


def test_unlinking_and_pausing_from_the_web_app(client, student, bot, db):
    link(client, student)
    assert client.post("/api/telegram/notify", headers=student["headers"], json={"notify": False}).json() == {"notify": False}
    assert client.post("/api/telegram/unlink", headers=student["headers"]).status_code == 204
    assert db.get(TelegramLink, student["id"]) is None
    assert client.post("/api/telegram/notify", headers=student["headers"], json={"notify": True}).status_code == 404


def test_the_admin_can_register_the_webhook_with_telegram(client, admin, student, bot, monkeypatch):
    monkeypatch.setattr(settings, "BACKEND_URL", "https://anatova.example")
    assert client.post("/api/telegram/admin/set-webhook", headers=student["headers"]).status_code == 403
    assert client.post("/api/telegram/admin/set-webhook", headers=admin["headers"]).json() == {"ok": True}
    method, payload = bot[-1]
    assert method == "setWebhook" and payload["url"] == "https://anatova.example/api/telegram/webhook/" + "w" * 40 and payload["secret_token"] == "w" * 40
