"""Multilingual medical sources: registry, ranking, tokenization, connectors, query planning, de-duplication, provenance, importer."""

from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import delete, select

from app.ai.prompts import detect_language
from app.core import ssrf
from app.core.config import settings
from app.db import session as dbsession
from app.db.models import CacheEntry, Citation, Document, MedicalSource
from app.rag import ingest as rag_ingest
from app.rag import textproc
from app.rag.retrieval import hybrid_search
from app.research import connectors, literature
from app.research.engine import ResearchOptions, run_research
from app.research.literature import LiteratureRecord, iso1
from app.research.multilingual import build_variants, dedupe_records, title_key
from app.research.source_ranking import (
    RANK_WEIGHTS, classify_domain, classify_evidence, language_relevance, publication_quality, rank_source, source_prior,
)
from app.research.source_registry import classify_source, trusted_domains


# ----------------------------------------------------------------------------- source registry


@pytest.mark.parametrize(
    "url,tier,kind,country",
    [
        ("https://register.awmf.org/de/leitlinien/detail/088-001", 1, "guideline_body", "DE"),
        ("https://www.rki.de/DE/Content/InfAZ/A.html", 1, "government", "DE"),
        ("https://www.bfarm.de/DE/Arzneimittel", 1, "regulator", "DE"),
        ("https://www.leitlinien.de/themen/diabetes", 1, "guideline_body", "DE"),
        ("https://www.aerzteblatt.de/archiv/1", 2, "journal", "DE"),
        ("https://www.uni-heidelberg.de/de/medizin", 3, "university", "DE"),
        ("https://cr.minzdrav.gov.ru/recomend/1", 1, "guideline_body", "RU"),
        ("https://minzdrav.gov.ru/documents", 1, "government", "RU"),
        ("https://roszdravnadzor.gov.ru/", 1, "regulator", "RU"),
        ("https://cardioweb.ru/klinicheskie-rekomendatsii", 2, "society", "RU"),
        ("https://cyberleninka.ru/article/n/1", 3, "aggregator", "RU"),
        ("https://emro.who.int/ar/index.html", 1, "government", ""),
        ("https://www.moh.gov.sa/Pages/Default.aspx", 1, "government", "SA"),
        ("https://www.sfda.gov.sa/ar", 1, "regulator", "SA"),
        ("https://www.mohp.gov.eg/", 1, "government", "EG"),
        ("https://www.kau.edu.sa/", 3, "university", ""),
        ("https://www.webteb.com/diseases", 4, "consumer", ""),
    ],
)
def test_registry_classifies_german_russian_and_arabic_institutions(url, tier, kind, country):
    c = classify_source(url)
    assert (c.tier, c.kind) == (tier, kind)
    if country:
        assert c.country == country


def test_language_alone_never_confers_authority():
    # an unknown medical-looking site in any language stays tier 5 and untrusted
    for url in ("https://gesundheit-tipps-blog.example.de/a", "https://medportal-example.ru/a", "https://ar-health-tips.example.com/a"):
        c = classify_source(url)
        assert c.tier == 5 and not c.matched
    assert classify_domain("https://random.example.org/x")[0] == 5


def test_most_specific_rule_wins():
    assert classify_source("https://cr.minzdrav.gov.ru/x").kind == "guideline_body"  # not the generic ministry rule
    assert classify_source("https://iris.who.int/handle/10665/1").kind == "database"
    assert classify_source("https://www.who.int/publications").kind == "government"


def test_trusted_domains_for_web_search_are_language_specific_and_tiered():
    de, ru, ar = trusted_domains("de", 2), trusted_domains("ru", 2), trusted_domains("ar", 2)
    assert "awmf.org" in de and "rki.de" in de and "minzdrav.gov.ru" not in de
    assert "cr.minzdrav.gov.ru" in ru and "cardioweb.ru" in ru
    assert "moh.gov.sa" in ar and "emro.who.int" in ar
    assert all(classify_source(d).tier <= 2 for d in de + ru + ar)
    assert "webteb.com" not in ar  # consumer portals are never offered as trusted search domains
    assert "awmf.org" in literature.trusted_search_domains("de") and "who.int" in literature.trusted_search_domains("de")


# ----------------------------------------------------------------------------- ranking


