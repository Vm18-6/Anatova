"""Choose one published language variant of a reviewed bilingual concept."""
from sqlalchemy import case, func, literal, select

from app.db.models import Question


def preferred_variant_ids(candidates, preferred: str):
    """Rank only eligible rows so unavailable translations don't hide English fallback.

    The input must already apply language, access, taxonomy and visibility rules.
    Untagged questions are independent, including legacy translations without a shared ID.
    """
    concept = func.nullif(Question.validation['concept_id'].as_string(), '')
    identity = case((concept.is_not(None), literal('concept:') + concept), else_=literal('question:') + Question.id)
    rank = func.row_number().over(
        partition_by=(Question.subject_id, Question.topic_id, identity),
        order_by=(case((Question.language == preferred, 0), else_=1), Question.id),
    ).label('variant_rank')
    rows = candidates.with_only_columns(Question.id.label('id'), rank).order_by(None).subquery()
    return select(rows.c.id).where(rows.c.variant_rank == 1)
