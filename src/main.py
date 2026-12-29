import logging
import shutil
import tempfile
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from src.auth import SESSION_COOKIE_NAME, PanelAuthManager
from src.config import Settings, load_settings
from src.gcp_services import GcpInfrastructureClient
from src.notifier import HybridEmailNotifier
from src.packager import build_medicina_direta_txt, build_prosody_audit_pdf
from src.plaud_client import PlaudCliAdapter, PlaudCliError
from src.schemas import (
    AnalyzeGcsRequest,
    LaunchToggleRequest,
    LoginRequest,
    MorningDigestRequest,
    MorningDigestResponse,
    NightlySyncRequest,
    NightlySyncResponse,
    PipelineItemOutcome,
)
from src.vertex_engine import VertexClinicalEngine
from src.web_ui import FAVICON_SVG, LOGIN_HTML, PANEL_HTML

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="LBG Plaud Clinical Pipeline",
    version="2.3.0",
    description="Painel privado e worker autonomo multimodal (Vertex AI global + Cloud Run us-east4).",
)


@lru_cache(maxsize=1)
def _get_runtime_components() -> tuple[Settings, GcpInfrastructureClient, VertexClinicalEngine, PanelAuthManager, HybridEmailNotifier]:
    settings = load_settings()
    infra = GcpInfrastructureClient(settings)
    engine = VertexClinicalEngine(settings)
    auth = PanelAuthManager(settings, infra)
    notifier = HybridEmailNotifier(settings, infra)
    return settings, infra, engine, auth, notifier