def test_rank_weights_are_explicit_and_sum_to_one():
    assert sum(RANK_WEIGHTS.values()) == pytest.approx(1.0)
    assert set(RANK_WEIGHTS) == {"authority", "evidence", "recency", "relevance", "language", "kind", "quality"}


def _rank(**kw):
    base = dict(authority=1.0, tier=1, evidence_type="guideline", published="2024", relevance=0.8, kind="guideline_body", doc_lang="en", user_lang="en", quality=0.75)
    base.update(kw)
    return rank_source(**base)


def test_authority_alone_does_not_decide_the_order():
    barely_relevant_guideline = _rank(relevance=0.0, published="1995")
    relevant_review = _rank(authority=0.85, tier=2, evidence_type="review", kind="journal", relevance=1.0, published="2025")
    assert relevant_review.total > barely_relevant_guideline.total


def test_low_authority_sources_cannot_outrank_guidelines_even_when_perfectly_relevant():
    guideline = _rank(relevance=0.4)
    blog = _rank(authority=0.15, tier=5, evidence_type="other", kind="other", relevance=1.0, quality=0.5, published="2026")
    consumer = _rank(authority=0.35, tier=4, evidence_type="educational", kind="consumer", relevance=1.0, published="2026")
    assert blog.capped and blog.total <= 0.40 and consumer.total <= 0.55
    assert guideline.total > blog.total and guideline.total > consumer.total


def test_language_relevance_prefers_user_language_but_keeps_english_evidence():
    assert language_relevance("de", "de") == 1.0
    assert language_relevance("en", "de") == 0.75
    assert language_relevance("ru", "de") == 0.45
    assert language_relevance("ru", "de", ["ru"]) == 0.8
    german_source = _rank(doc_lang="de", user_lang="de").total
    english_source = _rank(doc_lang="en", user_lang="de").total
    assert german_source > english_source > _rank(doc_lang="fr", user_lang="de").total


def test_publication_quality_signals():
    assert publication_quality(journal="The Lancet") == 1.0
    assert publication_quality(journal="Microcirculation") < 1.0  # substring must not match "Circulation"
    assert publication_quality(journal="medRxiv preprint server") == 0.25
    assert publication_quality(journal="Anything", retracted=True) == 0.0
    assert publication_quality(origin="pubmed") > publication_quality(origin="web")


def test_source_prior_excludes_relevance_and_is_capped_for_low_tiers():
    guideline = source_prior(authority=1.0, tier=1, evidence_type="guideline", published="2024", kind="guideline_body", quality=0.75)
    blog = source_prior(authority=0.15, tier=5, evidence_type="other", published="2026", kind="other", quality=0.5)
    assert guideline > 0.7 and blog <= 0.40


@pytest.mark.parametrize(
    "title,expected",
    [
        ("S3-Leitlinie Appendizitis", "guideline"), ("Klinische Empfehlungen: Bluthochdruck (Handlungsempfehlung)", "guideline"),
        ("Клинические рекомендации: артериальная гипертензия", "guideline"), ("Систематический обзор по лечению гипертонии", "systematic_review"),
        ("Метаанализ рандомизированных исследований", "meta_analysis"), ("إرشادات علاج السكري من النوع الثاني", "guideline"),
        ("مراجعة منهجية لعلاج ارتفاع الضغط", "systematic_review"), ("Randomisierte kontrollierte Studie zur Therapie", "rct"),
        ("Fallbericht: seltene Ursache von Bauchschmerzen", "case_report"),
    ],
)
def test_evidence_classification_understands_german_russian_and_arabic_titles(title, expected):
    assert classify_evidence([], title, "") == expected


# ----------------------------------------------------------------------------- multilingual tokenization and language detection


def test_arabic_normalisation_makes_inflected_forms_match():
    t = textproc.tokenize
    assert t("الزائدةُ الدوديّةُ", "ar") == t("زائدة دودية", "ar")  # diacritics and the article "ال" do not change the terms
    assert t("أعراض", "ar") == t("اعراض", "ar")  # alef variants
    assert t("مستشفى", "ar")  # words are kept; no crash on ى / ة
    assert t("التهاب الزائدة الدودية", "ar") and "ال" not in t("التهاب الزائدة الدودية", "ar")


def test_russian_stemming_is_consistent_between_noun_forms():
    t = textproc.tokenize
    assert t("аппендицит", "ru") == t("аппендицита", "ru") == t("аппендицитом", "ru")
    assert t("лечение гипертонии", "ru") == t("лечения гипертония", "ru")
    assert t("Ёлка", "ru") == t("Елка", "ru")


