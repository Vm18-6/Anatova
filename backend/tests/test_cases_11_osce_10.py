from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import CaseAttempt, ClinicalCase, OSCEAttempt, OSCEStation
from app.core.security import utcnow
from app.db.session import Base
from app.seed.cases_bank import stage as stage_cases
from app.seed.osce_bank import stage as stage_osce
from app.seed.run import seed_curriculum
from app.services import cases, osce


def test_new_cases_and_stations_publish_once_and_reward_safe_actions(monkeypatch, fake_llm):
    fake_llm.fail = True
    monkeypatch.setattr(osce.prog, "record", lambda *args, **kwargs: None)
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_curriculum(session)
    with engine.begin() as conn:
        assert stage_cases(conn, 'cases_11') == 2
        assert stage_osce(conn, 'osce_10') == 2
        assert stage_cases(conn, 'cases_11') == 0
        assert stage_osce(conn, 'osce_10') == 0
        with Session(bind=conn) as session:
            cs = session.scalars(select(ClinicalCase)).all()
            sts = session.scalars(select(OSCEStation)).all()
            assert all(c.status == 'approved' and c.origin == 'seed' for c in [*cs, *sts])
            for c in cs:
                v = c.data
                attempt = CaseAttempt(status='in_progress', state=cases.new_state(), stage_index=cases.STAGES.index('management'))
                answers = ' '.join(group[0] for x in v['management']['checklist'] for group in x['keywords'])
                good = cases.submit_management(c, attempt, answers)
                poor = cases.submit_management(c, attempt, 'Nothing further required.')
                assert good['score'] == 1 and not good['critical_missed'] and good['references']
                assert poor['score'] < 0.35 and poor['critical_missed']
            for st in sts:
                menu = st.patient_state['menu']
                for safe in (True, False):
                    att = OSCEAttempt(created_at=utcnow(), status='in_progress', submission='', transcript=[], revealed_topics=[])
                    public = osce.menu_public(st, att)
                    assert all(not (set(o) & {'bad', 'good', 'why', 'reply'}) for g in public['groups'] for o in g['options'])
                    for group in menu['groups']:
                        for o in group['options']:
                            if safe != bool(o.get('bad')):
                                osce.choose(st, att, o['id'])
                    choices = {c['id']: [next(o['id'] for o in c['options'] if o['good'] == safe)] for c in menu['conclusion']}
                    att.submission = osce.conclusion_text(st, choices)
                    result = osce.mark(session, st, att, choices=choices, choice_submission=True)
                    assert result['references']
                    if safe:
                        assert result['score'] == 1 and not result['critical_missed']
                    else:
                        assert result['score'] < 0.35 and result['critical_missed'] and result['choice_penalty'] > 0
    engine.dispose()


def test_new_osce_choice_text_has_local_russian_bundle_entries():
    from app.services import translate
    from app.seed.osce_bank import __file__ as station_module
    import json
    from pathlib import Path

    items = json.loads(Path(station_module).with_name('osce_10.json').read_text())
    bundle = translate.read_bundle('ru')
    for s in items:
        menu = s['patient_state']['menu']
        texts = translate.strings_in(menu)
        assert texts and all(translate.text_hash(t) in bundle for t in texts)
