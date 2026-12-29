from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


class PlaudRecordingMetadata(BaseModel):
    recording_id: str = Field(..., min_length=1)
    title: str = Field(default="Gravacao Sem Titulo")
    duration_seconds: int = Field(default=0, ge=0)
    created_at: Optional[datetime] = Field(default=None)
    local_audio_path: Optional[str] = Field(default=None)
    local_transcript_path: Optional[str] = Field(default=None)


class TriageClassification(BaseModel):
    session_type: Literal[
        "consulta_clinica",
        "aula_congresso",
        "nota_rapida",
        "descartavel",
    ]
    estimated_participants: int = Field(..., ge=1, le=20)
    urgency_flags: list[str] = Field(default_factory=list)
    clinical_context_summary: str = Field(..., min_length=1)
    requires_frontier_clinical: bool = Field(default=True)


class ProsodyAuditItem(BaseModel):
    timestamp_mmss: str = Field(..., description="Marcador temporal aproximado no formato MM:SS")
    speaker_label: str = Field(..., description="Identificacao do falante, ex.: Paciente, Familiar, Medico")
    vocal_marker: str = Field(..., description="Ex.: choro contido, latencia aumentada, fala acelerada, pausa prolongada")
    clinical_interpretation: str = Field(..., description="Correlacao semiologica objetiva sem diagnostico definitivo")
    confidence: Literal["alta", "media", "baixa"] = Field(default="media")


class ClinicalSynthesisResult(BaseModel):
    recording_id: str
    session_type: Literal[
        "consulta_clinica",
        "aula_congresso",
        "nota_rapida",
        "descartavel",
    ]
    anamnese_medicina_direta_plain_text: str = Field(
        ...,
        description="Texto puro sem qualquer formatacao Markdown pronto para Ctrl+Shift+V no Medicina Direta",
    )
    psychopharmacology_and_plan_plain_text: str = Field(
        ...,
        description="Plano terapeutico, exames e condutas em texto puro sem Markdown",
    )
    prosody_audit: list[ProsodyAuditItem] = Field(default_factory=list)
    safety_red_flags: list[str] = Field(default_factory=list)
    model_used: str = Field(default="gemini-4-neon")
    thought_signature_preserved: bool = Field(default=False)


class AnalyzeGcsRequest(BaseModel):
    recording_id: str = Field(..., min_length=1, max_length=128)
    recording_title: Optional[str] = Field(default=None, max_length=160)
    gcs_audio_uri: Optional[str] = Field(
        default=None,
        description="URI no formato gs://bucket/caminho/audio.mp3",
    )
    audio_mime_type: str = Field(default="audio/mpeg")
    transcript_text: str = Field(default="", description="Transcricao diarizada opcional do Plaud")
    cleanup_source_audio: bool = Field(default=False)


class NightlySyncRequest(BaseModel):
    max_recordings: int = Field(default=10, ge=1, le=50)
    force_reprocess: bool = Field(default=False)
    delete_ephemeral_audio_immediately: bool = Field(default=True)
    send_email_digest: bool = Field(default=True)


class PipelineItemOutcome(BaseModel):
    recording_id: str
    status: Literal[
        "processed",
        "skipped_already_processed",
        "skipped_disposable",
        "skipped_still_processing",
        "failed",
    ]
    deliverable_gcs_uri: Optional[str] = Field(default=None)
    pdf_gcs_uri: Optional[str] = Field(default=None)
    session_type: Optional[str] = Field(default=None)
    safety_red_flags_count: int = Field(default=0)
    thought_signature_preserved: bool = Field(default=False)
    error_detail: Optional[str] = Field(default=None)


class NightlySyncResponse(BaseModel):
    processed_count: int
    skipped_count: int
    failed_count: int
    email_digest_sent: bool = Field(default=False)
    outcomes: list[PipelineItemOutcome]


class LoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=256)


class LaunchToggleRequest(BaseModel):
    launched: bool


class MorningDigestRequest(BaseModel):
    send_if_empty: bool = Field(
        default=False,
        description="Se True, envia e-mail de confirmacao mesmo sem pendencias no painel (util para testes).",
    )


class MorningDigestResponse(BaseModel):
    email_sent: bool
    pending_count: int
    sessions_with_alerts: int
    total_alerts: int
    detail: str
