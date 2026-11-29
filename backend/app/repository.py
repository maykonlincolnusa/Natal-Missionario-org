import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.dedup import evaluate_household_duplicates
from app.models import AuditLog, Beneficiary, User
from app.schemas import (
    BeneficiaryCreate,
    BeneficiaryOrigin,
    BeneficiaryStatus,
    only_digits,
)
from app.security import compute_cpf_hash, decrypt_pii, encrypt_pii, mask_cpf


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _parse_reasons(raw: str | None) -> list[str]:
    decrypted = decrypt_pii(raw)
    if not decrypted:
        return []
    try:
        parsed = json.loads(decrypted)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


def _parse_extras(raw: str | None) -> dict[str, str]:
    decrypted = decrypt_pii(raw)
    if not decrypted:
        return {}
    try:
        parsed = json.loads(decrypted)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items()}
    except (ValueError, TypeError):
        pass
    return {}


class ConflictError(Exception):
    """Raised when a unique constraint (email or CPF) is violated."""

    def __init__(self, message: str, existing_protocolo: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.existing_protocolo = existing_protocolo


@dataclass
class UserRecord:
    id: int
    nome: str
    email: str
    password_hash: str
    role: str
    active: bool
    created_at: datetime


@dataclass
class BeneficiaryRecord:
    id: int
    protocolo: str
    nome: str
    nome_mae: str | None
    cpf: str
    cpf_masked: str
    telefone: str
    email: str | None
    sem_endereco_fixo: bool
    endereco_cep: str | None
    endereco_rua: str | None
    endereco_numero: str | None
    endereco_bairro: str | None
    endereco_complemento: str | None
    maps_place_id: str | None
    maps_formatted_address: str | None
    maps_lat: float | None
    maps_lng: float | None
    dados_extras: dict[str, str]
    observacoes: str | None
    origem: str
    status: str
    duplicate_score: int
    duplicate_flag: bool
    duplicate_reasons: list[str]
    duplicate_reviewed: bool
    cadastrado_por_id: int | None
    cadastrado_por_nome: str | None
    lgpd_consent_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DataRepository(Protocol):
    def init_and_seed_admin(self, nome: str, email: str, password_hash: str) -> None: ...
    def get_user_by_email(self, email: str) -> UserRecord | None: ...
    def get_user_by_id(self, user_id: int) -> UserRecord | None: ...
    def create_user(self, nome: str, email: str, password_hash: str, role: str) -> UserRecord: ...
    def update_user_password(self, user_id: int, new_password_hash: str) -> bool: ...
    def create_beneficiary(
        self,
        payload: BeneficiaryCreate,
        origem: BeneficiaryOrigin,
        volunteer: UserRecord | None = None,
    ) -> BeneficiaryRecord: ...
    def list_beneficiaries(
        self,
        q: str | None = None,
        origem: BeneficiaryOrigin | None = None,
        status_filter: BeneficiaryStatus | None = None,
        only_duplicates: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[BeneficiaryRecord], int]: ...
    def get_stats(self) -> dict[str, int]: ...
    def list_all_beneficiaries(self) -> list[BeneficiaryRecord]: ...
    def find_beneficiary_for_checkin(self, query: str) -> BeneficiaryRecord | None: ...
    def get_beneficiary_by_id(self, beneficiary_id: int) -> BeneficiaryRecord | None: ...
    def update_beneficiary_status(
        self,
        beneficiary_id: int,
        status: BeneficiaryStatus,
        observacoes: str | None = None,
        duplicate_reviewed: bool | None = None,
    ) -> BeneficiaryRecord | None: ...
    def delete_beneficiary(self, beneficiary_id: int) -> bool: ...
    def record_audit_log(
        self,
        action: str,
        actor_id: int | None = None,
        actor_email: str | None = None,
        target_id: str | None = None,
        ip_address: str | None = None,
        details: str | None = None,
    ) -> None: ...


def _user_from_orm(u: User) -> UserRecord:
    return UserRecord(
        id=u.id,
        nome=u.nome,
        email=u.email,
        password_hash=u.password_hash,
        role=u.role,
        active=u.active,
        created_at=_ensure_utc(u.created_at),
    )


def _beneficiary_from_orm(b: Beneficiary) -> BeneficiaryRecord:
    cpf_plain = decrypt_pii(b.cpf) or ""
    return BeneficiaryRecord(
        id=b.id,
        protocolo=b.protocolo,
        nome=b.nome,
        nome_mae=decrypt_pii(b.nome_mae),
        cpf=cpf_plain,
        cpf_masked=mask_cpf(cpf_plain),
        telefone=decrypt_pii(b.telefone) or "",
        email=decrypt_pii(b.email),
        sem_endereco_fixo=bool(b.sem_endereco_fixo),
        endereco_cep=decrypt_pii(b.endereco_cep),
        endereco_rua=decrypt_pii(b.endereco_rua),
        endereco_numero=decrypt_pii(b.endereco_numero),
        endereco_bairro=decrypt_pii(b.endereco_bairro),
        endereco_complemento=decrypt_pii(b.endereco_complemento),
        maps_place_id=b.maps_place_id,
        maps_formatted_address=decrypt_pii(b.maps_formatted_address),
        maps_lat=b.maps_lat,
        maps_lng=b.maps_lng,
        dados_extras=_parse_extras(b.dados_extras),
        observacoes=decrypt_pii(b.observacoes),
        origem=b.origem,
        status=b.status,
        duplicate_score=int(b.duplicate_score or 0),
        duplicate_flag=bool(b.duplicate_flag),
        duplicate_reasons=_parse_reasons(b.duplicate_reasons),
        duplicate_reviewed=bool(b.duplicate_reviewed),
        cadastrado_por_id=b.cadastrado_por_id,
        cadastrado_por_nome=b.cadastrado_por_nome,
        lgpd_consent_at=_ensure_utc(b.lgpd_consent_at) if b.lgpd_consent_at else None,
        created_at=_ensure_utc(b.created_at),
        updated_at=_ensure_utc(b.updated_at),
    )


def _filter_beneficiaries(
    records: list[BeneficiaryRecord],
    q: str | None,
    origem: BeneficiaryOrigin | None,
    status_filter: BeneficiaryStatus | None,
    only_duplicates: bool = False,
) -> list[BeneficiaryRecord]:
    if q and q.strip():
        term = q.strip().lower()
        digits = only_digits(q)
        filtered: list[BeneficiaryRecord] = []
        for item in records:
            text_match = term in item.nome.lower() or term in item.protocolo.lower()
            digits_match = bool(digits) and (digits in item.cpf or digits in item.telefone)
            if text_match or digits_match:
                filtered.append(item)
        records = filtered

    if origem:
        records = [item for item in records if item.origem == origem]
    if status_filter:
        records = [item for item in records if item.status == status_filter]
    if only_duplicates:
        records = [
            item
            for item in records
            if item.duplicate_flag and not item.duplicate_reviewed and item.status != "recusado"
        ]
    return records


def _compute_stats(records: list[BeneficiaryRecord]) -> dict[str, int]:
    return {
        "total": len(records),
        "autocadastro": sum(1 for r in records if r.origem == "autocadastro"),
        "voluntario": sum(1 for r in records if r.origem == "voluntario"),
        "pendentes": sum(1 for r in records if r.status == "pendente"),
        "aprovados": sum(1 for r in records if r.status == "aprovado"),
        "entregues": sum(1 for r in records if r.status == "entregue"),
        "recusados": sum(1 for r in records if r.status == "recusado"),
        "alertas_duplicidade": sum(
            1
            for r in records
            if r.duplicate_flag and not r.duplicate_reviewed and r.status != "recusado"
        ),
    }


def _match_checkin(records: list[BeneficiaryRecord], query: str) -> BeneficiaryRecord | None:
    cleaned = query.strip()
    upper_proto = cleaned.upper()
    digits = only_digits(cleaned)

    for item in records:
        if item.protocolo.upper() == upper_proto:
            return item
        if len(digits) == 11 and item.cpf == digits:
            return item
    return None


class SQLiteRepository:
    """SQLAlchemy-backed repository with AES-256-GCM PII encryption for local dev/tests."""

    def __init__(self, session_factory: sessionmaker = SessionLocal, db_engine: Any = engine) -> None:
        self._session_factory = session_factory
        self._engine = db_engine

    def init_and_seed_admin(self, nome: str, email: str, password_hash: str) -> None:
        Base.metadata.create_all(bind=self._engine)
        normalized_email = email.strip().lower()
        with self._session_factory() as db:
            existing = db.scalar(select(User).where(User.email == normalized_email))
            if existing is None:
                db.add(
                    User(
                        nome=nome,
                        email=normalized_email,
                        password_hash=password_hash,
                        role="admin",
                        active=True,
                    )
                )
                db.commit()

    def get_user_by_email(self, email: str) -> UserRecord | None:
        normalized_email = email.strip().lower()
        with self._session_factory() as db:
            user = db.scalar(select(User).where(User.email == normalized_email))
            return _user_from_orm(user) if user else None

    def get_user_by_id(self, user_id: int) -> UserRecord | None:
        with self._session_factory() as db:
            user = db.get(User, user_id)
            return _user_from_orm(user) if user else None

    def create_user(self, nome: str, email: str, password_hash: str, role: str) -> UserRecord:
        normalized_email = email.strip().lower()
        with self._session_factory() as db:
            existing = db.scalar(select(User).where(User.email == normalized_email))
            if existing is not None:
                raise ConflictError("Já existe um voluntário cadastrado com este e-mail.")
            user = User(
                nome=nome,
                email=normalized_email,
                password_hash=password_hash,
                role=role,
                active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            return _user_from_orm(user)

    def update_user_password(self, user_id: int, new_password_hash: str) -> bool:
        with self._session_factory() as db:
            user = db.get(User, user_id)
            if user is None:
                return False
            user.password_hash = new_password_hash
            db.commit()
            return True

    def create_beneficiary(
        self,
        payload: BeneficiaryCreate,
        origem: BeneficiaryOrigin,
        volunteer: UserRecord | None = None,
    ) -> BeneficiaryRecord:
        from uuid import uuid4

        cpf_hash = compute_cpf_hash(payload.cpf)
        consent_at = _utcnow() if payload.lgpd_consent else None
        existing_records = self.list_all_beneficiaries()
        assessment = evaluate_household_duplicates(payload, existing_records)
        reasons_enc = (
            encrypt_pii(json.dumps(assessment.reasons, ensure_ascii=False))
            if assessment.reasons
            else None
        )
        extras_enc = (
            encrypt_pii(json.dumps(payload.dados_extras, ensure_ascii=False))
            if payload.dados_extras
            else None
        )

        with self._session_factory() as db:
            existing = db.scalar(select(Beneficiary).where(Beneficiary.cpf_hash == cpf_hash))
            if existing is not None:
                raise ConflictError(
                    "CPF já cadastrado.",
                    existing_protocolo=existing.protocolo,
                )

            beneficiary = Beneficiary(
                protocolo=f"TMP-{uuid4().hex[:12]}",
                nome=payload.nome,
                nome_mae=encrypt_pii(payload.nome_mae),
                cpf_hash=cpf_hash,
                cpf=encrypt_pii(payload.cpf) or "",
                telefone=encrypt_pii(payload.telefone) or "",
                email=encrypt_pii(payload.email),
                sem_endereco_fixo=payload.sem_endereco_fixo,
                endereco_cep=encrypt_pii(payload.endereco_cep),
                endereco_rua=encrypt_pii(payload.endereco_rua),
                endereco_numero=encrypt_pii(payload.endereco_numero),
                endereco_bairro=encrypt_pii(payload.endereco_bairro),
                endereco_complemento=encrypt_pii(payload.endereco_complemento),
                maps_place_id=payload.maps_place_id,
                maps_formatted_address=encrypt_pii(payload.maps_formatted_address),
                maps_lat=payload.maps_lat,
                maps_lng=payload.maps_lng,
                dados_extras=extras_enc,
                observacoes=encrypt_pii(payload.observacoes),
                origem=origem,
                status="pendente",
                duplicate_score=assessment.score,
                duplicate_flag=assessment.flagged,
                duplicate_reasons=reasons_enc,
                duplicate_reviewed=False,
                cadastrado_por_id=volunteer.id if volunteer else None,
                cadastrado_por_nome=volunteer.nome if volunteer else None,
                lgpd_consent_at=consent_at,
            )
            db.add(beneficiary)
            db.flush()
            beneficiary.protocolo = f"NM-2026-{beneficiary.id:04d}"
            db.commit()
            db.refresh(beneficiary)
            return _beneficiary_from_orm(beneficiary)

    def list_all_beneficiaries(self) -> list[BeneficiaryRecord]:
        with self._session_factory() as db:
            rows = db.scalars(
                select(Beneficiary).order_by(Beneficiary.created_at.desc(), Beneficiary.id.desc())
            ).all()
            return [_beneficiary_from_orm(row) for row in rows]

    def list_beneficiaries(
        self,
        q: str | None = None,
        origem: BeneficiaryOrigin | None = None,
        status_filter: BeneficiaryStatus | None = None,
        only_duplicates: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[BeneficiaryRecord], int]:
        records = _filter_beneficiaries(
            self.list_all_beneficiaries(),
            q,
            origem,
            status_filter,
            only_duplicates=only_duplicates,
        )
        total = len(records)
        return records[offset : offset + limit], total

    def get_stats(self) -> dict[str, int]:
        return _compute_stats(self.list_all_beneficiaries())

    def find_beneficiary_for_checkin(self, query: str) -> BeneficiaryRecord | None:
        return _match_checkin(self.list_all_beneficiaries(), query)

    def get_beneficiary_by_id(self, beneficiary_id: int) -> BeneficiaryRecord | None:
        with self._session_factory() as db:
            beneficiary = db.get(Beneficiary, beneficiary_id)
            return _beneficiary_from_orm(beneficiary) if beneficiary else None

    def update_beneficiary_status(
        self,
        beneficiary_id: int,
        status: BeneficiaryStatus,
        observacoes: str | None = None,
        duplicate_reviewed: bool | None = None,
    ) -> BeneficiaryRecord | None:
        with self._session_factory() as db:
            beneficiary = db.get(Beneficiary, beneficiary_id)
            if beneficiary is None:
                return None
            beneficiary.status = status
            if observacoes is not None:
                beneficiary.observacoes = encrypt_pii(observacoes)
            if duplicate_reviewed is not None:
                beneficiary.duplicate_reviewed = duplicate_reviewed
            elif status in ("aprovado", "entregue", "recusado"):
                beneficiary.duplicate_reviewed = True
            db.commit()
            db.refresh(beneficiary)
            return _beneficiary_from_orm(beneficiary)

    def delete_beneficiary(self, beneficiary_id: int) -> bool:
        with self._session_factory() as db:
            beneficiary = db.get(Beneficiary, beneficiary_id)
            if beneficiary is None:
                return False
            db.delete(beneficiary)
            db.commit()
            return True

    def record_audit_log(
        self,
        action: str,
        actor_id: int | None = None,
        actor_email: str | None = None,
        target_id: str | None = None,
        ip_address: str | None = None,
        details: str | None = None,
    ) -> None:
        with self._session_factory() as db:
            db.add(
                AuditLog(
                    action=action,
                    actor_id=actor_id,
                    actor_email=actor_email,
                    target_id=target_id,
                    ip_address=ip_address,
                    details=details,
                )
            )
            db.commit()


class FirestoreRepository:
    """Google Cloud Firestore (Native) repository with AES-256-GCM PII encryption."""

    def __init__(self, project_id: str | None = None) -> None:
        from google.cloud import firestore

        self._firestore = firestore
        self._client = firestore.Client(project=project_id)

    def _user_from_doc(self, data: dict[str, Any]) -> UserRecord:
        return UserRecord(
            id=int(data["id"]),
            nome=data["nome"],
            email=data["email"],
            password_hash=data["password_hash"],
            role=data.get("role", "voluntario"),
            active=bool(data.get("active", True)),
            created_at=_ensure_utc(data.get("created_at")),
        )

    def _beneficiary_from_doc(self, data: dict[str, Any]) -> BeneficiaryRecord:
        cpf_plain = decrypt_pii(data.get("cpf")) or ""
        consent_raw = data.get("lgpd_consent_at")
        return BeneficiaryRecord(
            id=int(data["id"]),
            protocolo=data["protocolo"],
            nome=data["nome"],
            nome_mae=decrypt_pii(data.get("nome_mae")),
            cpf=cpf_plain,
            cpf_masked=mask_cpf(cpf_plain),
            telefone=decrypt_pii(data.get("telefone")) or "",
            email=decrypt_pii(data.get("email")),
            sem_endereco_fixo=bool(data.get("sem_endereco_fixo", False)),
            endereco_cep=decrypt_pii(data.get("endereco_cep")),
            endereco_rua=decrypt_pii(data.get("endereco_rua")),
            endereco_numero=decrypt_pii(data.get("endereco_numero")),
            endereco_bairro=decrypt_pii(data.get("endereco_bairro")),
            endereco_complemento=decrypt_pii(data.get("endereco_complemento")),
            maps_place_id=data.get("maps_place_id"),
            maps_formatted_address=decrypt_pii(data.get("maps_formatted_address")),
            maps_lat=data.get("maps_lat"),
            maps_lng=data.get("maps_lng"),
            dados_extras=_parse_extras(data.get("dados_extras")),
            observacoes=decrypt_pii(data.get("observacoes")),
            origem=data["origem"],
            status=data["status"],
            duplicate_score=int(data.get("duplicate_score", 0) or 0),
            duplicate_flag=bool(data.get("duplicate_flag", False)),
            duplicate_reasons=_parse_reasons(data.get("duplicate_reasons")),
            duplicate_reviewed=bool(data.get("duplicate_reviewed", False)),
            cadastrado_por_id=data.get("cadastrado_por_id"),
            cadastrado_por_nome=data.get("cadastrado_por_nome"),
            lgpd_consent_at=_ensure_utc(consent_raw) if consent_raw else None,
            created_at=_ensure_utc(data.get("created_at")),
            updated_at=_ensure_utc(data.get("updated_at")),
        )

    def init_and_seed_admin(self, nome: str, email: str, password_hash: str) -> None:
        normalized_email = email.strip().lower()
        user_ref = self._client.collection("users").document(normalized_email)
        if user_ref.get().exists:
            return
        try:
            self.create_user(nome=nome, email=normalized_email, password_hash=password_hash, role="admin")
        except ConflictError:
            pass

    def get_user_by_email(self, email: str) -> UserRecord | None:
        normalized_email = email.strip().lower()
        snap = self._client.collection("users").document(normalized_email).get()
        if not snap.exists:
            return None
        return self._user_from_doc(snap.to_dict() or {})

    def get_user_by_id(self, user_id: int) -> UserRecord | None:
        from google.cloud.firestore_v1.base_query import FieldFilter

        snaps = (
            self._client.collection("users")
            .where(filter=FieldFilter("id", "==", user_id))
            .limit(1)
            .stream()
        )
        for snap in snaps:
            return self._user_from_doc(snap.to_dict() or {})
        return None

    def create_user(self, nome: str, email: str, password_hash: str, role: str) -> UserRecord:
        normalized_email = email.strip().lower()
        user_ref = self._client.collection("users").document(normalized_email)
        counter_ref = self._client.collection("meta").document("user_counter")
        transaction = self._client.transaction()

        @self._firestore.transactional
        def _txn(txn: Any) -> dict[str, Any]:
            user_snap = user_ref.get(transaction=txn)
            if user_snap.exists:
                raise ConflictError("Já existe um voluntário cadastrado com este e-mail.")
            counter_snap = counter_ref.get(transaction=txn)
            last_id = int((counter_snap.to_dict() or {}).get("last_id", 0)) if counter_snap.exists else 0
            next_id = last_id + 1
            now = _utcnow()
            data = {
                "id": next_id,
                "nome": nome,
                "email": normalized_email,
                "password_hash": password_hash,
                "role": role,
                "active": True,
                "created_at": now,
            }
            txn.set(counter_ref, {"last_id": next_id})
            txn.set(user_ref, data)
            return data

        created = _txn(transaction)
        return self._user_from_doc(created)

    def update_user_password(self, user_id: int, new_password_hash: str) -> bool:
        from google.cloud.firestore_v1.base_query import FieldFilter

        snaps = list(
            self._client.collection("users")
            .where(filter=FieldFilter("id", "==", user_id))
            .limit(1)
            .stream()
        )
        if not snaps:
            return False
        snaps[0].reference.update({"password_hash": new_password_hash})
        return True

    def create_beneficiary(
        self,
        payload: BeneficiaryCreate,
        origem: BeneficiaryOrigin,
        volunteer: UserRecord | None = None,
    ) -> BeneficiaryRecord:
        cpf_hash = compute_cpf_hash(payload.cpf)
        doc_ref = self._client.collection("beneficiaries").document(cpf_hash)
        counter_ref = self._client.collection("meta").document("beneficiary_counter")

        existing_records = self.list_all_beneficiaries()
        assessment = evaluate_household_duplicates(payload, existing_records)
        reasons_enc = (
            encrypt_pii(json.dumps(assessment.reasons, ensure_ascii=False))
            if assessment.reasons
            else None
        )
        extras_enc = (
            encrypt_pii(json.dumps(payload.dados_extras, ensure_ascii=False))
            if payload.dados_extras
            else None
        )

        transaction = self._client.transaction()

        @self._firestore.transactional
        def _txn(txn: Any) -> dict[str, Any]:
            existing_snap = doc_ref.get(transaction=txn)
            if existing_snap.exists:
                existing_data = existing_snap.to_dict() or {}
                raise ConflictError(
                    "CPF já cadastrado.",
                    existing_protocolo=existing_data.get("protocolo"),
                )
            counter_snap = counter_ref.get(transaction=txn)
            last_id = int((counter_snap.to_dict() or {}).get("last_id", 0)) if counter_snap.exists else 0
            next_id = last_id + 1
            now = _utcnow()
            data = {
                "id": next_id,
                "protocolo": f"NM-2026-{next_id:04d}",
                "nome": payload.nome,
                "nome_mae": encrypt_pii(payload.nome_mae),
                "cpf_hash": cpf_hash,
                "cpf": encrypt_pii(payload.cpf),
                "telefone": encrypt_pii(payload.telefone),
                "email": encrypt_pii(payload.email),
                "sem_endereco_fixo": payload.sem_endereco_fixo,
                "endereco_cep": encrypt_pii(payload.endereco_cep),
                "endereco_rua": encrypt_pii(payload.endereco_rua),
                "endereco_numero": encrypt_pii(payload.endereco_numero),
                "endereco_bairro": encrypt_pii(payload.endereco_bairro),
                "endereco_complemento": encrypt_pii(payload.endereco_complemento),
                "maps_place_id": payload.maps_place_id,
                "maps_formatted_address": encrypt_pii(payload.maps_formatted_address),
                "maps_lat": payload.maps_lat,
                "maps_lng": payload.maps_lng,
                "dados_extras": extras_enc,
                "observacoes": encrypt_pii(payload.observacoes),
                "origem": origem,
                "status": "pendente",
                "duplicate_score": assessment.score,
                "duplicate_flag": assessment.flagged,
                "duplicate_reasons": reasons_enc,
                "duplicate_reviewed": False,
                "cadastrado_por_id": volunteer.id if volunteer else None,
                "cadastrado_por_nome": volunteer.nome if volunteer else None,
                "lgpd_consent_at": now if payload.lgpd_consent else None,
                "created_at": now,
                "updated_at": now,
            }
            txn.set(counter_ref, {"last_id": next_id})
            txn.set(doc_ref, data)
            return data

        created = _txn(transaction)
        return self._beneficiary_from_doc(created)

    def list_all_beneficiaries(self) -> list[BeneficiaryRecord]:
        records = [
            self._beneficiary_from_doc(snap.to_dict() or {})
            for snap in self._client.collection("beneficiaries").stream()
        ]
        records.sort(key=lambda r: (r.created_at, r.id), reverse=True)
        return records

    def list_beneficiaries(
        self,
        q: str | None = None,
        origem: BeneficiaryOrigin | None = None,
        status_filter: BeneficiaryStatus | None = None,
        only_duplicates: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[BeneficiaryRecord], int]:
        records = _filter_beneficiaries(
            self.list_all_beneficiaries(),
            q,
            origem,
            status_filter,
            only_duplicates=only_duplicates,
        )
        total = len(records)
        return records[offset : offset + limit], total

    def get_stats(self) -> dict[str, int]:
        return _compute_stats(self.list_all_beneficiaries())

    def find_beneficiary_for_checkin(self, query: str) -> BeneficiaryRecord | None:
        return _match_checkin(self.list_all_beneficiaries(), query)

    def get_beneficiary_by_id(self, beneficiary_id: int) -> BeneficiaryRecord | None:
        from google.cloud.firestore_v1.base_query import FieldFilter

        snaps = list(
            self._client.collection("beneficiaries")
            .where(filter=FieldFilter("id", "==", beneficiary_id))
            .limit(1)
            .stream()
        )
        if not snaps:
            return None
        return self._beneficiary_from_doc(snaps[0].to_dict() or {})

    def update_beneficiary_status(
        self,
        beneficiary_id: int,
        status: BeneficiaryStatus,
        observacoes: str | None = None,
        duplicate_reviewed: bool | None = None,
    ) -> BeneficiaryRecord | None:
        from google.cloud.firestore_v1.base_query import FieldFilter

        snaps = list(
            self._client.collection("beneficiaries")
            .where(filter=FieldFilter("id", "==", beneficiary_id))
            .limit(1)
            .stream()
        )
        if not snaps:
            return None
        doc_ref = snaps[0].reference
        updates: dict[str, Any] = {"status": status, "updated_at": _utcnow()}
        if observacoes is not None:
            updates["observacoes"] = encrypt_pii(observacoes)
        if duplicate_reviewed is not None:
            updates["duplicate_reviewed"] = duplicate_reviewed
        elif status in ("aprovado", "entregue", "recusado"):
            updates["duplicate_reviewed"] = True
        doc_ref.update(updates)
        updated_snap = doc_ref.get()
        return self._beneficiary_from_doc(updated_snap.to_dict() or {})

    def delete_beneficiary(self, beneficiary_id: int) -> bool:
        from google.cloud.firestore_v1.base_query import FieldFilter

        snaps = list(
            self._client.collection("beneficiaries")
            .where(filter=FieldFilter("id", "==", beneficiary_id))
            .limit(1)
            .stream()
        )
        if not snaps:
            return False
        snaps[0].reference.delete()
        return True

    def record_audit_log(
        self,
        action: str,
        actor_id: int | None = None,
        actor_email: str | None = None,
        target_id: str | None = None,
        ip_address: str | None = None,
        details: str | None = None,
    ) -> None:
        self._client.collection("audit_logs").add(
            {
                "action": action,
                "actor_id": actor_id,
                "actor_email": actor_email,
                "target_id": target_id,
                "ip_address": ip_address,
                "details": details,
                "created_at": _utcnow(),
            }
        )


_default_repo: DataRepository | None = None


def get_repository() -> DataRepository:
    """Return the active DataRepository singleton based on settings."""
    global _default_repo
    if _default_repo is None:
        if settings.storage_backend.strip().lower() == "firestore":
            _default_repo = FirestoreRepository(project_id=settings.gcp_project_id)
        else:
            _default_repo = SQLiteRepository()
    return _default_repo
