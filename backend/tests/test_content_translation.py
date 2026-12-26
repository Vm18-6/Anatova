"""Study-content translation: what is translated, what never is, caching, fallbacks, the router class and the shipped bundle.
The AI model is replaced by a deterministic fake; nothing leaves the process."""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.db import session as dbsession
from app.db.models import ContentTranslation, Drug, Question
from app.services import translate

RU = "ПЕРЕВОД "
calls: list[tuple[list[str], str]] = []


def fake_llm(texts, lang, role):
    calls.append((list(texts), lang))
    prefix = {"ru": RU, "de": "UEBERSETZT ", "ar": "ترجمة "}[lang]
    return [prefix + t for t in texts]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    calls.clear()
    translate._failed_until.clear()
    monkeypatch.setattr(translate, "_llm_translate", fake_llm)
    with dbsession.SessionLocal() as s:
        s.execute(delete(ContentTranslation))
        s.commit()
    yield
    translate._failed_until.clear()


def uniq(text: str) -> str:
    return f"{text} {uuid.uuid4().hex[:6]}"


# ------------------------------------------------------------------ what counts as translatable prose


@pytest.mark.parametrize("text,ok", [
    ("Binds penicillin-binding proteins and inhibits cross-linking", True),
    ("Chest pain", True),
    ("Hb 9.1 g/dL, MCV 68 fL", True),
    ("ECG", False),  # acronym
    ("A", False), ("42", False), ("2026-10-03", False),
    ("https://pubmed.ncbi.nlm.nih.gov/123/", False), ("a.b@example.org", False), ("3f2b8c1e-aaaa-bbbb-cccc-123456789012", False),
    ("Сердечная недостаточность", False),  # already Russian: never touched
    ("ما هي أسباب التهاب البنكرياس", False),
    ("Alkohol und Nikotin", True),
])
def test_only_english_prose_is_translatable(text, ok):
    assert translate.translatable(text) is ok


def test_ids_enums_sources_and_hidden_matching_keywords_are_never_collected():
    payload = {
        "id": "Some Identifier Text", "status": "approved review", "specialty": "Cardiology and surgery", "generic_name": "amoxicillin trihydrate",
        "mechanism": "Binds penicillin-binding proteins", "options": [{"key": "A", "text": "Left anterior descending artery"}],
        "references": [{"title": "A Randomised Trial of Something Important"}], "keywords": ["chest pain", "radiation"], "topic_id": "Heart failure basics",
        "checklist": [{"id": "c1", "domain": "history", "text": "Asks about radiation of the pain", "topic": "radiation"}],
        "indications": ["Community-acquired pneumonia (mild)"],
    }
    got = set(translate.strings_in(payload))
    assert got == {"Binds penicillin-binding proteins", "Left anterior descending artery", "Asks about radiation of the pain", "Community-acquired pneumonia (mild)"}


# ------------------------------------------------------------------ checking a translation before it is shown


@pytest.mark.parametrize("src,dst,lang,ok", [
    ("Give 0.5 mg intramuscularly every 5 minutes", "Вводить 0,5 мг внутримышечно каждые 5 минут", "ru", True),  # decimal comma is fine
    ("Give 0.5 mg intramuscularly every 5 minutes", "Вводить 5 мг внутримышечно каждые 5 минут", "ru", False),  # a changed dose is rejected
    ("Give 0.5 mg intramuscularly every 5 minutes", "Vorsicht bei 0.5 mg", "de", False),  # a dropped number
    ("Acute kidney injury in older adults", "Acute kidney injury in older adults", "ru", False),  # left in English
    ("Acute kidney injury in older adults", "الأذية الكلوية الحادة عند كبار السن", "ar", True),
    ("Acute kidney injury in older adults", "Akute Nierenschädigung bei älteren Erwachsenen", "de", True),
    ("Hypertension", "```json\nГипертензия\n```", "ru", False),
    ("Fever for 3 days", "", "ru", False), ("Fever for 3 days", None, "ru", False),
    ("Fever", "Лихорадка, сопровождающаяся множеством других симптомов и признаков, которые подробно описываются далее в тексте", "ru", False),  # absurd length
    ("Fever for 3 days", "الحمى لمدة ٣ أيام", "ar", True),  # Arabic-Indic digits are the same number
    ("D-dimer 4,200 ng/mL (raised)", "D-димер 4 200 нг/мл (повышен)", "ru", True),  # thousands separators are the same number
    ("D-dimer 4,200 ng/mL (raised)", "D-димер 420 нг/мл (повышен)", "ru", False),
    ("D-dimer 4,200 ng/mL (raised)", "D-Dimer 4.200 ng/ml (erhöht)", "de", True),  # German thousands dot
    ("Dose 0.500 mg", "Dosis 0.500 mg", "ru", True),
    ("D-dimer 4,200 ng/mL (raised)", "D-Dimer 420 ng/ml (erhöht)", "de", False),
])
def test_translation_checks(src, dst, lang, ok):
    assert translate.valid_translation(src, dst, lang) is ok


