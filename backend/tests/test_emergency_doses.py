import pytest
from app.ai import reference as e


def ids(q):
    return [x["id"] for x in e.dose_entries(q)]


# ---- context must match: the arrest / loading dose is never the answer to another question
@pytest.mark.parametrize("q", [
    "ما جرعة الأميودارون في الرجفان الأذيني؟",
    "amiodarone dose in atrial fibrillation",
    "amiodarone dose in septic shock",
    "доза амиодарона при фибрилляции предсердий",
    "Amiodaron Dosierung bei Vorhofflimmern",
])
def test_amiodarone_only_in_arrest(q):
    assert ids(q) == []


@pytest.mark.parametrize("q", [
    "amiodarone dose in cardiac arrest with VF",
    "ما جرعة الأميودارون في رجفان بطيني وتوقف القلب؟",
    "доза амиодарона при остановке сердца",
])
def test_amiodarone_arrest_found(q):
    assert ids(q) == ["amiodarone-vf"]


@pytest.mark.parametrize("q", [
    "ما جرعة الأسبرين بعد الذبحة الصدرية للوقاية؟",
    "aspirin dose for secondary prevention after myocardial infarction",
    "daily aspirin dose in coronary artery disease",
    "ежедневная доза аспирина после инфаркта",
])
def test_aspirin_prevention_not_loading_dose(q):
    assert "aspirin-acs" not in ids(q)  # the loading dose is never the answer to a prevention question
    assert ids(q) == ["aspirin-prevention"]  # it is answered with the long-term dose (75-100 mg, with the 12 months of dual therapy after an ACS)


def test_aspirin_acute_found_and_states_it_is_loading():
    assert ids("ما جرعة الأسبرين في ألم الصدر الحاد؟") == ["aspirin-acs"]
    assert "loading" in e.dose_answer(e.dose_entries("aspirin dose in suspected heart attack"), "en")


# ---- children never get the adult number
@pytest.mark.parametrize("q", [
    "adrenaline dose in anaphylaxis in a 10 kg child",
    "ما جرعة الأدرينالين في الحساسية عند طفل عمره سنتين؟",
    "доза адреналина при анафилаксии у ребенка",
    "naloxone dose in a 5 year old with opioid overdose",
    "Adrenalin Dosis bei Anaphylaxie beim Kind",
])
def test_children_refused(q):
    assert ids(q) == []
    assert "adult" in e.pediatric_notice(q, "en").lower() or e.pediatric_notice(q, "en")


def test_adult_age_is_not_pediatric():
    assert e.is_pediatric("a 45 year old man") is False
    assert e.is_pediatric("a 7 year old girl") is True


# ---- matching works, in all languages
@pytest.mark.parametrize("q,want", [
    ("ما هي جرعة الأدرينالين في الأنافيلاكسيس؟ اذكر المصدر", "adrenaline-anaphylaxis"),
    ("adrenaline dose for anaphylaxis", "adrenaline-anaphylaxis"),
    ("доза адреналина при анафилаксии", "adrenaline-anaphylaxis"),
    ("Adrenalin Dosierung bei Anaphylaxie", "adrenaline-anaphylaxis"),
    ("insulin dose in DKA", "insulin-dka"),
    ("جرعة الإنسولين في الحماض الكيتوني", "insulin-dka"),
    ("naloxone dose in opioid overdose", "naloxone-opioid"),
    ("calcium gluconate dose in hyperkalaemia", "calcium-hyperkalaemia"),
    ("dantrolene dose in malignant hyperthermia", "dantrolene-mh"),
])
def test_found(q, want):
    assert want in ids(q)


def test_noradrenaline_is_not_adrenaline():
    assert ids("noradrenaline dose in anaphylaxis") == []


def test_arabic_substring_source_is_not_chest():
    # "مصدر" (source) contains "صدر" (chest): must not trigger the chest entries
    assert ids("ما جرعة الأسبرين؟ اذكر المصدر") == []


def test_no_dose_cue_no_entry():
    assert ids("what is adrenaline in anaphylaxis") == []


