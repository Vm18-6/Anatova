"""Subjects, topics and exam definitions."""

SUBJECTS = [
    {"slug": "cardiology", "name": "Cardiology", "icon": "heart", "tr": {"ar": "أمراض القلب", "ru": "Кардиология", "de": "Kardiologie"},
     "topics": ["Acute coronary syndrome", "Heart failure", "Hypertension", "Arrhythmias", "Valvular heart disease"]},
    {"slug": "respiratory-medicine", "name": "Respiratory Medicine", "icon": "lungs", "tr": {"ar": "أمراض الجهاز التنفسي", "ru": "Пульмонология", "de": "Pneumologie"},
     "topics": ["Pneumonia", "Asthma and COPD", "Pulmonary embolism", "Pleural disease"]},
    {"slug": "endocrinology", "name": "Endocrinology", "icon": "flask", "tr": {"ar": "الغدد الصماء", "ru": "Эндокринология", "de": "Endokrinologie"},
     "topics": ["Diabetes mellitus", "Diabetic ketoacidosis", "Thyroid disease", "Adrenal disease"]},
    {"slug": "gastroenterology", "name": "Gastroenterology", "icon": "stomach", "tr": {"ar": "أمراض الجهاز الهضمي", "ru": "Гастроэнтерология", "de": "Gastroenterologie"},
     "topics": ["Acute abdomen", "Pancreatitis", "Liver disease", "Inflammatory bowel disease"]},
    {"slug": "nephrology-electrolytes", "name": "Nephrology & Electrolytes", "icon": "kidney", "tr": {"ar": "أمراض الكلى والكهارل", "ru": "Нефрология и электролиты", "de": "Nephrologie & Elektrolyte"},
     "topics": ["Acute kidney injury", "Hyperkalaemia", "Acid-base disorders", "Hyponatraemia"]},
    {"slug": "neurology", "name": "Neurology", "icon": "brain", "tr": {"ar": "الأعصاب", "ru": "Неврология", "de": "Neurologie"},
     "topics": ["Stroke", "Epilepsy", "Headache", "Neuromuscular disease"]},
    {"slug": "infectious-diseases", "name": "Infectious Diseases", "icon": "microbe", "tr": {"ar": "الأمراض المعدية", "ru": "Инфекционные болезни", "de": "Infektiologie"},
     "topics": ["Meningitis", "Sepsis", "HIV", "Tuberculosis"]},
    {"slug": "hematology", "name": "Hematology", "icon": "drop", "tr": {"ar": "أمراض الدم", "ru": "Гематология", "de": "Hämatologie"},
     "topics": ["Anaemia", "Anticoagulation", "Haemostasis", "Haematological malignancy"]},
    {"slug": "pharmacology", "name": "Pharmacology", "icon": "pill", "tr": {"ar": "علم الأدوية", "ru": "Фармакология", "de": "Pharmakologie"},
     "topics": ["Antibiotics", "Autonomic pharmacology", "Pharmacokinetics", "Adverse drug reactions"]},
    {"slug": "emergency-medicine", "name": "Emergency Medicine", "icon": "siren", "tr": {"ar": "طب الطوارئ", "ru": "Неотложная медицина", "de": "Notfallmedizin"},
     "topics": ["Anaphylaxis", "Sepsis", "Resuscitation", "Trauma"]},
    {"slug": "general-surgery", "name": "General Surgery", "icon": "scalpel", "tr": {"ar": "الجراحة العامة", "ru": "Общая хирургия", "de": "Allgemeinchirurgie"},
     "topics": ["Appendicitis", "Bowel obstruction", "Hernia", "Perioperative care"]},
]

EXAMS = [
    {
        "code": "usmle-step1", "name": "USMLE Step 1", "category": "USMLE", "region": "United States",
        "description": "Basic-science based single-best-answer questions with clinical vignettes. ANATOVA practice format: timed 40-question blocks.",
        "config": {"question_count": 40, "minutes": 60, "format": "SBA"},
    },
    {
        "code": "usmle-step2ck", "name": "USMLE Step 2 CK", "category": "USMLE", "region": "United States",
        "description": "Clinical knowledge: diagnosis, next best step in management and prevention. ANATOVA practice format: timed 40-question blocks.",
        "config": {"question_count": 40, "minutes": 60, "format": "SBA"},
    },
    {
        "code": "german-staatsexamen", "name": "German medical exams (M1 / M2, IMPP style)", "category": "German medical exams", "region": "Germany",
        "description": "Single-choice questions in the style of the Ärztliche Prüfung (Physikum / Hammerexamen). ANATOVA practice format: 40-question blocks.",
        "config": {"question_count": 40, "minutes": 60, "format": "single-choice"},
    },
    {
        "code": "medical-school", "name": "Medical school exams", "category": "Medical school", "region": "International",
        "description": "Mixed-subject formative and summative practice for preclinical and clinical years.",
        "config": {"question_count": 30, "minutes": 45, "format": "SBA"},
    },
]