# ------------------------------------------------------------------ localize: cache, fallbacks, switches


def test_translates_once_stores_it_and_serves_the_second_request_from_the_database():
    s1, s2 = uniq("Binds bacterial cell wall proteins"), uniq("Causes diarrhoea and nausea")
    out = translate.localize({"mechanism": s1, "adverse": [s2], "id": "keep-me"}, "ru")
    assert out == {"mechanism": RU + s1, "adverse": [RU + s2], "id": "keep-me"}
    assert len(calls) == 1
    again = translate.localize({"mechanism": s1, "adverse": [s2]}, "ru")
    assert again["mechanism"] == RU + s1 and len(calls) == 1  # no second AI call
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(ContentTranslation)) == 2


def test_each_language_is_stored_separately():
    s = uniq("Monitor liver enzymes")
    assert translate.localize({"x": s}, "de")["x"] == "UEBERSETZT " + s
    assert translate.localize({"x": s}, "ar")["x"] == "ترجمة " + s
    assert translate.localize({"x": s}, "en")["x"] == s and translate.localize({"x": s}, "fr")["x"] == s


def test_surrounding_whitespace_and_non_english_text_are_preserved():
    s = uniq("Take with food")
    out = translate.localize({"a": f"  {s}\n", "b": "Уже по-русски, ничего не менять"}, "ru")
    assert out["a"] == f"  {RU}{s}\n" and out["b"] == "Уже по-русски, ничего не менять"


def test_a_failed_or_invalid_translation_leaves_the_english_text_and_stores_nothing(monkeypatch):
    s = uniq("Give 5 mg every 8 hours")
    monkeypatch.setattr(translate, "_llm_translate", lambda texts, lang, role: ["Вводить 50 мг каждые 8 часов" for _ in texts])  # the dose was changed
    assert translate.localize({"x": s}, "ru")["x"] == s
    monkeypatch.setattr(translate, "_llm_translate", lambda texts, lang, role: (_ for _ in ()).throw(ConnectionError("provider down")))
    translate._failed_until.clear()
    assert translate.localize({"x": s}, "ru")["x"] == s
    with dbsession.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ContentTranslation)) == 0


def test_after_a_provider_failure_it_backs_off_instead_of_hammering(monkeypatch):
    n = {"calls": 0}

    def down(texts, lang, role):
        n["calls"] += 1
        raise ConnectionError("down")

    monkeypatch.setattr(translate, "_llm_translate", down)
    translate.localize({"x": uniq("First text to translate")}, "ru")
    first = n["calls"]
    translate.localize({"x": uniq("Second text to translate")}, "ru")
    assert n["calls"] == first  # still inside the two-minute pause


def test_wrong_item_count_from_the_model_is_discarded(monkeypatch):
    monkeypatch.setattr(translate, "_llm_translate", lambda texts, lang, role: [RU + texts[0], RU + "x", RU + "y"])  # never the right number of items
    a, b = uniq("First finding"), uniq("Second finding")
    out = translate.localize({"a": a, "b": b}, "ru")
    assert out["a"] == a and out["b"] == b


def test_the_switches_turn_translation_or_live_translation_off(monkeypatch):
    s = uniq("Order a chest radiograph")
    monkeypatch.setattr(settings, "CONTENT_TRANSLATION", False)
    assert translate.localize({"x": s}, "ru")["x"] == s and not calls
    monkeypatch.setattr(settings, "CONTENT_TRANSLATION", True)
    monkeypatch.setattr(settings, "CONTENT_TRANSLATION_RUNTIME", False)
    assert translate.localize({"x": s}, "ru")["x"] == s and not calls  # nothing stored yet and live translation is off


def test_a_stored_translation_is_still_served_when_live_translation_is_off(monkeypatch):
    s = uniq("Review the ECG")
    translate.localize({"x": s}, "ru")
    monkeypatch.setattr(settings, "CONTENT_TRANSLATION_RUNTIME", False)
    assert translate.localize({"x": s}, "ru")["x"] == RU + s


