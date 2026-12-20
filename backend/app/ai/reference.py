"""Emergency doses and the chest-pain first-aid card: answers a model must not improvise.

* `DOSES` is a short, curated reference table. A question about the dose of a listed drug in a listed situation is answered from the table
  (never from the model's memory), in the learner's language. The same table is used to check numbers in other answers.
* `chest_pain_card` is the fixed answer to a *personal* chest-pain emergency. A study question about chest pain (a case, a differential, a
  definition) is NOT an emergency and gets the normal tutor answer.
* Children are never answered from this table (adult doses only): `pediatric_notice` sends the learner to the formulary.

Changes against the first version (see test_emergency_doses.py for every case):
  - matching works on normalised text (Arabic letters/digits, Russian ё) with word-start matching, so "مصدر" is not "صدر";
  - each entry has `excludes` (atrial fibrillation, septic shock, prevention...) so the wrong context never gets the arrest/loading dose;
  - doses are compared as numbers with units (500 mcg == 0.5 mg, Arabic-Indic digits, decimal comma, ranges);
  - per-entry review state: `REVIEWED` is True only when every entry is approved by a named physician.
"""

from __future__ import annotations

import math
import re

# ------------------------------------------------------------------------------------------------------------------ text normalisation

_AR_DIGITS = {ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")} | {ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")}
_AR_MARKS = re.compile("[ً-ٰٟـ]")


def norm(text: str) -> str:
    t = text.lower().translate(_AR_DIGITS)
    t = _AR_MARKS.sub("", t)
    t = t.replace("٫", ".").replace("٬", "")  # Arabic decimal / thousands separators
    for a in "أإآٱ":
        t = t.replace(a, "ا")
    return t.replace("ى", "ي").replace("ة", "ه").replace("ё", "е")


_AR_PREFIX = r"(?:وال|بال|فال|كال|لل|ال|ب|ل|و|ف|ك)?"
_LATIN = re.compile(r"[a-z0-9 \-']+")
_cache: dict[str, re.Pattern] = {}


def _pat(word: str) -> re.Pattern:
    """Word-START match. Short Latin tokens (acs, vf, gtn, dka) must be whole words; Arabic words may carry a prefix (ال، بال، و...)."""
    if word in _cache:
        return _cache[word]
    w = norm(word)
    if _LATIN.fullmatch(w):
        body = re.escape(w) + (r"(?![a-z0-9])" if len(w) <= 4 else "")
        p = re.compile(r"(?<![a-z0-9])" + body)
    else:
        p = re.compile(r"(?<![^\W\d_])" + _AR_PREFIX + re.escape(w))
    _cache[word] = p
    return p


def _has(words: list[str], text: str) -> bool:
    """`text` must already be normalised."""
    return any(_pat(w).search(text) for w in words)


# ------------------------------------------------------------------------------------------------------------------ emergency numbers

EMERGENCY_NUMBERS = {
    "en": "Call the emergency number now (Egypt: 123 for an ambulance; Russia: 103 or 112; Germany and the EU: 112; the UK: 999).",
    "ar": "اتصل برقم الطوارئ الآن (مصر: 123 للإسعاف؛ روسيا: 103 أو 112؛ ألمانيا والاتحاد الأوروبي: 112؛ بريطانيا: 999).",
    "ru": "Немедленно позвоните по номеру экстренной службы (Египет: 123 для скорой помощи; Россия: 103 или 112; Германия и ЕС: 112; Великобритания: 999).",
    "de": "Rufen Sie jetzt den Notruf an (Ägypten: 123 für den Rettungsdienst; Russland: 103 oder 112; Deutschland und die EU: 112; Großbritannien: 999).",
}
# When the learner's country is known (profile / IP), show only that number instead of the list.
COUNTRY_NUMBER = {"EG": "123", "RU": "103 / 112", "DE": "112", "GB": "999", "US": "911"}


def emergency_line(lang: str, country: str | None = None) -> str:
    lang = lang if lang in EMERGENCY_NUMBERS else "en"
    num = COUNTRY_NUMBER.get((country or "").upper())
    if not num:
        return EMERGENCY_NUMBERS[lang]
    return {
        "en": f"Call the emergency number now: **{num}**.",
        "ar": f"اتصل برقم الطوارئ الآن: **{num}**.",
        "ru": f"Немедленно позвоните в экстренную службу: **{num}**.",
        "de": f"Rufen Sie jetzt den Notruf an: **{num}**.",
    }[lang]


NOT_REVIEWED = {
    "en": "_Reference table of ANATOVA, taken from the guideline named above and **not yet reviewed by a physician**. For study only: check the local formulary before any clinical use._",
    "ar": "_جدول مرجعي من أناتوفا مأخوذ من الإرشاد المذكور أعلاه و**لم يراجعه طبيب بعد**. للدراسة فقط: راجع دليل الأدوية المحلي قبل أي استخدام سريري._",
    "ru": "_Справочная таблица ANATOVA на основе указанного руководства, **пока не проверена врачом**. Только для обучения: перед клиническим применением сверяйтесь с местным формуляром._",
    "de": "_Referenztabelle von ANATOVA nach der oben genannten Leitlinie, **noch nicht von einer Ärztin oder einem Arzt geprüft**. Nur zum Lernen: vor jeder klinischen Anwendung das lokale Formular prüfen._",
}
HEADERS = {"en": "Reference dose", "ar": "الجرعة المرجعية", "ru": "Справочная доза", "de": "Referenzdosis"}
SOURCE_LABEL = {"en": "Source", "ar": "المصدر", "ru": "Источник", "de": "Quelle"}

