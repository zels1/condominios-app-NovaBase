"""Gestão de todos os utilizadores da plataforma (só super_admin): criar, atribuir
permissões (tipo de conta e condomínios que administra), apagar e gerir o acesso
(conta de login e palavra-passe)."""
import os
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..auth import get_current_user
from ..database import get_db
from ..services.ownership import normalize
from ..services.storage import (StorageError, create_auth_user, delete_auth_user, get_auth_user,
                                invite_user, set_auth_password, update_auth_email)

router = APIRouter(prefix="/platform/users", tags=["Utilizadores"])

ROLES = {"owner": models.UserRole.owner, "admin": models.UserRole.admin, "super_admin": models.UserRole.super_admin}


def require_super_admin(user: models.User = Depends(get_current_user)) -> models.User:
    if user.role != models.UserRole.super_admin:
        raise HTTPException(403, "Só o administrador principal da plataforma (super_admin) pode gerir utilizadores.")
    return user


class UserCreatePayload(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    phone: Optional[str] = None
    role: str = "owner"
    condominium_ids: List[str] = []  # condomínios que passa a administrar (admin / super_admin)
    password: Optional[str] = Field(None, min_length=8, max_length=72)  # cria já o acesso com esta palavra-passe
    send_invite: bool = False  # ou envia convite por email para a pessoa definir a palavra-passe


class UserUpdatePayload(BaseModel):
    email: Optional[EmailStr] = None
    full_name: Optional[str] = Field(None, min_length=1, max_length=200)
    phone: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    condominium_ids: Optional[List[str]] = None


class PasswordPayload(BaseModel):
    password: str = Field(min_length=8, max_length=72)


def _get(db: Session, user_id: str) -> models.User:
    u = db.query(models.User).filter(models.User.id == user_id).first()
    if not u:
        raise HTTPException(404, "Utilizador não encontrado.")
    return u


def _role(value: str) -> models.UserRole:
    if value not in ROLES:
        raise HTTPException(400, "Tipo de conta inválido: usa owner, admin ou super_admin.")
    return ROLES[value]


def _other_super_admins(db: Session, user_id: str) -> int:
    return db.query(models.User).filter(models.User.role == models.UserRole.super_admin,
                                        models.User.is_active == True, models.User.id != user_id).count()  # noqa: E712


def _set_condos(db: Session, user: models.User, condominium_ids: List[str]):
    """O utilizador passa a administrar exatamente estes condomínios (cada condomínio tem um
    administrador: os que já tinham outro passam para este)."""
    wanted = set(condominium_ids or [])
    if wanted:
        found = {c.id for c in db.query(models.Condominium).filter(models.Condominium.id.in_(wanted)).all()}
        if found != wanted:
            raise HTTPException(400, "Um dos condomínios indicados não existe.")
    for c in db.query(models.Condominium).filter(models.Condominium.admin_user_id == user.id).all():
        if c.id not in wanted:
            c.admin_user_id = None
    for c in db.query(models.Condominium).filter(models.Condominium.id.in_(wanted)).all() if wanted else []:
        c.admin_user_id = user.id


def _out(db: Session, u: models.User, condos_by_admin: dict, fractions_by_user: dict) -> dict:
    return {
        "id": u.id, "email": u.email, "full_name": u.full_name, "phone": u.phone,
        "role": u.role.value if hasattr(u.role, "value") else u.role,
        "is_active": u.is_active, "has_login": bool(u.supabase_user_id),
        "created_at": u.created_at.isoformat() if getattr(u, "created_at", None) else None,
        "condominiums": condos_by_admin.get(u.id, []),
        "fractions": fractions_by_user.get(u.id, []),
    }


def _indexes(db: Session):
    condos_by_admin = {}
    for c in db.query(models.Condominium).order_by(models.Condominium.name).all():
        if c.admin_user_id:
            condos_by_admin.setdefault(c.admin_user_id, []).append({"id": c.id, "name": c.name})
    fractions_by_user = {}
    rows = (db.query(models.FractionOwner.user_id, models.Fraction.identifier, models.Condominium.name)
            .join(models.Fraction, models.FractionOwner.fraction_id == models.Fraction.id)
            .join(models.Condominium, models.Fraction.condominium_id == models.Condominium.id)
            .filter(models.FractionOwner.user_id.isnot(None)).all())
    for uid, ident, cname in rows:
        fractions_by_user.setdefault(uid, []).append({"fraction": ident, "condominium": cname})
    return condos_by_admin, fractions_by_user


def _audit(db, admin, action, target, details=None):
    db.add(models.AuditLog(user_id=admin.id, action=action, entity_type="user", entity_id=target.id if target else None,
                           details=details))


@router.get("")
def list_users(db: Session = Depends(get_db), admin: models.User = Depends(require_super_admin)):
    condos_by_admin, fractions_by_user = _indexes(db)
    users = db.query(models.User).order_by(models.User.full_name).all()
    return [_out(db, u, condos_by_admin, fractions_by_user) for u in users]


@router.get("/condominiums")
def list_condominiums(db: Session = Depends(get_db), admin: models.User = Depends(require_super_admin)):
    names = dict(db.query(models.User.id, models.User.full_name).all())
    return [{"id": c.id, "name": c.name, "admin_user_id": c.admin_user_id, "admin_name": names.get(c.admin_user_id)}
            for c in db.query(models.Condominium).order_by(models.Condominium.name).all()]


@router.post("")
def create_user(payload: UserCreatePayload, db: Session = Depends(get_db), admin: models.User = Depends(require_super_admin)):
    email = payload.email.strip().lower()
    if db.query(models.User.id).filter(func.lower(models.User.email) == email).first():
        raise HTTPException(409, "Já existe um utilizador com este email.")
    role = _role(payload.role)
    if payload.password and payload.send_invite:
        raise HTTPException(400, "Escolhe só uma opção: definir a palavra-passe ou enviar convite.")
    user = models.User(email=email, full_name=payload.full_name.strip(), phone=(payload.phone or "").strip() or None,
                       role=role, is_active=True)
    db.add(user)
    db.flush()
    if role != models.UserRole.owner and payload.condominium_ids:
        _set_condos(db, user, payload.condominium_ids)
    access = "none"
    try:
        if payload.password:
            user.supabase_user_id = create_auth_user(email, payload.password, user.full_name)
            access = "password"
        elif payload.send_invite:
            access = invite_user(email, user.full_name, (os.getenv("FRONTEND_URL") or "").rstrip("/") or None)
    except StorageError as e:
        db.rollback()
        raise HTTPException(502, str(e))
    _audit(db, admin, "user.created", user, {"role": role.value, "access": access})
    db.commit()
    condos_by_admin, fractions_by_user = _indexes(db)
    return {"user": _out(db, user, condos_by_admin, fractions_by_user), "access": access}


@router.put("/{user_id}")
def update_user(user_id: str, payload: UserUpdatePayload, db: Session = Depends(get_db),
                admin: models.User = Depends(require_super_admin)):
    user = _get(db, user_id)
    is_self = user.id == admin.id
    if payload.role is not None:
        new_role = _role(payload.role)
        if new_role != user.role:
            if is_self:
                raise HTTPException(400, "Não podes mudar o teu próprio tipo de conta.")
            if user.role == models.UserRole.super_admin and not _other_super_admins(db, user.id):
                raise HTTPException(400, "Tem de existir pelo menos um super_admin ativo.")
            user.role = new_role
            if new_role == models.UserRole.owner:
                _set_condos(db, user, [])  # um condómino não administra condomínios
    if payload.is_active is not None and payload.is_active != user.is_active:
        if is_self:
            raise HTTPException(400, "Não podes desativar a tua própria conta.")
        if not payload.is_active and user.role == models.UserRole.super_admin and not _other_super_admins(db, user.id):
            raise HTTPException(400, "Tem de existir pelo menos um super_admin ativo.")
        user.is_active = payload.is_active
    if payload.condominium_ids is not None and user.role != models.UserRole.owner:
        _set_condos(db, user, payload.condominium_ids)
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.phone is not None:
        user.phone = payload.phone.strip() or None
    if payload.email is not None:
        email = payload.email.strip().lower()
        if email != (user.email or "").lower():
            if db.query(models.User.id).filter(func.lower(models.User.email) == email, models.User.id != user.id).first():
                raise HTTPException(409, "Já existe outro utilizador com este email.")
            if user.supabase_user_id:
                try:
                    update_auth_email(user.supabase_user_id, email)
                except StorageError as e:
                    raise HTTPException(502, str(e))
            user.email = email
    _audit(db, admin, "user.updated", user)
    db.commit()
    condos_by_admin, fractions_by_user = _indexes(db)
    return _out(db, user, condos_by_admin, fractions_by_user)


@router.delete("/{user_id}")
def delete_user(user_id: str, db: Session = Depends(get_db), admin: models.User = Depends(require_super_admin)):
    """Apaga o utilizador: deixa de administrar condomínios, sai das frações (os comproprietários
    ficam com as partes reajustadas) e perde o acesso. O histórico (pagamentos, ocorrências,
    quotas emitidas) mantém-se, sem o nome ligado."""
    user = _get(db, user_id)
    if user.id == admin.id:
        raise HTTPException(400, "Não podes apagar a tua própria conta.")
    if user.role == models.UserRole.super_admin and not _other_super_admins(db, user.id):
        raise HTTPException(400, "Tem de existir pelo menos um super_admin ativo.")
    uid, email, sid = user.id, user.email, user.supabase_user_id
    condos = [c.name for c in db.query(models.Condominium).filter(models.Condominium.admin_user_id == uid).all()]
    db.query(models.Condominium).filter(models.Condominium.admin_user_id == uid).update(
        {models.Condominium.admin_user_id: None}, synchronize_session=False)
    fraction_ids = [r[0] for r in db.query(models.FractionOwner.fraction_id).filter(models.FractionOwner.user_id == uid).all()]
    # as cobranças emitidas em nome dele guardam o nome (billed_to) antes de perder a ligação
    links = db.query(models.FractionOwner).filter(models.FractionOwner.user_id == uid).all()
    for link in links:
        db.query(models.Quota).filter(models.Quota.owner_link_id == link.id, models.Quota.billed_to.is_(None)).update(
            {models.Quota.billed_to: user.full_name}, synchronize_session=False)
    db.query(models.FractionOwner).filter(models.FractionOwner.user_id == uid).delete(synchronize_session=False)
    for model, col in [
        (models.Proxy, models.Proxy.proxy_holder_user_id), (models.Payment, models.Payment.recorded_by),
        (models.Occurrence, models.Occurrence.reported_by), (models.OccurrenceUpdate, models.OccurrenceUpdate.updated_by),
        (models.MaintenanceLog, models.MaintenanceLog.created_by), (models.Vote, models.Vote.cast_by_user_id),
        (models.Document, models.Document.uploaded_by), (models.Communication, models.Communication.sent_by),
        (models.AuditLog, models.AuditLog.user_id), (models.PlatformSetting, models.PlatformSetting.updated_by),
    ]:
        db.query(model).filter(col == uid).update({col: None}, synchronize_session=False)
    db.flush()
    for fid in set(fraction_ids):
        normalize(db, fid)
    db.query(models.User).filter(models.User.id == uid).delete(synchronize_session=False)
    _audit(db, admin, "user.deleted", None, {"email": email, "condominiums": condos})
    db.commit()
    login_deleted = True
    if sid:
        try:
            delete_auth_user(sid)
        except StorageError:
            login_deleted = False
    return {"ok": True, "condominiums_without_admin": condos, "fractions_unlinked": len(fraction_ids),
            "login_deleted": login_deleted}


# ---------- Acesso (conta de login e palavra-passe) ----------
@router.get("/{user_id}/account")
def get_access(user_id: str, db: Session = Depends(get_db), admin: models.User = Depends(require_super_admin)):
    user = _get(db, user_id)
    info = None
    if user.supabase_user_id:
        try:
            info = get_auth_user(user.supabase_user_id)
        except StorageError:
            info = None
    return {"has_account": bool(user.supabase_user_id), "email": user.email, "is_active": user.is_active,
            "last_sign_in_at": (info or {}).get("last_sign_in_at"), "created_at": (info or {}).get("created_at")}


@router.post("/{user_id}/account")
def create_access(user_id: str, payload: PasswordPayload, db: Session = Depends(get_db),
                  admin: models.User = Depends(require_super_admin)):
    user = _get(db, user_id)
    try:
        if user.supabase_user_id:
            set_auth_password(user.supabase_user_id, payload.password)
            sid = user.supabase_user_id
        else:
            sid = create_auth_user(user.email, payload.password, user.full_name)
    except StorageError as e:
        raise HTTPException(502, str(e))
    other = db.query(models.User).filter(models.User.supabase_user_id == sid, models.User.id != user.id).first()
    if other:
        raise HTTPException(409, f"Essa conta de login já está ligada a outro utilizador ({other.email}).")
    user.supabase_user_id = sid
    _audit(db, admin, "access.created", user)
    db.commit()
    return {"ok": True, "has_account": True}


@router.put("/{user_id}/password")
def change_password(user_id: str, payload: PasswordPayload, db: Session = Depends(get_db),
                    admin: models.User = Depends(require_super_admin)):
    user = _get(db, user_id)
    if not user.supabase_user_id:
        raise HTTPException(409, "Este utilizador ainda não tem acesso: cria primeiro o acesso.")
    try:
        set_auth_password(user.supabase_user_id, payload.password)
    except StorageError as e:
        raise HTTPException(502, str(e))
    _audit(db, admin, "access.password_changed", user)
    db.commit()
    return {"ok": True}


@router.delete("/{user_id}/account")
def delete_access(user_id: str, db: Session = Depends(get_db), admin: models.User = Depends(require_super_admin)):
    user = _get(db, user_id)
    if user.id == admin.id:
        raise HTTPException(400, "Não podes apagar o teu próprio acesso.")
    if not user.supabase_user_id:
        return {"ok": True, "has_account": False}
    try:
        delete_auth_user(user.supabase_user_id)
    except StorageError as e:
        raise HTTPException(502, str(e))
    user.revoked_auth_id = user.supabase_user_id
    user.supabase_user_id = None
    _audit(db, admin, "access.deleted", user)
    db.commit()
    return {"ok": True, "has_account": False}


@router.post("/{user_id}/invite")
def send_invite(user_id: str, db: Session = Depends(get_db), admin: models.User = Depends(require_super_admin)):
    user = _get(db, user_id)
    try:
        status = invite_user(user.email, user.full_name, (os.getenv("FRONTEND_URL") or "").rstrip("/") or None)
    except StorageError as e:
        raise HTTPException(502, str(e))
    _audit(db, admin, "access.invite_sent", user)
    db.commit()
    return {"ok": True, "status": status}
