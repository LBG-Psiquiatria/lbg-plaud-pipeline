# LBG Plaud Clinical Pipeline (`lbg-plaud-pipeline`)

Ecossistema autônomo de ingestão, triagem, síntese clínica multimodal e auditoria de prosódia para gravações do **Plaud NotePin S**, integrado ao fluxo de prontuário eletrônico **Medicina Direta** da **LBG Psiquiatria**.

---

## 1. Visão Geral da Arquitetura

O sistema opera em modelo híbrido de entrega e retenção diferenciada, eliminando o fluxo manual de arquivos compactados e protegendo dados sensíveis (PHI) em conformidade com a LGPD:

- **Ingestão automatizada (`@plaud-ai/cli` V2):** Lista gravações recentes, valida status de processamento na nuvem da Plaud, baixa o áudio original (com detecção automática de MIME por *magic bytes*), extrai transcrição polida (`--polished`) e captura as marcações físicas do botão do NotePin S (`--highlights` / `mark_memo`). Telemetria externa do PostHog bloqueada por padrão (`PLAUD_TELEMETRY_DISABLED=1`, `DO_NOT_TRACK=1`).
- **Motor Multimodal Vertex AI (`google-genai`, `location='global'`):**
  - **Etapa 1 — Triagem (`gemini-helium`, `thinking_level=LOW`):** Classifica o tipo de sessão (`consulta_clinica`, `aula_congresso`, `nota_rapida`, `descartavel`), estima participantes e detecta *red flags* iniciais.
  - **Etapa 2 — Síntese e Prosódia (`gemini-4-neon`, `thinking_level=HIGH`, `max_output_tokens=65536`):** Execução deliberativa em 2 turnos recirculando *thought signatures* (Turno 1 analisa áudio bruto + transcrição + highlights; Turno 2 audita contra extrapolações e gera texto puro sanitizado sem Markdown para `Ctrl + Shift + V` no Medicina Direta + tabela estruturada de prosódia).
- **Entrega Híbrida:**
  - **Painel Web Privado (`/`):** Agrupamento automático por data real da consulta (BRT, UTC-3), alertas de segurança destacados em vermelho, cópia em 1 clique para o Medicina Direta, download `.txt`, abertura inline do PDF de prosódia, marcação de *"Lançada"* e botão de exclusão definitiva antecipada.
  - **Aviso Matinal sem PHI (`/pipeline/morning-digest`):** E-mail diário às 07h00 para `leandroboson@lbgpsiquiatria.com.br` contendo apenas contadores agregados por data, contagem de alertas e link direto ao painel (zero nomes, títulos, IDs ou trechos clínicos).

---

## 2. Topologia GCP e Governança LGPD

| Componente | Configuração em Produção | Política de Segurança / Retenção |
| :--- | :--- | :--- |
| **Projeto GCP** | `lbg-plaud-pipeline` (Organização `lbgpsiquiatria.com.br`) | Faturamento vinculado à conta de créditos Google AI Ultra |
| **Região de Infraestrutura** | `us-east4` (Cloud Run, GCS, Firestore, Secret Manager, Scheduler) | Isolamento regional único; inferência LLM em `vertex_location=global` |
| **URL do Serviço** | `https://lbg-plaud-pipeline-npyonsarna-uk.a.run.app` | Borda HTTPS aberta apenas para `/login`; 100% das rotas de dados bloqueadas no FastAPI |
| **Conta de Runtime (IAM)** | `lbg-plaud-worker@lbg-plaud-pipeline.iam.gserviceaccount.com` | Privilégio mínimo (Vertex AI, Firestore, Secret Manager e bucket clínico) |
| **Conta de Build (IAM)** | `1064065408687-compute@developer.gserviceaccount.com` | Restrita a `run-sources-lbg-plaud-pipeline-us-east4` (sem acesso ao bucket clínico) |
| **Áudio Bruto (`gs://.../raw/`)** | `lbg-plaud-pipeline-audio-ephemeral` (`public_access_prevention: enforced`) | Excluído imediatamente após inferência + *Lifecycle* de segurança de **24 horas** (`age: 1`) |
| **PDFs e Entregas (`gs://.../deliverables/`)** | `lbg-plaud-pipeline-audio-ephemeral` | *Lifecycle* automático de **14 dias** (`age: 14`) + exclusão manual via painel |
| **Banco de Dados (Firestore)** | Coleção `consultations` (`FIRESTORE_NATIVE`) | TTL nativo de **14 dias** no campo `expire_at` + filtro em runtime |
| **Segredos (`Secret Manager`)** | `lbg-clinical-zip-password`, `lbg-smtp-app-password`, `plaud-cli-tokens` | Replicação restrita a `us-east4`; rotação automática por hash SHA-256 nos tokens Plaud |