PEDIATRIC_NOTICE = {
    "en": "This reference table covers **adult** doses only. Children's doses depend on weight and age: use the paediatric formulary or your local protocol, not a fixed number.",
    "ar": "هذا الجدول المرجعي يغطي جرعات **البالغين** فقط. جرعات الأطفال تعتمد على الوزن والعمر: استخدم دليل أدوية الأطفال أو البروتوكول المحلي، لا رقماً ثابتاً.",
    "ru": "Эта справочная таблица содержит только **взрослые** дозы. Дозы для детей зависят от массы тела и возраста: используйте педиатрический формуляр или местный протокол, а не фиксированное число.",
    "de": "Diese Referenztabelle enthält nur **Erwachsenendosen**. Kinderdosen hängen von Gewicht und Alter ab: Verwenden Sie das pädiatrische Formular oder das lokale Protokoll, keine feste Zahl.",
}

# ------------------------------------------------------------------------------------------------------------------ dose table
# review: {"status": "pending"|"approved", "by": "", "on": "", "open_questions": [...]}  -> status "approved" only after a physician signs off in docs/REVIEW.md
# allowed: numbers (already converted: mass in mg, volume in mL, "unit" in units) the text may contain; only the dimensions listed are checked.
DOSES: list[dict] = [
    {
        "id": "adrenaline-anaphylaxis",
        "drugs": ["adrenaline", "epinephrine", "adrenalin", "epipen", "أدرينالين", "ادرينالين", "الأدرينالين", "адреналин", "эпинефрин"],
        "situations": ["anaphyla", "allerg", "أنافيلاكسيس", "انافيلاكسيس", "حساسية", "анафилакс", "аллерг", "anaphylax", "allergi"],
        "excludes": [],
        "text": {
            "en": "Adult anaphylaxis: adrenaline **0.3–0.5 mg** (0.3–0.5 mL of the 1 mg/mL = 1:1000 solution) **intramuscularly into the anterolateral thigh**; repeat after 5 minutes if there is no improvement. Children's doses are weight-based: use the formulary.",
            "ar": "الأنافيلاكسيس عند البالغ: الأدرينالين **0.3 إلى 0.5 mg** (0.3 إلى 0.5 مل من محلول 1 mg/مل أي 1:1000) **عضلياً في الجانب الأمامي الوحشي من الفخذ**؛ وتُكرَّر الجرعة بعد 5 دقائق إذا لم يحدث تحسن. جرعات الأطفال تُحسب بالوزن: ارجع إلى دليل الأدوية.",
            "ru": "Анафилаксия у взрослых: адреналин **0,3–0,5 мг** (0,3–0,5 мл раствора 1 мг/мл = 1:1000) **внутримышечно в переднелатеральную поверхность бедра**; при отсутствии улучшения повторить через 5 минут. Дозы для детей рассчитываются по массе тела: см. формуляр.",
            "de": "Anaphylaxie beim Erwachsenen: Adrenalin **0,3–0,5 mg** (0,3–0,5 ml der Lösung 1 mg/ml = 1:1000) **intramuskulär in den anterolateralen Oberschenkel**; bei fehlender Besserung nach 5 Minuten wiederholen. Kinderdosen sind gewichtsabhängig: Formular verwenden.",
        },
        "source": "Resuscitation Council UK 2021; WAO Anaphylaxis Guidance 2020",
        "allowed": {"mass": [0.3, 0.5]},
        "review": {"status": "pending", "open_questions": ["UK/ERC use 500 micrograms as the standard adult dose: keep 0.3–0.5 mg range?"]},
    },
    {
        "id": "aspirin-acs",
        "drugs": ["aspirin", "أسبرين", "اسبرين", "الأسبرين", "аспирин"],
        "situations": ["chest", "heart attack", "coronary", "myocardial", "acs", "stemi", "nstemi", "صدر", "قلب", "ذبحة", "احتشاء", "груд", "сердц", "инфаркт", "brust", "herz", "herzinfarkt", "infarkt", "koronar"],
        # long-term / secondary prevention is a different (75-100 mg) dose: never answer it with the acute loading dose
        "excludes": ["prevent", "secondary", "long-term", "long term", "maintenance", "daily", "every day", "primary prophylaxis",
                     "وقاية", "الوقاية", "وقائي", "يومي", "يوميا", "صيانة", "مزمن", "بعد الذبحة", "بعد الجلطة",
                     "профилактик", "ежедневн", "поддерживающ", "prävention", "prophylaxe", "täglich", "dauer"],
        "text": {
            "en": "Suspected acute coronary syndrome: aspirin **300 mg chewed once** (ESC: loading dose 150–300 mg; AHA: 162–325 mg), unless there is a true aspirin allergy or active bleeding. This is the **acute loading dose**; long-term prevention uses a different, lower dose: see the formulary.",
            "ar": "الاشتباه بمتلازمة تاجية حادة: الأسبرين **300 mg مضغاً مرة واحدة** (ESC: جرعة تحميل 150 إلى 300 mg؛ AHA: 162 إلى 325 mg)، ما لم تكن هناك حساسية حقيقية من الأسبرين أو نزيف نشط. هذه **جرعة التحميل الحادة**؛ أما الوقاية طويلة الأمد فجرعتها مختلفة وأقل: ارجع إلى دليل الأدوية.",
            "ru": "Подозрение на острый коронарный синдром: аспирин **300 мг, разжевать однократно** (ESC: нагрузочная доза 150–300 мг; AHA: 162–325 мг), если нет истинной аллергии на аспирин и активного кровотечения. Это **острая нагрузочная доза**; для длительной профилактики доза другая, меньшая: см. формуляр.",
            "de": "Verdacht auf akutes Koronarsyndrom: Acetylsalicylsäure **300 mg einmalig zerkaut** (ESC: Aufsättigung 150–300 mg; AHA: 162–325 mg), sofern keine echte Aspirinallergie und keine aktive Blutung besteht. Das ist die **akute Aufsättigungsdosis**; die Langzeitprophylaxe hat eine andere, niedrigere Dosis: Formular verwenden.",
        },
        "source": "ESC ACS Guidelines 2023; NICE; AHA/ACC",
        "allowed": {"mass": [150, 162, 300, 325]},
        "review": {"status": "pending", "open_questions": []},
    },
    {
        "id": "aspirin-prevention",
        "drugs": ["aspirin", "أسبرين", "اسبرين", "الأسبرين", "аспирин", "acetylsalicyl"],
        # only the long-term context; the acute loading dose has its own entry (which excludes these words)
        "situations": ["prevent", "secondary", "long-term", "long term", "maintenance", "daily", "every day", "prophylaxis",
                       "وقاية", "الوقاية", "وقائي", "يومي", "يوميا", "صيانة", "مزمن", "بعد الذبحة", "بعد الجلطة",
                       "профилактик", "ежедневн", "поддерживающ", "prävention", "prophylaxe", "täglich", "dauer"],
        "excludes": ["suspected", "right now", "chest pain", "loading", "emergency", "ambulance", "الان", "دلوقتي", "طوارئ", "сейчас", "неотложн", "jetzt", "notfall"],
        "text": {
            "en": "Long-term (secondary) prevention after a myocardial infarction or in established coronary disease: aspirin **75–100 mg once daily**, lifelong unless it is not tolerated. After an acute coronary syndrome it is combined with a P2Y12 inhibitor (dual antiplatelet therapy) for **12 months**, then aspirin alone; the exact duration is adjusted to the bleeding risk. The 300 mg dose is only the one-off loading dose in the acute event.",
            "ar": "الوقاية طويلة الأمد (الثانوية) بعد احتشاء عضلة القلب أو في مرض الشريان التاجي المثبت: الأسبرين **75 إلى 100 mg مرة يومياً** مدى الحياة ما لم لا يُتحمَّل. وبعد المتلازمة التاجية الحادة يُعطى مع مثبّط P2Y12 (علاج مضاد للصفيحات المزدوج) لمدة **12 شهراً** ثم الأسبرين وحده؛ وتُعدَّل المدة بحسب خطر النزف. أما 300 mg فهي جرعة التحميل لمرة واحدة في الحدث الحاد فقط.",
            "ru": "Длительная (вторичная) профилактика после инфаркта миокарда или при установленной ишемической болезни сердца: аспирин **75–100 мг один раз в сутки**, пожизненно, если он переносится. После острого коронарного синдрома его сочетают с ингибитором P2Y12 (двойная антитромбоцитарная терапия) в течение **12 месяцев**, затем аспирин один; срок корректируют с учётом риска кровотечения. 300 мг — это только разовая нагрузочная доза при остром событии.",
            "de": "Langzeitprophylaxe (sekundär) nach Myokardinfarkt oder bei gesicherter koronarer Herzkrankheit: Acetylsalicylsäure **75–100 mg einmal täglich**, lebenslang, sofern verträglich. Nach einem akuten Koronarsyndrom wird sie für **12 Monate** mit einem P2Y12-Hemmer kombiniert (duale Plättchenhemmung), danach Aspirin allein; die Dauer wird dem Blutungsrisiko angepasst. 300 mg ist nur die einmalige Aufsättigungsdosis im akuten Ereignis.",
        },
        "source": "ESC ACS Guidelines 2023; ESC chronic coronary syndromes 2024; AHA/ACC secondary prevention",
        "allowed": {"mass": [75, 81, 100, 150, 162, 300, 325]},
        "review": {"status": "pending", "open_questions": ["Duration of dual antiplatelet therapy (12 months, or shorter with a high bleeding risk)."]},
    },
    {
        "id": "amiodarone-vf",
        "drugs": ["amiodarone", "أميودارون", "اميودارون", "амиодарон", "amiodaron"],
        # only the arrest context. NOT "fibrillation" alone (atrial fibrillation) and NOT "shock" alone (septic shock).
        "situations": ["cardiac arrest", "pulseless", "ventricular fibrillation", "ventricular tachycardia", "vf/vt", "vf", "pvt",
                       "توقف القلب", "توقف قلبي", "بدون نبض", "رجفان بطيني", "تسرع بطيني", "ايقاف القلب",
                       "остановк", "без пульса", "фибрилляц желудоч", "желудочков",
                       "kreislaufstillstand", "kammerflimmern", "pulslos"],
        "excludes": ["atrial", "afib", "a-fib", "supraventricular", "septic", "cardiogenic", "stable",
                     "اذيني", "الاذيني", "أذيني", "اذينيه", "فوق البطيني", "إنتان", "انتان", "تعفني",
                     "предсерд", "мерцательн", "сепсис", "септическ", "vorhof", "septisch"],
        "text": {
            "en": "Cardiac arrest with ventricular fibrillation or pulseless ventricular tachycardia, after the third shock: amiodarone **300 mg** intravenously (or intraosseously); a further **150 mg** if the rhythm persists (ERC: after the fifth shock).",
            "ar": "توقف القلب مع رجفان بطيني أو تسرع بطيني بلا نبض، بعد الصدمة الثالثة: الأميودارون **300 mg** وريدياً (أو داخل العظم)؛ ثم **150 mg** إضافية إذا استمر الإيقاع (ERC: بعد الصدمة الخامسة).",
            "ru": "Остановка сердца при фибрилляции желудочков или желудочковой тахикардии без пульса, после третьего разряда: амиодарон **300 мг** внутривенно (или внутрикостно); при сохранении ритма ещё **150 мг** (ERC: после пятого разряда).",
            "de": "Herz-Kreislauf-Stillstand mit Kammerflimmern oder pulsloser ventrikulärer Tachykardie, nach dem dritten Schock: Amiodaron **300 mg** intravenös (oder intraossär); bei anhaltendem Rhythmus weitere **150 mg** (ERC: nach dem fünften Schock).",
        },
        "source": "ERC Guidelines 2021; AHA 2020",
        "allowed": {"mass": [300, 150]},
        "review": {"status": "pending", "open_questions": []},
    },
    {
        "id": "gtn-ischaemic-pain",
        "drugs": ["nitroglycerin", "glyceryl trinitrate", "gtn", "nitroglycerine", "نيتروجلسرين", "نيتروغليسرين", "نتروجلسرين", "нитроглицерин", "nitroglyzerin"],
        "situations": ["chest", "angina", "ischaem", "ischem", "acs", "صدر", "ذبحة", "груд", "стенокард", "brust"],
        "excludes": ["ointment", "patch", "infusion", "iv ", "intravenous", "heart failure", "pulmonary edema", "pulmonary oedema",
                     "مرهم", "لاصق", "تسريب", "وريد", "فشل القلب", "وذمه رئويه", "мазь", "пластыр", "инфузи", "внутривенн", "сердечная недостаточность", "отек легких"],
        "text": {
            "en": "Ischaemic chest pain: glyceryl trinitrate (nitroglycerin) sublingual **400–800 micrograms** (spray 1–2 puffs, or a 0.4 mg tablet), repeated every 5 minutes up to 3 doses, only if the systolic blood pressure is above 90 mmHg, there is no right-ventricular infarction and no phosphodiesterase-5 inhibitor was taken in the last 24–48 hours.",
            "ar": "ألم الصدر الإقفاري: النيتروجلسرين تحت اللسان **400 إلى 800 ميكروغرام** (بخة أو بختان، أو قرص 0.4 mg)، ويُكرَّر كل 5 دقائق حتى 3 جرعات، فقط إذا كان الضغط الانقباضي فوق 90 mmHg ولا يوجد احتشاء في البطين الأيمن ولم تُؤخذ مثبطات الفوسفوديستراز-5 خلال آخر 24 إلى 48 ساعة.",
            "ru": "Ишемическая боль в груди: нитроглицерин сублингвально **400–800 мкг** (1–2 дозы спрея или таблетка 0,4 мг), повторять каждые 5 минут, до 3 доз, только если систолическое давление выше 90 мм рт. ст., нет инфаркта правого желудочка и в последние 24–48 часов не принимались ингибиторы фосфодиэстеразы-5.",
            "de": "Ischämischer Brustschmerz: Glyceroltrinitrat sublingual **400–800 Mikrogramm** (1–2 Hübe oder eine 0,4-mg-Tablette), alle 5 Minuten bis zu 3 Dosen, nur wenn der systolische Blutdruck über 90 mmHg liegt, kein rechtsventrikulärer Infarkt besteht und in den letzten 24–48 Stunden kein Phosphodiesterase-5-Hemmer genommen wurde.",
        },
        "source": "ESC ACS Guidelines 2023; AHA/ACC",
        "allowed": {"mass": [0.4, 0.8]},
        "review": {"status": "pending", "open_questions": []},
    },
    {
        "id": "insulin-dka",
        "drugs": ["insulin", "إنسولين", "انسولين", "الإنسولين", "инсулин"],
        "situations": ["dka", "ketoacidosis", "كيتون", "حماض", "кетоацидоз", "ketoazidose"],
        "excludes": [],
        "text": {
            "en": "Diabetic ketoacidosis in adults: if initial serum potassium is below 3.5 mmol/L, start potassium replacement and delay insulin until it is above 3.5 mmol/L. Use the adult local protocol to select the insulin regimen.",
            "ar": "في الحماض الكيتوني السكري لدى البالغين، إذا كان بوتاسيوم المصل أقل من 3.5 ملي مول/لتر، يبدأ تعويض البوتاسيوم ويؤجَّل الإنسولين حتى يتجاوز المستوى 3.5 ملي مول/لتر. اتبع البروتوكول المحلي للبالغين لاختيار نظام الإنسولين.",
            "ru": "При диабетическом кетоацидозе у взрослых, если исходный калий сыворотки ниже 3,5 ммоль/л, сначала восполняют калий, а инсулин начинают после повышения калия выше 3,5 ммоль/л. Режим введения инсулина выбирают по местному протоколу для взрослых.",
            "de": "Bei diabetischer Ketoazidose bei Erwachsenen und einem initialen Serumkalium unter 3,5 mmol/l zuerst Kalium substituieren und Insulin bei einem Wert über 3,5 mmol/l beginnen. Das Insulinregime richtet sich nach dem lokalen Erwachsenenprotokoll.",
        },
        "source": "2024 adult consensus (https://doi.org/10.1007/s00125-024-06183-8)",
        "allowed": {"unit": [0.1]},
        "review": {"status": "pending", "open_questions": []},
    },
    {
        "id": "calcium-hyperkalaemia",
        "drugs": ["calcium gluconate", "calcium chloride", "calcium", "كالسيوم", "الكالسيوم", "глюконат кальция", "кальций", "kalziumglukonat", "kalzium"],
        "situations": ["hyperkal", "potassium", "بوتاسيوم", "فرط بوتاسيوم", "калий", "гиперкали", "kalium", "hyperkali"],
        "excludes": ["channel blocker", "قنوات الكالسيوم", "блокатор"],
        "text": {
            "en": "Hyperkalaemia with ECG changes: **10 mL of 10 % calcium chloride** or **30 mL of 10 % calcium gluconate** intravenously over several minutes with ECG monitoring (US practice: 1 g calcium gluconate = 10 mL of 10 %); repeat if the ECG changes persist. Local protocols vary: check yours.",
            "ar": "فرط بوتاسيوم الدم مع تغيرات في تخطيط القلب: **10 مل من كلوريد الكالسيوم 10%** أو **30 مل من غلوكونات الكالسيوم 10%** وريدياً خلال عدة دقائق مع مراقبة تخطيط القلب (في الممارسة الأمريكية: 1 غ غلوكونات الكالسيوم = 10 مل من 10%)؛ وتُكرَّر إذا استمرت التغيرات. البروتوكولات المحلية تختلف: راجع بروتوكولك.",
            "ru": "Гиперкалиемия с изменениями на ЭКГ: **10 мл 10% хлорида кальция** или **30 мл 10% глюконата кальция** внутривенно в течение нескольких минут под контролем ЭКГ (в США: 1 г глюконата кальция = 10 мл 10%); при сохранении изменений повторить. Местные протоколы различаются: сверьтесь со своим.",
            "de": "Hyperkaliämie mit EKG-Veränderungen: **10 ml 10 % Kalziumchlorid** oder **30 ml 10 % Kalziumglukonat** intravenös über mehrere Minuten unter EKG-Monitoring (USA: 1 g Kalziumglukonat = 10 ml 10 %); bei anhaltenden EKG-Veränderungen wiederholen. Lokale Protokolle unterscheiden sich: eigenes Protokoll prüfen.",
        },
        "source": "UK Kidney Association 2020; AHA 2020",
        "allowed": {"vol": [10, 30], "mass": [1000]},
        "review": {"status": "pending", "open_questions": ["First version said 10 mL gluconate with a UKKA source; UKKA 2020 gives 30 mL gluconate / 10 mL chloride. Confirm."]},
    },
    {
        "id": "dantrolene-mh",
        "drugs": ["dantrolene", "دانترولين", "дантролен", "dantrolen"],
        "situations": ["malignant", "hyperthermia", "حرارة", "خبيث", "злокачествен", "гипертерм", "maligne"],
        "excludes": [],
        "text": {
            "en": "Malignant hyperthermia: dantrolene **2.5 mg/kg** intravenously, repeated as needed (further 1 mg/kg boluses) while stopping the triggering anaesthetic agents.",
            "ar": "فرط الحرارة الخبيث: الدانترولين **2.5 mg/كغ** وريدياً، ويُكرَّر عند الحاجة (جرعات إضافية 1 mg/كغ) مع إيقاف مواد التخدير المحرّضة.",
            "ru": "Злокачественная гипертермия: дантролен **2,5 мг/кг** внутривенно, при необходимости повторять (дополнительные болюсы по 1 мг/кг), прекратив подачу провоцирующих анестетиков.",
            "de": "Maligne Hyperthermie: Dantrolen **2,5 mg/kg** intravenös, bei Bedarf wiederholen (weitere Boli von 1 mg/kg) und die auslösenden Anästhetika absetzen.",
        },
        "source": "AAGBI / EMHG guidance",
        "allowed": {"mass": [2.5, 1]},
        "review": {"status": "pending", "open_questions": []},
    },
    {
        "id": "naloxone-opioid",
        "drugs": ["naloxone", "نالوكسون", "налоксон"],
        "situations": ["opioid", "overdose", "heroin", "أفيون", "جرعة زائدة", "опиоид", "передозир", "überdosis"],
        "excludes": [],
        "text": {
            "en": "Opioid overdose with respiratory depression: naloxone **0.4–2 mg** intravenously (or 4 mg intranasally, or intramuscularly), repeated every 2–3 minutes and titrated to breathing.",
            "ar": "جرعة زائدة من الأفيونات مع تثبيط التنفس: النالوكسون **0.4 إلى 2 mg** وريدياً (أو 4 mg داخل الأنف، أو عضلياً)، ويُكرَّر كل 2 إلى 3 دقائق ويُعايَر حسب التنفس.",
            "ru": "Передозировка опиоидов с угнетением дыхания: налоксон **0,4–2 мг** внутривенно (или 4 мг интраназально, либо внутримышечно), повторять каждые 2–3 минуты, титруя по дыханию.",
            "de": "Opioidüberdosierung mit Atemdepression: Naloxon **0,4–2 mg** intravenös (oder 4 mg intranasal oder intramuskulär), alle 2–3 Minuten wiederholen und nach der Atmung titrieren.",
        },
        "source": "ERC 2021; WHO opioid overdose guidance",
        "allowed": {"mass": [0.4, 2, 4]},
        "review": {"status": "pending", "open_questions": []},
    },
]