def test_german_folding_stemming_and_compound_splitting():
    t = textproc.tokenize
    assert t("Nierenerkrankung", "de") and "erkrank" in t("Nierenerkrankung", "de") and "nier" in t("Nierenerkrankung", "de")
    assert "blinddarm" in t("Blinddarmentzündung", "de") and "entzund" in t("Blinddarmentzündung", "de")
    assert t("Behandlung", "de") == t("Behandlungen", "de")
    assert t("Gefäße", "de") == t("Gefasse", "de")  # umlaut/eszett folding


def test_english_tokenization_is_unchanged():
    assert textproc.tokenize("the treatments of infections") == ["treatment", "infection"]


@pytest.mark.parametrize(
    "text,lang",
    [
        ("Therapie der akuten Appendizitis", "de"), ("Blutdruck bei Patienten mit Diabetes", "de"), ("Welche Nebenwirkungen hat Metformin?", "de"),
        ("أعراض التهاب الزائدة الدودية", "ar"), ("лечение гипертонии у взрослых", "ru"),
        ("What is the therapy of acute appendicitis?", None), ("how to die with dignity", None), ("acute patient management", None),
    ],
)
def test_language_detection_of_short_medical_queries(text, lang):
    assert detect_language(text) == lang


def test_iso_language_codes_from_pubmed_and_europepmc():
    assert (iso1("ger"), iso1("rus"), iso1("ara"), iso1("dut"), iso1("fre"), iso1("de"), iso1("")) == ("de", "ru", "ar", "nl", "fr", "de", "en")


# ----------------------------------------------------------------------------- retrieval across languages (lexical + filters)


def _ingest(db, title, text, lang, tier=1, kind="guideline_body"):
    src = MedicalSource(title=title, source_type="guideline", authority_tier=tier, authority_score=1.0, origin="import", language=lang, source_kind=kind, url=f"https://x.example/{abs(hash(title))}")
    db.add(src)
    db.flush()
    return rag_ingest.ingest_text(db, title=title, text=text, source=src, language=lang).document


def test_bm25_retrieval_and_language_filter_per_language(db):
    de = _ingest(db, "Leitlinie Appendizitis", "Die akute Appendizitis wird primär durch eine laparoskopische Appendektomie behandelt. Die Blinddarmentzündung erfordert rasches Handeln.", "de")
    ru = _ingest(db, "Клинические рекомендации Аппендицит", "Острый аппендицит лечится аппендэктомией. Лечение острого аппендицита у взрослых включает хирургическое вмешательство.", "ru")
    ar = _ingest(db, "إرشادات التهاب الزائدة الدودية", "يعالج التهاب الزائدة الدودية الحاد باستئصال الزائدة الدودية جراحيا. تشخيص التهاب الزائدة الدودية سريري.", "ar")
    for query, lang, doc in [("Therapie der Appendizitis", "de", de), ("лечение аппендицита", "ru", ru), ("علاج التهاب الزائدة الدودية", "ar", ar)]:
        top = hybrid_search(db, query, k=3, lang=lang, use_vector=False)
        assert top and top[0].document_id == doc.id, (query, [p.signals for p in top])
    only_ru = hybrid_search(db, "аппендицит", k=5, lang="ru", filters={"languages": ["ru"]}, use_vector=False)
    assert only_ru and all(p.signals["language"] == "ru" for p in only_ru)
    assert not hybrid_search(db, "аппендицит", k=5, lang="ru", filters={"languages": ["de"]}, use_vector=False)


def test_user_language_source_gets_a_higher_prior(db):
    d_de = _ingest(db, "Deutsche Quelle Hypertonie", "Arterielle Hypertonie: Diagnostik und Therapie des Bluthochdrucks bei Erwachsenen.", "de")
    d_en = _ingest(db, "English source hypertension", "Arterial hypertension: diagnosis and therapy of high blood pressure in adults, blood pressure.", "en")
    top = hybrid_search(db, "Hypertonie Therapie", k=6, lang="de", user_lang="de", use_vector=False)
    ids = [p.document_id for p in top]
    assert d_de.id in ids and (d_en.id not in ids or ids.index(d_de.id) < ids.index(d_en.id))


# ----------------------------------------------------------------------------- connectors: parsers and wire format


