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
    assert flagged_item["duplicate_score"] >= 75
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
