# LBG Plaud Clinical Pipeline (`lbg-plaud-pipeline` — v3.0)

Ecossistema autônomo multi-contexto de ingestão, roteamento semântico e síntese especializada para gravações do **Plaud NotePin S**, integrado ao prontuário **Medicina Direta** da **LBG Psiquiatria** e às atividades de Fellowship, congressos e reuniões externas.

---

## 1. Roteamento Multi-Contexto e Prompts Especializados

No fluxo padrão, as gravações caem soltas na raiz do Plaud sem nenhuma organização manual. Às 23h30, o worker baixa primeiro apenas a **transcrição leve + highlights físicos do botão do NotePin S** e aplica uma cascata de 3 níveis:

1. **Override Determinístico Opcional (Plaud):** Pasta `Ignorar` (bloqueia antes do GCP/Vertex AI), pastas opcionais (`Consultas`, `Fellowship`, `Congressos`, `Reunioes`, `Notas`) ou prefixos no título (`[IGN]`, `[HOB]`, `[CONG]`, `[ARQ]`, `[ADV]`, `[EXT]`).
2. **Roteador Semântico Autônomo (`gemini-helium`, `LOW`):** Classifica automaticamente gravações sem pasta/prefixo e aciona o download seletivo do áudio bruto **apenas para `consulta_clinica`** (ou se a transcrição estiver vazia).
3. **Reclassificação em 1 Clique no Painel Web:** Caso o roteador erre alguma fronteira, basta selecionar a nova categoria no card e clicar em **Reclassificar** (reprocessa sobre a transcrição retida por 14 dias e gera o novo PDF).

| Categoria (`session_type`) | Baixa Áudio Bruto? | Modelo / Esforço | Entregável no Painel Web |
| :--- | :--- | :--- | :--- |
| `consulta_clinica` | Sim (apagado pós-IA / 24h) | `gemini-4-neon` (`HIGH`, 2 turnos) | Texto puro para Medicina Direta + PDF de Auditoria de Prosódia + Alertas |
| `reuniao_clinica_fellowship` | Não | `gemini-4-neon` (`HIGH`, 2 turnos) | Casos separados individualmente, preceptoria e deliberações + PDF Ata Clínica |
| `aula_congresso` | Não | `gemini-4-neon` (`HIGH`, 2 turnos) | Fichamento científico (estudos, dados quantitativos, highlights) + PDF Fichamento |
| `reuniao_externa` | Não | `gemini-4-neon` (`MEDIUM`, 2 turnos) | Ata executiva (decisões, valores, prazos, riscos e Action Items) + PDF Ata |
| `nota_rapida` | Não | `gemini-helium` (`MEDIUM`, 1 turno) | Síntese organizada + checklist de tarefas |
| `descartavel` | Não | Apenas triagem `gemini-helium` | Oculto automaticamente no painel |

---

## 2. Topologia GCP e Governança LGPD

- **Projeto:** `lbg-plaud-pipeline` (Organização `lbgpsiquiatria.com.br`), região única **`us-east4`**, Vertex AI **`location=global`**.
- **Retenção diferenciada:** Áudio bruto em `gs://lbg-plaud-pipeline-audio-ephemeral/raw/` excluído imediatamente pós-IA (rede de segurança 24h); entregas em `deliverables/` e registros + transcrição no Firestore (`consultations`) com TTL de **14 dias**.
- **Segurança:** Painel Web protegido por cookie `HttpOnly; Secure` HMAC-SHA256 (7 dias) via `lbg-clinical-zip-password`; rotas `/pipeline/*` protegidas por token Google OIDC; aviso matinal SMTP às 07h00 estritamente **sem PHI** (apenas contadores por categoria e data); telemetria PostHog do Plaud CLI bloqueada (`PLAUD_TELEMETRY_DISABLED=1`, `DO_NOT_TRACK=1`).

---

## 3. Deploy em Produção (`us-east4`)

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

---

## 4. Ativação do Plaud NotePin S (Quando o Hardware Chegar)

```bash
# 1. Login OAuth (callback localhost:8199)
PLAUD_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1 plaud login
PLAUD_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1 plaud me

# 2. Salvar bundle OAuth no Secret Manager e apagar credenciais locais
python -c "
import json
from pathlib import Path
d = Path.home() / '.plaud'
files = {n: (d / n).read_text(encoding='utf-8') for n in ('tokens.json', 'oauth-client.json', 'cli.yaml') if (d / n).exists()}
assert 'tokens.json' in files, 'tokens.json nao encontrado em ~/.plaud'
print(json.dumps({'__lbg_plaud_bundle__': True, 'files': files}, ensure_ascii=False, sort_keys=True))
" | gcloud secrets versions add plaud-cli-tokens --project="lbg-plaud-pipeline" --data-file=-
rm -rf ~/.plaud

# 3. Testar 1 gravacao real e retomar agendador noturno (23h30 BRT)
export SERVICE_URL="https://lbg-plaud-pipeline-npyonsarna-uk.a.run.app"
curl -sS -X POST "${SERVICE_URL}/pipeline/nightly-sync" \
  -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
  -H "Content-Type: application/json" \
  -d '{"max_recordings": 1, "force_reprocess": false, "delete_ephemeral_audio_immediately": true, "send_email_digest": false}' | python -m json.tool

gcloud scheduler jobs resume lbg-plaud-nightly-sync \
  --project="lbg-plaud-pipeline" \
  --location="us-east4"
```
