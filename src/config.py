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
        description="Endpoint global obrigatorio para modelos Gemini 3.x e 4.x",
    )

    model_triage: str = Field(default="gemini-3.8-flash")
    triage_thinking_level: Literal["MINIMAL", "LOW", "MEDIUM"] = Field(default="LOW")

    model_clinical: str = Field(default="gemini-4-argon")
    clinical_thinking_level: Literal["LOW", "MEDIUM", "HIGH"] = Field(default="MEDIUM")

    gcs_audio_bucket: str = Field(default="", description="Bucket privado com lifecycle de 24h")
    plaud_token_secret_id: str = Field(default="plaud-cli-tokens")
    zip_password_secret_id: str = Field(default="lbg-clinical-zip-password")
    destination_email: str = Field(default="leandroboson@lbgpsiquiatria.com.br")


def load_settings() -> Settings:
    return Settings()
