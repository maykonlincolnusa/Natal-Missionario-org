from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.auth import hash_password
from app.config import settings
from app.main import app, mount_spa_routes
from app.models import AuditLog, Beneficiary
from app.repository import SQLiteRepository, get_repository
from app.security import rate_limiter


@pytest.fixture()
def test_env(tmp_path: Path):
    rate_limiter.clear()
    db_file = tmp_path / "test_natal.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    repo = SQLiteRepository(session_factory=TestingSessionLocal, db_engine=engine)
    repo.init_and_seed_admin(
        nome=settings.admin_name,
        email=settings.admin_email,
        password_hash=hash_password(settings.admin_password),
    )

    app.dependency_overrides[get_repository] = lambda: repo
    with TestClient(app) as test_client:
        yield test_client, TestingSessionLocal
    app.dependency_overrides.clear()
    rate_limiter.clear()


def _login_admin(client: TestClient) -> str:
    res = client.post(
        "/api/auth/login",
        json={"email": settings.admin_email, "password": settings.admin_password},
    )
    assert res.status_code == 200
    return res.json()["access_token"]


def test_public_registration_disabled(test_env):
    client, _ = test_env

    # Public endpoint must not exist
    pub = client.post(
        "/api/beneficiaries/public",
        json={
            "nome": "Maria da Silva",
            "cpf": "52998224725",
            "telefone": "11987654321",
            "sem_endereco_fixo": True,
        },
    )
    assert pub.status_code in (404, 405)

    # Volunteer registration requires authentication
    unauth = client.post(
        "/api/beneficiaries",
        json={
            "nome": "Maria da Silva",
            "cpf": "52998224725",
            "telefone": "11987654321",
            "sem_endereco_fixo": True,
        },
    )
    assert unauth.status_code == 401


def test_admin_login_cookie_headers_and_rate_limit(test_env):
    client, _ = test_env
    ok = client.post(
        "/api/auth/login",
        json={"email": settings.admin_email, "password": settings.admin_password},
    )
    assert ok.status_code == 200
    assert ok.headers.get("x-frame-options") == "DENY"
    assert ok.headers.get("x-content-type-options") == "nosniff"
    assert ok.headers.get("cache-control") == "no-store"
    assert "content-security-policy" in ok.headers
    assert settings.cookie_name in ok.cookies

    rate_limiter.clear()
    for _ in range(5):
        fail = client.post(
            "/api/auth/login",
            json={"email": settings.admin_email, "password": "wrong-password"},
        )
        assert fail.status_code == 401

    blocked = client.post(
        "/api/auth/login",
        json={"email": settings.admin_email, "password": "wrong-password"},
    )
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers


def test_cookie_auth_csrf_protection(test_env):
    client, _ = test_env
    res = client.post(
        "/api/auth/login",
        json={"email": settings.admin_email, "password": settings.admin_password},
    )
    assert res.status_code == 200

    no_csrf = client.post(
        "/api/beneficiaries",
        json={
            "nome": "Carlos Teste",
            "cpf": "52998224725",
            "telefone": "11988887777",
            "sem_endereco_fixo": True,
        },
    )
    assert no_csrf.status_code == 403

    with_csrf = client.post(
        "/api/beneficiaries",
        headers={"X-Requested-With": "XMLHttpRequest"},
        json={
            "nome": "Carlos Teste",
            "cpf": "52998224725",
            "telefone": "11988887777",
            "sem_endereco_fixo": True,
        },
    )
    assert with_csrf.status_code == 201


def test_address_required_unless_no_fixed_address(test_env):
    client, _ = test_env
    token = _login_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    missing_addr = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": "Pedro Sem Endereço",
            "cpf": "52998224725",
            "telefone": "11988887777",
        },
    )
    assert missing_addr.status_code == 422

    no_fixed = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": "Pedro Sem Endereço",
            "cpf": "52998224725",
            "telefone": "11988887777",
            "sem_endereco_fixo": True,
        },
    )
    assert no_fixed.status_code == 201


