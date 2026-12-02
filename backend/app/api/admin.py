from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.models import User
from app.schemas.admin import AdminUserList, AdminUserOut, RoleChange
from app.services.audit import AuditOp, log_event

# Toutes les routes de ce fichier exigent le rôle admin.
router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


def _get_user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable")
    return user


@router.get("/session")
def admin_session(admin: User = Depends(require_admin)):
    """Confirme que le jeton appartient à un administrateur."""
    role = getattr(admin.role, "value", admin.role)
    return {"username": admin.username, "email": admin.email, "role": role}


@router.get("/users", response_model=AdminUserList)
def list_users(
    search: str | None = Query(None, max_length=100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Liste des utilisateurs, avec recherche par e-mail ou nom d'utilisateur."""
    query = select(User)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.where(or_(User.email.ilike(pattern), User.username.ilike(pattern)))

    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(User.id).limit(limit).offset(offset)).all()
    return AdminUserList(total=total, items=[AdminUserOut.model_validate(u) for u in rows])


@router.patch("/users/{user_id}/role", response_model=AdminUserOut)
def change_user_role(
    user_id: int,
    body: RoleChange,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Change le rôle d'un utilisateur (action tracée dans audit_log)."""
    if user_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vous ne pouvez pas modifier votre propre rôle",
        )
    target = _get_user_or_404(db, user_id)

    old_role = target.role
    if old_role != body.role:
        target.role = body.role
        db.commit()
        db.refresh(target)
        log_event(
            AuditOp.ADMIN_ROLE_CHANGE,
            user_id=admin.id,
            details={"target_user_id": target.id, "old_role": old_role, "new_role": body.role},
            request=request,
        )
    return target


@router.post("/users/{user_id}/block", response_model=AdminUserOut)
def block_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Bloque un compte : plus de connexion, plus de renouvellement, plus d'accès aux routes."""
    if user_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vous ne pouvez pas bloquer votre propre compte",
        )
    target = _get_user_or_404(db, user_id)

    if not target.is_blocked:
        target.is_blocked = True
        db.commit()
        db.refresh(target)
        log_event(
            AuditOp.ADMIN_USER_BLOCK,
            user_id=admin.id,
            details={"target_user_id": target.id},
            request=request,
        )
    return target


@router.post("/users/{user_id}/unblock", response_model=AdminUserOut)
def unblock_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Débloque un compte."""
    target = _get_user_or_404(db, user_id)

    if target.is_blocked:
        target.is_blocked = False
        db.commit()
        db.refresh(target)
        log_event(
            AuditOp.ADMIN_USER_UNBLOCK,
            user_id=admin.id,
            details={"target_user_id": target.id},
            request=request,
        )
    return target