OPENALEX_JSON = {"results": [
    {"id": "https://openalex.org/W1", "title": "Артериальная гипертония: современные подходы", "language": "ru", "doi": "https://doi.org/10.15829/1560-4071-2006-4-45-50",
     "publication_date": "2006-04-01", "type": "article", "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/123456"}, "is_retracted": False, "updated_date": "2025-10-01T00:00:00",
     "primary_location": {"landing_page_url": "http://russjcardiol.elpub.ru/jour/article/view/1933", "source": {"display_name": "Russian Cardiology Journal", "type": "journal", "host_organization_name": "Russian Cardiology Society"}},
     "abstract_inverted_index": {"Артериальная": [0], "гипертония": [1], "является": [2], "ведущим": [3], "фактором": [4], "риска": [5], "сердечно-сосудистых": [6], "заболеваний": [7], "в": [8], "России": [9], "и": [10], "требует": [11], "длительного": [12], "лечения": [13]},
     "authorships": [{"author": {"display_name": "И. Иванов"}}]},
    {"id": "https://openalex.org/W2", "title": "A preprint about hypertension", "language": "en", "doi": "https://doi.org/10.1101/x", "type": "article",
     "primary_location": {"source": {"display_name": "medRxiv", "type": "repository"}}, "abstract_inverted_index": {"word": list(range(0, 40))}},
    {"id": "https://openalex.org/W3", "title": "Retracted work", "language": "en", "doi": "https://doi.org/10.1/r", "is_retracted": True, "abstract_inverted_index": {"w": list(range(0, 40))}},
    {"id": "https://openalex.org/W4", "title": "No abstract", "language": "en", "doi": "https://doi.org/10.1/na", "abstract_inverted_index": None},
]}

IRIS_JSON = {"_embedded": {"searchResult": {"_embedded": {"objects": [
    {"_embedded": {"indexableObject": {"metadata": {
        "dc.title": [{"value": "الوقاية من الداء السكري ومكافحته."}], "dc.description.abstract": [{"value": "يقدم هذا التقرير إرشادات منظمة الصحة العالمية للوقاية من الداء السكري ومكافحته على المستوى الوطني والمجتمعي."}],
        "dc.identifier.uri": [{"value": "https://iris.who.int/handle/10665/121395"}], "dc.language.iso": [{"value": "ar"}], "dc.date.issued": [{"value": "1994-12-31"}], "dc.type": [{"value": "Guidelines"}],
        "dc.contributor.corporateauthor": [{"value": "منظمة الصحة العالمية"}]}}}},
    {"_embedded": {"indexableObject": {"metadata": {"dc.title": [{"value": "No abstract document"}], "dc.identifier.uri": [{"value": "https://iris.who.int/handle/1"}]}}}},
]}}}}


def test_openalex_parser_rebuilds_abstract_and_skips_preprints_retractions_and_empty_abstracts():
    recs = connectors.parse_openalex(OPENALEX_JSON)
    assert len(recs) == 1
    r = recs[0]
    assert r.language == "ru" and r.doi == "10.15829/1560-4071-2006-4-45-50" and r.pmid == "123456" and r.origin == "openalex"
    assert r.abstract.startswith("Артериальная гипертония является") and r.journal == "Russian Cardiology Journal" and r.authors == ["И. Иванов"]
    assert r.updated_date == "2025-10-01" and r.url == "https://doi.org/10.15829/1560-4071-2006-4-45-50"


def test_who_iris_parser_keeps_arabic_document_with_abstract_only():
    recs = connectors.parse_who_iris(IRIS_JSON, "ar")
    assert len(recs) == 1 and recs[0].language == "ar" and recs[0].origin == "who_iris" and recs[0].publisher == "World Health Organization"
    assert recs[0].evidence_type == "guideline" and recs[0].url.endswith("/10665/121395")