def test_pii_encrypted_at_rest_and_duplicate_cpf(test_env):
    client, SessionLocal = test_env
    token = _login_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    payload = {
        "nome": "Maria da Silva",
        "nome_mae": "Francisca Silva",
        "cpf": "529.982.247-25",
        "telefone": "(11) 98765-4321",
        "email": "maria@example.com",
        "endereco_cep": "01001-000",
        "endereco_rua": "Rua das Flores",
        "endereco_numero": "120",
        "endereco_bairro": "Centro",
    }
    res = client.post("/api/beneficiaries", headers=headers, json=payload)
    assert res.status_code == 201
    data = res.json()
    assert data["protocolo"].startswith("NM-2026-")
    assert data["origem"] == "voluntario"

    with SessionLocal() as db:
        row = db.scalar(select(Beneficiary))
        assert row is not None
        assert row.cpf.startswith("enc:v1:")
        assert "52998224725" not in row.cpf
        assert row.telefone.startswith("enc:v1:")
        assert "987654321" not in row.telefone
        assert row.nome_mae and row.nome_mae.startswith("enc:v1:")
        assert len(row.cpf_hash) == 64

    dup = client.post("/api/beneficiaries", headers=headers, json=payload)
    assert dup.status_code == 409
    assert data["protocolo"] in dup.json()["detail"]


def test_household_duplicate_detection_and_checkin_lock(test_env):
    client, _ = test_env
    token = _login_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    r1 = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": "Maria Souza",
            "nome_mae": "Ana Souza",
            "cpf": "52998224725",
            "telefone": "11988887777",
            "endereco_rua": "Rua das Flores",
            "endereco_numero": "120",
            "endereco_bairro": "Centro",
        },
    )
    assert r1.status_code == 201
    p1 = r1.json()["protocolo"]

    r2 = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": "João Souza",
            "nome_mae": "Ana Souza",
            "cpf": "11144477735",
            "telefone": "11988887777",
            "endereco_rua": "R. das Flores",
            "endereco_numero": "120",
            "endereco_bairro": "Centro",
        },
    )
    assert r2.status_code == 201
    p2 = r2.json()["protocolo"]

    dups = client.get("/api/beneficiaries?only_duplicates=true", headers=headers)
    assert dups.status_code == 200
    assert dups.json()["total"] == 1
    item2 = dups.json()["items"][0]
    assert item2["protocolo"] == p2
    assert item2["duplicate_flag"] is True
    assert item2["duplicate_score"] >= 95

    lookup1 = client.get(f"/api/beneficiaries/checkin?q={p1}", headers=headers)
    assert lookup1.status_code == 200
    assert lookup1.json()["can_deliver"] is True
    id1 = lookup1.json()["beneficiary"]["id"]

    deliver1 = client.post(
        f"/api/beneficiaries/{id1}/deliver",
        headers=headers,
        json={"force_override": False},
    )
    assert deliver1.status_code == 200
    assert deliver1.json()["status"] == "entregue"

    deliver1_again = client.post(
        f"/api/beneficiaries/{id1}/deliver",
        headers=headers,
        json={"force_override": False},
    )
    assert deliver1_again.status_code == 409

    lookup2 = client.get(f"/api/beneficiaries/checkin?q={p2}", headers=headers)
    assert lookup2.status_code == 200
    assert lookup2.json()["can_deliver"] is False
    assert "Bloqueado" in lookup2.json()["block_reason"]

    deliver2_blocked = client.post(
        f"/api/beneficiaries/{item2['id']}/deliver",
        headers=headers,
        json={"force_override": False},
    )
    assert deliver2_blocked.status_code == 409

    deliver2_override = client.post(
        f"/api/beneficiaries/{item2['id']}/deliver",
        headers=headers,
        json={"force_override": True},
    )
    assert deliver2_override.status_code == 200
    assert deliver2_override.json()["status"] == "entregue"


def test_scikit_learn_fuzzy_typos_detect_same_household(test_env):
    client, _ = test_env
    token = _login_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    r1 = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": "Fernanda Costa Lima",
            "nome_mae": "Maria Aparecida da Silva",
            "cpf": "52998224725",
            "telefone": "11988881111",
            "endereco_rua": "Rua João Batista",
            "endereco_numero": "45",
            "endereco_bairro": "Jardim Luz",
        },
    )
    assert r1.status_code == 201
    p1 = r1.json()["protocolo"]

    r2 = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": "Rafael Costa",
            "nome_mae": "Maria Aparecida Sylva",
            "cpf": "11144477735",
            "telefone": "11977772222",
            "endereco_rua": "R. Jao Batysta",
            "endereco_numero": "45",
            "endereco_bairro": "Jardim Luz",
        },
    )
    assert r2.status_code == 201
    p2 = r2.json()["protocolo"]

    dups = client.get("/api/beneficiaries?only_duplicates=true", headers=headers)
    assert dups.status_code == 200
    assert dups.json()["total"] == 1
    flagged_item = dups.json()["items"][0]
    assert flagged_item["protocolo"] == p2
    assert flagged_item["duplicate_flag"] is True
    assert flagged_item["duplicate_score"] >= 70
    reasons_text = " ".join(flagged_item["duplicate_reasons"])
    assert "Endereço muito parecido" in reasons_text
    assert "Nome da mãe muito parecido" in reasons_text

    c1 = client.get(f"/api/beneficiaries/checkin?q={p1}", headers=headers)
    id1 = c1.json()["beneficiary"]["id"]
    assert client.post(f"/api/beneficiaries/{id1}/deliver", headers=headers, json={}).status_code == 200

    c2 = client.get(f"/api/beneficiaries/checkin?q={p2}", headers=headers)
    assert c2.status_code == 200
    assert c2.json()["can_deliver"] is False
    assert "Bloqueado" in c2.json()["block_reason"]

    ml_status = client.get("/api/beneficiaries/ml/status", headers=headers)
    assert ml_status.status_code == 200
    assert "LogisticRegression" in ml_status.json()["algorithm"]

    assert (
        client.patch(
            f"/api/beneficiaries/{flagged_item['id']}",
            headers=headers,
            json={"status": "recusado", "duplicate_reviewed": True},
        ).status_code
        == 200
    )
    retrained = client.post("/api/beneficiaries/ml/retrain", headers=headers)
    assert retrained.status_code == 200
    assert retrained.json()["mode"] == "hybrid_reviewed"
    assert retrained.json()["real_samples"] >= 1


