import datetime as dt

import pytest

from app.core.config import settings
from app.services import fx

XML = (b'<?xml version="1.0" encoding="windows-1251"?><ValCurs Date="26.12.2026" name="m">'
       b'<Valute><CharCode>USD</CharCode><Nominal>1</Nominal><Value>81,9040</Value></Valute>'
       b'<Valute><CharCode>EGP</CharCode><Nominal>10</Nominal><Value>15,1908</Value></Valute></ValCurs>')


@pytest.fixture(autouse=True)
def daily(monkeypatch):
    fx.reset_cache()
    monkeypatch.setattr(settings, 'DAILY_FX_PRICING', True)
    monkeypatch.setattr(settings, 'MANUAL_BILLING_EMAIL', 'billing@example.com')
    monkeypatch.setattr(fx, 'today', lambda: dt.date(2026, 12, 26))
    monkeypatch.setattr(fx, '_fetch', lambda on: XML)
    yield
    fx.reset_cache()


def test_quote_respects_nominal_and_rounds():
    assert fx.quotes()['plans'] == {'PRO': {'USD': 5, 'RUB': 410, 'EGP': 270}, 'PREMIUM': {'USD': 10, 'RUB': 819, 'EGP': 539}}


def test_stale_or_future_rate_is_refused():
    with pytest.raises(ValueError):
        fx.parse(XML, dt.date(2027, 1, 20))
    with pytest.raises(ValueError):
        fx.parse(XML, dt.date(2026, 12, 25))


def test_request_records_the_quote_the_learner_saw(client, student):
    body = {'plan': 'PRO', 'preferred_contact': 'email', 'currency': 'EGP', 'amount': 270, 'rate_date': '2026-12-26'}
    res = client.post('/api/billing/manual/request', json={**body, 'amount': 1}, headers=student['headers'])
    assert res.status_code == 409 and res.json()['detail']['code'] == 'quote_changed'
    res = client.post('/api/billing/manual/request', json=body, headers=student['headers'])
    assert res.status_code == 201, res.text
    assert (res.json()['quote_amount'], res.json()['quote_currency']) == (270, 'EGP')
    cfg = client.get('/api/subscription', headers=student['headers']).json()
    assert cfg['manual_billing']['quote']['rate_date'] == '2026-12-26'
    assert not any(p['price'] for p in cfg['plans'])


def test_no_rate_means_no_price_and_no_paid_request(client, student, monkeypatch):
    def down(on):
        raise OSError('down')
    monkeypatch.setattr(fx, '_fetch', down)
    cfg = client.get('/api/subscription', headers=student['headers']).json()['manual_billing']
    assert cfg['quote'] is None
    res = client.post('/api/billing/manual/request', json={'plan': 'PRO', 'preferred_contact': 'email', 'currency': 'RUB', 'amount': 410, 'rate_date': '2026-12-26'}, headers=student['headers'])
    assert res.status_code == 503
