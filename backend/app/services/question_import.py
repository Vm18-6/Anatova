"""Bulk question import from Excel (.xlsx) or CSV, with a dry-run preview, and the downloadable template.

One row = one single-best-answer question. Every row is validated with the same deterministic checks as a question created
by hand (`questions.validate_structure`); nothing is written unless the whole request is a real import (dry_run=False), and
then only the valid, non-duplicate rows are created.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Exam, Question, QuestionExam, Subject, Topic
from app.services import questions as q_svc

MAX_ROWS = 2000
LANGS = ("en", "ar", "ru", "de")
OPTION_COLS = ("option_a", "option_b", "option_c", "option_d", "option_e")

# canonical key -> (template header, accepted aliases). Headers are matched case-insensitively, ignoring spaces/punctuation.
COLUMNS: dict[str, tuple[str, tuple[str, ...]]] = {
    "stem": ("Question", ("stem", "question text", "السؤال", "вопрос")),
    "option_a": ("Option A", ("a", "الاختيار أ", "вариант а")),
    "option_b": ("Option B", ("b", "الاختيار ب", "вариант б")),
    "option_c": ("Option C", ("c", "الاختيار ج", "вариант в")),
    "option_d": ("Option D", ("d", "الاختيار د", "вариант г")),
    "option_e": ("Option E", ("e", "الاختيار هـ", "вариант д")),
    "correct": ("Correct (A-E)", ("correct", "answer", "correct answer", "key", "الإجابة", "الاجابة الصحيحة", "ответ")),
    "explanation": ("Explanation", ("الشرح", "объяснение")),
    "difficulty": ("Difficulty (1-5)", ("difficulty", "level", "الصعوبة", "сложность")),
    "subject": ("Subject", ("المادة", "предмет")),
    "topic": ("Topic", ("الموضوع", "тема")),
    "language": ("Language (en/ar/ru/de)", ("language", "lang", "اللغة", "язык")),
    "specialty": ("Specialty", ("التخصص", "специальность")),
    "reference": ("Reference", ("source", "references", "المرجع", "источник")),
    "exams": ("Exam codes", ("exams", "exam", "الامتحانات", "экзамены")),
}


def _key(s: object) -> str:
    return re.sub(r"[\s_\-().,/]+", "", str(s or "")).lower()


_HEADER_INDEX = {_key(alias): canon for canon, (label, aliases) in COLUMNS.items() for alias in (canon, label, *aliases)}


def _cell(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def read_rows(content: bytes, filename: str) -> tuple[list[tuple[int, dict]], list[str]]:
    """Returns ([(sheet row number, {canonical column: text})], file-level problems)."""
    name = filename.lower()
    if name.endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        grid = list(csv.reader(io.StringIO(text)))
    elif name.endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception:  # noqa: BLE001 - any parser failure is a bad upload, not a server error
            return [], ["The file could not be read as an Excel workbook (.xlsx)."]
        ws = wb["Questions"] if "Questions" in wb.sheetnames else wb.worksheets[0]
        grid = [[_cell(c) for c in row] for row in ws.iter_rows(values_only=True)]
        wb.close()
    else:
        return [], ["Upload an Excel (.xlsx) or CSV file."]
    if not grid:
        return [], ["The file is empty."]
    header = [_HEADER_INDEX.get(_key(h)) for h in grid[0]]
    missing = [COLUMNS[c][0] for c in ("stem", "option_a", "option_b", "option_c", "option_d", "correct", "explanation") if c not in header]
    if missing:
        return [], [f"Missing column(s): {', '.join(missing)}. Use the template's header row."]
    rows = []
    for n, raw in enumerate(grid[1:], start=2):
        rec = {col: _cell(raw[i]) for i, col in enumerate(header) if col and i < len(raw)}
        if any(rec.values()):
            rows.append((n, rec))
    if len(rows) > MAX_ROWS:
        return [], [f"Too many rows ({len(rows)}); import at most {MAX_ROWS} per file."]
    return rows, []


def detect_language(text: str) -> str:
    if re.search(r"[؀-ۿ]", text):
        return "ar"
    if re.search(r"[Ѐ-ӿ]", text):
        return "ru"
    if re.search(r"[äöüßÄÖÜ]", text):
        return "de"
    return "en"


def _norm_stem(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


@dataclass
class _Lookups:
    subjects: dict[str, Subject] = field(default_factory=dict)  # by slug / name / translated name (normalised)
    topics: dict[tuple[str, str], Topic] = field(default_factory=dict)  # (subject id, normalised name or slug)
    exams: dict[str, Exam] = field(default_factory=dict)
    stems: set[tuple[str, str]] = field(default_factory=set)  # (language, normalised stem) already in the bank

    @classmethod
    def load(cls, db: Session) -> _Lookups:
        lk = cls()
        for s in db.scalars(select(Subject)):
            names = [s.slug, s.name, *[(t or {}).get("name", "") for t in (s.translations or {}).values()]]
            for n in names:
                if n:
                    lk.subjects.setdefault(_key(n), s)
        for t in db.scalars(select(Topic)):
            lk.topics[(t.subject_id, _key(t.name))] = t
            lk.topics.setdefault((t.subject_id, _key(t.slug)), t)
        lk.exams = {e.code.lower(): e for e in db.scalars(select(Exam))}
        lk.stems = {(lang, _norm_stem(stem)) for lang, stem in db.execute(select(Question.language, Question.stem))}
        return lk


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s or "topic")[:90]


def _parse_row(rec: dict, lk: _Lookups, seen: set[tuple[str, str]]) -> tuple[dict | None, list[str], list[str]]:
    """-> (question data or None, blocking issues, warnings)."""
    issues: list[str] = []
    warns: list[str] = []
    texts = [rec.get(c, "") for c in OPTION_COLS]
    while texts and not texts[-1]:
        texts.pop()
    if any(not t for t in texts):
        issues.append("Options must be filled in order (A, B, C, D, then optional E) with no gaps.")
    options = [{"key": q_svc.KEYS[i], "text": t} for i, t in enumerate(texts) if t]
    correct = rec.get("correct", "").strip().upper()
    if correct in ("1", "2", "3", "4", "5"):
        correct = q_svc.KEYS[int(correct) - 1]
    correct = {"А": "A", "Б": "B", "В": "C", "Г": "D", "Д": "E", "أ": "A", "ب": "B", "ج": "C", "د": "D", "هـ": "E", "ه": "E"}.get(correct, correct)[:1]
    diff_raw = rec.get("difficulty", "") or "3"
    try:
        difficulty = int(float(diff_raw))
    except ValueError:
        difficulty = 0
    stem = rec.get("stem", "")
    language = (rec.get("language", "") or detect_language(stem)).lower()[:2]
    if language not in LANGS:
        issues.append(f"Language must be one of {', '.join(LANGS)}.")
    data = {"stem": stem, "options": options, "correct_key": correct, "explanation": rec.get("explanation", ""), "difficulty": difficulty}
    s_issues, s_warns = q_svc.validate_structure(data)
    issues += s_issues
    warns += s_warns

    subject = topic = None
    new_topic = ""
    if rec.get("subject"):
        subject = lk.subjects.get(_key(rec["subject"]))
        if not subject:
            issues.append(f"Unknown subject '{rec['subject']}' (see the Subjects sheet of the template).")
    if rec.get("topic"):
        if not rec.get("subject"):
            issues.append("A topic needs its subject in the same row.")
        elif subject:
            topic = lk.topics.get((subject.id, _key(rec["topic"])))
            if not topic:
                new_topic = rec["topic"][:160]
                warns.append(f"New topic '{new_topic}' will be created under {subject.name}.")
    exam_codes = [c.strip().lower() for c in re.split(r"[,;]", rec.get("exams", "")) if c.strip()]
    unknown = [c for c in exam_codes if c not in lk.exams]
    if unknown:
        warns.append(f"Unknown exam code(s) ignored: {', '.join(unknown)}.")

    dup_key = (language, _norm_stem(stem))
    if stem and dup_key in lk.stems:
        issues.append("Duplicate: this question is already in the bank.")
    elif stem and dup_key in seen:
        issues.append("Duplicate of an earlier row in this file.")
    if issues:
        return None, issues, warns
    seen.add(dup_key)
    ref = rec.get("reference", "")
    references = [{"title": ref, "url": ref} if re.match(r"https?://", ref) else {"title": ref}] if ref else []
    return {
        **data, "language": language, "specialty": rec.get("specialty", "")[:80], "references": references,
        "subject_id": subject.id if subject else None, "topic_id": topic.id if topic else None,
        "_new_topic": new_topic, "_exam_ids": [lk.exams[c].id for c in exam_codes if c in lk.exams],
    }, [], warns


def import_questions(db: Session, *, content: bytes, filename: str, status: str, created_by: str, dry_run: bool) -> dict:
    rows, problems = read_rows(content, filename)
    if problems:
        return {"ok": False, "problems": problems, "total": 0, "valid": 0, "created": 0, "rows": []}
    lk = _Lookups.load(db)
    seen: set[tuple[str, str]] = set()
    report, valid = [], []
    for n, rec in rows:
        data, issues, warns = _parse_row(rec, lk, seen)
        report.append({"row": n, "ok": data is not None, "stem": rec.get("stem", "")[:140], "language": data["language"] if data else "", "issues": issues, "warnings": warns})
        if data:
            valid.append(data)
    created = 0
    if not dry_run and valid:
        new_topics: dict[tuple[str, str], Topic] = {}
        source = f"Imported from {filename}"[:200]
        for d in valid:
            if d["_new_topic"] and d["subject_id"]:
                k = (d["subject_id"], _key(d["_new_topic"]))
                if k not in new_topics:
                    new_topics[k] = Topic(subject_id=d["subject_id"], name=d["_new_topic"], slug=_slug(d["_new_topic"]), specialty=d["specialty"])
                    db.add(new_topics[k])
                    db.flush()
                d["topic_id"] = new_topics[k].id
            exam_ids = d.pop("_exam_ids")
            d.pop("_new_topic")
            q = Question(**d, source=source, status=status, origin="admin", created_by=created_by,
                         validation={"structure_issues": [], "warnings": [], "llm_checked": False, "by": "import"})
            db.add(q)
            db.flush()
            for eid in exam_ids:
                db.add(QuestionExam(question_id=q.id, exam_id=eid))
            created += 1
        db.commit()
    return {"ok": True, "problems": [], "total": len(rows), "valid": len(valid), "created": created, "rows": report}


# ----------------------------------------------------------------------------- template

INSTRUCTIONS = [
    ("ANATOVA - question import / استيراد الأسئلة", ""),
    ("", ""),
    ("One row = one question. Keep the header row of the Questions sheet.", "كل صف = سؤال واحد. لا تغيّر صف العناوين في ورقة Questions."),
    ("Required: Question, Option A-D, Correct (A-E), Explanation.", "مطلوب: السؤال، الاختيارات من A إلى D، الإجابة الصحيحة، الشرح."),
    ("Option E is optional. Exactly one correct answer.", "الاختيار E اختياري. إجابة صحيحة واحدة فقط."),
    ("Question: at least 30 characters. Explanation: at least 40 characters.", "السؤال 30 حرف على الأقل، والشرح 40 حرف على الأقل."),
    ("Difficulty 1 (easy) to 5 (very hard); empty = 3.", "الصعوبة من 1 (سهل) إلى 5 (صعب جداً)؛ لو فاضية = 3."),
    ("Language en / ar / ru / de; empty = detected from the question text.", "اللغة en / ar / ru / de؛ لو فاضية بتتعرف من نص السؤال."),
    ("Subject: a name or slug from the Subjects sheet. Topic: existing or new (created automatically).", "المادة: اسم أو slug من ورقة Subjects. الموضوع: موجود أو جديد (بيتعمل تلقائياً)."),
    ("Reference: a URL or a citation (optional). Exam codes: comma-separated (optional).", "المرجع: لينك أو اسم مرجع (اختياري). أكواد الامتحانات مفصولة بفاصلة (اختياري)."),
    ("Upload it in Admin > Content review > Import from Excel: you get a preview with every problem before anything is saved.", "ارفعه من الأدمن > مراجعة المحتوى > استيراد من Excel: هتشوف معاينة بكل الأخطاء قبل ما يتحفظ أي حاجة."),
    ("Delete the two example rows before importing.", "امسح الصفين اللي فيهم أمثلة قبل الاستيراد."),
]

EXAMPLES = [
    ["A 58-year-old man has 40 minutes of crushing central chest pain. His ECG shows ST elevation in leads II, III and aVF. Which artery is most likely occluded?",
     "Left anterior descending artery", "Left circumflex artery", "Right coronary artery", "Left main coronary artery", "First diagonal branch", "C",
     "ST elevation in II, III and aVF indicates an inferior infarct; in most people the inferior wall is supplied by the right coronary artery.", 2, "", "", "en", "Cardiology", "", ""],
    ["مريض عمره 25 سنة عنده أزمة ربو حادة مع ضيق شديد في التنفس وتشبع الأكسجين 89٪. ما هو العلاج الأولي الأنسب؟",
     "سالبيوتامول بالبخار مع أكسجين", "مضاد حيوي وريدي", "مضاد هيستامين بالفم", "مدر للبول وريدي", "", "A",
     "العلاج الأولي لأزمة الربو الحادة هو موسّع الشعب قصير المفعول بالبخار مع الأكسجين، ثم الكورتيزون. المضادات الحيوية لا تُعطى إلا مع دليل على عدوى بكتيرية.", 2, "", "", "ar", "Pulmonology", "", ""],
]


def build_template(db: Session) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Questions"
    ws.append([label for label, _ in COLUMNS.values()])
    for row in EXAMPLES:
        ws.append(row)
    head_fill = PatternFill("solid", fgColor="1F4E79")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(wrap_text=True, vertical="center")
    widths = {"A": 70, "B": 28, "C": 28, "D": 28, "E": 28, "F": 28, "G": 12, "H": 70, "I": 12, "J": 22, "K": 26, "L": 14, "M": 18, "N": 30, "O": 18}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    for rng, formula in (("G2:G2001", '"A,B,C,D,E"'), ("I2:I2001", '"1,2,3,4,5"'), ("L2:L2001", '"en,ar,ru,de"')):
        dv = DataValidation(type="list", formula1=formula, allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(rng)

    subj = wb.create_sheet("Subjects")
    subj.append(["Subject (use in the Subject column)", "Slug", "Existing topics"])
    for c in subj[1]:
        c.font = Font(bold=True)
    for s in db.scalars(select(Subject).order_by(Subject.sort_order, Subject.name)):
        topics = ", ".join(t.name for t in db.scalars(select(Topic).where(Topic.subject_id == s.id).order_by(Topic.name)))
        subj.append([s.name, s.slug, topics])
    subj.column_dimensions["A"].width = 34
    subj.column_dimensions["B"].width = 26
    subj.column_dimensions["C"].width = 100

    ins = wb.create_sheet("Instructions")
    for en, ar in INSTRUCTIONS:
        ins.append([en, ar])
    ins["A1"].font = Font(bold=True, size=14)
    ins.column_dimensions["A"].width = 95
    ins.column_dimensions["B"].width = 95
    for c in ins["B"]:
        c.alignment = Alignment(horizontal="right")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
