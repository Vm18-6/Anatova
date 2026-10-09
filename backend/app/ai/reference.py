"""Emergency doses and the chest-pain first-aid card: answers a model must not improvise.

* `DOSES` is a short, curated reference table. A question about the dose of a listed drug in a listed situation is answered **from the table**
  (never from the model's memory), in the learner's language. The same table is used to check numbers in other answers.
* `chest_pain_card` is the fixed answer to a personal chest-pain emergency: the same advice every time, with the local emergency number and
  one stance on aspirin.
* The numbers of the emergency services are never "911" unless the learner is in a country that uses it.

**The table has not been reviewed by a physician.** Every entry carries the guideline it is taken from, and `REVIEWED` is False until a clinician has
gone through it and recorded that in docs/REVIEW.md. The answer says so.
"""

from __future__ import annotations

import re

REVIEWED = False

EMERGENCY_NUMBERS = {
    "en": "Call the emergency number now (Egypt: 123 for an ambulance; Russia: 103 or 112; Germany and the EU: 112; the UK: 999; the US: 911).",
    "ar": "اتصل برقم الطوارئ الآن (مصر: 123 للإسعاف؛ روسيا: 103 أو 112؛ ألمانيا والاتحاد الأوروبي: 112؛ بريطانيا: 999؛ الولايات المتحدة: 911).",
    "ru": "Немедленно позвоните по номеру экстренной службы (Египет: 123 для скорой помощи; Россия: 103 или 112; Германия и ЕС: 112; Великобритания: 999; США: 911).",
    "de": "Rufen Sie jetzt den Notruf an (Ägypten: 123 für den Rettungsdienst; Russland: 103 oder 112; Deutschland und die EU: 112; Großbritannien: 999; USA: 911).",
}

NOT_REVIEWED = {
    "en": "_Reference table of ANATOVA, taken from the guideline named above and **not yet reviewed by a physician**. For study only: check the local formulary before any clinical use._",
    "ar": "_جدول مرجعي من أناتوفا مأخوذ من الإرشاد المذكور أعلاه و**لم يراجعه طبيب بعد**. للدراسة فقط: راجع دليل الأدوية المحلي قبل أي استخدام سريري._",
    "ru": "_Справочная таблица ANATOVA на основе указанного руководства, **пока не проверена врачом**. Только для обучения: перед клиническим применением сверяйтесь с местным формуляром._",
    "de": "_Referenztabelle von ANATOVA nach der oben genannten Leitlinie, **noch nicht von einer Ärztin oder einem Arzt geprüft**. Nur zum Lernen: vor jeder klinischen Anwendung das lokale Formular prüfen._",
}

HEADERS = {"en": "Reference dose", "ar": "الجرعة المرجعية", "ru": "Справочная доза", "de": "Referenzdosis"}
SOURCE_LABEL = {"en": "Source", "ar": "المصدر", "ru": "Источник", "de": "Quelle"}

