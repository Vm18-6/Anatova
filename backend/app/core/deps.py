from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.models import AuditLog, User
from app.db.session import get_db
from app.services import entitlements as ent

bearer = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    if not creds or creds.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = decode_access_token(creds.credentials)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired", headers={"WWW-Authenticate": "Bearer"}) from None
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid token", headers={"WWW-Authenticate": "Bearer"}) from None
    user = db.get(User, payload.get("sub"))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account not found or disabled")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return user


def require_editor(user: User = Depends(get_current_user)) -> User:
    if user.role not in ("admin", "editor"):
        raise HTTPException(status_code=403, detail="Editor privileges required")
    return user


def feature_required(feature: str):
    """Dependency factory: 403 with an upgrade hint unless the user's plan/overrides include the feature."""

    def dep(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        ent.require_feature(db, user, feature)
        return user

    return dep


def audit(db: Session, request: Request | None, user_id: str | None, action: str, entity: str = "", entity_id: str = "", **meta) -> None:
    db.add(
        AuditLog(
            user_id=user_id, action=action, entity=entity, entity_id=str(entity_id),
            ip=client_ip(request) if request else "", user_agent=(request.headers.get("user-agent", "")[:200] if request else ""), meta=meta,
        )
    )
    db.commit()