def test_live_translation_is_capped_per_response():
    texts = [uniq(f"Finding number {i} of the examination") for i in range(translate.RUNTIME_MAX_PER_REQUEST + 15)]
    out = translate.localize({"items": list(texts)}, "ru")["items"]
    assert sum(t.startswith(RU) for t in out) == translate.RUNTIME_MAX_PER_REQUEST


# ------------------------------------------------------------------ the HTTP layer


def _pro(client):
    from tests.conftest import make_user

    return make_user(client, "PRO")


def _drug_id(client, headers):
    items = client.get("/api/drugs", headers=headers).json()["items"]
    return next(x["id"] for x in items if x["generic_name"] == "amoxicillin")


def test_drug_page_is_translated_only_when_the_web_app_asks_for_it(client):
    u = _pro(client)
    did = _drug_id(client, u["headers"])
    plain = client.get(f"/api/drugs/{did}", headers=u["headers"]).json()
    assert plain["mechanism"] and not plain["mechanism"].startswith(RU)
    ru = client.get(f"/api/drugs/{did}", headers={**u["headers"], "X-Content-Language": "ru"})
    assert ru.status_code == 200 and ru.headers["content-language"] == "ru"
    body = ru.json()
    assert body["mechanism"] == RU + plain["mechanism"].strip()
    assert body["indications"] == [RU + x.strip() for x in plain["indications"]]
    assert body["id"] == plain["id"] and body["generic_name"] == plain["generic_name"] and body["drug_class"] == plain["drug_class"]  # names stay as stored
    assert body["status"] == plain["status"] and body["brand_names"] == plain["brand_names"]


@pytest.mark.parametrize("header", ["", "en", "xx", "RU;drop table", "../ru"])
def test_other_values_of_the_language_header_change_nothing(client, header):
    u = _pro(client)
    did = _drug_id(client, u["headers"])
    base = client.get(f"/api/drugs/{did}", headers=u["headers"]).json()
    got = client.get(f"/api/drugs/{did}", headers={**u["headers"], "X-Content-Language": header}).json()
    assert got["mechanism"] == base["mechanism"]


def test_questions_keep_their_option_keys_and_get_translated_text(client):
    u = _pro(client)
    items = client.get("/api/questions", headers=u["headers"], params={"limit": 50}).json()["items"]
    q = next(x for x in items if x["language"] == "en")  # the seed also has questions written in Arabic, German and Russian: those are never touched
    r = client.get(f"/api/questions/{q['id']}", headers={**u["headers"], "X-Content-Language": "de"}).json()
    assert [o["key"] for o in r["options"]] == [o["key"] for o in q["options"]]
    assert r["stem"].startswith("UEBERSETZT ") and all(o["text"].startswith("UEBERSETZT ") for o in r["options"])


def test_errors_and_non_json_answers_are_passed_through(client):
    u = _pro(client)
    r = client.get("/api/drugs/does-not-exist", headers={**u["headers"], "X-Content-Language": "ru"})
    assert r.status_code == 404 and "content-language" not in r.headers
    assert client.get("/api/drugs", headers={"X-Content-Language": "ru"}).status_code == 401


def test_chat_answers_are_never_touched(client, premium, fake_llm):
    r = client.post("/api/chat", headers={**premium["headers"], "X-Content-Language": "ru"}, json={"message": "Explain the pathophysiology of diabetic ketoacidosis"})
    assert r.status_code == 200 and not r.headers.get("content-language") and not r.json()["message"]["content"].startswith(RU)


# ------------------------------------------------------------------ the shipped bundle


def test_bundle_loads_only_valid_entries_and_only_once(tmp_path, monkeypatch):
    monkeypatch.setattr(translate, "BUNDLE_DIR", tmp_path)
    en = "Monitor renal function in older adults"
    good = translate.text_hash(en)
    (tmp_path / "ru.json").write_text(json.dumps({
        good: {"en": en, "t": "Контролируйте функцию почек у пожилых"},
        "0" * 64: {"en": en, "t": "Контролируйте функцию почек у пожилых"},  # key is not the hash of the English text
        translate.text_hash("Give 5 mg daily"): {"en": "Give 5 mg daily", "t": "Давать 50 мг ежедневно"},  # a changed number
        translate.text_hash("Fever"): {"en": "Fever", "t": 5},  # not a string
    }, ensure_ascii=False), encoding="utf-8")
    with dbsession.SessionLocal() as db:
        assert translate.load_bundle(db) == {"ru": 1}
        assert translate.load_bundle(db) == {"ru": 0}
        assert translate.lookup(db, [en], "ru") == {en: "Контролируйте функцию почек у пожилых"}
    out = translate.localize({"x": en}, "ru")
    assert out["x"] == "Контролируйте функцию почек у пожилых" and not calls  # served from the bundle, no AI call


