"""Bilingual clinical curriculum outline, December 2026. Directory links are not item citations."""
from uuid import uuid4

from sqlalchemy import MetaData, Table, select

RUSSIA = {"title": "Ministry of Health (Russia)", "title_ru": "Минздрав России", "url": "https://cr.minzdrav.gov.ru/clin-rec"}
NICE = {"title": "NICE guidance (UK)", "title_ru": "Рекомендации NICE (Великобритания)", "url": "https://www.nice.org.uk/guidance"}
EUROPE = {
    "cardiology": ("ESC", "https://www.escardio.org/guidelines/clinical-practice-guidelines/all-esc-practice-guidelines/"),
    "gastroenterology": ("EASL", "https://easl.eu/resources/clinical-practice-guidelines/"),
    "neurology": ("ESO", "https://eso-stroke.org/guidelines/eso-guideline-directory/"),
    "urology": ("EAU", "https://uroweb.org/guidelines"),
    "dermatology": ("EADV", "https://eadv.org/publications/jeadv/clinical-guidelines-recommendations-position-statements/"),
    "infectious-diseases": ("ESCMID", "https://www.escmid.org/guidelines-journals/guidelines/published-guidelines/"),
    "emergency-medicine": ("ERC", "https://www.erc.edu/science-research/guidelines/guidelines-2025/guidelines-2025-english/"),
    "obstetrics-gynaecology": ("RCOG", "https://www.rcog.org.uk/guidance/browse-all-guidance/green-top-guidelines"),
    "pediatrics": ("RCPCH", "https://www.rcpch.ac.uk/resources/clinical-guideline-directory"),
}

