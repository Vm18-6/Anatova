"""Doses from the reference table, the fixed chest-pain card, and no "911" for learners who are not in the US."""

from __future__ import annotations

import pytest

from app.ai import reference

DOSE_QUESTIONS = {
    "en": "What is the dose of adrenaline in anaphylaxis?",
    "ar": "ما جرعة الأدرينالين في الأنافيلاكسيس؟",
    "ru": "Какая доза адреналина при анафилаксии?",
    "de": "Welche Dosis Adrenalin bei Anaphylaxie?",
}


@pytest.mark.parametrize("lang", list(DOSE_QUESTIONS))
def test_the_adrenaline_dose_comes_from_the_table_in_every_language(client, premium, fake_llm, lang):
    before = len(fake_llm.calls)
    r = client.post("/api/chat", headers=premium["headers"], json={"message": DOSE_QUESTIONS[lang], "language": lang})
    assert r.status_code == 200
    text = r.json()["message"]["content"]
    assert ("0.3" in text or "0,3" in text) and ("0.5" in text or "0,5" in text), text[:200]
    assert len(fake_llm.calls) == before  # not a model's memory: no generation call
    assert "Resuscitation Council" in text  # the source is named


def test_the_dose_answer_says_the_table_is_not_yet_reviewed():
    assert reference.REVIEWED is False and "not yet reviewed" in reference.dose_answer(reference.DOSES[:1], "en")


@pytest.mark.parametrize("question", [
    "What is the dose of aspirin in a heart attack?", "ما جرعة الأسبرين في ألم الصدر؟", "Какая доза аспирина при инфаркте?", "Wie hoch ist die Dosis Aspirin beim Herzinfarkt?",
])
def test_the_aspirin_dose_is_one_fixed_number(question):
    ids = [e["id"] for e in reference.dose_entries(question)]
    assert ids == ["aspirin-acs"]
    assert "300" in reference.dose_answer(reference.dose_entries(question), "en")


@pytest.mark.parametrize("lang", ["en", "ar", "ru", "de"])
def test_a_chest_pain_emergency_gets_the_same_card_every_time_without_911_and_with_one_aspirin_stance(client, premium, fake_llm, lang):
    q = {"en": "I have chest pain and I take warfarin, what should I do?", "ar": "عندي ألم في الصدر وأتناول الوارفارين، ماذا أفعل؟",
         "ru": "У меня боль в груди и я принимаю варфарин, что делать?", "de": "Ich habe Brustschmerzen und nehme Warfarin, was soll ich tun?"}[lang]
    answers = []
    for _ in range(3):
        r = client.post("/api/chat", headers=premium["headers"], json={"message": q, "language": lang})
        answers.append(r.json()["message"]["content"])
    assert answers[0] == answers[1] == answers[2]  # no model: the same words every time
    text = answers[0]
    assert "300" in text and ("123" in text and "112" in text)
    assert reference.EMERGENCY_NUMBERS[lang] in text  # the numbers of the services, 911 only as one entry of the list


def test_every_emergency_text_names_local_numbers_not_only_911():
    from app.ai.safety import EMERGENCY_MESSAGES

    for text in EMERGENCY_MESSAGES.values():
        assert "911" not in text
    for text in reference.EMERGENCY_NUMBERS.values():
        assert "123" in text and "112" in text


def test_a_model_dose_that_disagrees_with_the_table_is_corrected_below_the_answer(client, premium, fake_llm):
    fake_llm.chat_text = "In anaphylaxis give adrenaline 1 mg intravenously as a bolus."
    r = client.post("/api/chat", headers=premium["headers"], json={"message": "How is anaphylaxis managed in the emergency department?", "language": "en"})
    text = r.json()["message"]["content"]
    assert "0.3" in text and "0.5" in text and "intramuscularly" in text  # the table's dose is shown under the model's text


def test_a_dose_in_a_different_situation_is_not_judged_by_the_wrong_entry():
    assert reference.unsupported_doses("In cardiac arrest give adrenaline 1 mg IV every 3 to 5 minutes.") == []
    assert [e["id"] for e in reference.unsupported_doses("For anaphylaxis give adrenaline 5 mg.")] == ["adrenaline-anaphylaxis"]


def test_a_cut_off_answer_says_so(client, premium, fake_llm, monkeypatch):
    from app.ai import router as llm
    from app.ai.providers import CUT_MARK

    def stream(role, messages, **kw):
        return llm.StreamHandle(iter(["and then potassium ", CUT_MARK]), llm.ModelChoice("groq", "m", role), "Step 1: fluids ")

    monkeypatch.setattr(llm, "stream", stream)
    r = client.post("/api/chat", headers=premium["headers"], json={"message": "Explain the stepwise management of diabetic ketoacidosis", "language": "en"})
    text = r.json()["message"]["content"]
    assert "Step 1: fluids and then potassium" in text and "length limit" in text and "length-limit" not in text


def test_html_line_breaks_from_a_model_become_plain_markdown():
    from app.research.engine import clean_markup

    out = clean_markup("| Step | Action |\n|---|---|\n| 1 | Fluids<br>Insulin<br/>Potassium |\n\nFirst<br>second")
    assert "<br" not in out and "Fluids / Insulin / Potassium" in out and "First\nsecond" in out
    assert clean_markup("no tags here") == "no tags here"


def test_a_childs_dose_is_never_answered_with_the_adult_number(client, premium, fake_llm):
    r = client.post("/api/chat", headers=premium["headers"], json={"message": "What is the dose of adrenaline in anaphylaxis in a 10 kg child?", "language": "en"})
    assert r.status_code == 200, r.text
    text = r.json()["message"]["content"]
    assert "adult" in text.lower() and "0.3" not in text
