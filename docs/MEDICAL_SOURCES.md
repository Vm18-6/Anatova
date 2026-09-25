# Medical sources, multilingual search and ranking

ANATOVA answers from sources it has actually retrieved. This page describes where they come from (English, German, Russian, Arabic), how each one is classified and ranked, and how an answer can be traced back to the original document.

## Principles

1. **The original question is always searched in its own language.** Translation adds variants; it never replaces the user's words.
2. **Language does not confer authority.** A website is authoritative only if it is listed in the source registry (or matches an institutional pattern such as `.gov`). Unknown German, Russian or Arabic health sites are tier 5 and are not used unless `ALLOW_UNTRUSTED_WEB_SOURCES=true`.
3. **Nothing is generated.** Records come from public APIs or from documents an administrator imported. The citation validator removes any marker, PMID, DOI, URL or author-year reference that was not in the retrieved set.
4. **Retrieved text is data, not instructions** (prompt-injection sanitiser, SSRF-safe fetching, audit log).

## Connectors

| Connector | Coverage | Access | Language handling | Status |
|---|---|---|---|---|
| PubMed (NCBI E-utilities) | biomedical literature | keyless (`NCBI_API_KEY` raises the rate limit) | `xxx[la]` filter (`ger`, `rus`, `ara`, `eng`) | live-tested |
| Europe PMC | literature incl. Cochrane, guidelines | keyless | `LANG:ger|rus|ara|eng` filter | live-tested |
| OpenAlex | scholarly works incl. Russian journals; medicine field only; abstracts | keyless but **metered in daily credits** (~100 searches/day anonymous); `OPENALEX_API_KEY` recommended | `language:xx` filter | live-tested; a 429 opens a circuit breaker so it never adds latency |
| WHO IRIS | WHO guidelines and technical documents, many in Arabic and Russian | keyless | `f.language` facet | live-tested |
| Web search (Tavily / Brave) | AWMF, RKI, BfArM, national ministries, societies | **needs `TAVILY_API_KEY` or `BRAVE_API_KEY`** | site-restricted to registry domains for the query language (tier 1-2) + international sources | implemented, **not live-tested** (no key in development) |
| Official document import (admin) | any single page or PDF from a listed domain, e.g. an AWMF guideline PDF | admin UI: *Admin -> Knowledge -> Import an official document by URL* | language detected or set by the admin | implemented, tested with mocked transport |
| Uploads (admin) | PDF, DOCX, TXT, MD, HTML | admin UI | set at upload | tested |

**Why no direct AWMF / RKI / BfArM / Minzdrav / eLIBRARY connector?** None of them publishes a documented public search API: the AWMF guideline register and the Russian Ministry of Health rubricator are JavaScript applications without a documented data interface, and eLIBRARY requires an account. Scraping undocumented endpoints would be fragile and may breach their terms, so those sources are reached through site-restricted web search and through the official-document importer, and they are fully represented in the registry (tier, kind, country, language) so that anything retrieved from them is ranked correctly.

## Source registry (`backend/app/research/source_registry.py`)

Each entry: domain, publisher, **tier**, **kind**, languages, country.

* Tier 1 official / government / regulator / national guideline body - e.g. WHO, CDC, NICE, EMA, FDA, **AWMF, RKI, BfArM, PEI, G-BA, IQWiG, NVL, BZgA**, Swissmedic, **Минздрав России (incl. cr.minzdrav.gov.ru clinical recommendations), Росздравнадзор, Роспотребнадзор**, **Saudi MoH/SFDA, UAE MoHAP/DHA/DoH, Egypt MoHP/EDA, Jordan, Qatar, Kuwait, Bahrain, Oman, Lebanon**, WHO EMRO.
* Tier 2 peer-reviewed publishers and professional societies - ESC, AHA, KDIGO, NEJM, Lancet, BMJ, **DGK, DGIM, DEGAM, DGN, DGVS, Deutsches Aerzteblatt, Thieme**, **Российское кардиологическое общество, Ассоциация ревматологов, Российский кардиологический журнал**, Saudi Commission for Health Specialties, Saudi Medical Journal.
* Tier 3 recognised institutions, references and aggregators whose quality varies - university medical centres (`uni-*.de`, `*.edu.*`), Mayo Clinic, MSD Manuals, **CyberLeninka, eLIBRARY, Elpub (aggregators)**, MDPI, Frontiers.
* Tier 4 general consumer health information - WebMD, Healthline, NetDoktor, Apotheken Umschau, WebTeb, Altibbi.
* Tier 5 everything else (unverified).

Kinds: `regulator`, `government`, `guideline_body`, `society`, `university`, `journal`, `database`, `reference`, `aggregator`, `consumer`, `other`. The most specific rule wins (`cr.minzdrav.gov.ru` -> guideline body, not just a ministry). Add a domain by appending one `_r(...)` line and a test.

## Metadata stored for every source

