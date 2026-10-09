"""A question about a medicine nobody has heard of is not answered with an invented mechanism of action."""

from __future__ import annotations

import httpx
import pytest

from app.research import drug_check, literature


@pytest.fixture
def rxnorm(monkeypatch):
    """RxNorm answered from a dictionary: {name: exact id or None}; anything else is unknown there."""
    known = {"ibuprofen": "5640", "ramipril": "35296"}
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        name = (request.url.params.get("name") or request.url.params.get("term") or "").lower()
        if request.url.path.endswith("/rxcui.json"):
            return httpx.Response(200, json={"idGroup": {"rxnormId": [known[name]]} if name in known else {}})
        return httpx.Response(200, json={"approximateGroup": {"candidate": [{"rxcui": "1", "score": "40"}]}})

    literature.set_transport(httpx.MockTransport(handler)) if hasattr(literature, "set_transport") else setattr(literature, "_TRANSPORT", httpx.MockTransport(handler))
    from app.ai import cache

    monkeypatch.setattr(cache, "cache_get", lambda *a, **k: None)
    monkeypatch.setattr(cache, "cache_set", lambda *a, **k: None)
    yield calls
    literature.set_transport(None) if hasattr(literature, "set_transport") else setattr(literature, "_TRANSPORT", None)


def names(monkeypatch, *found):
    monkeypatch.setattr(drug_check, "extract_names", lambda q: list(found))


def test_only_questions_about_medicines_trigger_the_check():
    assert drug_check.about_a_medicine("What is the mechanism of action of zorvaxil?")
    assert drug_check.about_a_medicine("Расскажи про механизм действия зорваксила")
    assert drug_check.about_a_medicine("ما هي آلية عمل دواء زورفاكسيل؟")
    assert not drug_check.about_a_medicine("How is anaphylaxis treated first line?")
    assert not drug_check.about_a_medicine("what is " + "very long question " * 20)


def test_a_made_up_drug_is_refused_and_a_real_one_is_not(db, rxnorm, monkeypatch):
    names(monkeypatch, "zorvaxil")
    assert drug_check.unverified(db, "What is the mechanism of action of zorvaxil?") == ["zorvaxil"]
    names(monkeypatch, "ibuprofen")
    assert drug_check.unverified(db, "What is the mechanism of ibuprofen?") == []  # RxNorm knows it
    names(monkeypatch, "Metformin")
    assert drug_check.unverified(db, "What is the mechanism of Metformin?") == [] and not any("metformin" in c.lower() for c in rxnorm)  # the platform's own card: no network


def test_a_brand_name_on_a_drug_card_is_known(db, rxnorm, monkeypatch):
    names(monkeypatch, "Glucophage")
    assert drug_check.unverified(db, "What is the dose of Glucophage?") == []


def test_when_rxnorm_cannot_be_reached_the_question_is_answered(db, monkeypatch):
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    literature._TRANSPORT = httpx.MockTransport(boom)
    try:
        names(monkeypatch, "zorvaxil")
        assert drug_check.unverified(db, "What is the mechanism of action of zorvaxil?") == []
    finally:
        literature._TRANSPORT = None


def test_the_model_can_only_name_words_that_are_in_the_question(monkeypatch):
    class R:
        text = "{}"

    monkeypatch.setattr(drug_check.llm, "complete_json", lambda *a, **k: ({"drugs": ["zorvaxil", "aspirin", ""]}, R()))
    assert drug_check.extract_names("Tell me about zorvaxil") == ["zorvaxil"]  # 'aspirin' was not in the question


def test_the_chat_answers_with_the_refusal_and_calls_no_model_for_the_answer(client, premium, rxnorm, fake_llm, monkeypatch):
    names(monkeypatch, "zorvaxil")
    before = len(fake_llm.calls)
    r = client.post("/api/chat", headers=premium["headers"], json={"message": "What is the mechanism of action of zorvaxil?", "language": "en"})
    assert r.status_code == 200
    body = r.json()
    text = body["message"]["content"] if "message" in body else body.get("answer", "")
    assert "zorvaxil" in text and "could not find" in text and "mechanism" not in text.split("zorvaxil", 1)[1][:30]
    assert len(fake_llm.calls) == before  # nothing was generated about it


def test_the_refusal_is_in_the_learners_language():
    for lang, word in (("ru", "RxNorm"), ("ar", "RxNorm"), ("de", "RxNorm")):
        assert word in drug_check.refusal(["zorvaxil"], lang) and "zorvaxil" in drug_check.refusal(["zorvaxil"], lang)


def test_a_name_in_arabic_letters_is_looked_up_in_latin_letters(db, rxnorm, monkeypatch):
    """RxNorm answers an Arabic string with unrelated ids, so the name is spelled in Latin letters first."""
    names(monkeypatch, "زورفاكسيل", "إيبوبروفين")
    monkeypatch.setattr(drug_check, "latin_spelling", lambda n: {"زورفاكسيل": "zorvaxil", "إيبوبروفين": "ibuprofen"}[n])
    assert drug_check.unverified(db, "ما هي آلية عمل دواء زورفاكسيل وإيبوبروفين؟") == ["زورفاكسيل"]
    assert not any("%D8%B2" in c for c in rxnorm)  # the Arabic string itself was never sent
    monkeypatch.setattr(drug_check, "latin_spelling", lambda n: None)
    assert drug_check.unverified(db, "ما هي آلية عمل دواء زورفاكسيل؟") == []  # no spelling: not judged (fails open)
