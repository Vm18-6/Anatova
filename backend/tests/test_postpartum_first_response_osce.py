import copy

import pytest

from app.db.models import OSCEStation
from app.seed.osce_postpartum_first_response_2026_12 import STATION, STATION_ID, stage
from app.services import osce, translate


@pytest.mark.parametrize('language', ['en', 'ru'])
def test_postpartum_first_response_simulation_requires_approval_and_marks_both_languages(client, premium, admin, db, fake_llm, language):
    fake_llm.fail = True
    stage(db.connection())
    assert stage(db.connection()) == 0
    db.commit()
    h = {**premium['headers'], 'X-Content-Language': language}
    listing = '/api/osce/stations'
    path = f'{listing}/{STATION_ID}/start'
    assert STATION_ID not in {s['id'] for s in client.get(listing, headers=h).json()['items']}
    assert client.post(path, headers=h).status_code == 404
    assert db.get(OSCEStation, STATION_ID).status == 'draft'
    admin_path = f'/api/admin/osce/{STATION_ID}/status'
    assert client.post(admin_path, headers=admin['headers'], json={'status': 'approved'}).status_code == 200
    try:
        translate.load_bundle(db)
        station = next(s for s in client.get(listing, headers=h).json()['items'] if s['id'] == STATION_ID)
        assert station['has_menu'] and station['has_conclusion'] and 'patient_state' not in station
        assert station['title'].startswith('Primary postpartum haemorrhage' if language == 'en' else 'Раннее послеродовое кровотечение')
        for good in (True, False):
            start = client.post(path, headers=h)
            assert start.status_code == 201
            attempt = f"/api/osce/attempts/{start.json()['id']}"
            menus = client.get(attempt + '/menu', headers=h).json()
            assert all('good' not in o and 'why' not in o for g in menus['conclusion'] for o in g['options'])
            assert any(o['text'].startswith('Activate the postpartum haemorrhage pathway now' if language == 'en' else 'Немедленно запускаю протокол помощи при послеродовом кровотечении') for g in menus['groups'] for o in g['options'])
            for g in STATION['patient_state']['menu']['groups']:
                for o in g['options']:
                    if bool(o.get('bad')) != good:
                        assert client.post(attempt + '/choose', headers=h, json={'option_id': o['id']}).status_code == 200
            result = client.post(attempt + '/finish', headers=h, json={'choices': {'handover': ['p1' if good else 'p2']}, 'language': language})
            assert result.status_code == 200, result.text
            mark = result.json()['results']
            assert not mark['judged_by_ai']
            assert {r['url'] for r in mark['references']} == {r['url'] for r in STATION['patient_state']['references']}
            if good:
                assert mark['score'] >= .9 and not mark['critical_missed'], mark
            else:
                assert mark['score'] < .35 and len(mark['critical_missed']) >= 2, mark
                assert mark['choices_review']['distractors']
    finally:
        assert client.post(admin_path, headers=admin['headers'], json={'status': 'draft'}).status_code == 200


def test_postpartum_first_response_station_rejects_unusable_source_links():
    assert osce.validate_station_schema(STATION) == []
    bad = copy.deepcopy(STATION)
    bad['patient_state']['references'][0]['url'] = 'javascript:void(0)'
    assert any('HTTPS URL' in msg for msg in osce.validate_station_schema(bad))