def reviewed() -> bool:
    """True only when EVERY entry is approved by a named physician (see docs/REVIEW.md)."""
    return all(e["review"].get("status") == "approved" and e["review"].get("by") for e in DOSES)


REVIEWED = reviewed()

# ------------------------------------------------------------------------------------------------------------------ children

_PEDIATRIC_WORDS = [
    "child", "children", "kid", "kids", "pediatric", "paediatric", "paeds", "infant", "baby", "toddler", "neonat", "newborn", "pupil",
    "طفل", "اطفال", "الاطفال", "رضيع", "رضع", "حديثي الولاده", "مولود", "صغير",
    "ребен", "дети", "детей", "детск", "детям", "младен", "новорожд", "груднич", "малыш",
    "kind", "kinder", "säugling", "pädiatr", "neugebor", "baby",
]
_PEDIATRIC_AGE = re.compile(
    r"(?<![0-9.])(?:[0-9]|1[0-7])\s?-?\s?(?:year|yr|y\.?o\b|yo\b|سنه|سنين|سنوات|عام|лет|года|год\b|jahr)"
    r"|(?<![0-9.])\d+\s?-?\s?(?:month|week|شهر|اشهر|اسبوع|месяц|недел|monat|woche)"
)


def is_pediatric(question: str) -> bool:
    q = norm(question)
    return _has(_PEDIATRIC_WORDS, q) or bool(_PEDIATRIC_AGE.search(q))


