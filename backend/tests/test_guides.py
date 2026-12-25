from app.services import guides


def test_every_guide_is_complete_and_its_treatment_numbers_are_quoted():
    found = guides.load_all()
    assert found
    for key, guide in found.items():
        assert guides.check(guide) == [], key


def test_guide_needs_a_session(client):
    subject, topic = next(iter(guides.load_all()))
    assert client.get(f'/api/guides/{subject}/{topic}').status_code == 401
