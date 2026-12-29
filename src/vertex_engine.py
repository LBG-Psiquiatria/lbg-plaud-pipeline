import logging
import re
from typing import Optional, Type, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.config import Settings
from src.prompt_registry import TRIAGE_SYSTEM_INSTRUCTION, get_session_spec
from src.schemas import (
    ClinicalSynthesisResult,
    ConfidenceLevel,
    ProsodyAuditItem,
    SessionType,
    TriageClassification,
)

logger = logging.getLogger(__name__)
TModel = TypeVar("TModel", bound=BaseModel)


class _TriageLlmPayload(BaseModel):
    session_type: SessionType
    routing_confidence: ConfidenceLevel = Field(default="alta")
    routing_rationale: str = Field(default="")
    estimated_participants: int = Field(default=2, ge=1, le=50)
    urgency_flags: list[str] = Field(default_factory=list)
    clinical_context_summary: str = Field(default="")


class _StructuredSynthesisPayload(BaseModel):
    anamnese_medicina_direta_plain_text: str = Field(...)
    psychopharmacology_and_plan_plain_text: str = Field(...)
    prosody_audit: list[ProsodyAuditItem] = Field(default_factory=list)
    safety_red_flags: list[str] = Field(default_factory=list)


def sanitize_medicina_direta_plain_text(raw_text: str) -> str:
    """Remove qualquer resquicio de Markdown para colagem limpa (Ctrl+Shift+V)."""
    text = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"```[a-zA-Z0-9_-]*\n?", "", text)
    text = text.replace("```", "")
    text = re.sub(r"(?m)^#{1,6}\s+", "", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"__(.+?)__", r"\1", text)
    text = re.sub(r"(?<!\*)\*([^\*\n]+)\*(?!\*)", r"\1", text)
    text = text.replace("`", "")
    text = re.sub(r"(?m)^\s*[*•]\s+", "- ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class VertexClinicalEngine:
    """Motor multimodal na Vertex AI global (google-genai) com roteador semantico e prompts especializados."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = genai.Client(
            vertexai=True,
            project=settings.gcp_project_id,
            location=settings.vertex_location,
        )

    @staticmethod
    def _parse_structured_response(response: types.GenerateContentResponse, model_cls: Type[TModel]) -> TModel:
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, model_cls):
            return parsed
        if isinstance(parsed, dict):
            return model_cls.model_validate(parsed)
        raw_text = (response.text or "").strip()
        if not raw_text:
            raise RuntimeError("Vertex AI retornou resposta vazia ao gerar JSON estruturado.")
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
        return model_cls.model_validate_json(cleaned)

    @staticmethod
    def _has_thought_signature(content: Optional[types.Content]) -> bool:
        if content is None or not content.parts:
            return False
        for part in content.parts:
            sig = getattr(part, "thought_signature", None)
            if sig:
                return True
        return False

    def _resolve_model_and_thinking(self, model_tier: str) -> tuple[str, str]:
        if model_tier == "external":
            return self._settings.model_external_meeting, self._settings.external_meeting_thinking_level
        if model_tier == "quick_note":
            return self._settings.model_quick_note, self._settings.quick_note_thinking_level
        return self._settings.model_clinical, self._settings.clinical_thinking_level

    def classify_session(
        self,
        recording_id: str,
        transcript_text: str,
        gcs_audio_uri: Optional[str] = None,
        audio_mime_type: str = "audio/mpeg",
        recording_title: str = "",
        folder_path: str = "",
        duration_seconds: int = 0,
    ) -> TriageClassification:
        parts: list[types.Part] = []
        if gcs_audio_uri:
            parts.append(types.Part.from_uri(file_uri=gcs_audio_uri, mime_type=audio_mime_type))

        excerpt = (transcript_text or "").strip()
        if len(excerpt) > 28000:
            excerpt = excerpt[:20000] + "\n...[trecho intermediario omitido para triagem]...\n" + excerpt[-6000:]

        prompt = (
            f"ID da gravacao: {recording_id}\n"
            f"Titulo no Plaud: {recording_title or '(sem titulo)'}\n"
            f"Pasta no Plaud: {folder_path or '(raiz / sem pasta)'}\n"
            f"Duracao aproximada (segundos): {duration_seconds}\n"
            f"Audio bruto anexado nesta etapa: {'sim' if gcs_audio_uri else 'nao'}\n\n"
            f"TRANSCRICAO E HIGHLIGHTS DISPONIVEIS:\n{excerpt or '(transcricao indisponivel)'}"
        )
        parts.append(types.Part.from_text(text=prompt))

        config = types.GenerateContentConfig(
            system_instruction=TRIAGE_SYSTEM_INSTRUCTION,
            thinking_config=types.ThinkingConfig(thinking_level=self._settings.triage_thinking_level),
            max_output_tokens=4096,
            response_mime_type="application/json",
            response_schema=_TriageLlmPayload,
        )

        response = self._client.models.generate_content(
            model=self._settings.model_triage,
            contents=[types.Content(role="user", parts=parts)],
            config=config,
        )

        llm_result = self._parse_structured_response(response, _TriageLlmPayload)
        needs_audio = llm_result.session_type == "consulta_clinica" or len((transcript_text or "").strip()) < 80

        return TriageClassification(
            session_type=llm_result.session_type,
            routing_confidence=llm_result.routing_confidence,
            routing_rationale=llm_result.routing_rationale,
            routing_source="vertex_semantic",
            estimated_participants=llm_result.estimated_participants,
            urgency_flags=llm_result.urgency_flags,
            clinical_context_summary=llm_result.clinical_context_summary,
            requires_raw_audio=needs_audio,
            requires_frontier_clinical=(llm_result.session_type != "descartavel"),
        )

    def synthesize_clinical_session(
        self,
        recording_id: str,
        triage: TriageClassification,
        transcript_text: str,
        gcs_audio_uri: Optional[str] = None,
        audio_mime_type: str = "audio/mpeg",
        recording_title: str = "",
    ) -> ClinicalSynthesisResult:
        spec = get_session_spec(triage.session_type)
        model_name, thinking_level = self._resolve_model_and_thinking(spec.model_tier)

        attach_audio = bool(
            gcs_audio_uri and (spec.requires_raw_audio or len((transcript_text or "").strip()) < 80)
        )

        user_parts: list[types.Part] = []
        if attach_audio and gcs_audio_uri:
            user_parts.append(types.Part.from_uri(file_uri=gcs_audio_uri, mime_type=audio_mime_type))

        context_header = (
            f"ID da gravacao: {recording_id}\n"
            f"Titulo: {recording_title or recording_id}\n"
            f"Categoria roteada: {spec.session_type} ({spec.label_pt})\n"
            f"Origem do roteamento: {triage.routing_source} (confianca: {triage.routing_confidence})\n"
            f"Participantes estimados: {triage.estimated_participants}\n"
            f"Audio bruto anexado: {'SIM' if attach_audio else 'NAO (apenas texto/transcricao)'}\n"
            f"Sinais iniciais da triagem: {', '.join(triage.urgency_flags) if triage.urgency_flags else 'nenhum'}\n\n"
            f"INSTRUCOES DA TAREFA:\n{spec.turn1_instructions}\n\n"
            f"TRANSCRICAO E MARCADORES DISPONIVEIS:\n{(transcript_text or '').strip() or '(somente audio bruto)'}"
        )
        user_parts.append(types.Part.from_text(text=context_header))
        user_content = types.Content(role="user", parts=user_parts)

        thought_signature_preserved = False

        if spec.use_two_turn:
            turn1_config = types.GenerateContentConfig(
                system_instruction=spec.turn1_system,
                thinking_config=types.ThinkingConfig(thinking_level=thinking_level),
                max_output_tokens=self._settings.max_output_tokens,
            )
            turn1_response = self._client.models.generate_content(
                model=model_name,
                contents=[user_content],
                config=turn1_config,
            )
            if not turn1_response.candidates or not turn1_response.candidates[0].content:
                raise RuntimeError(f"Turno 1 ({model_name}) nao retornou conteudo valido para {recording_id}.")

            turn1_content = turn1_response.candidates[0].content
            thought_signature_preserved = self._has_thought_signature(turn1_content)

            turn2_user_content = types.Content(
                role="user",
                parts=[types.Part.from_text(text=spec.turn2_instructions)],
            )
            turn2_config = types.GenerateContentConfig(
                system_instruction=spec.turn1_system,
                thinking_config=types.ThinkingConfig(thinking_level=thinking_level),
                max_output_tokens=self._settings.max_output_tokens,
                response_mime_type="application/json",
                response_schema=_StructuredSynthesisPayload,
            )
            turn2_response = self._client.models.generate_content(
                model=model_name,
                contents=[user_content, turn1_content, turn2_user_content],
                config=turn2_config,
            )
            payload = self._parse_structured_response(turn2_response, _StructuredSynthesisPayload)
        else:
            single_config = types.GenerateContentConfig(
                system_instruction=spec.turn1_system,
                thinking_config=types.ThinkingConfig(thinking_level=thinking_level),
                max_output_tokens=self._settings.max_output_tokens,
                response_mime_type="application/json",
                response_schema=_StructuredSynthesisPayload,
            )
            single_response = self._client.models.generate_content(
                model=model_name,
                contents=[user_content],
                config=single_config,
            )
            payload = self._parse_structured_response(single_response, _StructuredSynthesisPayload)

        return ClinicalSynthesisResult(
            recording_id=recording_id,
            session_type=triage.session_type,
            document_title=spec.document_header,
            anamnese_medicina_direta_plain_text=sanitize_medicina_direta_plain_text(
                payload.anamnese_medicina_direta_plain_text
            ),
            psychopharmacology_and_plan_plain_text=sanitize_medicina_direta_plain_text(
                payload.psychopharmacology_and_plan_plain_text
            ),
            prosody_audit=payload.prosody_audit if triage.session_type == "consulta_clinica" else [],
            safety_red_flags=[sanitize_medicina_direta_plain_text(flag) for flag in payload.safety_red_flags if flag.strip()],
            model_used=model_name,
            thought_signature_preserved=thought_signature_preserved,
            routing_source=triage.routing_source,
            routing_confidence=triage.routing_confidence,
            routing_rationale=triage.routing_rationale,
        )