@pytest.fixture
def multi_mock(monkeypatch):
    """Mock transport for every literature connector; records each request so tests can assert what was searched, in which language."""
    calls: list[httpx.Request] = []
    state = {"openalex_429": False}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        url = str(request.url)
        if "esearch.fcgi" in url:
            return httpx.Response(200, json={"esearchresult": {"idlist": ["71111111"]}})
        if "efetch.fcgi" in url:
            return httpx.Response(200, text=_pubmed_xml("71111111", "10.1000/shared.doi", "Acute appendicitis: guideline for treatment", "eng"))
        if "europepmc" in url:
            return httpx.Response(200, json={"resultList": {"result": [{
                "id": "555", "source": "MED", "pmid": "555", "doi": "10.5555/de.1", "title": "Therapie der akuten Appendizitis: eine Übersicht", "language": "ger", "authorString": "Müller A.",
                "journalInfo": {"journal": {"title": "Chirurg"}}, "pubYear": "2022", "firstPublicationDate": "2022-05-01", "firstIndexDate": "2022-05-10",
                "abstractText": "Die akute Appendizitis wird operativ oder konservativ mit Antibiotika behandelt.", "pubTypeList": {"pubType": ["Review"]}}]}})
        if "openalex.org" in url:
            if state["openalex_429"]:
                return httpx.Response(429, headers={"retry-after": "120"})
            return httpx.Response(200, json=OPENALEX_JSON)
        if "iris.who.int" in url:
            return httpx.Response(200, json=IRIS_JSON)
        return httpx.Response(404)

    monkeypatch.setattr(settings, "SEARCH_ENABLE_PUBMED", True)
    monkeypatch.setattr(settings, "SEARCH_ENABLE_EUROPEPMC", True)
    monkeypatch.setattr(settings, "SEARCH_ENABLE_OPENALEX", True)
    monkeypatch.setattr(settings, "SEARCH_ENABLE_WHO_IRIS", True)
    monkeypatch.setattr(literature.time, "sleep", lambda s: None)
    connectors.reset_breakers()
    with dbsession.SessionLocal() as s:  # search results are cached in the database; every test must hit the (mock) network
        s.execute(delete(CacheEntry))
        s.commit()
    literature.set_transport(httpx.MockTransport(handler))
    yield calls, state
    literature.set_transport(None)
    connectors.reset_breakers()


def _pubmed_xml(pmid, doi, title, lang):
    return f"""<?xml version="1.0"?><PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>{pmid}</PMID><Article><Journal><JournalIssue><PubDate><Year>2024</Year></PubDate></JournalIssue><Title>World J Emerg Surg</Title></Journal>
<ArticleTitle>{title}</ArticleTitle><Abstract><AbstractText>Laparoscopic appendectomy is the standard treatment of acute appendicitis; antibiotics are an alternative.</AbstractText></Abstract>
<AuthorList><Author><LastName>Di Saverio</LastName><Initials>S</Initials></Author></AuthorList><Language>{lang}</Language>
<PublicationTypeList><PublicationType>Practice Guideline</PublicationType></PublicationTypeList></Article></MedlineCitation>
<PubmedData><ArticleIdList><ArticleId IdType="doi">{doi}</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>"""


def test_language_filters_are_sent_to_pubmed_europepmc_openalex_and_iris(multi_mock, db):
    calls, _ = multi_mock
    literature.pubmed_search("Therapie Appendizitis", lang="de")
    literature.europepmc_search("Therapie Appendizitis", lang="de")
    connectors.openalex_search("лечение", lang="ru")
    connectors.who_iris_search("السكري", lang="ar")
    urls = [str(c.url) for c in calls]
    esearch = next(u for u in urls if "esearch" in u)
    assert "ger%5Bla%5D" in esearch or "ger[la]" in esearch
    assert any("LANG%3Ager" in u or "LANG:ger" in u for u in urls)
    oa = next(u for u in urls if "openalex" in u)
    assert "language%3Aru" in oa and "primary_topic.field.id%3A27" in oa
    assert any("f.language=ar%2Cequals" in u or "f.language=ar,equals" in u for u in urls)


def test_europepmc_maps_language_and_index_date(multi_mock):
    rec = literature.europepmc_search("Appendizitis", lang="de")[0]
    assert rec.language == "de" and rec.updated_date == "2022-05-10" and rec.evidence_type == "review"


def test_openalex_rate_limit_opens_a_breaker_so_later_calls_do_not_hit_the_network(multi_mock):
    calls, state = multi_mock
    state["openalex_429"] = True
    assert connectors.openalex_search("гипертония", lang="ru") == []
    n = sum("openalex" in str(c.url) for c in calls)
    assert n == 1  # no retry loop on a 429
    assert connectors.openalex_search("другой запрос", lang="ru") == []
    assert sum("openalex" in str(c.url) for c in calls) == n  # breaker: skipped without a request
    connectors.reset_breakers()
    state["openalex_429"] = False
    assert connectors.openalex_search("гипертония 2", lang="ru")