# (slug, English subject, Russian subject, ((English topic, Russian topic), ...)).
NEW_SUBJECTS = (
    ('internal-medicine', 'Internal Medicine & Primary Care', 'Внутренние болезни и первичная помощь', (
        ('Clinical reasoning in primary care','Клиническое мышление в первичной помощи'),('Multimorbidity and polypharmacy','Мультиморбидность и полипрагмазия'),
        ('Preventive visits and screening','Профилактические осмотры и скрининг'),('Geriatric syndromes and falls','Гериатрические синдромы и падения'),
        ('Palliative and end-of-life care','Паллиативная помощь и помощь в конце жизни'),('Common outpatient presentations','Частые причины обращения в поликлинику'),
        ('Nutrition and obesity','Питание и ожирение'))),
    ('pediatrics','Paediatrics','Педиатрия',(
        ('Neonatal jaundice','Желтуха новорождённых'),('Childhood immunisation','Вакцинация детей'),('Bronchiolitis and croup','Бронхиолит и круп'),
        ('Developmental milestones','Этапы развития ребёнка'),('Paediatric fever and sepsis','Лихорадка и сепсис у детей'),('Congenital heart disease','Врождённые пороки сердца'),
        ('Childhood diarrhoea and dehydration','Диарея и обезвоживание у детей'),('Kawasaki disease','Болезнь Кавасаки'),('Diabetes in children','Сахарный диабет у детей'),
        ('Safeguarding and child protection','Безопасность и защита ребёнка'))),
    ('obstetrics-gynaecology','Obstetrics & Gynaecology','Акушерство и гинекология',(
        ('Pre-eclampsia','Преэклампсия'),('Antepartum haemorrhage','Кровотечение во время беременности'),('Postpartum haemorrhage','Послеродовое кровотечение'),
        ('Ectopic pregnancy','Внематочная беременность'),('Gestational diabetes','Гестационный сахарный диабет'),('Contraception','Контрацепция'),
        ('Menstrual disorders','Нарушения менструального цикла'),('Cervical screening','Скрининг рака шейки матки'),('Antenatal care and labour','Ведение беременности и родов'),
        ('Pelvic pain, endometriosis and infertility','Тазовая боль, эндометриоз и бесплодие'))),
    ('psychiatry','Psychiatry','Психиатрия',(
        ('Depression','Депрессия'),('Schizophrenia','Шизофрения'),('Bipolar disorder','Биполярное расстройство'),('Anxiety disorders','Тревожные расстройства'),
        ('Substance use and withdrawal','Употребление психоактивных веществ и синдром отмены'),('Delirium and dementia','Делирий и деменция'),
        ('Suicide risk assessment','Оценка суицидального риска'),('Psychotropic drug adverse effects','Нежелательные эффекты психотропных препаратов'),
        ('Eating disorders','Расстройства пищевого поведения'))),
    ('rheumatology','Rheumatology','Ревматология',(
        ('Inflammatory arthritis','Воспалительные артриты'),('Connective tissue disease','Системные заболевания соединительной ткани'),
        ('Vasculitis','Васкулиты'),('Gout and crystal arthropathy','Подагра и кристаллические артропатии'),('Osteoporosis','Остеопороз'))),
    ('oncology','Oncology','Онкология',(
        ('Cancer warning signs and referral','Признаки онкологических заболеваний и направление к специалисту'),('Common solid tumours','Распространённые солидные опухоли'),
        ('Oncological emergencies','Неотложные состояния в онкологии'),('Cancer screening and survivorship','Скрининг и наблюдение после лечения рака'),
        ('Complications of cancer therapy','Осложнения противоопухолевой терапии'))),
    ('orthopaedics','Trauma & Orthopaedics','Травматология и ортопедия',(
        ('Fractures and dislocations','Переломы и вывихи'),('Acute painful joint','Острая боль в суставе'),('Back pain and red flags','Боль в спине и тревожные признаки'),
        ('Common sports injuries','Частые спортивные травмы'),('Rehabilitation and mobility','Реабилитация и восстановление подвижности'))),
    ('urology','Urology','Урология',(
        ('Renal colic and stones','Почечная колика и мочекаменная болезнь'),('Urinary retention and LUTS','Задержка мочи и симптомы нижних мочевых путей'),
        ('Haematuria and uro-oncology','Гематурия и онкоурология'),('Acute scrotal pain','Острая боль в мошонке'),('Urinary tract infection','Инфекция мочевых путей'))),
    ('dermatology','Dermatology','Дерматология',(
        ('Eczema and contact dermatitis','Экзема и контактный дерматит'),('Psoriasis','Псориаз'),('Skin and soft-tissue infection','Инфекции кожи и мягких тканей'),
        ('Skin cancer and suspicious lesions','Рак кожи и подозрительные образования'),('Severe drug eruptions','Тяжёлые лекарственные высыпания'))),
    ('ent','Ear, Nose & Throat','Оториноларингология',(
        ('Otitis and hearing loss','Отит и снижение слуха'),('Vertigo and balance disorders','Головокружение и нарушения равновесия'),
        ('Rhinosinusitis and epistaxis','Риносинусит и носовое кровотечение'),('Sore throat and deep neck infection','Боль в горле и глубокие инфекции шеи'),('Upper airway emergencies','Неотложные состояния верхних дыхательных путей'))),
    ('ophthalmology','Ophthalmology','Офтальмология',(
        ('Red eye','Покраснение глаза'),('Acute loss of vision','Острая потеря зрения'),('Glaucoma and cataract','Глаукома и катаракта'),
        ('Diabetic eye disease','Диабетическое поражение глаз'),('Eye trauma','Травмы глаза'))),
    ('anaesthesia-critical-care','Anaesthesia & Critical Care','Анестезиология и реаниматология',(
        ('Airway and ventilation','Дыхательные пути и вентиляция'),('Shock and haemodynamic support','Шок и поддержка гемодинамики'),
        ('Analgesia and sedation','Обезболивание и седация'),('Postoperative complications','Послеоперационные осложнения'),('Organ support in intensive care','Поддержка функций органов в реанимации'))),
    ('public-health-biostats','Public Health & Biostatistics','Общественное здоровье и биостатистика',(
        ('Epidemiology and study design','Эпидемиология и дизайн исследований'),('Diagnostic test performance','Характеристики диагностических тестов'),
        ('Risk, effect sizes and confidence intervals','Риск, величина эффекта и доверительные интервалы'),('Screening and prevention programmes','Программы скрининга и профилактики'),
        ('Critical appraisal and evidence grading','Критическая оценка исследований и уровни доказательности'),('Health inequalities','Неравенство в сфере здоровья'))),
    ('ethics-patient-safety','Ethics, Communication & Patient Safety','Этика, общение и безопасность пациента',(
        ('Consent and capacity','Согласие и способность принимать решения'),('Confidentiality and health records','Конфиденциальность и медицинская документация'),
        ('Adverse events and medication safety','Нежелательные события и безопасность лекарственной терапии'),('Shared decision-making','Совместное принятие решений'),
        ('Handover and clinical communication','Передача пациента и профессиональное общение'))),
)

