from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class User(Base):
    """Volunteer or coordinator account for assisted registrations and management."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    nome: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="voluntario")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Beneficiary(Base):
    """Family/person registered to receive a Natal Missionário basic food basket."""

    __tablename__ = "beneficiaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    protocolo: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    nome: Mapped[str] = mapped_column(String(180), nullable=False)
    nome_mae: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cpf_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    cpf: Mapped[str] = mapped_column(String(512), nullable=False)
    telefone: Mapped[str] = mapped_column(String(512), nullable=False)
    email: Mapped[str | None] = mapped_column(String(512), nullable=True)

    sem_endereco_fixo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    endereco_cep: Mapped[str | None] = mapped_column(String(256), nullable=True)
    endereco_rua: Mapped[str | None] = mapped_column(String(512), nullable=True)
    endereco_numero: Mapped[str | None] = mapped_column(String(256), nullable=True)
    endereco_bairro: Mapped[str | None] = mapped_column(String(512), nullable=True)
    endereco_complemento: Mapped[str | None] = mapped_column(String(512), nullable=True)

    maps_place_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    maps_formatted_address: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    maps_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    maps_lng: Mapped[float | None] = mapped_column(Float, nullable=True)

    dados_extras: Mapped[str | None] = mapped_column(Text, nullable=True)
    observacoes: Mapped[str | None] = mapped_column(Text, nullable=True)
    origem: Mapped[str] = mapped_column(String(20), nullable=False, default="voluntario")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pendente")
    duplicate_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duplicate_reasons: Mapped[str | None] = mapped_column(Text, nullable=True)
    duplicate_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    cadastrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    cadastrado_por_nome: Mapped[str | None] = mapped_column(String(150), nullable=True)
    lgpd_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class AuditLog(Base):
    """Security and LGPD audit trail without storing raw PII."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