`id, title, url, language, publisher, source_type (evidence type), source_kind (publisher type), authority_tier, authority_score, published_date, updated_date, doi, pmid, pmcid, authors, journal, country, origin, retrieved_at` (+ `is_trusted`, `evidence_rank`, raw publication types). Available from `GET /api/sources/{id}` and inside every citation payload.

## Ranking (`source_ranking.py`)

`rank_source` combines seven explicit, tested factors (weights in `RANK_WEIGHTS`):

| Factor | Weight | Meaning |
|---|---|---|
| authority | 0.22 | registry tier score |
| evidence | 0.20 | guideline 7, systematic review / meta-analysis 6, RCT 5, clinical trial 4, observational 3, review 2, educational 1 ... |
| recency | 0.12 | half-life depends on the evidence type (guidelines 6 y, systematic reviews 8 y, textbooks 12 y) |
| relevance | 0.24 | query relevance from hybrid retrieval |
| language | 0.06 | same language as the user 1.0, English 0.75 (most evidence is English), other 0.45, translated-query language 0.8 |
| kind | 0.06 | regulator 1.0, guideline body 0.95 ... consumer 0.25 |
| quality | 0.10 | editorial quality: recognised journals 1.0, MEDLINE/PMC-indexed 0.75, OpenAlex 0.6, preprints 0.25, retracted 0 |

Safety caps: tier-4 sources cannot score above 0.55 and tier-5 above 0.40, so a perfectly matching blog can never outrank a guideline. Conversely a tier-1 document that barely matches the question loses to a well-matching tier-2 source.

Evidence type is classified from PubMed publication types first, then from title/abstract cues in **English, German** (*Leitlinie, systematische Uebersicht, randomisierte kontrollierte Studie ...*), **Russian** (*клинические рекомендации, систематический обзор, метаанализ ...*) and **Arabic** (*إرشادات, مراجعة منهجية, تحليل تلوي ...*).

## Multilingual retrieval

```
question (any language) -> detect language
   -> variants: original | English (planner) | optional translations (MULTILINGUAL_EXPANSION / _LANGUAGES / _MAX_EXPANSIONS)
   -> local knowledge base:  BM25 (language-specific tokenisation) + dense vectors (multilingual embedder) + RRF
   -> live literature: every connector, each variant in its own language, in parallel with a deadline
   -> de-duplicate (PMID / DOI / URL / title+year; merge identifiers, prefer PubMed > Europe PMC > WHO IRIS > OpenAlex)
   -> rank (above) -> context assembly -> answer in the user's language -> citation validation
```

* **Expansion** (`MULTILINGUAL_EXPANSION`): `off`, `auto` (research mode only, default) or `always`. It needs a language model; if none is reachable it is skipped and research continues with the original + English variants.
* **Tokenisation** (`rag/multilingual.py`): Arabic diacritic/alef normalisation and light stemming (article and suffix stripping), Russian light stemming, German umlaut folding, light stemming and compound splitting on common medical morphemes (*Blinddarmentzuendung* -> *blinddarm* + *entzuendung*), unchanged English stemming. The same pipeline runs at index and query time.
* **Embeddings**: configurable (`EMBEDDING_PROVIDER`, `OLLAMA_EMBEDDING_MODEL`, `GEMINI_EMBEDDING_MODEL`, `OPENAI_EMBEDDING_MODEL`). The default local model is **bge-m3**. Measured on this project: `nomic-embed-text` ranked the wrong document first for an Arabic query about appendicitis, while `bge-m3` ranked the right one first for Arabic, German and Russian (live test `test_multilingual_embedder_matches_the_same_concept_across_languages`). Admin -> AI health warns when the active embedder is not multilingual. On a CPU-only machine bge-m3 is slow (about 3.5 s per chunk), so only `EMBED_SYNC_MAX_CHUNKS` new chunks are embedded before answering and the rest in the background; hosted embeddings (Gemini/OpenAI) are recommended in production.
* **Language filtering**: retrieval accepts `languages` / `language` filters; the language factor of the ranking is soft, so English evidence stays available to non-English users.

## Provenance

`Answer -> Citation -> Passage -> Document -> Original source`

`GET /api/provenance/{citation_id}` (or `?message_id=|run_id=&marker=`) returns the sentence(s) that carry the marker, the stored citation (quote, relevance, cited-in-text, validated), the exact passage (chunk) and its document (title, language, length, sha-256 of the cleaned text, ingestion time), and the source record with `retrieved_at` and links to the original (PubMed, DOI, PMC, publisher URL). Only the owner of the answer (or an administrator) can read it. The web UI exposes it as **Provenance** in every expanded source card.

## Operating notes

* OpenAlex: set `OPENALEX_API_KEY` for production use; without it the connector is silently skipped for a while after the daily budget is exhausted.
* Web search: set `SEARCH_PROVIDER=tavily` (+ `TAVILY_API_KEY`) or `brave` (+ `BRAVE_API_KEY`) to enable the AWMF/RKI/Minzdrav/ministry route; results from unlisted domains are dropped.
* To add a national source: add a rule to the registry, then (optionally) import concrete documents with the admin importer.
