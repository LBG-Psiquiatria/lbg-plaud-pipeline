#!/usr/bin/env bash
set -euo pipefail

source .venv/bin/activate
python -m py_compile src/*.py

python - <<'PY'
from src.prompt_registry import resolve_deterministic_route
assert resolve_deterministic_route("Privado/Ignorar", "Conversa")[0] == "IGNORE"
assert resolve_deterministic_route("", "[ARQ] Reforma")[0] == "reuniao_externa"
assert resolve_deterministic_route("Fellowship", "Round")[0] == "reuniao_clinica_fellowship"
assert resolve_deterministic_route("", "Gravacao solta na raiz")[0] is None
print("OK: Roteador deterministico e compilacao validados.")
PY

git add src/ README.md scripts/deploy_and_test_v3.sh
git commit -m "feat(v3.0): multi-context semantic router, specialized prompts/PDFs, selective audio download and 1-click reclassification" || true
git push origin main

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

echo "=== HEALTH CHECK v3.0 ==="
curl -sS "${SERVICE_URL}/health" | python -m json.tool

export ID_TOKEN="$(gcloud auth print-identity-token)"

echo "=== TESTE 1: FELLOWSHIP / SERVICO (SEM PASTA/PREFIXO) ==="
curl -sS -X POST "${SERVICE_URL}/pipeline/analyze-gcs" \
  -H "Authorization: Bearer ${ID_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "recording_id": "teste-v3-fellowship-001",
    "recording_title": "Gravacao Automatica 10h00",
    "transcript_text": "[00:00] Fellow: Professor, queria discutir o caso 1 do ambulatorio de hoje, paciente feminina de 76 anos com MoCA 21/30, MTA 2 bilateral e flutuacao cognitiva com alucinacoes visuais bem formadas.\n[00:40] Preceptor: Excelente caso. Antes de pensar em Alzheimer puro, precisamos fechar criterios para Demencia com Corpos de Lewy e evitar antipsicoticos tipicos pelo risco grave de sensibilidade neuroleptica. Vamos investigar transtorno comportamental do sono REM e discutir rivastigmina na proxima supervisao.\n[01:30] Fellow: Combinado. Sobre a escala do mes que vem, a visita na ILPI fica na quarta de manha?"
  }' | python -m json.tool

echo "=== TESTE 2: AULA DE CONGRESSO (SEM PASTA/PREFIXO) ==="
curl -sS -X POST "${SERVICE_URL}/pipeline/analyze-gcs" \
  -H "Authorization: Bearer ${ID_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "recording_id": "teste-v3-congresso-002",
    "recording_title": "Gravacao Automatica 14h15",
    "transcript_text": "[00:00] Palestrante: Boa tarde a todos. Nesta conferencia vamos revisar o papel do biomarcador plasmatico p-tau217 na deteccao precoce da patologia amiloide.\n[00:45] Palestrante: Nos dados recentes de coortes europeias, a acuracia diagnostica do p-tau217 superou 90 por cento frente ao PET amiloide, reduzindo a necessidade de puncao lombar em pacientes selecionados, mas ainda exige cautela em doenca renal cronica estadio 3 ou superior por risco de falso positivo."
  }' | python -m json.tool

echo "=== TESTE 3: REUNIAO EXTERNA (ARQUITETO / CONTRATO, SEM PASTA/PREFIXO) ==="
curl -sS -X POST "${SERVICE_URL}/pipeline/analyze-gcs" \
  -H "Authorization: Bearer ${ID_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "recording_id": "teste-v3-externa-003",
    "recording_title": "Gravacao Automatica 17h30",
    "transcript_text": "[00:00] Arquiteto: Fechamos o layout da marcenaria com quatro niveis de prateleiras em MDP branco de 90 por 40 cm. O orcamento do marceneiro ficou em R$ 4.800 reais parcelado em duas vezes, com instalacao prevista para 18 de janeiro.\n[00:50] Cliente: Perfeito, mas preciso da revisao da clausula de garantia de 12 meses por escrito ate sexta-feira antes de liberar o sinal de 50 por cento."
  }' | python -m json.tool
