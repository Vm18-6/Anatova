"""Deterministic test doubles. FakeLLM is only ever used by the test-suite (never by the running application)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

from app.ai.providers import ChatMessage, LLMResult, Provider


class FakeLLM(Provider):
    name = "ollama"  # registered in place of the Ollama provider
    supports_embeddings = False

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.fail = False
        self.chat_text: str | None = None
        self.conflict = False
        self.mcq_solver_key: str | None = None  # what the blind-solver answers
        self.mcq_payload: dict | None = None

    def configured(self) -> bool:
        return True

    def list_models(self) -> list[dict]:
        return [{"id": "fake-small", "methods": [], "created": None, "size": 1}, {"id": "fake-large", "methods": [], "created": None, "size": 5}]

    # ------------------------------------------------------------------ behaviour
    def _respond(self, system: str, messages: list[ChatMessage], json_mode: bool) -> str:
        last = messages[-1].content if messages else ""
        s = system.lower()
        if "retrieval planner" in s:
            q = re.search(r"User question \(\w+\): (.*)", last)
            question = q.group(1).strip() if q else last
            return json.dumps({"needs_research": True, "intent": "explain", "english_query": question, "search_queries": [question, question.split()[0] if question else ""], "pubmed_query": question, "topics": [], "complexity": "standard"})
        if "medical translator" in s:
            targets = re.findall(r'"(\w\w)": <', last)
            query = last.split("Query:", 1)[-1].strip()
            return json.dumps({t: f"[{t}] {query}" for t in targets})
        if "retrieval judge" in s:
            n = len(re.findall(r"^\[\d+\]", last, re.M))
            return json.dumps({"scores": [{"i": i, "s": 3 - min(i, 3)} for i in range(n)]})
        if "compare medical sources" in s:
            if self.conflict:
                ids = sorted({int(x) for x in re.findall(r"\[S(\d+)\]", last)})[:2]
                return json.dumps({"conflicts": [{"topic": "Threshold", "positions": [{"source": ids[0], "stance": "recommends A"}, {"source": ids[1], "stance": "recommends B"}, {"source": 99, "stance": "ghost"}], "explanation": "Sources differ."}]})
            return json.dumps({"conflicts": []})
        if "medical question-bank reviewer" in s:
            return json.dumps({"one_best_answer": True, "unambiguous": True, "explanation_accurate": True, "distractors_plausible": True, "options_consistent": True, "supported_by_reference_material": True, "issues": []})
        if "expert medical examiner" in s:
            key = self.mcq_solver_key or re.search(r"Keyed answer: (\w)", last)
            return json.dumps({"answer": key if isinstance(key, str) else "A", "confidence": 0.9})
        if "single-best-answer" in s and "write" in s:
            return json.dumps(self.mcq_payload or _default_mcq(last))
        if "flashcards" in s:
            return json.dumps({"cards": [{"front": "First-line treatment of anaphylaxis?", "back": "Intramuscular adrenaline (epinephrine)"}, {"front": "Site of IM adrenaline injection?", "back": "Anterolateral thigh"}]})
        if "create an osce station" in last.lower():
            return json.dumps(_default_station())
        if "osce examiner" in s and json_mode:
            ids = re.findall(r"^(c\d+):", last, re.M)
            return json.dumps({"results": {i: True for i in ids}})
        if "supportive osce examiner" in s:
            return "Good structure overall; remember to summarise."
        if "role-playing a patient" in s:
            facts = last.split("FACTS TO REVEAL:")[-1].split("Reply as the patient")[0]
            lines = [l.lstrip("- ").strip() for l in facts.strip().splitlines() if l.strip()]
            return " ".join(lines) or "I don't know."
        if "clinical educator" in s:
            return json.dumps({"patient": {"age": 30}})
        if "case tutoring" in s or "clinical-case tutor" in s:
            return "What findings so far point toward a particular organ system? Consider what you have not yet asked."
        if self.chat_text is not None:
            return self.chat_text
        # default: cite whatever sources are present, plus deliberate fabrications for the validator to strip
        markers = sorted({int(x) for x in re.findall(r'<source id="S(\d+)">', last)})
        if markers:
            cite = "".join(f"[S{m}]" for m in markers[:2])
            return f"## Answer\nThe evidence in the retrieved sources supports the stated approach {cite}. This is an important educational point for learners today. Another claim cites a fake source [S99] and a fabricated DOI 10.9999/fake.123 and https://evil.example/paper and PMID 99999999 (Smith et al., 2001)."
        return "General educational answer without retrieved sources."

    # ------------------------------------------------------------------ Provider API
    def generate(self, model, messages, *, system="", temperature=0.3, max_tokens=None, json_mode=False) -> LLMResult:
        self.calls.append({"system": system, "messages": [m.content for m in messages], "json": json_mode, "model": model})
        if self.fail:
            from app.ai.providers import ProviderUnavailable

            raise ProviderUnavailable("ollama", "simulated outage")
        return LLMResult(self._respond(system, messages, json_mode), "ollama", model, 5)

    def stream(self, model, messages, *, system="", temperature=0.3, max_tokens=None) -> Iterator[str]:
        self.calls.append({"system": system, "messages": [m.content for m in messages], "json": False, "model": model, "stream": True})
        if self.fail:
            from app.ai.providers import ProviderUnavailable

            raise ProviderUnavailable("ollama", "simulated outage")
        text = self._respond(system, messages, False)
        for part in re.findall(r"\S+\s*", text):
            yield part


def _default_mcq(prompt: str) -> dict:
    return {
        "questions": [
            {
                "stem": "A 45-year-old man presents with sudden severe tearing chest pain radiating to the back and unequal arm blood pressures. What is the most likely diagnosis?",
                "options": [{"key": k, "text": t} for k, t in zip("ABCDE", ["Aortic dissection", "Myocardial infarction", "Pulmonary embolism", "Oesophageal spasm", "Pericarditis"])],
                "correct_key": "A",
                "explanation": "Tearing pain radiating to the back with a blood pressure differential between arms is characteristic of aortic dissection, whereas the alternatives lack this combination of features.",
                "difficulty": 3, "specialty": "Cardiology", "source_markers": [1],
            }
        ]
    }


def _default_station() -> dict:
    return {
        "title": "Headache - focused history", "specialty": "Neurology", "duration_min": 8,
        "candidate_instructions": "Take a focused history from Ms Lee, 32, who has a headache.",
        "patient_state": {
            "persona": {"name": "Ms Lee", "age": 32, "sex": "female", "occupation": "teacher", "demeanor": "worried"},
            "opening": "Doctor, I have had this headache for two days.",
            "default_reply": "I'm not sure.",
            "facts": [
                {"id": "f1", "topic": "onset", "keywords": ["when", "start", "onset"], "reveal": "It started suddenly two days ago."},
                {"id": "f2", "topic": "red-flags", "keywords": ["fever", "neck", "vision"], "reveal": "No fever, no stiff neck."},
            ],
        },
        "checklist": [
            {"id": "c1", "domain": "history", "text": "Establishes onset", "points": 1, "topic": "onset"},
            {"id": "c2", "domain": "history", "text": "Screens for red flags", "points": 2, "topic": "red-flags", "critical": True},
        ],
        "common_mistakes": ["Not asking about red flags"], "model_approach": "Open question, then SOCRATES and red flags.",
    }
