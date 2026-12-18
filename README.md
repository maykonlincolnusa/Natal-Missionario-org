# 🎄 Natal Missionário

**Português** · [English](#-english)

Sistema web da igreja para **cadastrar famílias, enviar o código de retirada pelo WhatsApp e entregar cestas básicas de Natal** com segurança, sem cesta repetida e com respeito à **LGPD**.
É de **uso exclusivo da equipe** (voluntários e coordenação), sempre com login.

---

## 📊 Natal 2026 em números

|   |   |
| --- | --- |
| Famílias cadastradas | **224** |
| Casos em alerta (possível cesta repetida), conferidos pela liderança | **19 casos · 44 pessoas** |
| Pessoas aptas a receber o código | **170** |
| Números de WhatsApp de voluntários dividindo o envio | **até 10** |
| Testes automatizados passando | **89** |

*Situação em 18/12/2026, véspera da entrega. Só números agregados: nenhum dado pessoal sai do sistema.*

---

## 🧠 Desempenho do algoritmo anti-duplicidade

Duas famílias podem ser a mesma casa mesmo com o nome escrito diferente, outro telefone ou um CPF de parente. O sistema usa **dois modelos em conjunto**:

- **Regressão logística** (scikit-learn): dá a probabilidade de dois cadastros serem da mesma casa.
- **Rede neural** (MLP com 17 sinais, em NumPy): reforça a nota quando há evidência, como mesmo telefone, sobrenome, CEP, data de nascimento ou endereço próximo no mapa.

Avaliação de 12/12/2026: **10 repetições**, **863 pares por repetição**, com treino, validação e teste separados por cadastro-base. O ponto de corte em uso é **0,5**.

| Modelo | Recall (acha a repetição) | Precisão (alerta certo) |
| --- | --- | --- |
| Regressão logística | 88,7% | 98,0% |
| Rede neural | 99,1% | 98,1% |
| **Sistema (os dois juntos)** | **98,5%** | **98,1%** |

Acerto médio por situação:

| Situação | Acerto |
| --- | --- |
| Mesma pessoa, nome com erro de digitação | 100% |
| Mesma pessoa, nome e endereço abreviados, sem telefone | 100% |
| Mesma pessoa usando CPF de parente (1 dígito diferente) | 100% |
| Mesma pessoa informando outro endereço, mesmo telefone | 99,5% |
| Mesma pessoa, outro telefone, mesmo endereço | 98,3% |
| Outro membro da família, mesma casa | 96,4% |
| Vizinho da mesma rua (não é repetição) | 99,2% |
| Homônimo com mesmo sobrenome e bairro (não é repetição) | 100% |
| Casa diferente no mesmo terreno (caso mais difícil) | 83,5% |

Nenhuma decisão é automática: o algoritmo **segura** o caso, e a **liderança decide** ("mesma família" ou "famílias diferentes"). Quem está em alerta não recebe código até essa decisão.

---

## ✨ O que o sistema faz

**Cadastro e conferência**
- Cadastro pela equipe, com validação de CPF, endereço com Google Maps e leitura de ficha escaneada.
- Aba **Alertas**: compara os cadastros lado a lado, e a liderança decide caso a caso.
- **Relatório para a liderança** e **Separação das pessoas**: podem receber, seguradas em alerta e sem celular.

**Código de retirada**
- Cada família recebe um **código de 6 números exclusivo**. Ele vem de uma rede de Feistel com HMAC sobre o protocolo, então **nunca se repete**, **vale uma única vez** e **não vence** até a entrega.
- **Baixa em dois passos**: o código só mostra a pessoa para conferir com o documento, e a entrega é registrada apenas em **"Confirmar entrega"**. A coordenação pode **desfazer** uma baixa feita por engano, e a família continua com o mesmo código.
- Bloqueia a segunda cesta para a mesma família ou endereço, inclusive por outro cadastro.

**Envio pelo WhatsApp, devagar, para proteger os números**
- Vários **números de voluntários**, cada um pareado por **código de pareamento** digitado no próprio celular (sem QR Code).
- O envio é dividido entre os números conectados, e o **ritmo é controlado pelo servidor**, então nenhuma tela consegue acelerar:
  - **2 a 4 minutos** entre mensagens, sorteado, por número;
  - **pausa de 15 a 25 minutos** a cada 10 mensagens;
  - **no máximo 50 mensagens por número em 24 horas**;
  - alguns segundos de **"digitando..."** antes de cada mensagem;
  - **3 recusas seguidas** param aquele número.
- Ninguém recebe duas vezes, e quem está em alerta nunca recebe.
- Acompanhamento em tempo real: **chegou** (dois tiques), **leu** (azul), **falhou** (com reenvio) e **sem WhatsApp** (com SMS).
- **Testar antes de enviar**: manda a mensagem modelo para um número da equipe e confirma a chegada.

---

## 🔒 Segurança e LGPD

- Dados pessoais **criptografados em repouso** com AES-256-GCM (chaves derivadas por HKDF-SHA256), com **selo de integridade** em cada cadastro.
- CPF sempre **mascarado** na tela. Busca por CPF via índice cego (HMAC-SHA256).
- Login com sessão curta, proteção CSRF e **limite de tentativas**. Funções sensíveis só para a coordenação.
- **Trilha de auditoria** de cada ação, sem dados pessoais.
- Autorização LGPD marcada **somente pela equipe**.
- **Servidor de WhatsApp blindado**:
  - **não guarda conversas** dos voluntários;
  - **só aceita os comandos que o site usa**, e qualquer pedido para ler conversas, contatos ou grupos é recusado;
  - telemetria desligada;
  - é temporário e é **apagado ao fim do evento**.
- Mensagem de texto livre só pela coordenação.

---

## 🏗️ Arquitetura

| Parte | Tecnologia |
| --- | --- |
| Backend | Python, FastAPI, scikit-learn, NumPy |
| Frontend | React, TypeScript, Vite, Tailwind |
| Produção | Google Cloud Run + Firestore + Secret Manager |
| WhatsApp | Evolution API v2.3.8 (Baileys), em máquina temporária com HTTPS |
| Local | SQLite |

---

## 🚀 Como rodar localmente

```bash
# Backend (FastAPI + SQLite)
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000

# Frontend (React + Vite), em outro terminal
cd frontend
npm install
npm run dev
```

A aplicação fica em `http://localhost:5173`. Defina `ADMIN_EMAIL` e `ADMIN_PASSWORD` no `.env` do `backend/`.

**Produção (Cloud Run):** `ENV=production`, `COOKIE_SECURE=true`, `STORAGE_BACKEND=firestore`, `GCP_PROJECT_ID`. `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `ADMIN_EMAIL` e `ADMIN_PASSWORD` vêm do Secret Manager, e as chaves têm no mínimo 32 caracteres. Use `PUBLIC_URL` para ligar as confirmações de chegada do WhatsApp.

**Testes:**

```bash
cd backend && uv run pytest -q
cd frontend && npx tsc --noEmit && npm run build
```

---
---

# 🎄 English

[Português](#-natal-missionário) · **English**

A church web system to **register families, send the pickup code over WhatsApp and hand out Christmas food baskets** safely, with no basket given twice and in line with Brazil's data protection law (**LGPD**).
Only the **church team** (volunteers and coordinators) can use it, always signed in.

---

## 📊 Christmas 2026 in numbers

|   |   |
| --- | --- |
| Families registered | **224** |
| Alert cases (possible repeated basket), checked by the leadership | **19 cases · 44 people** |
| People cleared to receive the code | **170** |
| Volunteer WhatsApp numbers sharing the sending | **up to 10** |
| Automated tests passing | **89** |

*Status on Dec 18, 2026, the day before delivery. Aggregate numbers only: no personal data leaves the system.*

---

## 🧠 Duplicate-detection performance

Two records can be the same household even with a misspelled name, another phone or a relative's ID number. The system uses **two models together**:

- **Logistic regression** (scikit-learn) gives the probability that two records are the same home.
- A **neural network** (17-signal MLP in NumPy) raises the score when there is evidence, such as the same phone, surname, postal code, birth date or a nearby address on the map.

Evaluation of Dec 12, 2026: **10 repetitions**, **863 pairs per repetition**, with train, validation and test sets split by base record. The threshold in use is **0.5**.

| Model | Recall (finds the repeat) | Precision (correct alert) |
| --- | --- | --- |
| Logistic regression | 88.7% | 98.0% |
| Neural network | 99.1% | 98.1% |
| **System (both together)** | **98.5%** | **98.1%** |

Average accuracy by situation:

| Situation | Accuracy |
| --- | --- |
| Same person, misspelled name | 100% |
| Same person, abbreviated name and address, no phone | 100% |
| Same person using a relative's ID (1 digit off) | 100% |
| Same person giving another address, same phone | 99.5% |
| Same person, another phone, same address | 98.3% |
| Another family member, same home | 96.4% |
| Neighbour on the same street (not a repeat) | 99.2% |
| Same surname and neighbourhood, different people (not a repeat) | 100% |
| Different house on the same plot (hardest case) | 83.5% |

No decision is automatic: the algorithm **holds** the case and the **leadership decides** ("same family" or "different families"). Nobody under alert receives a code until then.

---

## ✨ What it does

**Registration and review**
- The team registers families, with ID validation, Google Maps address checks and scanned-form reading.
- **Alerts** tab: records side by side, and the leadership decides case by case.
- **Leadership report** and **people split**: can receive, held under alert, and no mobile phone.

**Pickup code**
- Each family gets a **unique 6-digit code**. It comes from a Feistel network with HMAC over the protocol number, so it **never repeats**, **works once** and **does not expire** before delivery.
- **Two-step check-out**: the code only shows the person, to compare with the ID document, and the delivery is recorded only on **"Confirm delivery"**. Coordinators can **undo** a delivery recorded by mistake, and the family keeps the same code.
- Blocks a second basket for the same family or address, even through another record.

**WhatsApp sending, slow on purpose, to protect the numbers**
- Several **volunteer numbers**, each linked with a **pairing code** typed on the volunteer's own phone (no QR code).
- The sending is split across the connected numbers, and the **pace is enforced by the server**, so no screen can speed it up:
  - **2 to 4 minutes** between messages, randomised, per number;
  - a **15 to 25 minute rest** after every 10 messages;
  - **at most 50 messages per number in 24 hours**;
  - a few seconds of **"typing..."** before each message;
  - **3 refusals in a row** stop that number.
- Nobody receives the code twice, and nobody under alert ever receives it.
- Live tracking: **delivered** (two ticks), **read** (blue), **failed** (with resend) and **no WhatsApp** (with SMS).
- **Test before sending**: sends the template to a team number and confirms it arrived.

---

## 🔒 Security and privacy

- Personal data **encrypted at rest** with AES-256-GCM (keys derived with HKDF-SHA256), with an **integrity seal** on every record.
- ID numbers are always **masked** on screen. ID search uses a blind index (HMAC-SHA256).
- Short sessions, CSRF protection and **login rate limiting**. Sensitive actions are for coordinators only.
- **Audit trail** of every action, with no personal data in it.
- LGPD consent can be recorded **only by the team**.
- **Hardened WhatsApp server**:
  - **stores no conversations** from the volunteers' phones;
  - **accepts only the commands the site uses**, and any request to read chats, contacts or groups is refused;
  - telemetry is off;
  - it is temporary and is **deleted when the event ends**.
- Free-text messages are for coordinators only.

---

## 🏗️ Architecture

| Part | Technology |
| --- | --- |
| Backend | Python, FastAPI, scikit-learn, NumPy |
| Frontend | React, TypeScript, Vite, Tailwind |
| Production | Google Cloud Run + Firestore + Secret Manager |
| WhatsApp | Evolution API v2.3.8 (Baileys), on a temporary HTTPS machine |
| Local | SQLite |

---

## 🚀 Running locally

```bash
# Backend (FastAPI + SQLite)
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000

# Frontend (React + Vite), in another terminal
cd frontend
npm install
npm run dev
```

The app runs at `http://localhost:5173`. Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `backend/.env`.

**Production (Cloud Run):** `ENV=production`, `COOKIE_SECURE=true`, `STORAGE_BACKEND=firestore`, `GCP_PROJECT_ID`. `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `ADMIN_EMAIL` and `ADMIN_PASSWORD` come from Secret Manager, and the keys are at least 32 characters long. Set `PUBLIC_URL` to turn on WhatsApp delivery confirmations.

**Tests:**

```bash
cd backend && uv run pytest -q
cd frontend && npx tsc --noEmit && npm run build
```
