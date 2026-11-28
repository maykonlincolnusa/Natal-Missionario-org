import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from app.auth import get_current_user, require_admin, verify_csrf_for_cookie_auth
from app.dedup import evaluate_household_duplicates, retrain_classifier_from_records
from app.ml_classifier import household_classifier
from app.repository import (
    BeneficiaryRecord,
    ConflictError,
    DataRepository,
    UserRecord,
    get_repository,
)
from app.schemas import (
    BeneficiaryCreate,
    BeneficiaryListResponse,
    BeneficiaryOrigin,
    BeneficiaryOut,
    BeneficiaryStatus,
    BeneficiaryStatusUpdate,
    CheckinLookupResponse,
    DeliverRequest,
    RelatedMatchOut,
    StatsResponse,
)
from app.security import get_client_ip, sanitize_csv_cell

router = APIRouter(prefix="/api/beneficiaries", tags=["Cadastros"])

ORIGIN_LABELS = {
    "autocadastro": "Autocadastro (Celular)",
    "voluntario": "Voluntário (Presencial)",
}

STATUS_LABELS = {
    "pendente": "Pendente",
    "aprovado": "Aprovado",
    "entregue": "Entregue",
    "recusado": "Recusado",
}


def _format_address(b: BeneficiaryRecord) -> str:
    """Format optional/mandatory address fields into a single readable string for CSV export."""
    if b.sem_endereco_fixo:
        return "Sem endereço fixo"
    parts = [b.endereco_rua, b.endereco_numero, b.endereco_bairro, b.endereco_complemento]
    text = ", ".join(p for p in parts if p)
    if b.endereco_cep:
        cep_fmt = f"{b.endereco_cep[:5]}-{b.endereco_cep[5:]}"
        text = f"{text} - CEP {cep_fmt}" if text else f"CEP {cep_fmt}"
    return text


def _format_cpf(cpf: str) -> str:
    if len(cpf) == 11:
        return f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"
    return cpf


def _format_phone(phone: str) -> str:
    if len(phone) == 11:
        return f"({phone[:2]}) {phone[2:7]}-{phone[7:]}"
    if len(phone) == 10:
        return f"({phone[:2]}) {phone[2:6]}-{phone[6:]}"
    return phone


def _evaluate_checkin_state(
    beneficiary: BeneficiaryRecord,
    all_records: list[BeneficiaryRecord],
) -> tuple[bool, str | None, bool, list[str], list[RelatedMatchOut]]:
    """Evaluate delivery eligibility and household warnings for check-in/delivery."""
    assessment = evaluate_household_duplicates(
        beneficiary, all_records, exclude_id=beneficiary.id
    )
    related_matches = [
        RelatedMatchOut(
            id=m.beneficiary_id,
            protocolo=m.protocolo,
            nome=m.nome,
            status=m.status,
            score=m.score,
            reasons=m.reasons,
        )
        for m in assessment.matches
    ]

    if beneficiary.status == "entregue":
        return (
            False,
            "Esta cesta básica já foi entregue anteriormente.",
            False,
            [],
            related_matches,
        )
    if beneficiary.status == "recusado":
        return (
            False,
            "Este cadastro foi recusado pela coordenação.",
            False,
            [],
            related_matches,
        )

    delivered_match = next(
        (m for m in assessment.matches if m.score >= 50 and m.status == "entregue"),
        None,
    )
    if delivered_match is not None:
        return (
            False,
            (
                f"Bloqueado: já houve entrega de cesta para outro cadastro da mesma "
                f"família/endereço (Protocolo {delivered_match.protocolo} — {delivered_match.nome})."
            ),
            True,
            [],
            related_matches,
        )

    warnings: list[str] = []
    if beneficiary.status == "pendente":
        warnings.append("Cadastro ainda está pendente de aprovação.")
    for m in assessment.matches:
        if m.score >= 50:
            warnings.append(
                f"Vínculo familiar detectado com {m.protocolo} ({m.nome} — {STATUS_LABELS.get(m.status, m.status)}): {', '.join(m.reasons)}."
            )

    return True, None, False, warnings, related_matches


@router.get("/stats", response_model=StatsResponse)
def get_stats(
    repo: DataRepository = Depends(get_repository),
    _: UserRecord = Depends(get_current_user),
) -> StatsResponse:
    """Return summary metrics for the volunteer dashboard."""
    return StatsResponse(**repo.get_stats())


