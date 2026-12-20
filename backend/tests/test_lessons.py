"""Interactive lessons: every statement is tied to a verbatim quote of an official source, and the API never hands out the answers."""

from __future__ import annotations

import copy

import pytest

from app.services import lessons


def lesson():
    return copy.deepcopy(lessons.load_all()["nste-acs"])


def fake_source(l: dict) -> str:
    """A 'document' that really contains every quote followed by its strength label, like the published text does."""
    return " ".join(f"{c['quote']} [ 1 ]. {c.get('class', '')} Комментарий" for c in l["claims"].values())


def test_every_shipped_lesson_is_sound_offline():
    assert lessons.load_all()
    for slug, l in lessons.load_all().items():
        assert lessons.check_offline(l) == [], slug


def test_a_number_that_is_not_in_the_quote_is_caught():
    l = lesson()
    l["claims"]["aspirin"]["text"] = l["claims"]["aspirin"]["text"].replace("150-300", "500-1000")
    assert any("aspirin" in p and "500" in p for p in lessons.check_offline(l))


def test_structure_errors_are_caught():
    l = lesson()
    l["steps"][0]["cite"].append("nope")
    l["steps"][0]["checks"][0]["correct"] = "Z"
    l["steps"][2]["algorithm"]["nodes"]["n1"]["options"][0]["next"] = "missing"
    del l["claims"]["troponin"]["quote"]
    problems = " ".join(lessons.check_offline(l))
    assert "unknown claim nope" in problems and "correct key" in problems and "unknown next missing" in problems and "troponin" in problems


def test_a_quote_must_really_be_in_the_source_and_survive_formatting():
    l = lesson()
    source = fake_source(l).replace("тикагрелор", "тикагрелор**")  # the real text marks drugs with ** and breaks lines anywhere
    source = source.replace(" ", "\n  ", 40)
    assert lessons.check_against_source(l, source) == []
    l["claims"]["ticagrelor"]["quote"] = l["claims"]["ticagrelor"]["quote"].replace("180", "190")
    assert lessons.check_against_source(l, source) == ["claim ticagrelor: the quote is NOT in the source document"]


def test_the_strength_label_must_stand_next_to_the_quote():
    l = lesson()
    source = fake_source(l)
    l["claims"]["ecg-10"]["class"] = "ЕОК IIIC (УУР C , УДД 4)"
    assert any("strength label" in p for p in lessons.check_against_source(l, source))


def test_the_learner_view_has_no_answers():
    v = lessons.public_view(lesson())
    for st in v["steps"]:
        for q in st.get("checks", []):
            assert "correct" not in q and "explanation" not in q
    assert lessons.load_all()["nste-acs"]["steps"][0]["checks"][0]["correct"] == "A"  # the stored lesson is untouched


# ------------------------------------------------------------------ API


@pytest.fixture
def shown(db):
    """Publish the shipped lesson for one test (it is currently unpublished: see \"published\" in its file)."""
    from app.db.models import Lesson

    lessons.ensure_seeded(db)
    row = db.get(Lesson, "nste-acs")
    row.published = True
    db.commit()
    yield
    db.rollback()
    row = db.get(Lesson, "nste-acs")
    row.published = False
    db.commit()


def test_an_unpublished_lesson_is_neither_listed_nor_served(client, student):
    h = student["headers"]
    assert lessons.load_all()["nste-acs"]["published"] is False  # remove this test together with the flag when the lesson goes live again
    assert client.get("/api/lessons", headers=h).json() == {"items": []}
    assert client.get("/api/lessons/nste-acs", headers=h).status_code == 404
    assert client.post("/api/lessons/nste-acs/check", headers=h, json={"check_id": "q1", "choice": "A"}).status_code == 404


def test_lessons_need_a_signed_in_user(client):
    assert client.get("/api/lessons").status_code == 401
    assert client.get("/api/lessons/nste-acs").status_code == 401


def test_list_get_and_check(client, student, shown):
    h = student["headers"]
    items = client.get("/api/lessons", headers=h).json()["items"]
    assert [i["slug"] for i in items] == ["nste-acs"] and items[0]["checks"] == 8 and "cr.minzdrav" not in items[0]["source"]["url"]
    got = client.get("/api/lessons/nste-acs", headers=h).json()
    assert got["claims"]["ecg-10"]["quote"].startswith("В течение 10 мин") and "correct" not in str(got["steps"][0]["checks"])
    ok = client.post("/api/lessons/nste-acs/check", headers=h, json={"check_id": "q1", "choice": "A"}).json()
    assert ok["correct"] is True and ok["claim"] == "ecg-10" and ok["explanation"]
    wrong = client.post("/api/lessons/nste-acs/check", headers=h, json={"check_id": "q1", "choice": "C"}).json()
    assert wrong["correct"] is False and wrong["correct_key"] == "A"  # learning feedback: the right answer is shown after answering


