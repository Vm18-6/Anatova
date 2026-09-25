"""Registry of medical publishers and institutions: authority tier, kind, languages and country.

Being a medical website, or writing in Arabic/German/Russian, never makes a source authoritative by itself. A domain
receives a tier only if it is listed here (or matches an institutional pattern such as `.gov`); everything else is tier 5.

Tiers: 1 official / government / regulator / national guideline body, 2 peer-reviewed publisher or professional society,
3 recognised institution or reference / aggregator (quality varies), 4 general consumer health information, 5 unverified.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

TIER_SCORE = {1: 1.0, 2: 0.85, 3: 0.65, 4: 0.35, 5: 0.15}

# source kinds (what the publisher *is*, independent of the evidence type of a single document)
KINDS = ("regulator", "government", "guideline_body", "society", "university", "journal", "database", "reference", "aggregator", "consumer", "other")


@dataclass(frozen=True)
class DomainRule:
    domain: str
    publisher: str
    tier: int
    kind: str
    languages: tuple[str, ...] = ("en",)
    country: str = ""


@dataclass(frozen=True)
class SourceClass:
    tier: int
    score: float
    publisher: str
    kind: str
    languages: tuple[str, ...]
    country: str
    matched: str  # the rule or pattern that produced the class ("" when unknown)


def _r(domain: str, publisher: str, tier: int, kind: str, langs: str = "en", country: str = "") -> DomainRule:
    return DomainRule(domain, publisher, tier, kind, tuple(langs.split(",")), country)


RULES: list[DomainRule] = [
    # ------------------------------------------------------------------ international / English
    _r("who.int", "World Health Organization", 1, "government", "en,ar,ru,fr,es,zh"),
    _r("emro.who.int", "WHO Eastern Mediterranean Regional Office", 1, "government", "ar,en"),
    _r("iris.who.int", "WHO IRIS repository", 1, "database", "en,ar,ru,fr,es,zh"),
    _r("cdc.gov", "CDC", 1, "government", "en,es"),
    _r("nih.gov", "NIH", 1, "government"),
    _r("nlm.nih.gov", "NIH / NLM", 1, "database"),
    _r("ncbi.nlm.nih.gov", "NCBI / NLM", 1, "database"),
    _r("pubmed.ncbi.nlm.nih.gov", "PubMed / NLM", 1, "database"),
    _r("medlineplus.gov", "MedlinePlus / NLM", 1, "government", "en,es"),
    _r("cancer.gov", "National Cancer Institute", 1, "government"),
    _r("clinicaltrials.gov", "ClinicalTrials.gov", 1, "database"),
    _r("fda.gov", "US FDA", 1, "regulator"),
    _r("ema.europa.eu", "European Medicines Agency", 1, "regulator", "en,de,fr,es"),
    _r("ecdc.europa.eu", "ECDC", 1, "government"),
    _r("nice.org.uk", "NICE", 1, "guideline_body", "en", "GB"),
    _r("sign.ac.uk", "SIGN (Scottish guidelines)", 1, "guideline_body", "en", "GB"),
    _r("nhs.uk", "NHS", 1, "government", "en", "GB"),
    _r("cochranelibrary.com", "Cochrane", 1, "guideline_body", "en,de,ru,es,fr"),
    _r("cochrane.org", "Cochrane", 1, "guideline_body", "en,de,ru,es,fr"),
    _r("ahrq.gov", "AHRQ", 1, "guideline_body"),
    _r("uspreventiveservicestaskforce.org", "USPSTF", 1, "guideline_body"),
    _r("canada.ca", "Health Canada", 1, "government", "en,fr", "CA"),
    _r("health.gov.au", "Australian Department of Health", 1, "government", "en", "AU"),
    _r("europepmc.org", "Europe PMC", 1, "database", "en,de,ru,fr,es"),
    # ------------------------------------------------------------------ German-speaking countries
    _r("awmf.org", "AWMF (German guidelines)", 1, "guideline_body", "de", "DE"),
    _r("rki.de", "Robert Koch-Institut", 1, "government", "de,en", "DE"),
    _r("bfarm.de", "BfArM", 1, "regulator", "de,en", "DE"),
    _r("pei.de", "Paul-Ehrlich-Institut", 1, "regulator", "de,en", "DE"),
    _r("g-ba.de", "Gemeinsamer Bundesausschuss (G-BA)", 1, "government", "de", "DE"),
    _r("iqwig.de", "IQWiG", 1, "guideline_body", "de,en", "DE"),
    _r("gesundheitsinformation.de", "IQWiG Gesundheitsinformation", 2, "reference", "de", "DE"),
    _r("leitlinien.de", "Nationale VersorgungsLeitlinien (NVL)", 1, "guideline_body", "de", "DE"),
    _r("patienten-information.de", "Patienteninformation (AEZQ)", 2, "reference", "de", "DE"),
    _r("bzga.de", "BZgA", 1, "government", "de", "DE"),
    _r("gesund.bund.de", "Gesund.bund.de (BMG)", 1, "government", "de", "DE"),
    _r("bundesgesundheitsministerium.de", "Bundesministerium fuer Gesundheit", 1, "government", "de", "DE"),
    _r("bfr.bund.de", "BfR", 1, "government", "de,en", "DE"),
    _r("ages.at", "AGES (Austria)", 1, "government", "de,en", "AT"),
    _r("sozialministerium.at", "Sozialministerium (Austria)", 1, "government", "de", "AT"),
    _r("swissmedic.ch", "Swissmedic", 1, "regulator", "de,fr,en", "CH"),
    _r("bag.admin.ch", "Bundesamt fuer Gesundheit (Switzerland)", 1, "government", "de,fr,en", "CH"),
    _r("dgk.org", "Deutsche Gesellschaft fuer Kardiologie", 2, "society", "de", "DE"),
    _r("dgim.de", "Deutsche Gesellschaft fuer Innere Medizin", 2, "society", "de", "DE"),
    _r("degam.de", "DEGAM (Allgemeinmedizin)", 2, "society", "de", "DE"),
    _r("dgn.org", "Deutsche Gesellschaft fuer Neurologie", 2, "society", "de", "DE"),
    _r("dgvs.de", "Deutsche Gesellschaft fuer Gastroenterologie", 2, "society", "de", "DE"),
    _r("dgai.de", "Deutsche Gesellschaft fuer Anaesthesiologie", 2, "society", "de", "DE"),
    _r("pneumologie.de", "Deutsche Gesellschaft fuer Pneumologie", 2, "society", "de", "DE"),
    _r("aerzteblatt.de", "Deutsches Aerzteblatt", 2, "journal", "de,en", "DE"),
    _r("thieme-connect.de", "Thieme Connect", 2, "journal", "de,en", "DE"),
    _r("thieme-connect.com", "Thieme Connect", 2, "journal", "de,en", "DE"),
    _r("karger.com", "Karger", 2, "journal", "en,de"),
    _r("springermedizin.de", "SpringerMedizin", 3, "aggregator", "de", "DE"),
    _r("charite.de", "Charite Berlin", 3, "university", "de,en", "DE"),
    _r("netdoktor.de", "NetDoktor", 4, "consumer", "de", "DE"),
    _r("apotheken-umschau.de", "Apotheken Umschau", 4, "consumer", "de", "DE"),
    # ------------------------------------------------------------------ Russian-speaking sources
    _r("cr.minzdrav.gov.ru", "Минздрав России - клинические рекомендации", 1, "guideline_body", "ru", "RU"),
    _r("minzdrav.gov.ru", "Минздрав России", 1, "government", "ru", "RU"),
    _r("rosminzdrav.ru", "Минздрав России", 1, "government", "ru", "RU"),
    _r("grls.rosminzdrav.ru", "Государственный реестр лекарственных средств", 1, "regulator", "ru", "RU"),
    _r("roszdravnadzor.gov.ru", "Росздравнадзор", 1, "regulator", "ru", "RU"),
    _r("rospotrebnadzor.ru", "Роспотребнадзор", 1, "government", "ru", "RU"),
    _r("fmba.gov.ru", "ФМБА России", 1, "government", "ru", "RU"),
    _r("cardioweb.ru", "Российское кардиологическое общество", 2, "society", "ru", "RU"),
    _r("rheumatolog.ru", "Ассоциация ревматологов России", 2, "society", "ru", "RU"),
    _r("russjcardiol.ru", "Российский кардиологический журнал", 2, "journal", "ru,en", "RU"),
    _r("russjcardiol.elpub.ru", "Российский кардиологический журнал", 2, "journal", "ru,en", "RU"),
    _r("sechenov.ru", "Sechenov University", 3, "university", "ru,en", "RU"),
    _r("rsmu.ru", "Pirogov Russian National Research Medical University", 3, "university", "ru,en", "RU"),
    _r("elibrary.ru", "eLIBRARY.RU (index; quality varies by journal)", 3, "aggregator", "ru,en", "RU"),
    _r("cyberleninka.ru", "CyberLeninka (open repository; quality varies by journal)", 3, "aggregator", "ru", "RU"),
    _r("elpub.ru", "Elpub journal platform (quality varies by journal)", 3, "aggregator", "ru,en", "RU"),
    # ------------------------------------------------------------------ Arabic-speaking countries
    _r("moh.gov.sa", "Saudi Ministry of Health", 1, "government", "ar,en", "SA"),
    _r("sfda.gov.sa", "Saudi Food and Drug Authority", 1, "regulator", "ar,en", "SA"),
    _r("mohap.gov.ae", "UAE Ministry of Health and Prevention", 1, "government", "ar,en", "AE"),
    _r("dha.gov.ae", "Dubai Health Authority", 1, "government", "ar,en", "AE"),
    _r("doh.gov.ae", "Department of Health Abu Dhabi", 1, "government", "ar,en", "AE"),
    _r("mohp.gov.eg", "Egyptian Ministry of Health and Population", 1, "government", "ar,en", "EG"),
    _r("edaegypt.gov.eg", "Egyptian Drug Authority", 1, "regulator", "ar,en", "EG"),
    _r("moh.gov.jo", "Jordan Ministry of Health", 1, "government", "ar,en", "JO"),
    _r("moph.gov.qa", "Qatar Ministry of Public Health", 1, "government", "ar,en", "QA"),
    _r("moh.gov.kw", "Kuwait Ministry of Health", 1, "government", "ar,en", "KW"),
    _r("moh.gov.bh", "Bahrain Ministry of Health", 1, "government", "ar,en", "BH"),
    _r("moh.gov.om", "Oman Ministry of Health", 1, "government", "ar,en", "OM"),
    _r("moph.gov.lb", "Lebanon Ministry of Public Health", 1, "government", "ar,en", "LB"),
    _r("scfhs.org.sa", "Saudi Commission for Health Specialties", 2, "society", "ar,en", "SA"),
    _r("smj.org.sa", "Saudi Medical Journal", 2, "journal", "en,ar", "SA"),
    _r("webteb.com", "WebTeb (consumer health portal)", 4, "consumer", "ar", ""),
    _r("altibbi.com", "Altibbi (consumer health portal)", 4, "consumer", "ar", ""),
    # ------------------------------------------------------------------ professional societies and journals (international)
    _r("escardio.org", "European Society of Cardiology", 2, "society"),
    _r("esc.org", "ESC", 2, "society"),
    _r("heart.org", "American Heart Association", 2, "society"),
    _r("ahajournals.org", "AHA Journals", 2, "journal"),
    _r("acc.org", "American College of Cardiology", 2, "society"),
    _r("diabetes.org", "American Diabetes Association", 2, "society"),
    _r("diabetesjournals.org", "ADA Journals", 2, "journal"),
    _r("easd.org", "EASD", 2, "society"),
    _r("kdigo.org", "KDIGO", 2, "guideline_body"),
    _r("esmo.org", "ESMO", 2, "society"),
    _r("asco.org", "ASCO", 2, "society"),
    _r("acog.org", "ACOG", 2, "society"),
    _r("aap.org", "American Academy of Pediatrics", 2, "society"),
    _r("aafp.org", "American Academy of Family Physicians", 2, "society"),
    _r("acponline.org", "American College of Physicians", 2, "society"),
    _r("acpjournals.org", "ACP Journals", 2, "journal"),
    _r("idsociety.org", "IDSA", 2, "society"),
    _r("escmid.org", "ESCMID", 2, "society"),
    _r("thoracic.org", "American Thoracic Society", 2, "society"),
    _r("ersnet.org", "European Respiratory Society", 2, "society"),
    _r("goldcopd.org", "GOLD", 2, "guideline_body"),
    _r("ginasthma.org", "GINA", 2, "guideline_body"),
    _r("gastro.org", "American Gastroenterological Association", 2, "society"),
    _r("aasld.org", "AASLD", 2, "society"),
    _r("ecco-ibd.eu", "ECCO", 2, "society"),
    _r("eular.org", "EULAR", 2, "society"),
    _r("rheumatology.org", "American College of Rheumatology", 2, "society"),
    _r("uroweb.org", "European Association of Urology", 2, "society"),
    _r("eshonline.org", "European Society of Hypertension", 2, "society"),
    _r("wfns.org", "WFNS", 2, "society"),
    _r("ilae.org", "ILAE", 2, "society"),
    _r("aan.com", "American Academy of Neurology", 2, "society"),
    _r("eso-stroke.org", "European Stroke Organisation", 2, "society"),
    _r("strokeassociation.org", "American Stroke Association", 2, "society"),
    _r("ashp.org", "ASHP", 2, "society"),
    _r("nejm.org", "New England Journal of Medicine", 2, "journal"),
    _r("thelancet.com", "The Lancet", 2, "journal"),
    _r("jamanetwork.com", "JAMA Network", 2, "journal"),
    _r("bmj.com", "BMJ", 2, "journal"),
    _r("cmaj.ca", "CMAJ", 2, "journal"),
    _r("nature.com", "Nature Portfolio", 2, "journal"),
    _r("sciencedirect.com", "ScienceDirect (Elsevier)", 2, "journal"),
    _r("link.springer.com", "Springer", 2, "journal", "en,de"),
    _r("onlinelibrary.wiley.com", "Wiley", 2, "journal"),
    _r("academic.oup.com", "Oxford Academic", 2, "journal"),
    _r("plos.org", "PLOS", 2, "journal"),
    _r("pmc.ncbi.nlm.nih.gov", "PubMed Central", 2, "database"),
    # ------------------------------------------------------------------ recognised institutions and reference works (tier 3)
    _r("mayoclinic.org", "Mayo Clinic", 3, "university"),
    _r("clevelandclinic.org", "Cleveland Clinic", 3, "university"),
    _r("hopkinsmedicine.org", "Johns Hopkins Medicine", 3, "university"),
    _r("msdmanuals.com", "MSD Manuals", 3, "reference", "en,de,ru,ar,fr,es"),
    _r("uptodate.com", "UpToDate", 3, "reference"),
    _r("medscape.com", "Medscape", 3, "reference"),
    _r("statpearls.com", "StatPearls", 3, "reference"),
    _r("radiopaedia.org", "Radiopaedia", 3, "reference"),
    _r("ebmconsult.com", "EBM Consult", 3, "reference"),
    _r("mdpi.com", "MDPI (quality varies by journal)", 3, "journal"),
    _r("frontiersin.org", "Frontiers (quality varies by journal)", 3, "journal"),
    # ------------------------------------------------------------------ general consumer information (tier 4)
    _r("webmd.com", "WebMD", 4, "consumer"),
    _r("healthline.com", "Healthline", 4, "consumer"),
    _r("verywellhealth.com", "Verywell Health", 4, "consumer"),
    _r("wikipedia.org", "Wikipedia", 4, "reference", "en,de,ru,ar"),
    _r("drugs.com", "Drugs.com", 4, "consumer"),
    _r("medicalnewstoday.com", "Medical News Today", 4, "consumer"),
    _r("cureus.com", "Cureus (open-access, light review)", 4, "journal"),
]

# institutional patterns (last resort, after explicit rules): (regex on host, tier, score, kind, label, languages, country)
_PATTERNS: list[tuple[re.Pattern[str], int, float, str, str, tuple[str, ...], str]] = [
    (re.compile(r"\.gov$|\.gov\.[a-z]{2}$|\.gob\.es$"), 1, 0.90, "government", "", ("en",), ""),
    (re.compile(r"\.bund\.de$|\.admin\.ch$|\.gv\.at$"), 1, 0.90, "government", "", ("de",), ""),
    (re.compile(r"\.gov\.ru$|\.gov\.(sa|eg|ae|jo|qa|kw|bh|om|lb|iq|ma|dz|tn|ly|sd|ye|sy|ps)$"), 1, 0.90, "government", "", ("ru", "ar"), ""),
    (re.compile(r"(^|\.)uni-[a-z0-9-]+\.de$|(^|\.)uniklinik[a-z0-9-]*\.de$|(^|\.)klinikum[a-z0-9-]*\.de$|(^|\.)tu-[a-z0-9-]+\.de$"), 3, 0.60, "university", "", ("de",), "DE"),
    (re.compile(r"\.edu$|\.ac\.[a-z]{2}$|\.edu\.[a-z]{2}$|\.edu\.ru$"), 3, 0.60, "university", "", ("en",), ""),
]


def host_of(url: str) -> str:
    try:
        host = (urlparse(url if "//" in url else f"//{url}").hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _rule_for(host: str) -> DomainRule | None:
    best: DomainRule | None = None
    for r in RULES:
        if host == r.domain or host.endswith("." + r.domain):
            if best is None or len(r.domain) > len(best.domain):  # most specific rule wins (cr.minzdrav.gov.ru over minzdrav.gov.ru)
                best = r
    return best


def classify_source(url: str) -> SourceClass:
    host = host_of(url)
    if not host:
        return SourceClass(5, TIER_SCORE[5], "", "other", (), "", "")
    rule = _rule_for(host)
    if rule:
        return SourceClass(rule.tier, TIER_SCORE[rule.tier], rule.publisher, rule.kind, rule.languages, rule.country, rule.domain)
    for rx, tier, score, kind, label, langs, country in _PATTERNS:
        if rx.search(host):
            return SourceClass(tier, score, label or host, kind, langs, country, rx.pattern)
    return SourceClass(5, TIER_SCORE[5], host, "other", (), "", "")


def trusted_domains(lang: str | None = None, max_tier: int = 3, kinds: tuple[str, ...] | None = None) -> list[str]:
    """Explicitly listed domains suitable for site-restricted web search, most authoritative first."""
    rules = [r for r in RULES if r.tier <= max_tier and (lang is None or lang in r.languages) and (kinds is None or r.kind in kinds)]
    rules.sort(key=lambda r: (r.tier, r.domain))
    seen: list[str] = []
    for r in rules:
        if r.domain not in seen:
            seen.append(r.domain)
    return seen