# ----------------------------------------------------------------------------- de-duplication and query variants


def test_dedupe_merges_identifiers_across_sources_and_prefers_the_trusted_origin():
    a = LiteratureRecord(title="Appendicitis guideline 2024", abstract="A" * 100, pmid="1", doi="10.1/x", origin="pubmed", published_date="2024")
    b = LiteratureRecord(title="Appendicitis Guideline 2024", abstract="B" * 300, doi="https://doi.org/10.1/X", pmcid="PMC9", origin="openalex", published_date="2024-01-01", url="https://doi.org/10.1/x")
    c = LiteratureRecord(title="Другая статья", abstract="C" * 100, doi="10.2/y", origin="openalex", url="https://doi.org/10.2/y")
    d = LiteratureRecord(title="Same title different ids", abstract="D" * 100, origin="web", url="https://who.int/a", published_date="2020")
    e = LiteratureRecord(title="same TITLE, different ids!", abstract="E" * 100, origin="web", url="https://who.int/b", published_date="2020")
    out = dedupe_records([b, a, c, d, e])
    assert len(out) == 3
    merged = next(r for r in out if r.pmid == "1")
    assert merged.origin == "pubmed" and merged.pmcid == "PMC9" and merged.abstract == "A" * 100
    assert title_key("Same title, different ids!", "2020") == title_key("same TITLE different ids", "2020-05")


def test_variants_always_keep_the_original_language_query_first(monkeypatch):
    monkeypatch.setattr(settings, "MULTILINGUAL_EXPANSION", "off")
    v = build_variants("Therapie der akuten Appendizitis", "de", "treatment of acute appendicitis", "research")
    assert [(x.lang, x.purpose) for x in v] == [("de", "original"), ("en", "english")]
    assert v[0].text == "Therapie der akuten Appendizitis"  # never replaced by a translation
    assert [x.lang for x in build_variants("acute appendicitis", "en", "acute appendicitis", "research")] == ["en"]


def test_expansion_is_configurable_and_capped(monkeypatch):
    seen = []

    def translator(text, source_lang, targets):
        seen.append((text, source_lang, targets))
        return {t: f"{t}:{text}" for t in targets}

    monkeypatch.setattr(settings, "MULTILINGUAL_LANGUAGES", "en,de,ru,ar")
    monkeypatch.setattr(settings, "MULTILINGUAL_MAX_EXPANSIONS", 2)
    monkeypatch.setattr(settings, "MULTILINGUAL_EXPANSION", "auto")
    assert [x.purpose for x in build_variants("Appendizitis", "de", "appendicitis", "chat", translator=translator)] == ["original", "english"]  # auto: research mode only
    research = build_variants("Appendizitis", "de", "appendicitis", "research", translator=translator)
    assert [x.lang for x in research] == ["de", "en", "ru", "ar"] and len(seen) == 1 and seen[0][2] == ["ru", "ar"]
    monkeypatch.setattr(settings, "MULTILINGUAL_EXPANSION", "always")
    monkeypatch.setattr(settings, "MULTILINGUAL_MAX_EXPANSIONS", 1)
    assert [x.lang for x in build_variants("Appendizitis", "de", "appendicitis", "chat", translator=translator)] == ["de", "en", "ru"]
    monkeypatch.setattr(settings, "MULTILINGUAL_LANGUAGES", "en,de")
    assert [x.lang for x in build_variants("appendicitis", "en", "appendicitis", "chat", translator=translator)] == ["en", "de"]


def test_expansion_failure_never_breaks_research(monkeypatch):
    monkeypatch.setattr(settings, "MULTILINGUAL_EXPANSION", "always")

    def broken(*a, **k):
        raise RuntimeError("no model")

    assert [x.lang for x in build_variants("Appendizitis", "de", "appendicitis", "research", translator=broken)] == ["de", "en"]


# ----------------------------------------------------------------------------- engine: German question end-to-end (mocked network, real pipeline)