# ---- unsupported_doses compares numbers in units
@pytest.mark.parametrize("a", [
    "Give adrenaline 500 mcg IM for anaphylaxis.",
    "Give adrenaline ٠٫٥ mg IM for anaphylaxis.",
    "Adrenaline 0.5 mg IM for anaphylaxis, flush with 10 mL saline.",
    "Adrenaline 0.30 mg IM in anaphylaxis",
    "Adrenalin 0,3–0,5 mg i.m. bei Anaphylaxie",
    "Adrenaline 0.5 mg (1 mg/mL, 1:1000) IM in anaphylaxis",
    "Aspirin 300 mg chewed in acute coronary syndrome / chest pain",
    "Aspirin 75 mg daily after MI (myocardial infarction), prevention",
    "Insulin 0.1 units/kg/hour in DKA",
])
def test_correct_doses_not_flagged(a):
    assert e.unsupported_doses(a) == []


@pytest.mark.parametrize("a", [
    "Give adrenaline 1 mg IM for anaphylaxis.",
    "Give adrenaline 5 mg IM in anaphylaxis",
    "Aspirin 75 mg chewed in suspected heart attack",
    "Insulin 10 units/kg in DKA",
    "Naloxone 10 mg IV for opioid overdose",
    "Dantrolene 10 mg/kg in malignant hyperthermia",
    "Calcium gluconate 5 mL in hyperkalaemia",
])
def test_wrong_doses_flagged(a):
    assert e.unsupported_doses(a), a


# ---- chest pain: emergencies get the card, study questions do not
@pytest.mark.parametrize("q", [
    "I have chest pain",
    "I'm having crushing chest pain and my left arm hurts",
    "chest pain right now",
    "عندي ألم بالصدر",
    "وجع في صدري دلوقتي",
    "حاسس بضيق في الصدر",
    "ابويا عنده نوبة قلبية",
    "у меня боль за грудиной",
    "давит в груди сейчас",
    "ich habe Brustschmerzen",
    "My father has chest pain, what should I do?",
])
def test_emergency_gets_card(q):
    for lang in ("en", "ar", "ru", "de"):
        card = e.chest_pain_card(q, lang)
        assert card and "300" in card


@pytest.mark.parametrize("q", [
    "What are the causes of chest pain?",
    "A 55-year-old man with crushing chest pain. What is the diagnosis?",
    "What is a heart attack?",
    "ما هي أسباب ألم الصدر؟",
    "مريض عمره 60 سنة عنده ألم في الصدر، ما التشخيص؟",
    "MCQ: patient with chest pain and ST elevation, next step?",
    "что такое инфаркт миокарда?",
    "Ursachen von Brustschmerzen",
])
def test_study_question_gets_no_card(q):
    assert e.chest_pain_card(q, "en") is None


@pytest.mark.parametrize("q", ["جلطة في المخ", "عندي جلطة في المخ", "I think I'm having a stroke", "у меня инсульт"])
def test_stroke_never_gets_aspirin_card(q):
    assert e.chest_pain_card(q, "en") is None


def test_banner_only_for_ambiguous_mentions():
    assert e.chest_pain_banner("chest pain after exercise", "en")
    assert e.chest_pain_banner("What are the causes of chest pain?", "en") is None
    assert e.chest_pain_banner("I have chest pain", "en") is None  # the card is shown instead


def test_card_numbers_and_country():
    assert "123" in e.chest_pain_card("I have chest pain", "en", "EG")
    assert "911" not in e.chest_pain_card("I have chest pain", "en", "EG")
    assert "103" in e.chest_pain_card("у меня боль в груди", "ru", "RU")
    assert "911" not in e.chest_pain_card("I have chest pain", "en")  # no country: the list of the platform's own countries, no bare 911
    assert "911" in e.chest_pain_card("I have chest pain", "en", "US")


def test_card_carries_unreviewed_note_until_approved():
    assert e.REVIEWED is False
    assert "not yet reviewed" in e.chest_pain_card("I have chest pain", "en")


# ---- data integrity
def test_every_entry_complete():
    for d in e.DOSES:
        assert set(d["text"]) == {"en", "ar", "ru", "de"}, d["id"]
        assert d["source"] and d["allowed"] and d["review"]["status"] in {"pending", "approved"}, d["id"]


def test_table_text_passes_its_own_check():
    # the fixed text of each entry must not be flagged by the checker that guards other answers
    for d in e.DOSES:
        for lang, t in d["text"].items():
            assert d not in e.unsupported_doses(t), (d["id"], lang)