def test_the_shipped_bundle_is_well_formed():
    """Whatever translations are committed must all pass the same checks the app applies when it loads them."""
    for lang in translate.TARGET_LANGS:
        for h, e in translate.read_bundle(lang).items():
            assert translate.text_hash(e["en"]) == h, f"{lang}: bad key"
            assert translate.valid_translation(e["en"], e["t"], lang), f"{lang}: {e['en'][:60]!r}"


def test_the_collector_finds_the_built_in_content():
    from app.seed.translate_content import collect

    with dbsession.SessionLocal() as db:
        strings = collect(db)
        assert db.scalar(select(func.count()).select_from(Drug)) >= 10 and db.scalar(select(func.count()).select_from(Question)) >= 50
    assert len(strings) > 800 and all(translate.translatable(s) for s in strings)


# ------------------------------------------------------------------ which questions a learner is given


def _ru_user(client):
    from tests.conftest import make_user

    return make_user(client, "PRO", language="ru")


def test_a_russian_learner_is_never_given_german_or_arabic_questions(client):
    u = _ru_user(client)
    langs = {x["language"] for x in client.get("/api/questions", headers=u["headers"], params={"limit": 100}).json()["items"]}
    assert langs == {"en", "ru"}  # English ones are translated for them, the Russian ones are shown as written
    sess = client.post("/api/practice/sessions", headers=u["headers"], json={"mode": "practice", "count": 100}).json()
    ids = [q["id"] for q in client.get(f"/api/practice/sessions/{sess['id']}", headers=u["headers"]).json()["questions"]]
    with dbsession.SessionLocal() as db:
        assert {db.get(Question, i).language for i in ids} <= {"en", "ru"}


def test_english_learners_see_english_questions_and_an_explicit_language_still_wins(client):
    from tests.conftest import make_user

    en = make_user(client, "PRO")
    assert {x["language"] for x in client.get("/api/questions", headers=en["headers"], params={"limit": 100}).json()["items"]} == {"en"}
    assert {x["language"] for x in client.get("/api/questions", headers=en["headers"], params={"limit": 100, "language": "de"}).json()["items"]} == {"de"}


def test_a_translation_that_fails_the_checks_does_not_switch_translation_off_for_everyone(monkeypatch):
    """One string whose dose the model changed is not an outage: the next learner must still get their translations."""
    translate._failed_until.clear()
    bad = uniq("Give 5 mg every 8 hours")
    good = uniq("Take the tablet with food")
    monkeypatch.setattr(translate, "_llm_translate", lambda texts, lang, role: ["Вводить 50 мг каждые 8 часов" for _ in texts])
    assert translate.localize({"x": bad}, "ru")["x"] == bad
    assert "ru" not in translate._failed_until
    monkeypatch.setattr(translate, "_llm_translate", lambda texts, lang, role: [f"{RU}{t}" for t in texts])
    assert translate.localize({"x": good}, "ru")["x"] == f"{RU}{good}"


def test_the_provider_back_off_is_per_language(monkeypatch):
    translate._failed_until.clear()
    monkeypatch.setattr(translate, "_llm_translate", lambda texts, lang, role: (_ for _ in ()).throw(ConnectionError("down")))
    translate.localize({"x": uniq("Sepsis is life-threatening organ dysfunction")}, "ru")
    assert "ru" in translate._failed_until and "de" not in translate._failed_until
    monkeypatch.setattr(translate, "_llm_translate", lambda texts, lang, role: [f"[de] {t}" for t in texts])
    s = uniq("Asthma is a chronic airway disease")
    assert translate.localize({"x": s}, "de")["x"] == f"[de] {s}"  # German is unaffected by the Russian outage


# drug names and common terms that must be written in the learner's own language in Russian and Arabic text (a machine translation had left them in English)
LATIN_DRUGS = (
    "adrenaline epinephrine norepinephrine metformin warfarin phenytoin ceftriaxone rifampicin isoniazid ethambutol pyrazinamide ciprofloxacin acetazolamide azithromycin carbamazepine "
    "simvastatin lorazepam levetiracetam ampicillin dopamine dobutamine vasopressin heparin theophylline rifabutin clarithromycin atorvastatin digoxin amiodarone vancomycin "
    "dexamethasone metronidazole spironolactone eplerenone alteplase penicillin desmopressin propofol nsaids nsaid copd mmhg egfr"
).split()