def test_german_question_searches_every_connector_in_its_own_language(db, fake_llm, multi_mock, monkeypatch):
    monkeypatch.setattr(settings, "MULTILINGUAL_EXPANSION", "always")
    monkeypatch.setattr(settings, "MULTILINGUAL_MAX_EXPANSIONS", 3)
    calls, _ = multi_mock
    res = run_research(db, "Therapie der akuten Appendizitis", ResearchOptions(mode="research", language="de", allow_live=True))
    urls = [str(c.url) for c in calls]
    assert any("europepmc" in u and ("LANG%3Ager" in u or "LANG:ger" in u) for u in urls), "German Europe PMC search missing"
    assert any("openalex" in u and "language%3Ade" in u for u in urls)
    assert any("iris.who.int" in u for u in urls)
    variants = res["plan"]["variants"]
    assert variants[0] == {"text": "Therapie der akuten Appendizitis", "lang": "de", "purpose": "original"}
    assert {v["lang"] for v in variants} >= {"de", "ru", "ar"}
    origins = {s["origin"] for s in res["sources"]}
    assert origins & {"europepmc", "pubmed"}
    for s in res["sources"]:
        assert s["language"] and s["source_kind"] and s["evidence_type"] and "retrieved_at" in s
    assert res["diagnostics"]["retrieval"]["by_source"].get("europepmc", 0) >= 1
    # no fabricated identifiers survive in the final answer
    assert "10.9999/fake" not in res["answer"] and "evil.example" not in res["answer"] and "[S99]" not in res["answer"]


def test_without_a_translator_a_non_english_question_is_never_passed_off_as_english(db, monkeypatch, multi_mock):
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "xai")  # no LLM configured: heuristic planning only
    calls, _ = multi_mock
    res = run_research(db, "Therapie der akuten Appendizitis", ResearchOptions(mode="search", language="de", allow_live=True))
    assert res["plan"]["english_query"] == ""
    pubmed_terms = [str(c.url) for c in calls if "esearch" in str(c.url)]
    assert pubmed_terms and all("ger%5Bla%5D" in u or "ger[la]" in u for u in pubmed_terms), "PubMed must only be searched with a language filter here"
    assert res["provider"] == "extractive"  # degraded gracefully, still cites real retrieved sources


def test_duplicate_records_across_connectors_are_stored_once(db, fake_llm, multi_mock):
    run_research(db, "acute appendicitis guideline", ResearchOptions(mode="research", language="en", allow_live=True))
    dois = list(db.scalars(select(MedicalSource.doi).where(MedicalSource.doi == "10.1000/shared.doi")))
    assert len(dois) <= 1


# ----------------------------------------------------------------------------- provenance API


def test_provenance_chain_answer_citation_passage_document_source(client, premium, fake_llm, multi_mock):
    with client.stream("POST", "/api/research/stream", json={"query": "acute appendicitis guideline treatment", "live": True}, headers=premium["headers"]) as r:
        body = "".join(r.iter_text())
    done = json.loads([l for l in body.split("\n\n") if '"type": "done"' in l or '"type":"done"' in l][-1][6:])
    run_id = done["result"]["id"]
    marker = done["result"]["sources"][0]["marker"]
    chain = client.get("/api/provenance", params={"run_id": run_id, "marker": marker}, headers=premium["headers"])
    assert chain.status_code == 200, chain.text
    c = chain.json()
    assert c["answer"]["kind"] == "research" and c["answer"]["id"] == run_id
    assert c["citation"]["marker"] == marker and c["passage"]["text"] and c["document"]["title"] and c["document"]["text_hash"]
    assert c["source"]["title"] and c["source"]["links"]["original"] and c["source"]["retrieved_at"]
    by_id = client.get(f"/api/provenance/{c['citation']['id']}", headers=premium["headers"]).json()
    assert by_id["source"]["id"] == c["source"]["id"]


def test_provenance_is_private_to_the_owner(client, premium, admin, pro, fake_llm, multi_mock, db):
    with client.stream("POST", "/api/research/stream", json={"query": "acute appendicitis guideline treatment", "live": True}, headers=premium["headers"]) as r:
        "".join(r.iter_text())
    cit = db.scalars(select(Citation).where(Citation.research_run_id.is_not(None)).order_by(Citation.created_at.desc())).first()
    assert client.get(f"/api/provenance/{cit.id}", headers=pro["headers"]).status_code == 404
    assert client.get(f"/api/provenance/{cit.id}", headers=admin["headers"]).status_code == 200
    assert client.get(f"/api/provenance/{cit.id}").status_code == 401
    assert client.get("/api/provenance", params={"marker": 1}, headers=premium["headers"]).status_code == 422