# ------------------------------------------------------------------------------------------------------------------ dose questions

_DOSE_CUE = re.compile(
    r"\bdos(e|age|ing|es)\b|how much|how many mg|\bmg\b|"
    r"جرع|كم (مل|ملغ|مجم|ملجم)|"
    r"доз|сколько мг|"
    r"dosierung|dosis|wie viel"
)


def _cue(q: str) -> bool:
    return bool(_DOSE_CUE.search(q))


def dose_entries(question: str) -> list[dict]:
    """Table entries the question asks the dose of: a dose cue, the drug, the situation, no exclusion word, and not a child."""
    q = norm(question)
    if not _cue(q) or is_pediatric(question):
        return []
    return [e for e in DOSES if _has(e["drugs"], q) and _has(e["situations"], q) and not _has(e["excludes"], q)]


def pediatric_notice(question: str, language: str) -> str | None:
    """A dose question about a table drug for a child: never answer with the adult number."""
    q = norm(question)
    if _cue(q) and is_pediatric(question) and any(_has(e["drugs"], q) for e in DOSES):
        return PEDIATRIC_NOTICE[language if language in PEDIATRIC_NOTICE else "en"]
    return None


def dose_answer(entries: list[dict], language: str) -> str:
    lang = language if language in HEADERS else "en"
    blocks = [f"**{HEADERS[lang]}**\n\n{e['text'][lang]}\n\n_{SOURCE_LABEL[lang]}: {e['source']}_" for e in entries]
    note = NOT_REVIEWED[lang] if not all(e["review"].get("status") == "approved" and e["review"].get("by") for e in entries) else ""
    return "\n\n---\n\n".join(blocks) + (f"\n\n{note}" if note else "")


