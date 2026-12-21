"""Settings an administrator changes from the console, without opening Render or redeploying.

What is here: the contact and price texts, who may register and the trial, the daily AI cap, the friend-invitation, study-group, challenge and report limits, the announcement
banner, whether the AI chat is shown, and the plans themselves (which feature belongs to which plan, the daily quotas). What is NOT here on purpose: secrets (API keys, the
database address, SECRET_KEY, the Telegram token): those stay in Render's environment, where nobody can read them back out of a web page, and settings that decide whether the
server can start at all.

A change is stored in `app_settings` and applied at once to this process; other processes (and a restart) read the table again (`maybe_refresh`, at most every 20 seconds).
A setting with no row keeps the value of the environment; removing the row restores it. Nothing is applied unless a row exists or existed, so a test or a deployment that never
used the console behaves exactly as before.
"""

from __future__ import annotations

import copy
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import AppSetting

TTL_SECONDS = 20
_URL = re.compile(r"^https://[^\s]{3,200}$")
_EMAIL = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$")


@dataclass
class Spec:
    key: str
    label: str
    group: str
    kind: str  # bool | int | str | choice | url | email
    help: str = ""
    min: int | None = None
    max: int | None = None
    maxlen: int = 200
    choices: tuple[str, ...] = ()
    get: Callable[[], Any] = field(default=lambda: None)
    set: Callable[[Any], None] = field(default=lambda v: None)


def _env(name: str) -> tuple[Callable[[], Any], Callable[[Any], None]]:
    return (lambda: getattr(settings, name)), (lambda v: setattr(settings, name, v))


def _mod(module: str, name: str) -> tuple[Callable[[], Any], Callable[[Any], None]]:
    import importlib

    m = lambda: importlib.import_module(module)  # noqa: E731
    return (lambda: getattr(m(), name)), (lambda v: setattr(m(), name, v))


def _spec(key: str, label: str, group: str, kind: str, source: tuple, **kw) -> Spec:  # noqa: ANN001
    return Spec(key=key, label=label, group=group, kind=kind, get=source[0], set=source[1], **kw)


