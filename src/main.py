import logging
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException

from src.config import load_settings
from src.gcp_services import GcpInfrastructureClient
from src.packager import create_encrypted_clinical_zip
from src.plaud_client import PlaudCliAdapter, PlaudCliError
from src.schemas import (
    AnalyzeGcsRequest,
    NightlySyncRequest,
    NightlySyncResponse,
    PipelineItemOutcome,
)
from src.vertex_engine import VertexClinicalEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="LBG Plaud Clinical Pipeline",
    version="1.0.0",
    description="Worker autonomo multimodal (Vertex AI global + Cloud Run us-east4) para apoio ao Medicina Direta.",
)


def _process_single_session(
    recording_id: str,
    transcript_text: str,
    gcs_audio_uri: str | None,
    audio_mime_type: str,
    cleanup_source_audio: bool,
    infra: GcpInfrastructureClient,
    engine: VertexClinicalEngine,
    zip_password: str,
) -> PipelineItemOutcome:
    try:
        triage = engine.classify_session(
            recording_id=recording_id,
            transcript_text=transcript_text,
            gcs_audio_uri=gcs_audio_uri,
            audio_mime_type=audio_mime_type,
        )

        if triage.session_type == "descartavel":
            infra.mark_recording_status(
                recording_id=recording_id,
                status="skipped_disposable",
                session_type=triage.session_type,
            )
            return PipelineItemOutcome(
                recording_id=recording_id,
                status="skipped_disposable",
                session_type=triage.session_type,
            )

        synthesis = engine.synthesize_clinical_session(
            recording_id=recording_id,
            triage=triage,
            transcript_text=transcript_text,
            gcs_audio_uri=gcs_audio_uri,
            audio_mime_type=audio_mime_type,
        )

        encrypted_zip = create_encrypted_clinical_zip(synthesis, zip_password)
        deliverable_blob = f"deliverables/{recording_id}_lbg_clinical.zip"
        deliverable_uri = infra.upload_bytes_to_gcs(
            data=encrypted_zip,
            destination_blob=deliverable_blob,
            content_type="application/zip",
        )

        infra.mark_recording_status(
            recording_id=recording_id,
            status="processed",
            session_type=synthesis.session_type,
            deliverable_gcs_uri=deliverable_uri,
            safety_red_flags_count=len(synthesis.safety_red_flags),
        )

        return PipelineItemOutcome(
            recording_id=recording_id,
            status="processed",
            deliverable_gcs_uri=deliverable_uri,
            session_type=synthesis.session_type,
            safety_red_flags_count=len(synthesis.safety_red_flags),
            thought_signature_preserved=synthesis.thought_signature_preserved,
        )
    except Exception as exc:
        logger.exception("Falha ao processar gravacao %s", recording_id)
        infra.mark_recording_status(
            recording_id=recording_id,
            status="failed",
            error_detail=str(exc)[:500],
        )
        return PipelineItemOutcome(
            recording_id=recording_id,
            status="failed",
            error_detail=str(exc)[:500],
        )
    finally:
        if cleanup_source_audio and gcs_audio_uri:
            infra.delete_gcs_uri(gcs_audio_uri)


@app.get("/health")
def health_check() -> dict[str, Any]:
    settings = load_settings()
    return {
        "status": "ok",
        "project_id": settings.gcp_project_id,
        "region": settings.gcp_region,
        "vertex_location": settings.vertex_location,
        "model_triage": settings.model_triage,
        "model_clinical": settings.model_clinical,
    }


@app.post("/pipeline/analyze-gcs", response_model=PipelineItemOutcome)
def analyze_gcs_session(payload: AnalyzeGcsRequest) -> PipelineItemOutcome:
    if not payload.gcs_audio_uri and not payload.transcript_text.strip():
        raise HTTPException(
            status_code=400,
            detail="Informe gcs_audio_uri ou transcript_text para executar a analise clinica.",
        )

    settings = load_settings()
    infra = GcpInfrastructureClient(settings)
    engine = VertexClinicalEngine(settings)
    zip_password = infra.get_secret_text(settings.zip_password_secret_id)

    return _process_single_session(
        recording_id=payload.recording_id,
        transcript_text=payload.transcript_text,
        gcs_audio_uri=payload.gcs_audio_uri,
        audio_mime_type=payload.audio_mime_type,
        cleanup_source_audio=payload.cleanup_source_audio,
        infra=infra,
        engine=engine,
        zip_password=zip_password,
    )


@app.post("/pipeline/nightly-sync", response_model=NightlySyncResponse)
def run_nightly_sync(payload: NightlySyncRequest) -> NightlySyncResponse:
    settings = load_settings()
    infra = GcpInfrastructureClient(settings)
    engine = VertexClinicalEngine(settings)

    zip_password = infra.get_secret_text(settings.zip_password_secret_id)
    token_json = infra.get_secret_text(settings.plaud_token_secret_id)

    plaud = PlaudCliAdapter(token_json)
    work_dir = Path(tempfile.mkdtemp(prefix="plaud_work_"))
    outcomes: list[PipelineItemOutcome] = []

    try:
        recordings = plaud.list_recent_recordings(limit=payload.max_recordings)
        for rec in recordings:
            if not payload.force_reprocess and infra.is_recording_processed(rec.recording_id):
                outcomes.append(
                    PipelineItemOutcome(
                        recording_id=rec.recording_id,
                        status="skipped_already_processed",
                    )
                )
                continue

            rec_dir = work_dir / rec.recording_id
            audio_path, transcript_text = plaud.download_recording_assets(rec.recording_id, rec_dir)

            gcs_uri: str | None = None
            if audio_path is not None:
                gcs_uri = infra.upload_file_to_gcs(
                    local_path=audio_path,
                    destination_blob=f"raw/{rec.recording_id}/{audio_path.name}",
                    content_type="audio/mpeg",
                )

            outcome = _process_single_session(
                recording_id=rec.recording_id,
                transcript_text=transcript_text,
                gcs_audio_uri=gcs_uri,
                audio_mime_type="audio/mpeg",
                cleanup_source_audio=payload.delete_ephemeral_audio_immediately,
                infra=infra,
                engine=engine,
                zip_password=zip_password,
            )
            outcomes.append(outcome)
            shutil.rmtree(rec_dir, ignore_errors=True)
    except PlaudCliError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        current_tokens, initial_sha = plaud.export_current_token_state()
        infra.save_secret_text_if_changed(settings.plaud_token_secret_id, current_tokens, initial_sha)
        plaud.cleanup()
        shutil.rmtree(work_dir, ignore_errors=True)

    return NightlySyncResponse(
        processed_count=sum(1 for item in outcomes if item.status == "processed"),
        skipped_count=sum(1 for item in outcomes if item.status.startswith("skipped")),
        failed_count=sum(1 for item in outcomes if item.status == "failed"),
        outcomes=outcomes,
    )