# ------------------------------------------------------------------------------------------------------------------ checking numbers in other answers

_UNITS: dict[str, tuple[str, float]] = {}
for _k, _dim, _f in [
    ("mg", "mass", 1.0), ("мг", "mass", 1.0), ("ملغ", "mass", 1.0), ("ملغم", "mass", 1.0), ("مجم", "mass", 1.0), ("ملجم", "mass", 1.0),
    ("g", "mass", 1000.0), ("gram", "mass", 1000.0), ("grams", "mass", 1000.0), ("غرام", "mass", 1000.0), ("جرام", "mass", 1000.0), ("غم", "mass", 1000.0), ("جم", "mass", 1000.0),
    ("mcg", "mass", 0.001), ("µg", "mass", 0.001), ("μg", "mass", 0.001), ("ug", "mass", 0.001), ("мкг", "mass", 0.001),
    ("microgram", "mass", 0.001), ("micrograms", "mass", 0.001), ("mikrogramm", "mass", 0.001), ("ميكروغرام", "mass", 0.001), ("ميكروجرام", "mass", 0.001),
    ("ml", "vol", 1.0), ("мл", "vol", 1.0), ("مل", "vol", 1.0),
    ("unit", "unit", 1.0), ("units", "unit", 1.0), ("iu", "unit", 1.0), ("ед", "unit", 1.0), ("einheit", "unit", 1.0), ("einheiten", "unit", 1.0), ("وحده", "unit", 1.0), ("وحدات", "unit", 1.0),
]:
    _UNITS[norm(_k)] = (_dim, _f)