def test_google_maps_cross_match_and_address_validate(test_env, monkeypatch):
    client, _ = test_env
    token = _login_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    from app.maps_service import ValidatedAddress

    def fake_geocode(rua, numero, bairro, cep=None, cidade=None):
        return ValidatedAddress(
            place_id="ChIJNatalTestPlace123",
            formatted_address="Rua da Esperança, 50 - Vila Nova, São Paulo - SP, 01001-000, Brasil",
            lat=-23.55052,
            lng=-46.633308,
            precision="ROOFTOP",
            rua="Rua da Esperança",
            numero="50",
            bairro="Vila Nova",
            cep="01001000",
        )

    monkeypatch.setattr("app.routers.beneficiaries.validate_and_geocode_address", fake_geocode)

    # First registration geocoded automatically via Maps
    r1 = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": "Lucia Almeida",
            "cpf": "52998224725",
            "telefone": "11988883333",
            "endereco_rua": "Rua da Esperança",
            "endereco_numero": "50",
            "endereco_bairro": "Vila Nova",
        },
    )
    assert r1.status_code == 201
    assert r1.json()["maps_place_id"] == "ChIJNatalTestPlace123"

    # Second person types completely different street alias, but Maps resolves to same place/location
    val_res = client.post(
        "/api/beneficiaries/address/validate",
        headers=headers,
        json={
            "endereco_rua": "Travessa Projetada B",
            "endereco_numero": "50",
            "endereco_bairro": "Vila Nova",
        },
    )
    assert val_res.status_code == 200
    val_body = val_res.json()
    assert val_body["validated"] is True
    assert len(val_body["existing_matches"]) == 1
    assert "Google Maps" in " ".join(val_body["existing_matches"][0]["reasons"])

    r2 = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": "Marcos Pinheiro",
            "cpf": "11144477735",
            "telefone": "11977774444",
            "endereco_rua": "Travessa Projetada B",
            "endereco_numero": "50",
            "endereco_bairro": "Vila Nova",
        },
    )
    assert r2.status_code == 201
    assert r2.json()["duplicate_flag"] is True
    assert "Google Maps" in " ".join(r2.json()["duplicate_reasons"])