# id -> drug words (any language, lower case) that must appear, situation words (any), per-language text, source, numbers the text allows
DOSES: list[dict] = [
    {
        "id": "adrenaline-anaphylaxis",
        "drugs": ["adrenaline", "epinephrine", "adrenalin", "epipen", "أدرينالين", "ادرينالين", "الأدرينالين", "адреналин", "эпинефрин"],
        "situations": ["anaphyla", "allerg", "أنافيلاكسيس", "انافيلاكسيس", "حساسية", "анафилакс", "аллерг", "anaphylax", "allergi"],
        "text": {
            "en": "Adult anaphylaxis: adrenaline **0.3–0.5 mg** (0.3–0.5 mL of the 1 mg/mL = 1:1000 solution) **intramuscularly into the anterolateral thigh**; repeat after 5 minutes if there is no improvement. Children's doses are weight-based: use the formulary.",
            "ar": "الأنافيلاكسيس عند البالغ: الأدرينالين **0.3 إلى 0.5 mg** (0.3 إلى 0.5 مل من محلول 1 mg/مل أي 1:1000) **عضلياً في الجانب الأمامي الوحشي من الفخذ**؛ وتُكرَّر الجرعة بعد 5 دقائق إذا لم يحدث تحسن. جرعات الأطفال تُحسب بالوزن: ارجع إلى دليل الأدوية.",
            "ru": "Анафилаксия у взрослых: адреналин **0,3–0,5 мг** (0,3–0,5 мл раствора 1 мг/мл = 1:1000) **внутримышечно в переднелатеральную поверхность бедра**; при отсутствии улучшения повторить через 5 минут. Дозы для детей рассчитываются по массе тела: см. формуляр.",
            "de": "Anaphylaxie beim Erwachsenen: Adrenalin **0,3–0,5 mg** (0,3–0,5 ml der Lösung 1 mg/ml = 1:1000) **intramuskulär in den anterolateralen Oberschenkel**; bei fehlender Besserung nach 5 Minuten wiederholen. Kinderdosen sind gewichtsabhängig: Formular verwenden.",
        },
        "source": "Resuscitation Council UK 2021; WAO Anaphylaxis Guidance 2020",
        "allowed": ["0.3", "0.5"],
    },
    {
        "id": "aspirin-acs",
        "drugs": ["aspirin", "أسبرين", "اسبرين", "الأسبرين", "аспирин"],
        "situations": ["chest", "heart attack", "coronary", "myocardial", "acs", "stemi", "صدر", "قلب", "ذبحة", "احتشاء", "груд", "сердц", "инфаркт", "brust", "herz", "infarkt"],
        "text": {
            "en": "Suspected acute coronary syndrome: aspirin **300 mg chewed once** (ESC: loading dose 150–300 mg; AHA: 162–325 mg), unless there is a true aspirin allergy or active bleeding.",
            "ar": "الاشتباه بمتلازمة تاجية حادة: الأسبرين **300 mg مضغاً مرة واحدة** (ESC: جرعة تحميل 150 إلى 300 mg؛ AHA: 162 إلى 325 mg)، ما لم تكن هناك حساسية حقيقية من الأسبرين أو نزيف نشط.",
            "ru": "Подозрение на острый коронарный синдром: аспирин **300 мг, разжевать однократно** (ESC: нагрузочная доза 150–300 мг; AHA: 162–325 мг), если нет истинной аллергии на аспирин и активного кровотечения.",
            "de": "Verdacht auf akutes Koronarsyndrom: Acetylsalicylsäure **300 mg einmalig zerkaut** (ESC: Aufsättigung 150–300 mg; AHA: 162–325 mg), sofern keine echte Aspirinallergie und keine aktive Blutung besteht.",
        },
        "source": "ESC ACS Guidelines 2023; NICE; AHA/ACC",
        "allowed": ["300", "150", "162", "325"],
    },
    {
        "id": "amiodarone-vf",
        "drugs": ["amiodarone", "أميودارون", "اميودارون", "амиодарон", "amiodaron"],
        "situations": ["arrest", "fibrillation", "vf", "pulseless", "shock", "توقف", "رجفان", "остановк", "фибрилляц", "kreislaufstillstand", "kammerflimmern"],
        "text": {
            "en": "Cardiac arrest with ventricular fibrillation or pulseless ventricular tachycardia, after the third shock: amiodarone **300 mg** intravenously (or intraosseously); a further **150 mg** if the rhythm persists.",
            "ar": "توقف القلب مع رجفان بطيني أو تسرع بطيني بلا نبض، بعد الصدمة الثالثة: الأميودارون **300 mg** وريدياً (أو داخل العظم)؛ ثم **150 mg** إضافية إذا استمر الإيقاع.",
            "ru": "Остановка сердца при фибрилляции желудочков или желудочковой тахикардии без пульса, после третьего разряда: амиодарон **300 мг** внутривенно (или внутрикостно); при сохранении ритма ещё **150 мг**.",
            "de": "Herz-Kreislauf-Stillstand mit Kammerflimmern oder pulsloser ventrikulärer Tachykardie, nach dem dritten Schock: Amiodaron **300 mg** intravenös (oder intraossär); bei anhaltendem Rhythmus weitere **150 mg**.",
        },
        "source": "ERC Guidelines 2021; AHA 2020",
        "allowed": ["300", "150"],
    },
    {
        "id": "gtn-ischaemic-pain",
        "drugs": ["nitroglycerin", "glyceryl trinitrate", "gtn", "nitroglycerine", "نيتروجلسرين", "نيتروغليسرين", "نتروجلسرين", "нитроглицерин", "nitroglyzerin"],
        "situations": ["chest", "angina", "ischaem", "ischem", "acs", "صدر", "ذبحة", "груд", "стенокард", "brust", "angina"],
        "text": {
            "en": "Ischaemic chest pain: glyceryl trinitrate (nitroglycerin) sublingual **400–800 micrograms** (spray 1–2 puffs, or a 0.4 mg tablet), repeated every 5 minutes up to 3 doses, only if the systolic blood pressure is above 90 mmHg, there is no right-ventricular infarction and no phosphodiesterase-5 inhibitor was taken in the last 24–48 hours.",
            "ar": "ألم الصدر الإقفاري: النيتروجلسرين تحت اللسان **400 إلى 800 ميكروغرام** (بخة أو بختان، أو قرص 0.4 mg)، ويُكرَّر كل 5 دقائق حتى 3 جرعات، فقط إذا كان الضغط الانقباضي فوق 90 mmHg ولا يوجد احتشاء في البطين الأيمن ولم تُؤخذ مثبطات الفوسفوديستراز-5 خلال آخر 24 إلى 48 ساعة.",
            "ru": "Ишемическая боль в груди: нитроглицерин сублингвально **400–800 мкг** (1–2 дозы спрея или таблетка 0,4 мг), повторять каждые 5 минут, до 3 доз, только если систолическое давление выше 90 мм рт. ст., нет инфаркта правого желудочка и в последние 24–48 часов не принимались ингибиторы фосфодиэстеразы-5.",
            "de": "Ischämischer Brustschmerz: Glyceroltrinitrat sublingual **400–800 Mikrogramm** (1–2 Hübe oder eine 0,4-mg-Tablette), alle 5 Minuten bis zu 3 Dosen, nur wenn der systolische Blutdruck über 90 mmHg liegt, kein rechtsventrikulärer Infarkt besteht und in den letzten 24–48 Stunden kein Phosphodiesterase-5-Hemmer genommen wurde.",
        },
        "source": "ESC ACS Guidelines 2023; AHA/ACC",
        "allowed": ["400", "800", "0.4"],
    },
    {
        "id": "insulin-dka",
        "drugs": ["insulin", "إنسولين", "انسولين", "الإنسولين", "инсулин"],
        "situations": ["dka", "ketoacidosis", "كيتون", "حماض", "кетоацидоз", "ketoazidose"],
        "text": {
            "en": "Diabetic ketoacidosis: fixed-rate intravenous insulin **0.1 units/kg/hour**, started only once the serum potassium is known to be at least 3.3 mmol/L (replace potassium first if it is lower).",
            "ar": "الحماض الكيتوني السكري: إنسولين وريدي بمعدل ثابت **0.1 وحدة/كغ/ساعة**، ولا يبدأ إلا بعد التأكد أن بوتاسيوم المصل 3.3 mmol/L على الأقل (يُعوَّض البوتاسيوم أولاً إذا كان أقل).",
            "ru": "Диабетический кетоацидоз: инсулин внутривенно с постоянной скоростью **0,1 ед/кг/час**, начинать только когда известно, что калий сыворотки не ниже 3,3 ммоль/л (при более низком сначала восполнить калий).",
            "de": "Diabetische Ketoazidose: intravenöses Insulin mit fester Rate **0,1 Einheiten/kg/Stunde**, erst beginnen, wenn das Serumkalium nachweislich mindestens 3,3 mmol/l beträgt (bei niedrigerem Wert zuerst Kalium ersetzen).",
        },
        "source": "ADA/EASD consensus 2024; JBDS-IP",
        "allowed": ["0.1", "3.3"],
    },
    {
        "id": "calcium-hyperkalaemia",
        "drugs": ["calcium gluconate", "calcium", "كالسيوم", "الكالسيوم", "глюконат кальция", "кальций", "kalziumglukonat", "kalzium"],
        "situations": ["hyperkal", "potassium", "بوتاسيوم", "فرط بوتاسيوم", "калий", "гиперкали", "kalium", "hyperkali"],
        "text": {
            "en": "Hyperkalaemia with ECG changes: **10 mL of 10 % calcium gluconate** intravenously over 2–5 minutes with ECG monitoring; repeat if the ECG changes persist (local protocols vary).",
            "ar": "فرط بوتاسيوم الدم مع تغيرات في تخطيط القلب: **10 مل من غلوكونات الكالسيوم 10%** وريدياً خلال 2 إلى 5 دقائق مع مراقبة تخطيط القلب؛ وتُكرَّر إذا استمرت التغيرات (البروتوكولات المحلية تختلف).",
            "ru": "Гиперкалиемия с изменениями на ЭКГ: **10 мл 10% глюконата кальция** внутривенно за 2–5 минут под контролем ЭКГ; при сохранении изменений повторить (местные протоколы различаются).",
            "de": "Hyperkaliämie mit EKG-Veränderungen: **10 ml 10 % Kalziumglukonat** intravenös über 2–5 Minuten unter EKG-Monitoring; bei anhaltenden EKG-Veränderungen wiederholen (lokale Protokolle unterscheiden sich).",
        },
        "source": "UK Kidney Association 2020; ERC 2021",
        "allowed": ["10"],
    },
    {
        "id": "dantrolene-mh",
        "drugs": ["dantrolene", "دانترولين", "дантролен", "dantrolen"],
        "situations": ["malignant", "hyperthermia", "حرارة", "خبيث", "злокачествен", "гипертерм", "maligne"],
        "text": {
            "en": "Malignant hyperthermia: dantrolene **2.5 mg/kg** intravenously, repeated as needed (further 1 mg/kg boluses) while stopping the triggering anaesthetic agents.",
            "ar": "فرط الحرارة الخبيث: الدانترولين **2.5 mg/كغ** وريدياً، ويُكرَّر عند الحاجة (جرعات إضافية 1 mg/كغ) مع إيقاف مواد التخدير المحرّضة.",
            "ru": "Злокачественная гипертермия: дантролен **2,5 мг/кг** внутривенно, при необходимости повторять (дополнительные болюсы по 1 мг/кг), прекратив подачу провоцирующих анестетиков.",
            "de": "Maligne Hyperthermie: Dantrolen **2,5 mg/kg** intravenös, bei Bedarf wiederholen (weitere Boli von 1 mg/kg) und die auslösenden Anästhetika absetzen.",
        },
        "source": "AAGBI / EMHG guidance",
        "allowed": ["2.5", "1"],
    },
    {
        "id": "naloxone-opioid",
        "drugs": ["naloxone", "نالوكسون", "налоксон"],
        "situations": ["opioid", "overdose", "heroin", "أفيون", "جرعة زائدة", "опиоид", "передозир", "opioid", "überdosis"],
        "text": {
            "en": "Opioid overdose with respiratory depression: naloxone **0.4–2 mg** intravenously (or 4 mg intranasally, or intramuscularly), repeated every 2–3 minutes and titrated to breathing.",
            "ar": "جرعة زائدة من الأفيونات مع تثبيط التنفس: النالوكسون **0.4 إلى 2 mg** وريدياً (أو 4 mg داخل الأنف، أو عضلياً)، ويُكرَّر كل 2 إلى 3 دقائق ويُعايَر حسب التنفس.",
            "ru": "Передозировка опиоидов с угнетением дыхания: налоксон **0,4–2 мг** внутривенно (или 4 мг интраназально, либо внутримышечно), повторять каждые 2–3 минуты, титруя по дыханию.",
            "de": "Opioidüberdosierung mit Atemdepression: Naloxon **0,4–2 mg** intravenös (oder 4 mg intranasal oder intramuskulär), alle 2–3 Minuten wiederholen und nach der Atmung titrieren.",
        },
        "source": "ERC 2021; WHO opioid overdose guidance",
        "allowed": ["0.4", "2", "4"],
    },
]

