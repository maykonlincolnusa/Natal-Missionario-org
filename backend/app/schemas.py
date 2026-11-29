import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

BeneficiaryOrigin = Literal["autocadastro", "voluntario"]
BeneficiaryStatus = Literal["pendente", "aprovado", "entregue", "recusado"]
UserRole = Literal["admin", "voluntario"]


def only_digits(value: str) -> str:
    """Extract numeric characters from a string."""
    return re.sub(r"\D", "", value or "")


def empty_to_none(value: Any) -> Any:
    """Normalize blank strings to None for optional fields."""
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return value


def validate_cpf(value: str) -> str:
    """Validate Brazilian CPF (11 digits + modulo-11 check digits) and return clean digits."""
    digits = only_digits(value)
    if len(digits) != 11:
        raise ValueError("CPF deve conter 11 dígitos.")
    if len(set(digits)) == 1:
        raise ValueError("CPF inválido.")

    for check_index in (9, 10):
        total = sum(int(digits[i]) * ((check_index + 1) - i) for i in range(check_index))
        expected = ((total * 10) % 11) % 10
        if int(digits[check_index]) != expected:
            raise ValueError("CPF inválido. Confira os números digitados.")
    return digits


def normalize_phone(value: str) -> str:
    """Normalize Brazilian phone number to 10 or 11 digits."""
    digits = only_digits(value)
    if len(digits) not in (10, 11):
        raise ValueError("Telefone/WhatsApp deve ter DDD + 8 ou 9 dígitos.")
    return digits


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    email: EmailStr
    role: str
    created_at: datetime


class UserCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = "voluntario"

    @field_validator("nome")
    @classmethod
    def clean_nome(cls, v: str) -> str:
        return v.strip()

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class BeneficiaryCreate(BaseModel):
    nome: str = Field(min_length=3, max_length=180)
    nome_mae: str | None = Field(default=None, max_length=180)
    cpf: str
    telefone: str
    email: EmailStr | None = None
    sem_endereco_fixo: bool = False
    endereco_cep: str | None = None
    endereco_rua: str | None = Field(default=None, max_length=200)
    endereco_numero: str | None = Field(default=None, max_length=20)
    endereco_bairro: str | None = Field(default=None, max_length=120)
    endereco_complemento: str | None = Field(default=None, max_length=150)
    maps_place_id: str | None = Field(default=None, max_length=256)
    maps_formatted_address: str | None = Field(default=None, max_length=512)
    maps_lat: float | None = None
    maps_lng: float | None = None
    dados_extras: dict[str, str] = Field(default_factory=dict)
    observacoes: str | None = Field(default=None, max_length=1000)
    lgpd_consent: bool = True

    @field_validator("nome")
    @classmethod
    def clean_nome(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 3:
            raise ValueError("Informe o nome completo.")
        return cleaned

    @field_validator("cpf")
    @classmethod
    def check_cpf(cls, v: str) -> str:
        return validate_cpf(v)

    @field_validator("telefone")
    @classmethod
    def check_phone(cls, v: str) -> str:
        return normalize_phone(v)

    @field_validator(
        "nome_mae",
        "email",
        "endereco_cep",
        "endereco_rua",
        "endereco_numero",
        "endereco_bairro",
        "endereco_complemento",
        "maps_place_id",
        "maps_formatted_address",
        "observacoes",
        mode="before",
    )
    @classmethod
    def normalize_optional(cls, v: Any) -> Any:
        return empty_to_none(v)

    @field_validator("email")
    @classmethod
    def lowercase_optional_email(cls, v: EmailStr | None) -> str | None:
        return str(v).strip().lower() if v else None

    @field_validator("endereco_cep")
    @classmethod
    def check_cep(cls, v: str | None) -> str | None:
        if v is None:
            return None
        digits = only_digits(v)
        if len(digits) != 8:
            raise ValueError("CEP deve conter 8 dígitos.")
        return digits

    @field_validator("dados_extras", mode="before")
    @classmethod
    def clean_dados_extras(cls, v: Any) -> dict[str, str]:
        if not isinstance(v, dict):
            return {}
        cleaned: dict[str, str] = {}
        for k, val in list(v.items())[:60]:
            key = str(k).strip()[:80]
            text = str(val).strip()[:240] if val is not None else ""
            if key and text:
                cleaned[key] = text
        return cleaned

    @model_validator(mode="after")
    def validate_address_requirement(self) -> "BeneficiaryCreate":
        if not self.sem_endereco_fixo:
            if not self.endereco_rua or not self.endereco_numero or not self.endereco_bairro:
                raise ValueError(
                    "Informe Rua, Número e Bairro do endereço (ou marque 'Não possuo endereço fixo')."
                )
        return self


class BeneficiaryStatusUpdate(BaseModel):
    status: BeneficiaryStatus
    observacoes: str | None = Field(default=None, max_length=1000)
    duplicate_reviewed: bool | None = None

    @field_validator("observacoes", mode="before")
    @classmethod
    def normalize_obs(cls, v: Any) -> Any:
        return empty_to_none(v)


class BeneficiaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    protocolo: str
    nome: str
    nome_mae: str | None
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


class BeneficiaryListResponse(BaseModel):
    items: list[BeneficiaryOut]
    total: int


class StatsResponse(BaseModel):
    total: int
    autocadastro: int
    voluntario: int
    pendentes: int
    aprovados: int
    entregues: int
    recusados: int
    alertas_duplicidade: int


class RelatedMatchOut(BaseModel):
    id: int
    protocolo: str
    nome: str
    status: str
    score: int
    reasons: list[str]


class CheckinLookupResponse(BaseModel):
    beneficiary: BeneficiaryOut
    can_deliver: bool
    block_reason: str | None
    household_warnings: list[str]
    related_matches: list[RelatedMatchOut]


class DeliverRequest(BaseModel):
    force_override: bool = False


class AddressValidateRequest(BaseModel):
    endereco_rua: str = Field(min_length=2, max_length=200)
    endereco_numero: str = Field(min_length=1, max_length=20)
    endereco_bairro: str = Field(min_length=2, max_length=120)
    endereco_cep: str | None = None
    cidade: str | None = Field(default=None, max_length=100)

    @field_validator("endereco_cep", "cidade", mode="before")
    @classmethod
    def normalize_opt(cls, v: Any) -> Any:
        return empty_to_none(v)


class AddressValidateResponse(BaseModel):
    validated: bool
    place_id: str | None = None
    formatted_address: str | None = None
    lat: float | None = None
    lng: float | None = None
    precision: str | None = None
    rua: str | None = None
    numero: str | None = None
    bairro: str | None = None
    cep: str | None = None
    existing_matches: list[RelatedMatchOut] = Field(default_factory=list)


class ScannedCandidateOut(BaseModel):
    nome: str | None = None
    nome_mae: str | None = None
    cpf: str | None = None
    telefone: str | None = None
    email: str | None = None
    endereco_cep: str | None = None
    endereco_rua: str | None = None
    endereco_numero: str | None = None
    endereco_bairro: str | None = None
    endereco_complemento: str | None = None
    observacoes: str | None = None
    dados_extras: dict[str, str] = Field(default_factory=dict)


class ScanDocumentResponse(BaseModel):
    raw_text: str
    confidence: float
    pages_processed: int
    primary: ScannedCandidateOut
    candidates: list[ScannedCandidateOut]
    warnings: list[str] = Field(default_factory=list)
    maps_formatted_address: str | None = None
    maps_place_id: str | None = None
    maps_lat: float | None = None
    maps_lng: float | None = None