def test_document_scanner_dense_sheet_and_encrypted_extras(test_env, monkeypatch):
    client, SessionLocal = test_env
    token = _login_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    dense_sheet_text = "\n".join(
        [
            "FICHA DE CADASTRO NATAL MISSIONÁRIO",
            "Nome Completo: Beatriz Oliveira Santos",
            "Nome da Mãe: Rosa Oliveira",
            "CPF: 529.982.247-25",
            "Telefone: (11) 99123-4567",
            "E-mail: beatriz@example.com",
            "Endereço: Rua das Palmeiras, 88, Casa 2 - Jardim Brasil",
            "CEP: 02002-000",
            "RG: 12.345.678-9",
            "NIS: 12345678901",
            "Moradores na casa: 5 pessoas (2 crianças)",
            "Renda familiar: Até 1 salário mínimo",
            "Necessidades: Fraldas G, Leite integral",
            "[X] Desempregado  [ ] Aposentado  [X] Aluguel",
        ]
    )

    from app.document_scanner import ScannedCandidate, ScanDocumentResult, parse_scanned_segments

    def fake_scan(files):
        segments = [line.strip() for line in dense_sheet_text.splitlines() if line.strip()]
        cand = parse_scanned_segments(segments, dense_sheet_text)
        return ScanDocumentResult(
            raw_text=dense_sheet_text,
            confidence=96.4,
            pages_processed=len(files),
            primary=cand,
            candidates=[cand],
            warnings=[],
        )

    monkeypatch.setattr("app.routers.beneficiaries.scan_documents", fake_scan)
    monkeypatch.setattr("app.routers.beneficiaries.validate_and_geocode_address", lambda **kwargs: None)

    scan_res = client.post(
        "/api/beneficiaries/scan-document",
        headers=headers,
        files=[("files", ("ficha.jpg", b"fake-jpeg-bytes", "image/jpeg"))],
    )
    assert scan_res.status_code == 200
    body = scan_res.json()
    assert body["confidence"] == 96.4
    primary = body["primary"]
    assert primary["nome"] == "Beatriz Oliveira Santos"
    assert primary["nome_mae"] == "Rosa Oliveira"
    assert primary["cpf"] == "52998224725"
    assert primary["telefone"] == "11991234567"
    assert primary["endereco_rua"] == "Rua das Palmeiras"
    assert primary["endereco_numero"] == "88"
    assert primary["endereco_bairro"] == "Jardim Brasil"
    assert primary["endereco_complemento"] == "Casa 2"
    assert primary["dados_extras"]["NIS"] == "12345678901"
    assert primary["dados_extras"]["Moradores na casa"] == "5 pessoas (2 crianças)"
    assert "Desempregado" in primary["dados_extras"]["Opções marcadas"]

    # Save scanned data + extras and confirm AES-256-GCM encryption at rest
    create_res = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": primary["nome"],
            "nome_mae": primary["nome_mae"],
            "cpf": primary["cpf"],
            "telefone": primary["telefone"],
            "email": primary["email"],
            "endereco_cep": primary["endereco_cep"],
            "endereco_rua": primary["endereco_rua"],
            "endereco_numero": primary["endereco_numero"],
            "endereco_bairro": primary["endereco_bairro"],
            "endereco_complemento": primary["endereco_complemento"],
            "dados_extras": primary["dados_extras"],
        },
    )
    assert create_res.status_code == 201
    assert create_res.json()["dados_extras"]["NIS"] == "12345678901"

    with SessionLocal() as db:
        row = db.scalar(select(Beneficiary))
        assert row is not None
        assert row.dados_extras and row.dados_extras.startswith("enc:v1:")
        assert "12345678901" not in row.dados_extras


def test_volunteer_flow_masked_cpf_csv_injection_and_password_change(test_env):
    client, SessionLocal = test_env
    token = _login_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    r_vol = client.post(
        "/api/beneficiaries",
        headers=headers,
        json={
            "nome": "José Santos",
            "cpf": "39053344705",
            "telefone": "11977776666",
            "endereco_rua": "Praça da Sé",
            "endereco_numero": "10",
            "endereco_bairro": "Sé",
            "observacoes": "=CMD('calc')",
        },
    )
    assert r_vol.status_code == 201
    vol_data = r_vol.json()
    assert vol_data["cpf_masked"] == "390.***.***-05"
    assert "cpf" not in vol_data

    listed = client.get("/api/beneficiaries?q=39053344705", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    patched = client.patch(
        f"/api/beneficiaries/{vol_data['id']}",
        headers=headers,
        json={"status": "recusado"},
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "recusado"

    stats = client.get("/api/beneficiaries/stats", headers=headers)
    assert stats.status_code == 200
    assert stats.json()["recusados"] == 1

    csv_res = client.get("/api/beneficiaries/export.csv", headers=headers)
    assert csv_res.status_code == 200
    assert "'=CMD('calc')" in csv_res.text

    pwd_res = client.post(
        "/api/auth/change-password",
        headers=headers,
        json={
            "current_password": settings.admin_password,
            "new_password": "NovaSenhaForte2026!",
        },
    )
    assert pwd_res.status_code == 204

    with SessionLocal() as db:
        actions = {log.action for log in db.scalars(select(AuditLog)).all()}
        assert {"login_success", "volunteer_register", "export_csv", "password_change"} <= actions


def test_spa_fallback_and_api_404(tmp_path: Path):
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html><body>Natal SPA</body></html>", encoding="utf-8")

    spa_app = FastAPI()

    @spa_app.get("/api/health")
    def health():
        return {"status": "ok"}

    mount_spa_routes(spa_app, static_dir.resolve())

    with TestClient(spa_app) as c:
        assert c.get("/api/health").json() == {"status": "ok"}
        assert c.get("/api/unknown").status_code == 404
        res = c.get("/painel")
        assert res.status_code == 200
        assert "Natal SPA" in res.text
