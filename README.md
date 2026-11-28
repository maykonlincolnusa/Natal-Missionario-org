# Natal Missionário — Sistema de Cadastro de Cestas Básicas

Sistema web para gerenciar cadastros e entregas de cestas básicas do **Natal Missionário**, de **uso exclusivo da equipe de voluntários e coordenação** (com login obrigatório, proteção de dados **LGPD** e detecção inteligente de duplicidade familiar).

---

## Principais Recursos

1. **Acesso Exclusivo para Voluntários (`/login` → `/painel`)**
   - Sessão em cookie `HttpOnly` + proteção CSRF (`X-Requested-With`) + rate limiting contra tentativas repetidas de login.
   - Cadastro de famílias com **Nome**, **Nome da mãe (opcional)**, **CPF** (validação matemática + unicidade via blind index HMAC-SHA256), **Telefone/WhatsApp**, **E-mail (opcional)**, **Endereço obrigatório** (Rua, Número, Bairro + CEP/Complemento opcionais) com opção **"Não possuo endereço fixo"** e **Observações**.
2. **Prevenção de Múltiplas Cestas por Família (Scikit-Learn + Check-in)**
   - **Similaridade textual (TF-IDF char n-grams + SequenceMatcher):** detecta abreviações e erros de digitação em endereço, nome da mãe e nome completo no mesmo bairro.
   - **Classificador ML (`LogisticRegression`):** calcula probabilidade (`0–100%`) de dois cadastros pertencerem à mesma residência e sinaliza na aba **Alertas de Duplicidade**, com recalibração contínua (*human-in-the-loop*) conforme a coordenação aprova ou recusa alertas.
   - **Check-in de Entrega:** consulta por CPF ou Protocolo (`NM-2026-XXXX`) bloqueando entrega repetida ou retirada por outro cadastro vinculado à mesma família.
3. **Segurança & LGPD**
   - Dados pessoais (CPF, telefone, e-mail, endereço, nome da mãe, observações) criptografados em repouso com **AES-256-GCM** (HKDF-SHA256).
   - Listagem exibe CPF mascarado (`XXX.***.***-XX`).
   - Exportação CSV restrita a `admin` com neutralização contra *CSV Formula Injection*.
   - Trilha de auditoria (`audit_logs`) sem armazenamento de PII.

---

## Como rodar localmente

### 1. Backend (FastAPI + SQLite)

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (React + Vite + Tailwind)

Em outro terminal:

```bash
cd frontend
npm install
npm run dev
```

- Aplicação disponível em `http://localhost:5173`.
- Em desenvolvimento local, defina `ADMIN_EMAIL` e `ADMIN_PASSWORD` no `.env` do `backend/` (padrão local sem `.env`: `admin@natalmissionario.org` / `dev-local-only`).

---

## Variáveis de ambiente (Produção — Cloud Run + Firestore + Secret Manager)

- `ENV=production`
- `COOKIE_SECURE=true`
- `STORAGE_BACKEND=firestore`
- `GCP_PROJECT_ID=<seu-projeto-gcp>`
- `SECRET_KEY` (via Secret Manager, mínimo 32 caracteres)
- `DATA_ENCRYPTION_KEY` (via Secret Manager, mínimo 32 caracteres)
- `ADMIN_EMAIL` e `ADMIN_PASSWORD` (via Secret Manager)

---

## Testes e Build

```bash
# Testes automatizados (backend)
cd backend && uv run pytest -q --tb=short

# Verificação TypeScript e build (frontend)
cd frontend && npx tsc --noEmit && npm run build
```