SPECS: list[Spec] = [
    _spec("ANNOUNCEMENT_TEXT", "Announcement banner (empty = none)", "Site", "str", _env("ANNOUNCEMENT_TEXT"), maxlen=300, help="Shown at the top of the web app to everyone, for example a maintenance notice or a new feature."),
    _spec("ANNOUNCEMENT_TONE", "Announcement style", "Site", "choice", _env("ANNOUNCEMENT_TONE"), choices=("info", "warn")),
    _spec("CHAT_ENABLED", "Show the AI chat (AI Tutor and conversations)", "Site", "bool", _env("CHAT_ENABLED"), help="The chat code and the API stay; this only shows or hides the pages and the menu entries for everyone, at once."),
    _spec("SUPPORT_EMAIL", "Support e-mail (named on the privacy and terms pages)", "Contact and prices", "email", _env("SUPPORT_EMAIL")),
    _spec("SUPPORT_TELEGRAM_URL", "Support Telegram link (https://t.me/...)", "Contact and prices", "url", _env("SUPPORT_TELEGRAM_URL")),
    _spec("MANUAL_BILLING_TELEGRAM_URL", "Subscription contact: Telegram link", "Contact and prices", "url", _env("MANUAL_BILLING_TELEGRAM_URL"), help="At least one of the three contacts must stay filled, or nobody can subscribe."),
    _spec("MANUAL_BILLING_WHATSAPP_URL", "Subscription contact: WhatsApp link", "Contact and prices", "url", _env("MANUAL_BILLING_WHATSAPP_URL")),
    _spec("MANUAL_BILLING_EMAIL", "Subscription contact: e-mail", "Contact and prices", "email", _env("MANUAL_BILLING_EMAIL")),
    _spec("MANUAL_PRICE_PRO", "Price shown for PRO (text with the currency, per 30 days)", "Contact and prices", "str", _env("MANUAL_PRICE_PRO"), maxlen=40, help='For example "300 EGP". Display only: it never grants anything.'),
    _spec("MANUAL_PRICE_PREMIUM", "Price shown for PREMIUM", "Contact and prices", "str", _env("MANUAL_PRICE_PREMIUM"), maxlen=40),
    _spec("ALLOW_REGISTRATION", "Allow new sign-ups", "Access", "bool", _env("ALLOW_REGISTRATION")),
    _spec("NEW_USER_TRIAL_PLAN", "Plan a new account gets for the trial", "Access", "choice", _env("NEW_USER_TRIAL_PLAN"), choices=("FREE", "PRO", "PREMIUM")),
    _spec("NEW_USER_TRIAL_DAYS", "Trial length in days (0 = new accounts start on FREE)", "Access", "int", _env("NEW_USER_TRIAL_DAYS"), min=0, max=365),
    _spec("GLOBAL_DAILY_LLM_CALLS", "Daily cap of AI calls for the whole platform (0 = no cap)", "AI", "int", _env("GLOBAL_DAILY_LLM_CALLS"), min=0, max=1_000_000, help="Past the cap, answers fall back to a summary of the sources."),
    _spec("HOLD_UNREVIEWED_SOURCES", "Keep unreviewed teaching summaries out of answers", "AI", "bool", _env("HOLD_UNREVIEWED_SOURCES")),
    _spec("REFERRAL_REWARD_DAYS", "Friend invitation: days of PRO for each", "Community", "int", _mod("app.services.referrals", "REWARD_DAYS"), min=1, max=60),
    _spec("REFERRAL_MIN_ANSWERS", "Friend invitation: questions the friend must answer", "Community", "int", _mod("app.services.referrals", "MIN_ANSWERS"), min=1, max=200),
    _spec("REFERRAL_MAX_REWARDS", "Friend invitation: friends an inviter is rewarded for", "Community", "int", _mod("app.services.referrals", "MAX_REWARDS"), min=0, max=100),
    _spec("GROUPS_MAX_OWNED", "Study groups: most a learner can own", "Community", "int", _mod("app.api.groups", "MAX_OWNED"), min=0, max=20),
    _spec("GROUPS_MAX_JOINED", "Study groups: most a learner can be in", "Community", "int", _mod("app.api.groups", "MAX_JOINED"), min=1, max=50),
    _spec("GROUPS_MAX_MEMBERS", "Study groups: members per group", "Community", "int", _mod("app.api.groups", "MAX_MEMBERS"), min=2, max=2000),
    _spec("CHALLENGE_QUESTIONS_PER_WEEK", "Weekly challenge: questions per week (from the next week)", "Community", "int", _mod("app.api.challenge", "QUESTIONS_PER_WEEK"), min=5, max=30),
    _spec("REPORTS_MAX_PER_DAY", "Question reports: most a learner can send a day", "Community", "int", _mod("app.api.reports", "MAX_PER_DAY"), min=1, max=200),
]
BY_KEY = {s.key: s for s in SPECS}
PLAN_FEATURES_KEY = "plans.features"
PLAN_QUOTAS_KEY = "plans.quotas"
PLANS = ("FREE", "PRO", "PREMIUM")
_defaults: dict[str, Any] = {}
_applied: set[str] = set()
_loaded_at = 0.0


def _remember_default(key: str, value: Any) -> None:
    _defaults.setdefault(key, copy.deepcopy(value))


def clean(spec: Spec, value: Any) -> Any:
    """The value in its type, or ValueError with a sentence for the administrator."""
    k = spec.kind
    if k == "bool":
        if not isinstance(value, bool):
            raise ValueError("Use on or off.")
        return value
    if k == "int":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
            raise ValueError("Use a whole number.")
        v = int(value)
        if (spec.min is not None and v < spec.min) or (spec.max is not None and v > spec.max):
            raise ValueError(f"Use a number from {spec.min} to {spec.max}.")
        return v
    if not isinstance(value, str):
        raise ValueError("Use text.")
    v = " ".join(value.split()) if k != "str" else value.strip()
    if len(v) > spec.maxlen:
        raise ValueError(f"At most {spec.maxlen} characters.")
    if k == "choice" and v not in spec.choices:
        raise ValueError(f"Choose one of: {', '.join(spec.choices)}.")
    if k == "url" and v and not _URL.match(v):
        raise ValueError("Use a link that starts with https://")
    if k == "email" and v and not _EMAIL.match(v):
        raise ValueError("Use an e-mail address like name@example.com")
    return v