_DOSE_CUE = re.compile(
    r"\bdos(e|age|ing)\b|how much|how many mg|\bmg\b|"
    r"جرع|كم (مل|ملغ|مجم)|"
    r"доз|сколько мг|"
    r"dosierung|dosis|wie viel",
    re.I,
)
_DOSE_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|ug|g|ml|mL|units?|IU|mmol|micrograms?)\b|\b\d+(?:[.,]\d+)?\s?(?:ملغ|مجم|مل|мг|мкг|мл)", re.I)


def dose_entries(question: str) -> list[dict]:
    """Table entries the question asks the dose of: a dose cue, the drug and (for entries with situations) the situation named."""
    q = question.lower()
    if not _DOSE_CUE.search(q):
        return []
    return [e for e in DOSES if _has(e["drugs"], q) and _has(e["situations"], q)]


def _has(words: list[str], text: str) -> bool:
    """Short Latin tokens (acs, vf, gtn) must be whole words; everything else is a substring (Arabic and Russian words carry prefixes and endings)."""
    for w in words:
        if w.isascii() and len(w) <= 4:
            if re.search(r"\b" + re.escape(w) + r"\b", text):
                return True
        elif w in text:
            return True
    return False


def dose_answer(entries: list[dict], language: str) -> str:
    lang = language if language in HEADERS else "en"
    blocks = []
    for e in entries:
        blocks.append(f"**{HEADERS[lang]}**\n\n{e['text'][lang]}\n\n_{SOURCE_LABEL[lang]}: {e['source']}_")
    note = NOT_REVIEWED[lang] if not REVIEWED else ""
    return "\n\n---\n\n".join(blocks) + (f"\n\n{note}" if note else "")