@pytest.mark.parametrize("lang", ["ru", "ar"])
def test_the_shipped_translations_do_not_leave_drug_names_in_english(lang):
    import re

    bad = []
    for entry in translate.read_bundle(lang).values():
        found = [w for w in LATIN_DRUGS if re.search(rf"(?<![A-Za-z]){w}(?![A-Za-z])", _prose(entry["t"]), re.I)]  # not \b: it finds no boundary between an Arabic letter and a Latin one
        if found:
            bad.append((found, entry["t"][:100]))
    assert bad == [], f"{lang}: {len(bad)} translations still contain English drug names or abbreviations"


def _prose(text):
    """The translated prose without its closing attribution: guideline and source titles stay in their original language."""
    return text.split("استناداً إلى التوصيات الطبية:")[0]


# Latin-script words that may stay inside Russian and Arabic text: organism names, eponymous and mnemonic terms, exam names, units and symbols.
LATIN_OK = set(
    "mmol mosm mol clostridioides difficile helicobacter pylori pseudomonas aeruginosa campylobacter jejuni listeria monocytogenes pneumocystis jirovecii mycobacterium avium complex "
    "confusion urea respiratory rate blood pressure perception invitation knowledge emotions summarise strategy step lead hmg coa atpase marcumar rztliche fung physikum hammerexamen "
    "crohn nstemi stemi paco nt-probnp na-k- hmg-coa d-dimer dnase nacl glasgow-blatchford hfref qsofa vasc resuscitation council highland ssris yuzpe consider college optometrists borders sanpin forrest moca centor mcisaac feverpain".split()
)


@pytest.mark.parametrize("lang", ["ru", "ar"])
def test_the_shipped_translations_keep_only_the_listed_latin_words(lang):
    import re

    stray = {}
    for entry in translate.read_bundle(lang).values():
        if len(entry["t"].split()) < 2:  # a lone token is an id or tag copied as it came
            continue
        for w in re.findall(r"(?<![A-Za-z])[A-Za-z][A-Za-z\-]{3,}(?![A-Za-z])", _prose(entry["t"])):
            if w.lower() not in LATIN_OK and not w.isupper():
                stray.setdefault(w, entry["t"][:80])
    assert stray == {}, f"{lang}: Latin words left in the translation: {sorted(stray)}"


def test_translations_with_an_english_word_left_in_them_or_a_known_wrong_term_are_refused():
    assert translate.looks_wrong("وضع المريض supine مع كشف البطن", "ar")
    assert translate.looks_wrong("Lagern Sie den Patienten supine mit entblößtem Bauch", "de")
    assert not translate.looks_wrong("Lagern Sie den Patienten in Rückenlage (supine)", "de")  # an English term in brackets next to its translation is fine
    assert translate.looks_wrong("المريض يعاني من رفرف البطين", "ar")
    assert not translate.looks_wrong("المريض يعاني من الرجفان البطيني", "ar")


def test_a_machine_translation_stored_earlier_that_fails_the_checks_is_dropped_when_the_bundle_loads(db):
    from sqlalchemy import select as sql_select

    from app.db.models import ContentTranslation

    text = "Wash your hands and lay the patient supine"
    h = translate.text_hash(text)
    db.add(ContentTranslation(text_hash=h, lang="de", text="Waschen Sie sich die Hände und lagern Sie den patient supine", model="gemini"))
    db.commit()
    translate.load_bundle(db)
    assert db.scalar(sql_select(ContentTranslation).where(ContentTranslation.text_hash == h, ContentTranslation.lang == "de")) is None
    db.execute(__import__("sqlalchemy").delete(ContentTranslation).where(ContentTranslation.text_hash == h))
    db.commit()


def test_lesson_claim_ids_do_not_shadow_prose_fields():
    sentence = "Combine assessment findings and input from the person, those close to them and the team to judge whether the person is deteriorating, stable or improving."
    quote = "Use all the information gathered to determine whether the person is deteriorating."
    payload = {"status": "keep this metadata unchanged", "claims": {"status": {"text": sentence, "quote": quote, "source_id": "status"}},
               "steps": [{"body": [sentence]}]}
    assert translate.strings_in(payload) == [sentence]
    expected = translate.read_bundle("ru")[translate.text_hash(sentence)]["t"]
    with dbsession.SessionLocal() as db:
        translate.store(db, {sentence: expected}, "ru", model="curated")
    result = translate.localize(payload, "ru", runtime=False)
    assert result["status"] == "keep this metadata unchanged"
    assert result["steps"][0]["body"] == [expected]
    assert result["claims"]["status"] == {"text": expected, "quote": quote, "source_id": "status"}
