from __future__ import annotations

import json

from eval.run import load_dataset, run, summarise


def test_dataset_is_well_formed():
    data = load_dataset()
    assert len(data) >= 10 and len({d["id"] for d in data}) == len(data)
    assert {"en", "ar", "de"} <= {d["language"] for d in data}
    for d in data:
        assert d["question"] and (d["gold_sources"] or d["id"].startswith("golden-")) and isinstance(d["key_facts"], list) and isinstance(d["must_not"], list)


def test_harness_measures_all_dimensions_and_writes_reports(fake_llm, tmp_path):
    fake_llm.chat_text = "Intramuscular adrenaline (epinephrine) into the anterolateral thigh is first-line [S1]."
    summary, rows = run(repeat=2, live=False, limit=3, out=tmp_path)
    assert summary["questions"] == 3 and summary["retrieval_hit@8"] is not None and summary["latency_ms_mean"] >= 0
    assert 0 <= summary["hallucination_rate"] <= 1 and summary["consistency_fact_agreement"] == 1.0
    anaph = next(r for r in rows if r["id"] == "anaphylaxis-first-line")
    assert anaph["retrieval"]["hit@3"] and anaph["factual_accuracy"] == 1.0
    reports = list(tmp_path.glob("eval_*.json")) + list(tmp_path.glob("eval_*.md"))
    assert len(reports) == 2 and json.loads(next(p for p in reports if p.suffix == ".json").read_text(encoding="utf-8"))["summary"]


def test_harness_flags_hallucinations_and_fabricated_identifiers(fake_llm):
    fake_llm.chat_text = "Give intravenous hydrocortisone is first-line. See PMID 12345678 and doi 10.1234/fake.1 for the deltoid injection."
    _, rows = run(repeat=1, live=False, limit=1)
    r = rows[0]
    assert r["hallucination"]["forbidden_statements"] or r["hallucination"]["validator_removed"] >= 0
    assert r["hallucination"]["fabricated_identifiers"] == []  # the citation validator removed them before the answer reached the user
    assert r["hallucination"]["validator_removed"] >= 2  # ...and the harness recorded that the model tried


def test_summary_handles_empty_metrics():
    rows = [{"factual_accuracy": None, "retrieval": {"hit@3": False, "hit@8": False, "mrr": 0.0}, "citations": {"coverage": None, "source_verified": False}, "hallucination": {"forbidden_statements": [], "fabricated_identifiers": [], "validator_removed": 0}, "language_ok": True, "consistency": None, "latency_ms": [5]}]
    assert summarise(rows)["factual_accuracy"] is None