def validate_contacts(values: dict[str, Any]) -> None:
    """At least one subscription contact must stay (the platform refuses to start without one; the console must not make that state reachable)."""
    if not any(values.get(k) for k in ("MANUAL_BILLING_TELEGRAM_URL", "MANUAL_BILLING_WHATSAPP_URL", "MANUAL_BILLING_EMAIL")) and settings.is_production:
        raise ValueError("Keep at least one subscription contact (Telegram, WhatsApp or e-mail): otherwise nobody can subscribe.")


def current(spec: Spec) -> Any:
    return spec.get()


def plan_defaults() -> tuple[dict, dict]:
    from app.services import entitlements as ent

    _remember_default(PLAN_FEATURES_KEY, ent.FEATURE_MIN_PLAN)
    _remember_default(PLAN_QUOTAS_KEY, ent.QUOTAS)
    return copy.deepcopy(_defaults[PLAN_FEATURES_KEY]), copy.deepcopy(_defaults[PLAN_QUOTAS_KEY])


def clean_features(value: Any) -> dict[str, str]:
    df, _ = plan_defaults()
    if not isinstance(value, dict) or set(value) != set(df):
        raise ValueError("Give the plan of every feature (and no other feature).")
    if any(p not in PLANS for p in value.values()):
        raise ValueError("A plan must be FREE, PRO or PREMIUM.")
    return {k: value[k] for k in df}


def clean_quotas(value: Any) -> dict[str, dict[str, int | None]]:
    _, dq = plan_defaults()
    if not isinstance(value, dict) or set(value) != set(dq):
        raise ValueError("Give the quotas of FREE, PRO and PREMIUM.")
    out: dict[str, dict[str, int | None]] = {}
    for plan, kinds in dq.items():
        got = value[plan]
        if not isinstance(got, dict) or set(got) != set(kinds):
            raise ValueError(f"{plan}: give a quota for {', '.join(kinds)}.")
        for kind, v in got.items():
            if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 100_000):
                raise ValueError(f"{plan} {kind}: a whole number from 0 to 100000, or empty for no limit.")
        out[plan] = {k: got[k] for k in kinds}
    return out


def _apply_plans(features: dict | None, quotas: dict | None) -> None:
    from app.services import entitlements as ent

    df, dq = plan_defaults()
    f = features if features is not None else df
    q = quotas if quotas is not None else dq
    ent.FEATURE_MIN_PLAN.clear()
    ent.FEATURE_MIN_PLAN.update(f)
    for plan in dq:
        ent.QUOTAS[plan].clear()
        ent.QUOTAS[plan].update(q[plan])


def apply_one(key: str, value: Any) -> None:
    spec = BY_KEY[key]
    _remember_default(key, spec.get())
    spec.set(value)
    _applied.add(key)


