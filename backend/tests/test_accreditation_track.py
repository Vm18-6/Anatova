from app.core.languages import exam_languages, published_exam
from app.seed.curriculum import EXAMS


def test_accreditation_track_uses_the_russian_bank():
    spec = next(e for e in EXAMS if e['code'] == 'russian-accreditation')
    assert spec['config'] == {'question_count': 80, 'minutes': 60, 'format': 'SBA'}
    assert len(spec['code']) <= 40 and len(spec['name']) <= 160 and len(spec['category']) <= 30
    assert exam_languages(spec['code'], 'en') == ('ru',)
    assert published_exam(spec['code'])