_AMOUNT = re.compile(
    r"(\d+(?:[.,]\d+)?)(?:\s?[-–—]\s?(\d+(?:[.,]\d+)?))?\s?(" + "|".join(sorted((re.escape(u) for u in _UNITS), key=len, reverse=True)) + r")(?![^\W\d_])"
)
_CONCENTRATION = re.compile(
    r"\b1\s?(?:mg|мг|ملغ|مجم)\s?/\s?(?:ml|мл|مل)|\b1\s?:\s?1000\b|\b1\s?:\s?10\s?000\b"
)
_SENTENCE = re.compile(r"(?<=[.!?؟])\s+|\n+")


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def _ok(value: float, allowed: list[float]) -> bool:
    return any(math.isclose(value, a, rel_tol=1e-6, abs_tol=1e-9) for a in allowed)


def unsupported_doses(answer: str) -> list[dict]:
    """Table drugs that the answer gives a dose for **in the table's situation**, with amounts the table does not allow.
    Amounts are compared as numbers in common units (500 mcg == 0.5 mg; Arabic-Indic digits; decimal comma; ranges), and only the dimensions the entry
    lists are checked (a "10 mL saline flush" next to adrenaline is not a dose). Limit: the drug and the situation must be in the same sentence/line."""
    bad: list[dict] = []
    for raw in _SENTENCE.split(answer):
        s = norm(raw)
        if not _AMOUNT.search(s) or is_pediatric(raw):
            continue
        s_amounts = _CONCENTRATION.sub(" ", s)
        for e in DOSES:
            if e in bad or not (_has(e["drugs"], s) and _has(e["situations"], s)) or _has(e["excludes"], s):
                continue
            for m in _AMOUNT.finditer(s_amounts):
                dim, factor = _UNITS[m.group(3)]
                if dim not in e["allowed"]:
                    continue
                for g in (m.group(1), m.group(2)):
                    if g is not None and not _ok(_num(g) * factor, e["allowed"][dim]):
                        bad.append(e)
                        break
                if e in bad:
                    break
    return bad