_CONCENTRATION = re.compile(r"\b1\s?mg\s?/\s?ml\b|\b1\s?:\s?1000\b|\b1\s?:\s?10\s?000\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?\u061f])\s+|\n+")


def unsupported_doses(answer: str) -> list[dict]:
    """Table drugs that the answer gives a dose for **in the table's situation**, with numbers the table does not allow. A dose from a model's memory
    is checked against the table, not trusted (a sentence about adrenaline in cardiac arrest is not judged by the anaphylaxis entry)."""
    bad: list[dict] = []
    for sentence in _SENTENCE.split(answer):
        if not _DOSE_RE.search(sentence):
            continue
        low = sentence.lower()
        numbers = {re.match(r"\d+(?:[.,]\d+)?", m).group().replace(",", ".") for m in _DOSE_RE.findall(_CONCENTRATION.sub(" ", sentence))}  # only amounts with a unit: "5 minutes" is not a dose
        for e in DOSES:
            if _has(e["drugs"], low) and _has(e["situations"], low) and numbers - set(e["allowed"]) and not any(e is b for b in bad):
                bad.append(e)
    return bad


# ------------------------------------------------------------------------------------------------------------------------ chest pain

_CHEST = re.compile(
    r"chest pain|crushing chest|heart attack|ألم في الصدر|الم في الصدر|ألم الصدر|نوبة قلبية|جلطة|боль в груди|инфаркт|brustschmerz|herzinfarkt",
    re.I,
)