@router.get("/ml/status")
def get_ml_status(
    _: UserRecord = Depends(get_current_user),
) -> dict[str, object]:
    """Return current state and learned feature weights of the ML duplicate classifier."""
    return household_classifier.get_status()


@router.post("/ml/retrain")
def retrain_ml_model(
    request: Request,
    repo: DataRepository = Depends(get_repository),
    current_user: UserRecord = Depends(require_admin),
    _: None = Depends(verify_csrf_for_cookie_auth),
) -> dict[str, object]:
    """Retrain the LogisticRegression classifier with human-reviewed alerts."""
    records = repo.list_all_beneficiaries()
    status_info = retrain_classifier_from_records(records)
    repo.record_audit_log(
        action="ml_retrain",
        actor_id=current_user.id,
        actor_email=current_user.email,
        ip_address=get_client_ip(request),
        details=f"real_samples={status_info['real_samples']}",
    )
    return status_info


@router.get("/export.csv")
def export_csv(
    request: Request,
    repo: DataRepository = Depends(get_repository),
    current_user: UserRecord = Depends(require_admin),
) -> StreamingResponse:
    """Export all beneficiaries as UTF-8 BOM CSV with formula-injection neutralization."""
    rows = repo.list_all_beneficiaries()
    repo.record_audit_log(
        action="export_csv",
        actor_id=current_user.id,
        actor_email=current_user.email,
        ip_address=get_client_ip(request),
        details=f"rows={len(rows)}",
    )

    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, delimiter=";")
    writer.writerow(
        [
            "Protocolo",
            "Nome",
            "Nome da Mãe",
            "CPF",
            "Telefone",
            "Email",
            "Sem Endereço Fixo",
            "Endereço",
            "Origem",
            "Status",
            "Score Duplicidade",
            "Alertas Duplicidade",
            "Cadastrado Por",
            "Observações",
            "Data",
        ]
    )

    for item in rows:
        raw_cells = [
            item.protocolo,
            item.nome,
            item.nome_mae or "",
            _format_cpf(item.cpf),
            _format_phone(item.telefone),
            item.email or "",
            "Sim" if item.sem_endereco_fixo else "Não",
            _format_address(item),
            ORIGIN_LABELS.get(item.origem, item.origem),
            STATUS_LABELS.get(item.status, item.status),
            str(item.duplicate_score),
            " | ".join(item.duplicate_reasons),
            item.cadastrado_por_nome or "Autocadastro",
            item.observacoes or "",
            item.created_at.strftime("%d/%m/%Y %H:%M"),
        ]
        writer.writerow([sanitize_csv_cell(cell) for cell in raw_cells])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="natal-missionario-cadastros.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/checkin", response_model=CheckinLookupResponse)
def lookup_checkin(
    q: str = Query(min_length=3, max_length=32, description="CPF completo ou protocolo"),
    repo: DataRepository = Depends(get_repository),
    _: UserRecord = Depends(get_current_user),
) -> CheckinLookupResponse:
    """Lookup beneficiary by CPF or protocol and evaluate household delivery locks."""
    beneficiary = repo.find_beneficiary_for_checkin(q)
    if beneficiary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhum cadastro encontrado para este CPF ou protocolo.",
        )

    all_records = repo.list_all_beneficiaries()
    can_deliver, block_reason, _, warnings, matches = _evaluate_checkin_state(
        beneficiary, all_records
    )
    return CheckinLookupResponse(
        beneficiary=BeneficiaryOut.model_validate(beneficiary),
        can_deliver=can_deliver,
        block_reason=block_reason,
        household_warnings=warnings,
        related_matches=matches,
    )


@router.post("", response_model=BeneficiaryOut, status_code=status.HTTP_201_CREATED)
def register_by_volunteer(
    payload: BeneficiaryCreate,
    request: Request,
    repo: DataRepository = Depends(get_repository),
    current_user: UserRecord = Depends(get_current_user),
    _: None = Depends(verify_csrf_for_cookie_auth),
) -> BeneficiaryOut:
    """Register a beneficiary assisted by a logged-in volunteer."""
    try:
        beneficiary = repo.create_beneficiary(
            payload, origem="voluntario", volunteer=current_user
        )
    except ConflictError as exc:
        if exc.existing_protocolo:
            detail = (
                f"Este CPF já possui cadastro no Natal Missionário "
                f"(Protocolo {exc.existing_protocolo})."
            )
        else:
            detail = "Este CPF já possui um cadastro no Natal Missionário."
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail) from exc

    repo.record_audit_log(
        action="volunteer_register",
        actor_id=current_user.id,
        actor_email=current_user.email,
        target_id=beneficiary.protocolo,
        ip_address=get_client_ip(request),
    )
    return BeneficiaryOut.model_validate(beneficiary)


