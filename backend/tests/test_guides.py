from app.services import guides


def test_every_guide_is_complete_and_its_treatment_numbers_are_quoted():
    found = guides.load_all()
    assert found
    for key, guide in found.items():
        assert guides.check(guide) == [], key


def test_guide_needs_a_session(client):
    subject, topic = next(iter(guides.load_all()))
    assert client.get(f'/api/guides/{subject}/{topic}').status_code == 401


def test_arabic_guides_match_english_line_by_line():
    import re

    def numbers(text):
        return sorted(n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", re.sub(r"(?<=\d)[ \u00a0](?=\d{3}\b)", "", text)))

    for key, guide in guides.load_all().items():
        if "ar" not in guide:
            continue
        for section in guides.SECTIONS:
            en, ar = guide["en"][section], guide["ar"][section]
            assert len(en) == len(ar), (key, section)
            for a, b in zip(en, ar):
                assert numbers(a) == numbers(b), (key, section, a)
                assert re.search("[\u0600-\u06ff]", b), (key, section, a)


def test_arabic_guide_served_with_english_fallback():
    for (subject, topic), guide in guides.load_all().items():
        assert guides.view(subject, topic, "ar")["language"] == ("ar" if "ar" in guide else "en")