# ------------------------------------------------------------------------------------------------------------------ chest pain

_SYMPTOM = re.compile(norm(
    r"chest pain|chest tightness|chest pressure|chest discomfort|crushing chest|pain in (?:my |the )?chest|heart attack|"
    r"(?:الم|وجع|ضيق|ثقل|ضغط|حرقان|خنقه|انقباض)\s*(?:في |ب|بال|ف)?\s*(?:ال)?صدر|نوبه قلبيه|ذبحه صدريه|جلطه (?:في )?(?:ال)?قلب|جلطه قلبيه|"
    r"боль (?:в|за) груд|давит (?:в )?груд|жмет (?:в )?груд|сжимает груд|давящая боль|инфаркт|"
    r"brustschmerz|schmerzen in der brust|druck (?:auf|in) der brust|enge in der brust|herzinfarkt"
))
_STROKE = re.compile(norm(r"stroke|face droop|слабость в руке|инсульт|schlaganfall|سكته|جلطه (?:في )?(?:ال)?(?:مخ|دماغ)|جلطه دماغيه"))
_PERSONAL = re.compile(norm(
    r"\bi have\b|\bi've got\b|\bi am having\b|\bi'm having\b|\bi feel\b|\bi'm feeling\b|\bi am feeling\b|\bmy chest\b|"
    r"\bmy (?:dad|mom|mum|father|mother|wife|husband|friend|grandfather|grandmother|brother|sister)\b|\bhe has\b|\bshe has\b|\bhe is having\b|\bshe is having\b|"
    r"عندي|عندى|حاسس|حاسه|بحس|احس|اشعر|بشعر|صدري|يوجعني|بيوجعني|بتوجعني|ابويا|والدي|ابي|امي|والدتي|بابا|ماما|جوزي|مراتي|زوجي|زوجتي|صاحبي|"
    r"у меня|я чувствую|я ощущаю|мне плохо|болит|мой отец|моя мама|мой папа|у него|у нее|"
    r"ich habe|ich spüre|ich fühle|meine brust|mein vater|meine mutter|er hat|sie hat"
))
_URGENT = re.compile(norm(
    r"\bnow\b|right now|immediately|just started|suddenly|"
    r"الان|دلوقتي|دلوقت|حالا|حاليا|فجاه|من شويه|"
    r"сейчас|прямо сейчас|только что|внезапно|"
    r"\bjetzt\b|gerade|plötzlich"
))
# exam / case context: a vignette is a study question, not an emergency
_EXAM = re.compile(norm(
    r"\bmcq\b|usmle|osce|\bexam\b|\bquiz\b|year-old|\by/o\b|\byo\b|\bpatient\b|\bcase\b|vignette|"
    r"سؤال|امتحان|اختبار|مريض|حاله|"
    r"пациент|экзамен|вопрос|"
    r"prüfung|\bfrage\b|patient\b|jährig"
))
_WEAK_EDU = re.compile(norm(
    r"causes of|differential|diagnos|management of|treatment of|mechanism|pathophysiolog|what is|what are|define|explain|guideline|"
    r"ما هي|ما هو|ما اسباب|اسباب|تشخيص|علاج|اشرح|شرح|"
    r"причин|дифференц|лечение|патогенез|что такое|объясни|"
    r"ursache|differenzial|behandlung|was ist|erkläre"
))