---

## 3. Mapa de Módulos (`src/`)

| Arquivo | Responsabilidade |
| :--- | :--- |
| `src/config.py` | Configurações tipadas Pydantic v2 (`Settings`), slugs de modelos, `thinking_level`, retenção e lista OIDC |
| `src/schemas.py` | Contratos estritos Pydantic v2 para triagem, auditoria de prosódia, síntese clínica e payloads HTTP |
| `src/vertex_engine.py` | Orquestração Vertex AI global (`gemini-helium` + `gemini-4-neon`), *thought signatures* e sanitizador anti-Markdown |
| `src/plaud_client.py` | Adaptador V2 do `@plaud-ai/cli` sem telemetria, hidratação de bundle OAuth em `$HOME/.plaud/`, highlights e MIME real |
| `src/gcp_services.py` | Cliente unificado para Secret Manager, Cloud Storage e Firestore (TTL 14 dias e expurgo manual completo) |
| `src/auth.py` | Sessão web por frase-senha (cookie `HttpOnly; Secure` HMAC-SHA256 de 7 dias) e verificação OIDC Google |
| `src/packager.py` | Geração do texto puro para o Medicina Direta, PDF de prosódia (ReportLab) e suporte legado AES-256 (`pyzipper`) |
| `src/notifier.py` | Disparo SMTP SSL (`smtp.gmail.com:465`) de avisos operacionais estritamente sem PHI |
| `src/web_ui.py` | Interface HTML/CSS/JS autocontida (`/login`, Painel Web `/`) e favicon SVG institucional |
| `src/main.py` | Gateway FastAPI (`v2.3.0`) com rotas do painel, downloads autenticados e automações `/pipeline/*` |

---

## 4. Endpoints da Aplicação

| Método e Rota | Autenticação Exigida | Função |
| :--- | :--- | :--- |
| `GET /health` | Pública | Verificação de saúde, versão, modelos ativos e janela de retenção |
| `GET /login`, `POST /auth/login`, `POST /auth/logout` | Frase-senha (`lbg-clinical-zip-password`) | Emissão e revogação do cookie `lbg_plaud_session` (7 dias) |
| `GET /` | Cookie de sessão | Painel Web privado agrupado por data de atendimento (BRT) |
| `GET /api/consultations` | Cookie de sessão | Lista sessões ativas dentro da janela de 14 dias |
| `GET /api/consultations/{id}/txt` | Cookie de sessão | Download direto do texto puro para o Medicina Direta |
| `GET /api/consultations/{id}/pdf` | Cookie de sessão | Visualização inline do PDF de auditoria de prosódia |
| `GET /api/consultations/{id}/zip` | Cookie de sessão | Fallback de download para pacotes AES-256 legados (v1) |
| `PATCH /api/consultations/{id}/launched` | Cookie de sessão | Alterna status entre *Pendente* e *Lançada* |
| `DELETE /api/consultations/{id}` | Cookie de sessão | Exclusão definitiva imediata (Firestore + artefatos GCS) |
| `POST /pipeline/analyze-gcs` | Google OIDC ou sessão | Processa uma transcrição e/ou áudio no GCS sob demanda |
| `POST /pipeline/nightly-sync` | Google OIDC ou sessão | Sincroniza gravações novas do Plaud, processa via Vertex AI e expurga áudio bruto |
| `POST /pipeline/morning-digest` | Google OIDC ou sessão | Envia resumo matinal sem PHI caso existam sessões pendentes |

---

## 5. Agendamentos (`Cloud Scheduler` em `us-east4`)

| Job | Expressão Cron (`America/Sao_Paulo`) | Endpoint | Estado Inicial |
| :--- | :--- | :--- | :--- |
| `lbg-plaud-nightly-sync` | `30 23 * * *` (23h30 diário) | `/pipeline/nightly-sync` (`send_email_digest: false`) | **PAUSADO** (ativar após pareamento do NotePin S) |
| `lbg-plaud-morning-digest` | `0 7 * * *` (07h00 diário) | `/pipeline/morning-digest` (`send_if_empty: false`) | **ATIVO** |

