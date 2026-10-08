"""Translate the texts of the admin console into Arabic, Russian and German.

    cd backend
    AI_PROVIDER=gemini python -m app.seed.translate_admin_ui

Reads every ta('...') text of frontend/src/pages/Admin*.tsx (plus the enum words the console shows), translates the ones that have no entry yet
(resumable), checks them, stores them in app/seed/admin_ui_translations.json (hand it to a native speaker to polish) and regenerates
frontend/src/i18n/adminTable.ts, which the web app imports.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from app.ai import router as llm
from app.ai.providers import ChatMessage

ROOT = Path(__file__).resolve().parents[3]
PAGES = [ROOT / "frontend/src/pages/Admin.tsx", ROOT / "frontend/src/pages/AdminContent.tsx", ROOT / "frontend/src/pages/AdminFeedback.tsx"]
JSON_PATH = Path(__file__).resolve().parent / "admin_ui_translations.json"
TS_PATH = ROOT / "frontend/src/i18n/adminTable.ts"
LANGS = {"ar": "Arabic (Modern Standard Arabic)", "ru": "Russian", "de": "German"}
ORDER = ["ar", "ru", "de"]
BS = chr(92)

ENUMS = [
    "draft", "pending_review", "validated", "approved", "rejected", "student", "editor", "admin", "pending", "open", "contacted", "payment_pending", "cancelled", "all",
    "guideline", "systematic_review", "rct", "textbook", "educational", "drug_label", "other", "history", "examination", "communication", "counseling", "diagnosis", "emergency", "management",
    "seed", "ai", "manual", "upload", "import", "default", "simulated", "admin_manual", "pubmed", "europepmc", "openalex", "who_iris", "web",
    "users", "active (7d)", "new (7d)", "thumbs up", "thumbs down",
    "assistant messages", "source verified messages", "question attempts", "question accuracy", "research runs", "case attempts", "osce attempts", "citations",
    "questions by status", "cases", "osce stations", "sources", "documents", "drugs", "active", "expired", "canceled", "trialing", "past due", "ready", "processing", "failed",
    "complaint", "bug", "suggestion", "praise", "new", "in_progress", "fixed", "declined", "planned", "done", "improvement", "fix", "feature",
    "private", "public", "global", "trusted", "untrusted", "observational", "case_report", "review", "meta_analysis", "clinical_trial", "stripe", "telegram", "whatsapp", "yes", "no",
]

GLOSSARY = (
    "Glossary (use consistently): question bank = банк вопросов / Fragenbank / بنك الأسئلة; pending_review = awaiting review (на проверке / zur Prüfung / بانتظار المراجعة); "
    "approve/reject = одобрить/отклонить / freigeben/ablehnen / اعتماد/رفض; draft = черновик / Entwurf / مسودة; knowledge base = база знаний / Wissensbasis / قاعدة المعرفة; "
    "AI = ИИ / KI / الذكاء الاصطناعي; station (OSCE) = станция / Station / محطة; checklist = чек-лист / Checkliste / قائمة التحقق; subscription = подписка / Abonnement / اشتراك."
)


def literals() -> list[str]:
    out: list[str] = []
    pat = re.compile(r"\bta\('((?:[^'" + BS + BS + r"]|" + BS + BS + r".)*)'")
    for p in PAGES:
        for m in pat.finditer(p.read_text(encoding="utf-8")):
            out.append(m.group(1).replace(BS + "'", "'").replace(BS + BS, BS))
    return list(dict.fromkeys(out + ENUMS))


def placeholders(s: str) -> list[str]:
    return sorted(re.findall(r"\{[a-zA-Z]+\}", s))


def good(src: str, dst: str | None, lang: str) -> bool:
    if not dst or not dst.strip():
        return False
    if placeholders(src) != placeholders(dst):
        return False
    words = re.findall(r"[A-Za-z]{3,}", re.sub(r"\{[a-zA-Z]+\}|[A-Z][A-Z0-9_]{3,}", " ", src))
    if lang == "ru" and len(words) >= 1 and not re.search(r"[Ѐ-ӿ]", dst):
        return False
    if lang == "ar" and len(words) >= 1 and not re.search(r"[؀-ۿ]", dst):
        return False
    return True


def call(texts: list[str], lang: str) -> list[str | None]:
    system = (
        f"You translate the interface of a medical-education admin console from English into {LANGS[lang]}. {GLOSSARY}\n"
        "Rules: keep placeholders like {name} or {n} exactly; keep technical identifiers (MANUAL_BILLING_TELEGRAM_URL, API, PDF, DOCX, XLSX, CSV, URL, PMID, DOI, IP, OSCE, E, A-D) unchanged; "
        "keep button labels short (imperative); keep leading/trailing punctuation or spaces exactly as given (for example a trailing ' (' or ':'); "
        'a string that is a single enum word (like "approved") is a status label: translate it as a short adjective or noun. '
        'Return ONLY a JSON object {"t": [...]} with exactly one translation per input item, in order.'
    )
    data, _ = llm.complete_json("reasoning", [ChatMessage("user", json.dumps({"items": texts}, ensure_ascii=False))], system=system, max_tokens=8000)
    items = data.get("t") if isinstance(data, dict) else None
    if not isinstance(items, list) or len(items) != len(texts):
        return [None] * len(texts)
    return [x if isinstance(x, str) else None for x in items]


def write_ts(table: dict[str, dict[str, str]]) -> None:
    lines = [
        "// generated by `python -m app.seed.translate_admin_ui` from backend/app/seed/admin_ui_translations.json: edit the JSON, not this file",
        "// each row is [العربية, Русский, Deutsch] for the English text",
        "export const ADMIN_TABLE: Record<string, readonly [string, string, string]> = {",
    ]
    for en, row in table.items():
        if all(row.get(lang) for lang in ORDER):
            lines.append(f"  {json.dumps(en, ensure_ascii=False)}: [{', '.join(json.dumps(row[lang], ensure_ascii=False) for lang in ORDER)}],")
    lines.append("}")
    TS_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    table: dict[str, dict[str, str]] = json.loads(JSON_PATH.read_text(encoding="utf-8")) if JSON_PATH.exists() else {}
    want = literals()
    failed = 0
    for lang in ORDER:
        todo = [t for t in want if not table.get(t, {}).get(lang)]
        print(f"[{lang}] {len(todo)} to translate")
        for i in range(0, len(todo), 40):
            chunk = todo[i : i + 40]
            got = call(chunk, lang)
            for src, dst in zip(chunk, got):
                if good(src, dst, lang):
                    table.setdefault(src, {})[lang] = dst.strip() if not (src.endswith(" ") or src.startswith(" ")) else dst  # type: ignore[union-attr]
                else:
                    failed += 1
            JSON_PATH.write_text(json.dumps(table, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"[{lang}] {min(i + 40, len(todo))}/{len(todo)}", flush=True)
    write_ts(table)
    missing = [t for t in want if not all(table.get(t, {}).get(lang) for lang in ORDER)]
    print(f"done: {len(want) - len(missing)}/{len(want)} texts fully translated; {len(missing)} missing -> shown in English", missing[:10])
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