def _process_single_session(
    recording_id: str,
    recording_title: str | None,
    transcript_text: str,
    gcs_audio_uri: str | None,
    audio_mime_type: str,
    cleanup_source_audio: bool,
    settings: Settings,
    infra: GcpInfrastructureClient,
    engine: VertexClinicalEngine,
    recorded_at: datetime | None = None,
) -> PipelineItemOutcome:
    try:
        triage = engine.classify_session(
            recording_id=recording_id,
            transcript_text=transcript_text,
            gcs_audio_uri=gcs_audio_uri,
            audio_mime_type=audio_mime_type,
        )

        if triage.session_type == "descartavel":
            infra.save_consultation_record(
                recording_id=recording_id,
                recording_title=recording_title or recording_id,
                status="skipped_disposable",
                session_type=triage.session_type,
                ttl_days=settings.retention_days,
                recorded_at=recorded_at,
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

        medicina_direta_text = build_medicina_direta_txt(synthesis).decode("utf-8")
        pdf_bytes = build_prosody_audit_pdf(synthesis)
        pdf_blob = f"deliverables/{recording_id}_prosodia.pdf"
        pdf_uri = infra.upload_bytes_to_gcs(
            data=pdf_bytes,
            destination_blob=pdf_blob,
            content_type="application/pdf",
        )

        infra.save_consultation_record(
            recording_id=recording_id,
            recording_title=recording_title or recording_id,
            status="processed",
            session_type=synthesis.session_type,
            medicina_direta_full_text=medicina_direta_text,
            prosody_audit=[item.model_dump() for item in synthesis.prosody_audit],
            safety_red_flags=synthesis.safety_red_flags,
            pdf_gcs_uri=pdf_uri,
            model_used=synthesis.model_used,
            thought_signature_preserved=synthesis.thought_signature_preserved,
            ttl_days=settings.retention_days,
            recorded_at=recorded_at,
        )

        return PipelineItemOutcome(
            recording_id=recording_id,
            status="processed",
            pdf_gcs_uri=pdf_uri,
            session_type=synthesis.session_type,
            safety_red_flags_count=len(synthesis.safety_red_flags),
            thought_signature_preserved=synthesis.thought_signature_preserved,
        )
    except Exception as exc:
        logger.exception("Falha ao processar gravacao %s", recording_id)
        infra.save_consultation_record(
            recording_id=recording_id,
            recording_title=recording_title or recording_id,
            status="failed",
            error_detail=str(exc)[:500],
            ttl_days=settings.retention_days,
            recorded_at=recorded_at,
        )
        return PipelineItemOutcome(
            recording_id=recording_id,
            status="failed",
            error_detail=str(exc)[:500],
        )
    finally:
        if cleanup_source_audio and gcs_audio_uri:
            infra.delete_gcs_uri(gcs_audio_uri)


@app.get("/favicon.svg", include_in_schema=False)
@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(
        content=FAVICON_SVG,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/health")
def health_check() -> dict[str, Any]:
    settings, _, _, _, _ = _get_runtime_components()
    return {
        "status": "ok",
        "version": app.version,
        "region": settings.gcp_region,
        "vertex_location": settings.vertex_location,
        "model_triage": settings.model_triage,
        "model_clinical": settings.model_clinical,
        "retention_days": settings.retention_days,
    }


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> Response:
    _, _, _, auth, _ = _get_runtime_components()
    if auth.is_valid_session_cookie(request):
        return RedirectResponse(url="/", status_code=303)
    return HTMLResponse(content=LOGIN_HTML, headers={"Cache-Control": "no-store"})


@app.post("/auth/login")
def perform_login(payload: LoginRequest) -> JSONResponse:
    settings, _, _, auth, _ = _get_runtime_components()
    if not auth.verify_passphrase(payload.password):
        raise HTTPException(status_code=401, detail="Frase-senha invalida.")

    token = auth.create_session_token()
    response = JSONResponse({"status": "authenticated"})
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_ttl_days * 86400,
        httponly=True,
        secure=True,
        samesite="lax",
    )
    return response


@app.post("/auth/logout")
def perform_logout() -> JSONResponse:
    response = JSONResponse({"status": "logged_out"})
    response.delete_cookie(key=SESSION_COOKIE_NAME)
    return response


@app.get("/", response_class=HTMLResponse)
def panel_home(request: Request) -> Response:
    _, _, _, auth, _ = _get_runtime_components()
    if not auth.is_valid_session_cookie(request):
        return RedirectResponse(url="/login", status_code=303)
    return HTMLResponse(content=PANEL_HTML, headers={"Cache-Control": "no-store"})


@app.get("/api/consultations")
def api_list_consultations(request: Request) -> JSONResponse:
    _, infra, _, auth, _ = _get_runtime_components()
    auth.require_web_session(request)
    items = infra.list_active_consultations(limit=120)
    return JSONResponse({"items": items}, headers={"Cache-Control": "no-store"})


@app.get("/api/consultations/{recording_id}/txt")
def api_get_medicina_direta_txt(recording_id: str, request: Request) -> Response:
    _, infra, _, auth, _ = _get_runtime_components()
    auth.require_web_session(request)
    record = infra.get_consultation(recording_id)
    if not record or not record.get("medicina_direta_full_text"):
        raise HTTPException(status_code=404, detail="Texto nao encontrado para este registro.")

    return Response(
        content=record["medicina_direta_full_text"].encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="prontuario_medicina_direta_{recording_id}.txt"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/consultations/{recording_id}/pdf")
def api_get_prosody_pdf(recording_id: str, request: Request) -> Response:
    _, infra, _, auth, _ = _get_runtime_components()
    auth.require_web_session(request)
    record = infra.get_consultation(recording_id)
    if not record or not record.get("pdf_gcs_uri"):
        raise HTTPException(status_code=404, detail="PDF de prosodia nao encontrado ou expirado.")

    try:
        pdf_bytes = infra.download_gcs_bytes(record["pdf_gcs_uri"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="auditoria_prosodia_{recording_id}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/consultations/{recording_id}/zip")
def api_get_legacy_zip(recording_id: str, request: Request) -> Response:
    _, infra, _, auth, _ = _get_runtime_components()
    auth.require_web_session(request)
    record = infra.get_consultation(recording_id)
    if not record or not record.get("deliverable_gcs_uri"):
        raise HTTPException(status_code=404, detail="Arquivo ZIP legado nao encontrado ou expirado.")

    try:
        zip_bytes = infra.download_gcs_bytes(record["deliverable_gcs_uri"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{recording_id}_lbg_clinical.zip"',
            "Cache-Control": "no-store",
        },
    )


@app.patch("/api/consultations/{recording_id}/launched")
def api_toggle_launched(recording_id: str, payload: LaunchToggleRequest, request: Request) -> dict[str, Any]:
    _, infra, _, auth, _ = _get_runtime_components()
    auth.require_web_session(request)
    updated = infra.set_launched_status(recording_id, payload.launched)
    if not updated:
        raise HTTPException(status_code=404, detail="Registro nao encontrado.")
    return {"recording_id": recording_id, "launched_in_ehr": payload.launched}


@app.delete("/api/consultations/{recording_id}")
def api_delete_consultation(recording_id: str, request: Request) -> dict[str, Any]:
    _, infra, _, auth, _ = _get_runtime_components()
    auth.require_web_session(request)
    deleted = infra.delete_consultation_completely(recording_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Registro nao encontrado.")
    return {"recording_id": recording_id, "deleted": True}


@app.post("/pipeline/morning-digest", response_model=MorningDigestResponse)
def send_morning_digest(payload: MorningDigestRequest, request: Request) -> MorningDigestResponse:
    _, infra, _, auth, notifier = _get_runtime_components()
    auth.require_pipeline_authorization(request)
    active_items = infra.list_active_consultations(limit=120)
    fallback_url = str(request.base_url).rstrip("/")
    result = notifier.send_pending_morning_digest(
        active_items=active_items,
        fallback_panel_url=fallback_url,
        send_if_empty=payload.send_if_empty,
    )
    return MorningDigestResponse(**result)


@app.post("/pipeline/analyze-gcs", response_model=PipelineItemOutcome)
def analyze_gcs_session(payload: AnalyzeGcsRequest, request: Request) -> PipelineItemOutcome:
    settings, infra, engine, auth, _ = _get_runtime_components()
    auth.require_pipeline_authorization(request)

    if not payload.gcs_audio_uri and not payload.transcript_text.strip():
        raise HTTPException(
            status_code=400,
            detail="Informe gcs_audio_uri ou transcript_text para executar a analise clinica.",
        )

    return _process_single_session(
        recording_id=payload.recording_id,
        recording_title=payload.recording_title,
        transcript_text=payload.transcript_text,
        gcs_audio_uri=payload.gcs_audio_uri,
        audio_mime_type=payload.audio_mime_type,
        cleanup_source_audio=payload.cleanup_source_audio,
        settings=settings,
        infra=infra,
        engine=engine,
    )


@app.post("/pipeline/nightly-sync", response_model=NightlySyncResponse)
def run_nightly_sync(payload: NightlySyncRequest, request: Request) -> NightlySyncResponse:
    settings, infra, engine, auth, notifier = _get_runtime_components()
    auth.require_pipeline_authorization(request)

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

            if not plaud.is_recording_ready(rec.recording_id):
                outcomes.append(
                    PipelineItemOutcome(
                        recording_id=rec.recording_id,
                        status="skipped_still_processing",
                    )
                )
                continue

            rec_dir = work_dir / rec.recording_id
            audio_path, audio_mime_type, transcript_text = plaud.download_recording_assets(rec.recording_id, rec_dir)

            gcs_uri: str | None = None
            if audio_path is not None:
                gcs_uri = infra.upload_file_to_gcs(
                    local_path=audio_path,
                    destination_blob=f"raw/{rec.recording_id}/{audio_path.name}",
                    content_type=audio_mime_type,
                )

            outcome = _process_single_session(
                recording_id=rec.recording_id,
                recording_title=rec.title,
                transcript_text=transcript_text,
                gcs_audio_uri=gcs_uri,
                audio_mime_type=audio_mime_type,
                cleanup_source_audio=payload.delete_ephemeral_audio_immediately,
                settings=settings,
                infra=infra,
                engine=engine,
                recorded_at=rec.created_at,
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

    digest_sent = False
    if payload.send_email_digest:
        fallback_url = str(request.base_url).rstrip("/")
        digest_sent = notifier.send_nightly_digest(outcomes, fallback_panel_url=fallback_url)

    return NightlySyncResponse(
        processed_count=sum(1 for item in outcomes if item.status == "processed"),
        skipped_count=sum(1 for item in outcomes if item.status.startswith("skipped")),
        failed_count=sum(1 for item in outcomes if item.status == "failed"),
        email_digest_sent=digest_sent,
        outcomes=outcomes,
    )