# ----------------------------------------------------------------------------- admin importer for official documents


HTML_PAGE = "<html><head><title>S3-Leitlinie Appendizitis (AWMF)</title></head><body><h1>Leitlinie</h1><p>" + ("Die akute Appendizitis wird primär durch eine laparoskopische Appendektomie behandelt. Die Antibiotikatherapie ist bei unkomplizierter Appendizitis eine Alternative. " * 6) + "</p></body></html>"


@pytest.fixture
def ssrf_mock():
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host.endswith("awmf.org"):
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=HTML_PAGE)
        if host.endswith("pdf.example.org") or host.endswith("who.int"):
            return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"not really a pdf")
        return httpx.Response(200, headers={"content-type": "text/html"}, text=HTML_PAGE)

    ssrf.set_transport(httpx.MockTransport(handler))
    yield
    ssrf.set_transport(None)


def test_admin_imports_an_official_german_guideline_page(client, admin, ssrf_mock, db):
    r = client.post("/api/admin/sources/import-url", json={"url": "https://register.awmf.org/de/leitlinien/detail/088-001"}, headers=admin["headers"])
    assert r.status_code == 201, r.text
    s = r.json()["source"]
    assert s["authority_tier"] == 1 and s["source_kind"] == "guideline_body" and s["language"] == "de" and s["country"] == "DE"
    assert s["evidence_type"] == "guideline" and s["origin"] == "import" and r.json()["chunks"] >= 1
    assert client.post("/api/admin/sources/import-url", json={"url": "https://register.awmf.org/de/leitlinien/detail/088-001"}, headers=admin["headers"]).status_code == 409


def test_importer_rejects_untrusted_private_and_broken_urls(client, admin, ssrf_mock, pro):
    post = lambda url, **kw: client.post("/api/admin/sources/import-url", json={"url": url, **kw}, headers=admin["headers"])  # noqa: E731
    assert post("https://random-blog.example.net/a").status_code == 422  # not on the authoritative list
    assert post("http://127.0.0.1/admin").status_code == 422 and post("http://169.254.169.254/latest/meta-data").status_code == 422
    assert post("file:///etc/passwd").status_code == 422
    assert post("https://www.who.int/publications/doc.pdf").status_code == 422  # declared PDF that is not a PDF
    assert post("https://register.awmf.org/x", source_type="not-a-type").status_code == 422
    assert client.post("/api/admin/sources/import-url", json={"url": "https://register.awmf.org/x"}, headers=pro["headers"]).status_code == 403


def test_safe_fetch_only_allows_pdf_when_asked(ssrf_mock):
    with pytest.raises(ssrf.UnsafeURL):
        ssrf.safe_fetch("https://www.who.int/publications/doc.pdf")
    assert ssrf.safe_fetch("https://www.who.int/publications/doc.pdf", allow_pdf=True).content == b"not really a pdf"


# ----------------------------------------------------------------------------- embedder capability flag


def test_embedder_reports_whether_it_is_multilingual():
    from app.ai.embeddings import Embedder

    assert Embedder("ollama", "bge-m3:latest").multilingual
    assert Embedder("gemini", "gemini-embedding-001").multilingual and Embedder("openai", "text-embedding-3-small").multilingual
    assert not Embedder("ollama", "nomic-embed-text:latest").multilingual
    assert not Embedder("local", "hash-512").multilingual


def test_multilingual_embedder_is_the_default_local_model():
    from app.core.config import Settings

    assert Settings.model_fields["OLLAMA_EMBEDDING_MODEL"].default == "bge-m3"  # (a local .env may override it)


__all__ = ["Document", "dbsession"]


def test_openalex_gets_plain_words_not_wildcards_or_operators(multi_mock, db):
    """OpenAlex answers HTTP 400 to any query containing ? or * (wildcards), so every question ending in "?" silently lost this source."""
    calls, _ = multi_mock
    connectors.openalex_search("Какое лечение первой линии при анафилаксии?", lang="ru")
    connectors.openalex_search('"sepsis" (adults) AND children* NOT neonates?')
    searches = [dict(c.url.params)["search"] for c in calls if "openalex" in str(c.url)]
    assert searches[0] == "Какое лечение первой линии при анафилаксии"
    assert searches[1] == "sepsis adults and children not neonates"
    assert connectors.openalex_query("???") == "" and connectors.openalex_search("???") == []
