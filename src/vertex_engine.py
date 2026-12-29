import logging
import re
import time
from typing import Optional

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from src.config import Settings
from src.schemas import ClinicalSynthesisResult, TriageClassification

logger = logging.getLogger(__name__)

RETRYABLE_HTTP_CODES = {429, 500, 502, 503, 504}


def sanitize_medicina_direta_plain_text(raw_text: str) -> str:
    """Remove artefatos Markdown para colagem limpa (Ctrl+Shift+V) no Medicina Direta."""
    cleaned = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"^\s{0,3}#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__(.*?)__", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]*)`", r"\1", cleaned)
    cleaned = re.sub(r"^\s*[\*\-]\s+", "- ", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


class VertexClinicalEngine:
    """Motor multimodal na Vertex AI global utilizando estritamente google-genai."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = genai.Client(
            vertexai=True,
            project=settings.gcp_project_id,
            location=settings.vertex_location,
        )

    def _call_with_retry(
        self,
        model: str,
        contents: list[types.Content],
        config: types.GenerateContentConfig,
    ) -> types.GenerateContentResponse:
        max_attempts = 4
        base_delay = 2.0
        for attempt in range(1, max_attempts + 1):
            try:
                return self._client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
            except genai_errors.APIError as exc:
                status_code = getattr(exc, "code", None)
                if status_code not in RETRYABLE_HTTP_CODES or attempt == max_attempts:
                    raise RuntimeError(f"Erro Vertex AI ({model}, HTTP {status_code}): {exc}") from exc
                wait_seconds = base_delay * (2 ** (attempt - 1))
                logger.warning("Vertex AI transitorio (HTTP %s). Nova tentativa em %.1fs...", status_code, wait_seconds)
                time.sleep(wait_seconds)
            except (httpx.HTTPError, TimeoutError) as exc:
                if attempt == max_attempts:
                    raise RuntimeError(f"Falha de rede na inferencia Vertex AI ({model}): {exc}") from exc
                wait_seconds = base_delay * (2 ** (attempt - 1))
                logger.warning("Erro de rede Vertex AI (%s). Nova tentativa em %.1fs...", exc, wait_seconds)
                time.sleep(wait_seconds)

        raise RuntimeError("Falha inesperada no loop de retry da Vertex AI.")

    def classify_session(
        self,
        recording_id: str,
        transcript_text: str,
        gcs_audio_uri: Optional[str] = None,
        audio_mime_type: str = "audio/mpeg",
    ) -> TriageClassification:
        """Etapa 1: Triagem rapida de contexto com gemini-helium."""
        triage_prompt = (
            "Voce e um medico assistente de triagem para um neuropsiquiatra clinico. "
            "Analise o material fornecido (transcricao e/ou audio) da gravacao "
            f"ID '{recording_id}' e classifique objetivamente o tipo de sessao "
            "(consulta_clinica, aula_congresso, nota_rapida ou descartavel), "
            "o numero estimado de participantes, eventuais sinais de alerta de seguranca "
            "(ideacao suicida, risco de auto/heteroagressao, sintomas psicoticos agudos, delirium) "
            "e se a sessao exige raciocinio multimodal profundo no modelo clinico de fronteira."
        )

        parts: list[types.Part] = [types.Part.from_text(text=triage_prompt)]
        if transcript_text.strip():
            parts.append(types.Part.from_text(text=f"TRANSCRICAO DIARIZADA:\n{transcript_text[:25000]}"))
        elif gcs_audio_uri:
            parts.append(types.Part.from_uri(file_uri=gcs_audio_uri, mime_type=audio_mime_type))
        else:
            raise ValueError("E necessario fornecer transcricao ou URI de audio no GCS para triagem.")

        contents = [types.Content(role="user", parts=parts)]
        config = types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(thinking_level=self._settings.triage_thinking_level),
            max_output_tokens=4096,
            response_mime_type="application/json",
            response_schema=TriageClassification,
        )

        response = self._call_with_retry(
            model=self._settings.model_triage,
            contents=contents,
            config=config,
        )
        if not response.text:
            raise RuntimeError(f"Resposta vazia do modelo de triagem ({self._settings.model_triage}).")
        return TriageClassification.model_validate_json(response.text)

    def synthesize_clinical_session(
        self,
        recording_id: str,
        triage: TriageClassification,
        transcript_text: str,
        gcs_audio_uri: Optional[str] = None,
        audio_mime_type: str = "audio/mpeg",
    ) -> ClinicalSynthesisResult:
        """Etapa 2: Sintese multimodal em 2 turnos no gemini-4-neon recirculando thought signatures."""
        turn_1_instructions = (
            "Voce atua em apoio tecnico a um medico especialista em Psiquiatria Biologica, "
            "Neuropsiquiatria Geriatrica e Psiquiatria do Esporte (LBG Psiquiatria). "
            f"Gravacao ID: {recording_id}. Tipo triado: {triage.session_type}. "
            f"Participantes estimados: {triage.estimated_participants}. "
            "Realize uma analise clinica rigorosa integrando o audio bruto (quando presente) e a transcricao.\n"
            "Requisitos obrigatorios do Turno 1:\n"
            "1. Reconstruir anamnese longitudinal, sintomas atuais, exame do estado mental inferivel, "
            "uso de psicofarmacos (doses, horarios, adesao, efeitos adversos), sono, rotina, comorbidades e plano.\n"
            "2. Realizar auditoria de prosodia e paralinguagem com timestamps aproximados (MM:SS): "
            "latencia de resposta, embotamento ou labilidade afetiva, choro, taquilalia/pressao de fala, "
            "pausas longas, hesitacoes cognitivas ou discordancia entre conteudo verbal e tom afetivo.\n"
            "3. Nunca inventar dados ausentes; sinalizar explicitamente informacoes nao mencionadas.\n"
            "4. Identificar quaisquer red flags clinicos ou de seguranca."
        )

        turn_1_parts: list[types.Part] = [types.Part.from_text(text=turn_1_instructions)]
        if gcs_audio_uri:
            turn_1_parts.append(types.Part.from_uri(file_uri=gcs_audio_uri, mime_type=audio_mime_type))
        if transcript_text.strip():
            turn_1_parts.append(types.Part.from_text(text=f"TRANSCRICAO DIARIZADA COMPLETA:\n{transcript_text}"))

        user_content_turn_1 = types.Content(role="user", parts=turn_1_parts)
        config_turn_1 = types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(thinking_level=self._settings.clinical_thinking_level),
            max_output_tokens=self._settings.max_output_tokens,
        )

        response_turn_1 = self._call_with_retry(
            model=self._settings.model_clinical,
            contents=[user_content_turn_1],
            config=config_turn_1,
        )

        if not response_turn_1.candidates or not response_turn_1.candidates[0].content:
            raise RuntimeError(f"Turno 1 do {self._settings.model_clinical} nao retornou conteudo valido.")

        model_content_turn_1 = response_turn_1.candidates[0].content
        thought_signature_preserved = any(
            getattr(part, "thought_signature", None) is not None
            for part in (model_content_turn_1.parts or [])
        )

        turn_2_instructions = (
            "Revise criticamente sua analise do turno anterior para eliminar qualquer extrapolacao "
            "nao sustentada pelo audio ou transcricao e entregue o artefato final estritamente no schema JSON.\n"
            "Regras de formatacao para o prontuario Medicina Direta:\n"
            "- Os campos anamnese_medicina_direta_plain_text e psychopharmacology_and_plan_plain_text "
            "devem ser escritos em portugues brasileiro clinico objetivo e em TEXTO PURO LIMPO, "
            "sem absolutamente nenhum caractere Markdown (proibido **, ##, *, crases ou tabelas).\n"
            "- Use secoes em CAIXA ALTA seguidas de quebra de linha (ex.: QUEIXA PRINCIPAL E HMA, "
            "EXAME DO ESTADO MENTAL E PROSODIA, MEDICACOES EM USO, IMPRESSAO CLINICA, CONDUTA E PLANO).\n"
            "- Mantenha a auditoria de prosodia detalhada em prosody_audit com timestamps MM:SS."
        )

        user_content_turn_2 = types.Content(
            role="user",
            parts=[types.Part.from_text(text=turn_2_instructions)],
        )

        config_turn_2 = types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(thinking_level=self._settings.clinical_thinking_level),
            max_output_tokens=self._settings.max_output_tokens,
            response_mime_type="application/json",
            response_schema=ClinicalSynthesisResult,
        )

        response_turn_2 = self._call_with_retry(
            model=self._settings.model_clinical,
            contents=[user_content_turn_1, model_content_turn_1, user_content_turn_2],
            config=config_turn_2,
        )

        if not response_turn_2.text:
            raise RuntimeError(f"Turno 2 do {self._settings.model_clinical} nao retornou JSON estruturado.")

        result = ClinicalSynthesisResult.model_validate_json(response_turn_2.text)
        result.recording_id = recording_id
        result.session_type = triage.session_type
        result.anamnese_medicina_direta_plain_text = sanitize_medicina_direta_plain_text(
            result.anamnese_medicina_direta_plain_text
        )
        result.psychopharmacology_and_plan_plain_text = sanitize_medicina_direta_plain_text(
            result.psychopharmacology_and_plan_plain_text
        )
        result.model_used = self._settings.model_clinical
        result.thought_signature_preserved = thought_signature_preserved
        return result