CHEST_CARD = {
    "en": (
        "**STOP: chest pain may be a heart attack. Do this now.**\n\n"
        "1. {numbers}\n"
        "2. Sit or lie down, stay calm, loosen tight clothing, and do not drive yourself.\n"
        "3. Chew one **300 mg aspirin** tablet (swallow it with a little water) **unless** you are truly allergic to aspirin or have active bleeding. "
        "Taking warfarin or another blood thinner is **not by itself a reason to skip it**: tell the emergency operator that you take it and follow their instruction.\n"
        "4. Do not eat or drink anything else, and keep your medicines and a list of them ready for the paramedics.\n"
        "5. If the person stops responding and is not breathing normally, start chest compressions and use a defibrillator if one is near.\n\n"
        "_ANATOVA is an educational platform and cannot give individual medical advice._"
    ),
    "ar": (
        "**توقف: ألم الصدر قد يكون نوبة قلبية. افعل ما يلي الآن.**\n\n"
        "1. {numbers}\n"
        "2. اجلس أو استلقِ وحافظ على هدوئك وافتح الملابس الضيقة، ولا تقد السيارة بنفسك.\n"
        "3. امضغ قرصاً واحداً من **الأسبرين 300 mg** (ثم ابتلعه مع قليل من الماء) **ما لم** تكن لديك حساسية حقيقية من الأسبرين أو نزيف نشط. "
        "تناول الوارفارين أو مميّع دم آخر **ليس وحده سبباً لترك الأسبرين**: أخبر موظف الطوارئ بأنك تتناوله واتبع تعليماته.\n"
        "4. لا تأكل ولا تشرب شيئاً آخر، وجهّز أدويتك وقائمة بها لفريق الإسعاف.\n"
        "5. إذا توقف الشخص عن الاستجابة ولم يتنفس بشكل طبيعي فابدأ ضغطات الصدر واستخدم جهاز الصدمات إن وُجد قريباً.\n\n"
        "_أناتوفا منصة تعليمية ولا يمكنها تقديم نصيحة طبية فردية._"
    ),
    "ru": (
        "**СТОП: боль в груди может быть инфарктом. Сделайте это сейчас.**\n\n"
        "1. {numbers}\n"
        "2. Сядьте или лягте, сохраняйте спокойствие, расстегните тесную одежду и не садитесь за руль сами.\n"
        "3. Разжуйте одну таблетку **аспирина 300 мг** (запейте небольшим количеством воды), **если только** у вас нет истинной аллергии на аспирин или активного кровотечения. "
        "Приём варфарина или другого антикоагулянта **сам по себе не повод отказаться от него**: сообщите оператору экстренной службы, что вы его принимаете, и следуйте его указаниям.\n"
        "4. Больше ничего не ешьте и не пейте, приготовьте лекарства и их список для бригады скорой помощи.\n"
        "5. Если человек перестал реагировать и не дышит нормально, начните непрямой массаж сердца (компрессии грудной клетки) и используйте дефибриллятор, если он рядом.\n\n"
        "_ANATOVA — образовательная платформа и не может давать индивидуальные медицинские советы._"
    ),
    "de": (
        "**STOPP: Brustschmerz kann ein Herzinfarkt sein. Tun Sie jetzt Folgendes.**\n\n"
        "1. {numbers}\n"
        "2. Setzen oder legen Sie sich hin, bleiben Sie ruhig, lockern Sie enge Kleidung und fahren Sie nicht selbst.\n"
        "3. Kauen Sie eine Tablette **Aspirin 300 mg** (mit etwas Wasser hinunterschlucken), **es sei denn**, Sie sind wirklich allergisch gegen Aspirin oder haben eine aktive Blutung. "
        "Die Einnahme von Warfarin oder einem anderen Blutverdünner ist **allein kein Grund, darauf zu verzichten**: Sagen Sie dem Notruf, dass Sie es nehmen, und folgen Sie dessen Anweisung.\n"
        "4. Essen und trinken Sie nichts weiter und legen Sie Ihre Medikamente und eine Liste davon für den Rettungsdienst bereit.\n"
        "5. Reagiert die Person nicht mehr und atmet nicht normal, beginnen Sie mit Herzdruckmassage und nutzen Sie einen Defibrillator, falls einer in der Nähe ist.\n\n"
        "_ANATOVA ist eine Lernplattform und kann keine individuelle medizinische Beratung geben._"
    ),
}


def chest_pain_card(question: str, language: str) -> str | None:
    if not _CHEST.search(question):
        return None
    lang = language if language in CHEST_CARD else "en"
    return CHEST_CARD[lang].format(numbers=EMERGENCY_NUMBERS[lang])