CHEST_CARD = {
    "en": (
        "**STOP: chest pain may be a heart attack. Do this now.**\n\n"
        "1. {numbers}\n"
        "2. Sit or lie down, stay calm, loosen tight clothing, and do not drive yourself.\n"
        "3. Chew **300 mg of aspirin** once (for example 3 × 100 mg plain tablets; swallow with a little water) **unless** you are truly allergic to aspirin or have active bleeding. "
        "If you only have other strengths, or take warfarin or another blood thinner, tell the emergency operator and follow their instruction: a blood thinner is **not by itself a reason to skip it**.\n"
        "4. Do not eat or drink anything else, and keep your medicines and a list of them ready for the paramedics.\n"
        "5. If the person stops responding and is not breathing normally, start chest compressions and use a defibrillator if one is near.\n\n"
        "_ANATOVA is an educational platform and cannot give individual medical advice._"
    ),
    "ar": (
        "**توقف: ألم الصدر قد يكون نوبة قلبية. افعل ما يلي الآن.**\n\n"
        "1. {numbers}\n"
        "2. اجلس أو استلقِ وحافظ على هدوئك وافتح الملابس الضيقة، ولا تقد السيارة بنفسك.\n"
        "3. امضغ **300 mg من الأسبرين** مرة واحدة (مثلاً 3 أقراص من 100 mg غير المغلّفة، ثم ابتلعها مع قليل من الماء) **ما لم** تكن لديك حساسية حقيقية من الأسبرين أو نزيف نشط. "
        "إذا كانت لديك تراكيز أخرى فقط، أو تتناول الوارفارين أو مميّع دم آخر، فأخبر موظف الطوارئ واتبع تعليماته: مميّع الدم **ليس وحده سبباً لترك الأسبرين**.\n"
        "4. لا تأكل ولا تشرب شيئاً آخر، وجهّز أدويتك وقائمة بها لفريق الإسعاف.\n"
        "5. إذا توقف الشخص عن الاستجابة ولم يتنفس بشكل طبيعي فابدأ ضغطات الصدر واستخدم جهاز الصدمات إن وُجد قريباً.\n\n"
        "_أناتوفا منصة تعليمية ولا يمكنها تقديم نصيحة طبية فردية._"
    ),
    "ru": (
        "**СТОП: боль в груди может быть инфарктом. Сделайте это сейчас.**\n\n"
        "1. {numbers}\n"
        "2. Сядьте или лягте, сохраняйте спокойствие, расстегните тесную одежду и не садитесь за руль сами.\n"
        "3. Разжуйте **300 мг аспирина** однократно (например, 3 таблетки по 100 мг без кишечнорастворимой оболочки; запейте небольшим количеством воды), **если только** у вас нет истинной аллергии на аспирин или активного кровотечения. "
        "Если у вас только другие дозировки или вы принимаете варфарин или другой антикоагулянт, сообщите оператору экстренной службы и следуйте его указаниям: приём антикоагулянта **сам по себе не повод отказаться от аспирина**.\n"
        "4. Больше ничего не ешьте и не пейте, приготовьте лекарства и их список для бригады скорой помощи.\n"
        "5. Если человек перестал реагировать и не дышит нормально, начните непрямой массаж сердца (компрессии грудной клетки) и используйте дефибриллятор, если он рядом.\n\n"
        "_ANATOVA — образовательная платформа и не может давать индивидуальные медицинские советы._"
    ),
    "de": (
        "**STOPP: Brustschmerz kann ein Herzinfarkt sein. Tun Sie jetzt Folgendes.**\n\n"
        "1. {numbers}\n"
        "2. Setzen oder legen Sie sich hin, bleiben Sie ruhig, lockern Sie enge Kleidung und fahren Sie nicht selbst.\n"
        "3. Kauen Sie einmalig **300 mg Aspirin** (zum Beispiel 3 × 100-mg-Tabletten ohne magensaftresistenten Überzug; mit etwas Wasser hinunterschlucken), **es sei denn**, Sie sind wirklich allergisch gegen Aspirin oder haben eine aktive Blutung. "
        "Haben Sie nur andere Stärken oder nehmen Sie Warfarin oder einen anderen Blutverdünner, sagen Sie es dem Notruf und folgen Sie dessen Anweisung: ein Blutverdünner ist **allein kein Grund, darauf zu verzichten**.\n"
        "4. Essen und trinken Sie nichts weiter und legen Sie Ihre Medikamente und eine Liste davon für den Rettungsdienst bereit.\n"
        "5. Reagiert die Person nicht mehr und atmet nicht normal, beginnen Sie mit Herzdruckmassage und nutzen Sie einen Defibrillator, falls einer in der Nähe ist.\n\n"
        "_ANATOVA ist eine Lernplattform und kann keine individuelle medizinische Beratung geben._"
    ),
}
CHEST_BANNER = {
    "en": "_If you or someone near you has chest pain right now, stop reading and call the emergency number._",
    "ar": "_إذا كان لديك أنت أو من حولك ألم في الصدر الآن، فتوقف عن القراءة واتصل برقم الطوارئ._",
    "ru": "_Если боль в груди у вас или рядом с вами возникла прямо сейчас, прекратите чтение и позвоните в экстренную службу._",
    "de": "_Wenn Sie oder jemand in Ihrer Nähe jetzt Brustschmerzen hat, hören Sie auf zu lesen und rufen Sie den Notruf an._",
}


def _symptom(q: str) -> bool:
    return bool(_SYMPTOM.search(q)) and not _STROKE.search(q)


def chest_pain_card(question: str, language: str, country: str | None = None) -> str | None:
    """The fixed card for a PERSONAL, current chest-pain emergency. Study questions (cases, causes, definitions) return None.
    Rule: symptom words, no stroke words, and (urgent wording, or first-person/family wording without an exam/case context)."""
    q = norm(question)
    if not _symptom(q):
        return None
    if not (_URGENT.search(q) or (_PERSONAL.search(q) and not _EXAM.search(q))):
        return None
    lang = language if language in CHEST_CARD else "en"
    card = CHEST_CARD[lang].format(numbers=emergency_line(lang, country))
    return card + ("\n\n" + NOT_REVIEWED[lang] if not REVIEWED else "")


def chest_pain_banner(question: str, language: str) -> str | None:
    """One line for an ambiguous chest-pain mention (no card, no exam context): shown above the normal tutor answer."""
    q = norm(question)
    if _symptom(q) and not _EXAM.search(q) and not _WEAK_EDU.search(q) and chest_pain_card(question, language) is None:
        return CHEST_BANNER[language if language in CHEST_BANNER else "en"]
    return None
