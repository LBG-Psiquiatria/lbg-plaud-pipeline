from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuracao centralizada e tipada do pipeline multi-contexto LBG Plaud (v3.0)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gcp_project_id: str = Field(..., description="ID do projeto GCP sob a Organizacao LBG")
    gcp_region: str = Field(default="us-east4", description="Regiao padrao Cloud Run, GCS e Firestore")
    vertex_location: Literal["global"] = Field(
        default="global",
        description="Endpoint global obrigatorio para modelos Gemini Helium e familia Gemini 4",
    )

    model_triage: str = Field(default="gemini-helium")
    triage_thinking_level: Literal["MINIMAL", "LOW", "MEDIUM", "HIGH"] = Field(default="LOW")

    model_clinical: str = Field(default="gemini-4-neon")
    clinical_thinking_level: Literal["LOW", "MEDIUM", "HIGH", "XHIGH"] = Field(default="HIGH")

    model_external_meeting: str = Field(default="gemini-4-neon")
    external_meeting_thinking_level: Literal["LOW", "MEDIUM", "HIGH", "XHIGH"] = Field(default="MEDIUM")

    model_quick_note: str = Field(default="gemini-helium")
    quick_note_thinking_level: Literal["MINIMAL", "LOW", "MEDIUM", "HIGH"] = Field(default="MEDIUM")

    max_output_tokens: int = Field(default=65536, ge=2048, le=65536)

    retention_days: int = Field(default=14, ge=1, le=30, description="Retencao de texto, transcricao e PDF no painel web")
    session_ttl_days: int = Field(default=7, ge=1, le=30, description="Validade da sessao web autenticada")
    max_stored_transcript_chars: int = Field(
        default=120000,
        ge=10000,
        le=500000,
        description="Limite de caracteres da transcricao retida no Firestore (14d) para reclassificacao em 1 clique",
    )

    gcs_audio_bucket: str = Field(default="", description="Bucket privado com lifecycle 24h raw / 14d deliverables")
    plaud_token_secret_id: str = Field(default="plaud-cli-tokens")
    zip_password_secret_id: str = Field(default="lbg-clinical-zip-password")
    smtp_password_secret_id: str = Field(default="lbg-smtp-app-password")

    destination_email: str = Field(default="leandroboson@lbgpsiquiatria.com.br")
    panel_public_url: str = Field(default="", description="URL HTTPS do Painel Web para link no e-mail matinal")
    allowed_oidc_emails: str = Field(
        default="leandroboson@lbgpsiquiatria.com.br,lbg-plaud-worker@lbg-plaud-pipeline.iam.gserviceaccount.com",
        description="Emails autorizados via token OIDC Google para endpoints /pipeline/*",
    )

    @property
    def allowed_oidc_email_set(self) -> set[str]:
        return {email.strip().lower() for email in self.allowed_oidc_emails.split(",") if email.strip()}


def load_settings() -> Settings:
    return Settings()