def test_unknown_lesson_or_checkpoint(client, student, shown):
    h = student["headers"]
    assert client.get("/api/lessons/nope", headers=h).status_code == 404
    assert client.post("/api/lessons/nste-acs/check", headers=h, json={"check_id": "zz", "choice": "A"}).status_code == 404
    assert client.post("/api/lessons/nope/check", headers=h, json={"check_id": "q1", "choice": "A"}).status_code == 404
    assert client.post("/api/lessons/nste-acs/check", headers=h, json={"check_id": "q1", "choice": ""}).status_code == 422


@pytest.mark.parametrize("lang", ["ru", "de", "ar"])
def test_translation_never_touches_the_official_wording(client, student, lang, shown):
    en = client.get("/api/lessons/nste-acs", headers=student["headers"]).json()
    tr = client.get("/api/lessons/nste-acs", headers={**student["headers"], "X-Content-Language": lang}).json()
    for cid, c in en["claims"].items():
        assert tr["claims"][cid]["quote"] == c["quote"] and tr["claims"][cid].get("class") == c.get("class")
    assert tr["source"] == en["source"] and tr["steps"][2]["algorithm"]["start"] == "n1"


# ------------------------------------------------------------------ illustrations


def test_an_illustration_needs_its_author_licence_and_page_and_the_right_host():
    l = lesson()
    fig = next(s["figure"] for s in l["steps"] if s.get("figure"))
    assert lessons.check_offline(l) == []
    del fig["license_url"]
    fig["image_url"] = "https://example.org/x.png"
    problems = " ".join(lessons.check_offline(l))
    assert "license_url" in problems and "images must come from" in problems


def test_the_page_policy_allows_exactly_the_image_host_the_lessons_use():
    from app.main import build_csp

    for google in (True, False):
        csp = build_csp(google)
        assert "https://upload.wikimedia.org" in csp and lessons.IMAGE_HOST.rstrip("/") in csp
        assert "img-src 'self' data: https://*.googleusercontent.com https://upload.wikimedia.org;" in csp  # nothing broader


# ------------------------------------------------------------------ translations


NAMES = {  # English drug name -> accepted spellings per language: a wrong drug name in a lesson is a patient-safety error
    "Ticagrelor": {"ru": "тикагрел", "de": "Ticagrelor", "ar": "تيكاغريلور"},
    "Prasugrel": {"ru": "прасугрел", "de": "Prasugrel", "ar": "براسوغريل"},
    "Clopidogrel": {"ru": "клопидогрел", "de": "Clopidogrel", "ar": "كلوبيدوغريل"},
    "Atorvastatin": {"ru": "аторвастатин", "de": "Atorvastatin", "ar": "أتورفاستاتين"},
    "Rosuvastatin": {"ru": "розувастатин", "de": "Rosuvastatin", "ar": "روزوفاستاتين"},
    "Simvastatin": {"ru": "симвастатин", "de": "Simvastatin", "ar": "سيمفاستاتين"},
    "Pravastatin": {"ru": "правастатин", "de": "Pravastatin", "ar": "برافاستاتين"},
}


@pytest.mark.parametrize("lang", ["ru", "de", "ar"])
def test_the_curated_translations_line_up_with_the_lesson_and_are_what_ships(lang):
    from app.services import translate

    for slug, l in lessons.load_all().items():
        if lang not in l.get("curated_languages", ["ru", "de", "ar"]):
            continue  # paused languages are preserved in legacy lessons, not required for new ones
        strings = lessons.strings_for(l)
        texts = lessons.curated(slug)[lang]
        assert len(texts) == len(strings), "the lesson changed: update seed/lessons/%s.i18n.json and run python -m app.seed.apply_lesson_translations" % slug.replace("-", "_")
        bundle = translate.read_bundle(lang)
        for en, t in zip(strings, texts):
            assert translate.valid_translation(en, t, lang), (lang, en)
            entry = bundle.get(translate.text_hash(en))
            assert entry and entry["t"] == t and entry.get("by") == "curated", (lang, en)  # not a machine translation


@pytest.mark.parametrize("lang", ["ru", "de", "ar"])
def test_drug_names_are_spelled_right_in_every_language(lang):
    for slug, l in lessons.load_all().items():
        if lang not in l.get("curated_languages", ["ru", "de", "ar"]):
            continue
        for en, t in zip(lessons.strings_for(l), lessons.curated(slug)[lang]):
            for name, forms in NAMES.items():
                if name.lower() in en.lower():
                    assert forms[lang].lower() in t.lower(), f"{lang}: '{name}' is not written as '{forms[lang]}' in: {t}"


