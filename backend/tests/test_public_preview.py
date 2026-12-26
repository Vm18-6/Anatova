from app.core.config import settings


def test_public_preview_keeps_sample_available_but_pauses_registration_and_billing(client, student, monkeypatch):
    monkeypatch.setattr(settings, 'PUBLIC_PREVIEW_ONLY', True)
    monkeypatch.setattr(settings, 'ALLOW_REGISTRATION', True)
    monkeypatch.setattr(settings, 'MANUAL_BILLING_EMAIL', 'billing@example.test')
    monkeypatch.setattr(settings, 'MANUAL_PRICE_PRO', '490 RUB')
    assert client.get('/api/auth/config').json()['registration_enabled'] is False
    assert client.get('/api/auth/config').json()['preview_only'] is True
    res = client.post('/api/auth/register', json={'email': 'preview@example.com', 'password': 'Synthetic-QA-2026!', 'full_name': 'Preview QA'})
    assert res.status_code == 403, res.text
    cfg = client.get('/api/subscription', headers=student['headers']).json()
    assert cfg['manual_billing'] == {'contacts': {}, 'prices': {'PRO': None, 'PREMIUM': None}, 'preview_only': True}
    assert not any(x['price'] for x in cfg['plans'])
    assert client.get('/api/auth/me', headers=student['headers']).status_code == 200
    res = client.post('/api/billing/manual/request', headers=student['headers'], json={'plan': 'PRO', 'preferred_contact': 'email'})
    assert res.status_code == 403 and res.json()['detail']['code'] == 'preview_only'