@router.get("", response_model=BeneficiaryListResponse)
def list_beneficiaries(
    q: str | None = Query(default=None, description="Busca por nome, CPF, telefone ou protocolo"),
    origem: BeneficiaryOrigin | None = Query(default=None),
    status_filter: BeneficiaryStatus | None = Query(default=None, alias="status"),
    only_duplicates: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    repo: DataRepository = Depends(get_repository),
    _: UserRecord = Depends(get_current_user),
) -> BeneficiaryListResponse:
    """List registered beneficiaries with search and filters (CPF masked)."""
    items, total = repo.list_beneficiaries(
        q=q,
        origem=origem,
        status_filter=status_filter,
        only_duplicates=only_duplicates,
        limit=limit,
        offset=offset,
    )
    return BeneficiaryListResponse(
        items=[BeneficiaryOut.model_validate(item) for item in items],
        total=total,
    )


@router.post("/{beneficiary_id}/deliver", response_model=BeneficiaryOut)
def deliver_basket(
    beneficiary_id: int,
    payload: DeliverRequest,
    request: Request,
    repo: DataRepository = Depends(get_repository),
    current_user: UserRecord = Depends(get_current_user),
    _: None = Depends(verify_csrf_for_cookie_auth),
) -> BeneficiaryOut:
    """Confirm basket delivery with household duplicate protection."""
    beneficiary = repo.get_beneficiary_by_id(beneficiary_id)
    if beneficiary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cadastro não encontrado.",
        )

    all_records = repo.list_all_beneficiaries()
    can_deliver, block_reason, is_household_block, _, _ = _evaluate_checkin_state(
        beneficiary, all_records
    )

    if not can_deliver:
        if is_household_block and payload.force_override:
            if current_user.role != "admin":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Apenas coordenadores podem liberar entrega excepcional em vínculo familiar.",
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=block_reason or "Entrega bloqueada.",
            )

    updated = repo.update_beneficiary_status(
        beneficiary_id=beneficiary_id,
        status="entregue",
        duplicate_reviewed=True,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cadastro não encontrado.",
        )

    repo.record_audit_log(
        action="deliver_basket_override" if (not can_deliver and payload.force_override) else "deliver_basket",
        actor_id=current_user.id,
        actor_email=current_user.email,
        target_id=updated.protocolo,
        ip_address=get_client_ip(request),
    )
    return BeneficiaryOut.model_validate(updated)


@router.patch("/{beneficiary_id}", response_model=BeneficiaryOut)
def update_beneficiary_status(
    beneficiary_id: int,
    payload: BeneficiaryStatusUpdate,
    request: Request,
    repo: DataRepository = Depends(get_repository),
    current_user: UserRecord = Depends(get_current_user),
    _: None = Depends(verify_csrf_for_cookie_auth),
) -> BeneficiaryOut:
    """Update basket status (and optional notes/review flag) for a beneficiary."""
    updated = repo.update_beneficiary_status(
        beneficiary_id=beneficiary_id,
        status=payload.status,
        observacoes=payload.observacoes,
        duplicate_reviewed=payload.duplicate_reviewed,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cadastro não encontrado.",
        )
    repo.record_audit_log(
        action="status_update",
        actor_id=current_user.id,
        actor_email=current_user.email,
        target_id=updated.protocolo,
        ip_address=get_client_ip(request),
        details=f"status={payload.status}",
    )
    return BeneficiaryOut.model_validate(updated)


@router.delete("/{beneficiary_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_beneficiary(
    beneficiary_id: int,
    request: Request,
    repo: DataRepository = Depends(get_repository),
    current_user: UserRecord = Depends(require_admin),
    _: None = Depends(verify_csrf_for_cookie_auth),
) -> Response:
    """Remove a beneficiary record (restricted to admins)."""
    deleted = repo.delete_beneficiary(beneficiary_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cadastro não encontrado.",
        )
    repo.record_audit_log(
        action="delete_beneficiary",
        actor_id=current_user.id,
        actor_email=current_user.email,
        target_id=str(beneficiary_id),
        ip_address=get_client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