def test_a_curated_translation_replaces_a_machine_one_already_in_the_database(db):
    from sqlalchemy import select

    from app.db.models import ContentTranslation
    from app.services import translate

    en = lessons.strings_for(lessons.load_all()["nste-acs"])[16]  # the ticagrelor statement
    h = translate.text_hash(en)
    db.query(ContentTranslation).filter_by(text_hash=h, lang="ru").delete()
    db.add(ContentTranslation(text_hash=h, lang="ru", text="Тикарелор (a machine mistake)", model="gemini"))
    db.commit()
    translate.load_bundle(db)
    row = db.scalar(select(ContentTranslation).where(ContentTranslation.text_hash == h, ContentTranslation.lang == "ru"))
    assert row.model == "curated" and "Тикагрелор" in row.text


def test_arabic_dual_hours_count_as_the_number_two():
    from app.services import translate

    assert translate.valid_translation("In the first 2 hours", "خلال أول ساعتين", "ar")
    assert not translate.valid_translation("In the first 2 hours", "خلال أول ساعة", "ar")


def test_topic_lesson_is_linked_only_after_publish_and_has_both_languages(client, admin, student, db):
    from app.db.models import Subject, Topic
    from app.services import translate

    slug = 'adult-anaphylaxis'
    draft = lessons.load_all()[slug]
    topic = db.query(Topic).join(Subject, Topic.subject_id == Subject.id).filter(
        Subject.slug == draft['subject_slug'], Topic.slug == draft['topic_slug']).one_or_none()
    if topic is None:
        from app.seed.curriculum_2026_12 import ensure_outline
        from app.seed.clinical_pack_at_2026_12 import stage
        ensure_outline(db.connection())
        stage(db.connection())
        db.commit()
    h = student['headers']
    path = f'/api/lessons/{slug}'

    def linked_topic(lang='en'):
        subjects = client.get('/api/subjects', params={'lang': lang}, headers=h).json()['items']
        return next(t for s in subjects if s['slug'] == draft['subject_slug'] for t in s['topics'] if t['slug'] == draft['topic_slug'])

    assert client.get(path, headers=h).status_code == 404
    assert linked_topic()['lesson_slug'] is None
    admin_path = f'/api/admin/lessons/{slug}'
    try:
        assert client.put(admin_path, json={'data': draft, 'published': True}, headers=admin['headers']).status_code == 200
        assert linked_topic()['lesson_slug'] == linked_topic('ru')['lesson_slug'] == slug
        translate.load_bundle(db)
        en = client.get(path, headers=h).json()
        ru = client.get(path, headers={**h, 'X-Content-Language': 'ru'}).json()
        assert len(en['steps']) == len(ru['steps']) == 5
        assert en['title'].startswith('Adult anaphylaxis') and ru['title'].startswith('Анафилаксия у взрослых')
        assert en['claims']['refer']['quote'] == ru['claims']['refer']['quote']
        assert ru['claims']['refer']['source_id'] == 'nice'
        check = ru['steps'][1]['checks'][0]
        assert 'correct' not in check
        assert client.post(f'{path}/check', json={'check_id': check['id'], 'choice': 'B'}, headers=h).json()['correct'] is True
    finally:
        assert client.put(admin_path, json={'data': draft, 'published': False}, headers=admin['headers']).status_code == 200


def test_multi_source_quotes_cannot_be_verified_against_the_wrong_source():
    l = copy.deepcopy(lessons.load_all()['adult-anaphylaxis'])
    ru = ' '.join(c['quote'] for c in l['claims'].values() if c['source_id'] == 'minzdrav')
    assert lessons.check_against_source(l, ru, source_id='minzdrav') == []
    assert len(lessons.check_against_source(l, ru, source_id='nice')) == 2
    l['claims']['refer']['source_id'] = 'missing'
    assert any('unknown source missing' in e for e in lessons.check_offline(l))


def test_stroke_lesson_has_complete_curated_steps_and_acute_to_rehabilitation_scope():
    l = lessons.load_all()['adult-ischaemic-stroke']
    assert (l['subject_slug'], l['topic_slug'], l['published']) == ('neurology', 'stroke', False)
    assert [s['id'] for s in l['steps']] == ['recognise', 'imaging', 'reperfusion', 'swallow', 'recovery', 'recap']
    assert {s['language'] for s in l['sources'].values()} == {'en', 'ru'}
    assert len(l['claims']) == 9
    assert sum(len(s['checks']) for s in l['steps']) == 4
    assert lessons.validate(l['slug'], l, publish=True) == []
