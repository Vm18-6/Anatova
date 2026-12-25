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

# Basic and clinical subjects the question bank does not cover yet. They are NOT seeded: `python -m app.seed.generate_drafts --subjects <slug>` creates
# a subject (with these topics) only when it also produces draft questions for it, so a learner never opens an empty subject.
EXTRA_SUBJECTS = [
    {"slug": "anatomy", "name": "Anatomy", "icon": "bone", "tr": {"ar": "التشريح", "ru": "Анатомия", "de": "Anatomie"},
     "topics": ["Brachial plexus and upper limb", "Lower limb nerves and vessels", "Thorax and mediastinum", "Abdominal wall and peritoneum", "Head and neck", "Cranial nerves", "Pelvis and perineum", "Embryology"]},
    {"slug": "physiology", "name": "Physiology", "icon": "activity", "tr": {"ar": "علم وظائف الأعضاء", "ru": "Физиология", "de": "Physiologie"},
     "topics": ["Cardiac cycle and output", "Renal physiology", "Respiratory mechanics and gas exchange", "Acid-base balance", "Endocrine feedback loops", "Neurophysiology and action potentials", "Gastrointestinal physiology", "Muscle physiology"]},
    {"slug": "biochemistry", "name": "Biochemistry", "icon": "flask", "tr": {"ar": "الكيمياء الحيوية", "ru": "Биохимия", "de": "Biochemie"},
     "topics": ["Glycolysis and gluconeogenesis", "Lipid metabolism", "Amino acid metabolism and urea cycle", "Vitamins and cofactors", "Enzyme kinetics", "Inborn errors of metabolism", "Purine and pyrimidine metabolism", "Molecular genetics"]},
    {"slug": "pathology", "name": "Pathology", "icon": "microscope", "tr": {"ar": "علم الأمراض", "ru": "Патология", "de": "Pathologie"},
     "topics": ["Cell injury and necrosis", "Inflammation and repair", "Neoplasia", "Haemodynamic disorders", "Atherosclerosis", "Amyloidosis", "Genetic disorders", "Immunopathology"]},
    {"slug": "microbiology", "name": "Microbiology", "icon": "bug", "tr": {"ar": "الأحياء الدقيقة", "ru": "Микробиология", "de": "Mikrobiologie"},
     "topics": ["Gram-positive cocci", "Gram-negative rods", "Mycobacteria", "Viral hepatitis", "HIV and retroviruses", "Fungal infections", "Parasitic infections", "Antimicrobial resistance"]},
    {"slug": "pediatrics", "name": "Paediatrics", "icon": "baby", "tr": {"ar": "طب الأطفال", "ru": "Педиатрия", "de": "Pädiatrie"},
     "topics": ["Neonatal jaundice", "Childhood immunisation", "Bronchiolitis and croup", "Developmental milestones", "Paediatric fever and sepsis", "Congenital heart disease", "Childhood diarrhoea and dehydration", "Kawasaki disease"]},
    {"slug": "obstetrics-gynaecology", "name": "Obstetrics & Gynaecology", "icon": "heart", "tr": {"ar": "النساء والتوليد", "ru": "Акушерство и гинекология", "de": "Geburtshilfe & Gynäkologie"},
     "topics": ["Pre-eclampsia", "Antepartum haemorrhage", "Postpartum haemorrhage", "Ectopic pregnancy", "Gestational diabetes", "Contraception", "Menstrual disorders", "Cervical screening"]},
    {"slug": "psychiatry", "name": "Psychiatry", "icon": "brain", "tr": {"ar": "الطب النفسي", "ru": "Психиатрия", "de": "Psychiatrie"},
     "topics": ["Depression", "Schizophrenia", "Bipolar disorder", "Anxiety disorders", "Substance use and withdrawal", "Delirium and dementia", "Suicide risk assessment", "Psychotropic drug adverse effects"]},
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
        "code": "russian-accreditation", "name": "Аккредитация: тренировочный вариант (Russian accreditation practice)", "category": "Russian accreditation", "region": "Russia",
        "description": "Тренировка первого этапа: 80 вопросов за 60 минут, ориентир сдачи 70%. Это не официальный экзамен и не вопросы из базы Методического центра аккредитации. Practice for stage 1 (80 questions, 60 minutes, pass mark 70%); not the official exam or question bank.",
        "config": {"question_count": 80, "minutes": 60, "format": "SBA"},
    },
    {
        "code": "medical-school", "name": "Medical school exams", "category": "Medical school", "region": "International",
        "description": "Mixed-subject formative and summative practice for preclinical and clinical years.",
        "config": {"question_count": 30, "minutes": 45, "format": "SBA"},
    },
]