---

## 6. Deploy e Calibração de Modelos

### Deploy completo a partir do Codespaces

```bash
source .venv/bin/activate
python -m py_compile src/*.py

export PROJECT_ID="lbg-plaud-pipeline"
export REGION="us-east4"
export BUCKET_NAME="${PROJECT_ID}-audio-ephemeral"
export SA_EMAIL="lbg-plaud-worker@${PROJECT_ID}.iam.gserviceaccount.com"
export SERVICE_URL="https://lbg-plaud-pipeline-npyonsarna-uk.a.run.app"

gcloud run deploy lbg-plaud-pipeline \
  --source . \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --service-account="${SA_EMAIL}" \
  --allow-unauthenticated \
  --cpu=2 \
  --memory=2Gi \
  --timeout=900 \
  --concurrency=1 \
  --max-instances=2 \
  --set-env-vars="GCP_PROJECT_ID=${PROJECT_ID},GCP_REGION=${REGION},VERTEX_LOCATION=global,GCS_AUDIO_BUCKET=${BUCKET_NAME},RETENTION_DAYS=14,PANEL_PUBLIC_URL=${SERVICE_URL},PLAUD_TELEMETRY_DISABLED=1,DO_NOT_TRACK=1"
```

### Trocar modelo ou `thinking_level` sem refazer build

```bash
gcloud run services update lbg-plaud-pipeline \
  --project="lbg-plaud-pipeline" \
  --region="us-east4" \
  --update-env-vars="MODEL_CLINICAL=gemini-4-carbon,CLINICAL_THINKING_LEVEL=HIGH"
```

---

## 7. Roteiro de Ativação do Plaud NotePin S (Dia da Entrega)

Após parear o NotePin S no aplicativo oficial da Plaud e realizar a primeira gravação de teste, execute no Codespaces:

### Passo 1 — Autenticar no `@plaud-ai/cli` (callback OAuth em `localhost:8199`)

```bash
PLAUD_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1 plaud login
PLAUD_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1 plaud me
```

### Passo 2 — Salvar o bundle OAuth no Secret Manager e limpar credenciais locais

```bash
python -c "
import json
from pathlib import Path
d = Path.home() / '.plaud'
files = {n: (d / n).read_text(encoding='utf-8') for n in ('tokens.json', 'oauth-client.json', 'cli.yaml') if (d / n).exists()}
assert 'tokens.json' in files, 'tokens.json nao encontrado em ~/.plaud'
print(json.dumps({'__lbg_plaud_bundle__': True, 'files': files}, ensure_ascii=False, sort_keys=True))
" | gcloud secrets versions add plaud-cli-tokens --project="lbg-plaud-pipeline" --data-file=-

rm -rf ~/.plaud
```

### Passo 3 — Testar 1 gravação real e ativar o agendador noturno

```bash
export SERVICE_URL="https://lbg-plaud-pipeline-npyonsarna-uk.a.run.app"

curl -sS -X POST "${SERVICE_URL}/pipeline/nightly-sync" \
  -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
  -H "Content-Type: application/json" \
  -d '{"max_recordings": 1, "force_reprocess": false, "delete_ephemeral_audio_immediately": true, "send_email_digest": false}' | python -m json.tool

gcloud scheduler jobs resume lbg-plaud-nightly-sync \
  --project="lbg-plaud-pipeline" \
  --location="us-east4"
```

---

## 8. Comandos Rápidos de Auditoria e Testes

```bash
# 1. Conferir saude e versao em producao
curl -sS "https://lbg-plaud-pipeline-npyonsarna-uk.a.run.app/health" | python -m json.tool

# 2. Disparar resumo matinal manualmente (mesmo sem pendencias)
curl -sS -X POST "https://lbg-plaud-pipeline-npyonsarna-uk.a.run.app/pipeline/morning-digest" \
  -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
  -H "Content-Type: application/json" \
  -d '{"send_if_empty": true}' | python -m json.tool

# 3. Verificar estado dos jobs do Cloud Scheduler
gcloud scheduler jobs list --project="lbg-plaud-pipeline" --location="us-east4" --format="table(name.basename(),schedule,timeZone,state)"
```