def apply_overrides(db: Session) -> int:
    """Read the table and bring this process in line: rows are applied, rows that disappeared restore the environment's value. Returns how many rows exist."""
    global _loaded_at
    rows = {r.key: r.value for r in db.scalars(select(AppSetting))}
    for key, spec in BY_KEY.items():
        if key in rows:
            try:
                apply_one(key, clean(spec, rows[key]))
            except ValueError:
                continue  # a stored value that no longer passes the rules is ignored
        elif key in _applied:
            spec.set(copy.deepcopy(_defaults[key]))
            _applied.discard(key)
    if PLAN_FEATURES_KEY in rows or PLAN_QUOTAS_KEY in rows or PLAN_FEATURES_KEY in _applied or PLAN_QUOTAS_KEY in _applied:
        try:
            feats = clean_features(rows[PLAN_FEATURES_KEY]) if PLAN_FEATURES_KEY in rows else None
            quotas = clean_quotas(rows[PLAN_QUOTAS_KEY]) if PLAN_QUOTAS_KEY in rows else None
        except ValueError:
            feats = quotas = None
        _apply_plans(feats, quotas)
        for k, present in ((PLAN_FEATURES_KEY, PLAN_FEATURES_KEY in rows), (PLAN_QUOTAS_KEY, PLAN_QUOTAS_KEY in rows)):
            (_applied.add if present else _applied.discard)(k)
    _loaded_at = time.monotonic()
    return len(rows)


def maybe_refresh(db: Session) -> None:
    """Re-read the table when it is older than TTL_SECONDS (a second worker picks up a change within seconds)."""
    if time.monotonic() - _loaded_at > TTL_SECONDS:
        try:
            apply_overrides(db)
        except Exception:  # noqa: BLE001 - a missing table during a rollout must not take the site down
            db.rollback()


def set_value(db: Session, key: str, value: Any, user_id: str | None) -> Any:
    spec = BY_KEY.get(key)
    if not spec:
        raise KeyError(key)
    v = clean(spec, value)
    merged = {s.key: (v if s.key == key else s.get()) for s in SPECS}
    validate_contacts(merged)
    row = db.get(AppSetting, key)
    if row:
        row.value, row.updated_by = v, user_id
    else:
        db.add(AppSetting(key=key, value=v, updated_by=user_id))
    db.commit()
    apply_one(key, v)
    return v


def reset_value(db: Session, key: str) -> None:
    if key not in BY_KEY:
        raise KeyError(key)
    db.execute(delete(AppSetting).where(AppSetting.key == key))
    db.commit()
    apply_overrides(db)


def save_plans(db: Session, features: Any, quotas: Any, user_id: str | None) -> None:
    f = clean_features(features) if features is not None else None
    q = clean_quotas(quotas) if quotas is not None else None
    for key, val in ((PLAN_FEATURES_KEY, f), (PLAN_QUOTAS_KEY, q)):
        if val is None:
            continue
        row = db.get(AppSetting, key)
        if row:
            row.value, row.updated_by = val, user_id
        else:
            db.add(AppSetting(key=key, value=val, updated_by=user_id))
    db.commit()
    apply_overrides(db)


def reset_plans(db: Session) -> None:
    db.execute(delete(AppSetting).where(AppSetting.key.in_([PLAN_FEATURES_KEY, PLAN_QUOTAS_KEY])))
    db.commit()
    apply_overrides(db)


def overview(db: Session) -> dict:
    rows = {r.key: r for r in db.scalars(select(AppSetting))}
    groups: dict[str, list[dict]] = {}
    for s in SPECS:
        _remember_default(s.key, s.get() if s.key not in _applied else _defaults.get(s.key))
        groups.setdefault(s.group, []).append({
            "key": s.key, "label": s.label, "kind": s.kind, "help": s.help, "min": s.min, "max": s.max, "maxlen": s.maxlen, "choices": list(s.choices),
            "value": s.get(), "default": _defaults.get(s.key), "overridden": s.key in rows,
            "updated_at": rows[s.key].updated_at if s.key in rows else None,
        })
    from app.services import entitlements as ent

    df, dq = plan_defaults()
    return {
        "groups": [{"name": n, "items": items} for n, items in groups.items()],
        "plans": {
            "names": list(PLANS), "features": dict(ent.FEATURE_MIN_PLAN), "default_features": df, "labels": ent.FEATURE_LABELS,
            "quotas": {p: dict(v) for p, v in ent.QUOTAS.items()}, "default_quotas": dq,
            "overridden": {"features": PLAN_FEATURES_KEY in rows, "quotas": PLAN_QUOTAS_KEY in rows},
        },
    }
