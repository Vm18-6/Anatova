"""Shared staging for versioned bilingual packs; all inserts are drafts."""
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlparse
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import MetaData, Table, select

LANGS = ('en', 'ru')


def stable_id(batch: str, concept: str, lang: str) -> str:
    return str(uuid5(NAMESPACE_URL, f'https://anatova.onrender.com/editorial/{batch}/{concept}/{lang}'))


def validate_pack(pack: list[dict]) -> None:
    concepts = set()
    stems = set()
    for item in pack:
        assert item['concept'] not in concepts, item['concept']
        concepts.add(item['concept'])
        assert item['correct_key'] in 'ABCD' and len(item['correct_key']) == 1
        assert 1 <= item['difficulty'] <= 5
        regions = {r['region'] for r in item['references']}
        assert 'RU' in regions and regions.intersection({'UK', 'Europe', 'International'})
        for reference in item['references']:
            parsed = urlparse(reference['url'])
            assert parsed.scheme == 'https' and parsed.hostname in {'apicr.minzdrav.gov.ru', 'cr.minzdrav.gov.ru', 'www.nice.org.uk', 'cks.nice.org.uk',
                                                            'jamanetwork.com', 'link.springer.com', 'academic.oup.com', 'adc.bmj.com', 'uroweb.org', 'www.rosoncoweb.ru', 'survivingsepsis.org', 'www.ecdc.europa.eu', 'epp.genproc.gov.ru', 'nokpc53.gosuslugi.ru', 'dpoaps.ru', 'www.consultant.ru', 'www.gov.uk', 'sudact.ru', 'pmc.ncbi.nlm.nih.gov', 'base.garant.ru', 'www.nhs.uk', 'rnmot.org', 'www.rightdecisions.scot.nhs.uk', 'cms.cgo.mod.uk', 'www.probl-endojournals.ru', 'nature.com', 'www.rcog.org.uk', 'gut.bmj.com', 'www.pediatr-russia.ru', 'www.gmc-uk.org', 'www.syst-hypertension.ru', 'cyberleninka.ru', 'rsp.mediar-press.net', 'www.ema.europa.eu', 'www.eyes.nhs.scot', 'medvestnik.ru', 'remedy.bnssg.icb.nhs.uk', 'minzdravtuva.ru', 'rosoncoweb.ru', 'www.annalsofoncology.org', 'jbji.copernicus.org', 'www.nn.nhs.scot', 'medi.ru', 'publications.rwth-aachen.de', 'old.scardio.ru', 'spulmo.ru', 'www.brit-thoracic.org.uk', 'www.college-optometrists.org', 'gnicpm.ru', 'reader.assets.udocz.com', 'easl.eu', 'kdigo.org', 'nasci.confreg.org', 'ashpublications.org', 'www.cosrh.org', 'www.nature.com', 'pro-palliativ.ru', 'cdn.who.int', 'hubble-live-assets.s3.eu-west-1.amazonaws.com', 'www.interin.ru', 'xn--d1amk6a.xn--p1ai', 'static-0.minzdrav.gov.ru', 'www.medicines.org.uk', 'www.esge.com', 'www.who.int', 'sccm.org', 'cpd.mhra.gov.uk', 'intensive-care.ru', 'uroweb.ru', 'gdt.gradepro.org', 'www.mediasphera.ru', 'xn--90adclrioar.xn--p1ai', 'www.resus.org.uk', 'www.ncbi.nlm.nih.gov', 'erj.ersjournals.com', 'guidelines.ukkidney.org', 'www.cardio.ru'}
            assert all(reference.get(k) for k in ('title', 'section', 'version', 'evidence'))
        for lang in LANGS:
            q = item[lang]
            assert len(q['stem']) >= 30 and len(q['explanation']) >= 40
            assert (lang, q['stem'].casefold()) not in stems
            stems.add((lang, q['stem'].casefold()))
            assert len(q['options']) == 4 and len({x.strip().casefold() for x in q['options']}) == 4 and all(x.strip() for x in q['options'])


def stage_pack(connection, *, pack: list[dict], batch: str, label: str, core_subjects: dict, topic_names: dict) -> dict:
    validate_pack(pack)
    md = MetaData()
    subjects = Table('subjects', md, autoload_with=connection)
    topics = Table('topics', md, autoload_with=connection)
    questions = Table('questions', md, autoload_with=connection)
    existing = {s['slug']: s for s in connection.execute(select(subjects)).mappings()}
    for slug, (name, icon, sort_order, labels) in core_subjects.items():
        if slug not in existing:
            data = dict(id=str(uuid4()), slug=slug, name=name, icon=icon, sort_order=sort_order,
                        description='', translations={lang: {'name': label} for lang, label in labels.items()})
            connection.execute(subjects.insert().values(**data))
            existing[slug] = data
    current_topics = set(connection.execute(select(topics.c.subject_id, topics.c.slug)).tuples())
    for (subject_slug, topic_slug), name in topic_names.items():
        subject = existing[subject_slug]
        if (subject['id'], topic_slug) not in current_topics:
            connection.execute(topics.insert().values(id=str(uuid4()), subject_id=subject['id'], slug=topic_slug,
                                                       name=name, specialty=subject['name'], description=''))
    taxonomy = {tuple(r[:2]): tuple(r[2:]) for r in connection.execute(
        select(subjects.c.slug, topics.c.slug, subjects.c.id, topics.c.id, subjects.c.name)
        .join(topics, topics.c.subject_id == subjects.c.id)
    )}
    have = {r.id for r in connection.execute(select(questions.c.id).where(
        questions.c.id.in_([stable_id(batch, item['concept'], lang) for item in pack for lang in LANGS])
    ))}
    missing = sorted({(q['subject'], q['topic']) for q in pack if (q['subject'], q['topic']) not in taxonomy})
    if missing:
        raise ValueError(f'Required topic slugs are missing: {missing}')
    total = Counter()
    stamp = datetime.now(timezone.utc)
    for item in pack:
        subject_id, topic_id, specialty = taxonomy[item['subject'], item['topic']]
        pending = [lang for lang in LANGS if stable_id(batch, item['concept'], lang) not in have]
        if any(connection.execute(select(questions.c.id).where(
            questions.c.language == lang, questions.c.stem == item[lang]['stem'],
        ).limit(1)).scalar_one_or_none() is not None for lang in pending):
            total['existing_stem_conflicts'] += 1
            continue  # Do not create a half pair when an existing stem collides.
        for lang in pending:
            key = stable_id(batch, item['concept'], lang)
            q = item[lang]
            connection.execute(questions.insert().values(
                id=key, subject_id=subject_id, topic_id=topic_id, specialty=specialty,
                stem=q['stem'], explanation=q['explanation'],
                options=[{'key': k, 'text': v} for k, v in zip('ABCD', q['options'], strict=True)],
                correct_key=item['correct_key'], difficulty=item['difficulty'], source=label,
                references=item['references'], language=lang, status='draft', origin='seed',
                validation={
                    'concept_id': item['concept'], 'editorial_batch': batch, 'competency': item['skill'],
                    'review_status': 'medical_review_required', 'llm_checked': False,
                    'suggested_exam': 'medical-school',
                }, created_at=stamp, updated_at=stamp,
            ))
            total[item['subject']] += 1
    return dict(total)