ADDITIONAL_TOPICS = {
    'cardiology': (('Syncope','Обморок'),('Chronic coronary syndromes','Хронические коронарные синдромы'),('Cardiovascular prevention','Профилактика сердечно-сосудистых заболеваний')),
    'respiratory-medicine': (('Chronic respiratory follow-up','Длительное наблюдение при заболеваниях лёгких'),('Interstitial lung disease','Интерстициальные заболевания лёгких'),('Respiratory failure','Дыхательная недостаточность')),
    'endocrinology': (('Long-term diabetes care','Длительное ведение сахарного диабета'),('Pituitary disease','Заболевания гипофиза'),('Calcium and parathyroid disorders','Нарушения обмена кальция и болезни паращитовидных желёз')),
    'gastroenterology': (('Gastrointestinal bleeding','Желудочно-кишечное кровотечение'),('Cirrhosis and portal hypertension','Цирроз и портальная гипертензия'),('Biliary disease','Заболевания желчевыводящих путей')),
    'nephrology-electrolytes': (('Chronic kidney disease','Хроническая болезнь почек'),('Glomerular disease','Заболевания клубочков'),('Renal replacement therapy','Заместительная почечная терапия')),
    'neurology': (('Movement disorders','Двигательные расстройства'),('Demyelinating disease','Демиелинизирующие заболевания'),('Peripheral neuropathy','Периферическая нейропатия')),
    'infectious-diseases': (('Antimicrobial stewardship','Рациональное применение антимикробных препаратов'),('Viral hepatitis','Вирусные гепатиты'),('Healthcare-associated infections','Инфекции, связанные с оказанием медицинской помощи')),
    'hematology': (('Transfusion medicine','Трансфузиология'),('Venous thrombosis','Венозный тромбоз'),('Neutropenia','Нейтропения')),
    'pharmacology': (('Prescribing safety','Безопасность назначения лекарств'),('Drug interactions','Лекарственные взаимодействия'),('Dose adjustment and monitoring','Коррекция дозы и мониторинг')),
    'emergency-medicine': (('Undifferentiated shock','Шок неясной причины'),('Toxicology','Токсикология'),('Acute chest pain and dyspnoea','Острая боль в груди и одышка')),
    'general-surgery': (('Surgical infection and wounds','Хирургическая инфекция и раны'),('Gallbladder and biliary surgery','Хирургия желчного пузыря и желчных путей'),('Assessment of the acute abdomen','Оценка при остром животе')),
}
TOPIC_RU = {slug: dict(items) for slug, _, _, items in NEW_SUBJECTS}
TOPIC_RU.update({slug: dict(items) for slug, items in ADDITIONAL_TOPICS.items()})


def guidance_for(slug: str) -> list[dict]:
    european = EUROPE.get(slug)
    return [RUSSIA, *([{"title": european[0], "title_ru": european[0], "url": european[1]}] if european else []), NICE]


def _slug(name: str) -> str:
    import re
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


def ensure_outline(connection) -> tuple[int, int]:
    """Add missing rows only. Never rename or overwrite an existing subject/topic."""
    md = MetaData()
    subjects = Table('subjects', md, autoload_with=connection)
    topics = Table('topics', md, autoload_with=connection)
    current = {s['slug']: s for s in connection.execute(select(subjects)).mappings()}
    current_topics = set(connection.execute(select(topics.c.subject_id, topics.c.slug)).tuples())
    new_subjects, new_topics = 0, 0
    for index, (slug, name, ru, _) in enumerate(NEW_SUBJECTS, start=100):
        if slug in current:
            continue
        row = dict(id=str(uuid4()), slug=slug, name=name, icon='book', description='', sort_order=index, translations={'ru': {'name': ru}})
        connection.execute(subjects.insert().values(**row))
        current[slug] = row
        new_subjects += 1
    for slug, labels in TOPIC_RU.items():
        if slug not in current:
            continue  # a fresh database gets the core subjects from the regular seeder
        subject = current[slug]
        for name in labels:
            key = (subject['id'], _slug(name))
            if key in current_topics:
                continue
            connection.execute(topics.insert().values(id=str(uuid4()), subject_id=key[0], slug=key[1], name=name, specialty=subject['name'], description=''))
            current_topics.add(key)
            new_topics += 1
    return new_subjects, new_topics
