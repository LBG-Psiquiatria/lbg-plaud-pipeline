from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuracao centralizada e tipada do pipeline clinico LBG Plaud."""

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
    max_output_tokens: int = Field(default=65536, ge=2048, le=65536)

    gcs_audio_bucket: str = Field(default="", description="Bucket privado com lifecycle de 24h")
    plaud_token_secret_id: str = Field(default="plaud-cli-tokens")
    zip_password_secret_id: str = Field(default="lbg-clinical-zip-password")
    destination_email: str = Field(default="leandroboson@lbgpsiquiatria.com.br")


def load_settings() -> Settings:
    return Settings()
