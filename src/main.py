import logging
import shutil
import tempfile
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from src.auth import SESSION_COOKIE_NAME, PanelAuthManager
from src.config import Settings, load_settings
from src.gcp_services import GcpInfrastructureClient
from src.notifier import HybridEmailNotifier
from src.packager import build_medicina_direta_txt, build_prosody_audit_pdf
from src.plaud_client import PlaudCliAdapter, PlaudCliError
from src.prompt_registry import SESSION_SPECS, resolve_deterministic_route
from src.schemas import (
    AnalyzeGcsRequest,
    LaunchToggleRequest,
    LoginRequest,
    MorningDigestRequest,
    MorningDigestResponse,
    NightlySyncRequest,
    NightlySyncResponse,
    PipelineItemOutcome,
    ReclassifyRequest,
    TriageClassification,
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
    version="3.0.0",
    description="Painel privado e worker autonomo multi-contexto (Vertex AI global + Cloud Run us-east4).",
)


@lru_cache(maxsize=1)
def _get_runtime_components() -> tuple[Settings, GcpInfrastructureClient, VertexClinicalEngine, PanelAuthManager, HybridEmailNotifier]:
    settings = load_settings()
    infra = GcpInfrastructureClient(settings)
    engine = VertexClinicalEngine(settings)
    auth = PanelAuthManager(settings, infra)
    notifier = HybridEmailNotifier(settings, infra)
    return settings, infra, engine, auth, notifier


def _synthesize_and_persist(
    recording_id: str,
    recording_title: Optional[str],
    triage: TriageClassification,
    transcript_text: str,
    gcs_audio_uri: Optional[str],
    audio_mime_type: str,
    folder_path: str,
    settings: Settings,
    infra: GcpInfrastructureClient,
    engine: VertexClinicalEngine,
    recorded_at: Optional[datetime] = None,
    consultation_date_br: Optional[str] = None,
    consultation_time_br: Optional[str] = None,
    launched_in_ehr: Optional[bool] = None,
) -> PipelineItemOutcome:
    if triage.session_type == "descartavel":
        infra.save_consultation_record(
            recording_id=recording_id,
            recording_title=recording_title or recording_id,
            status="skipped_disposable",
            session_type=triage.session_type,
            routing_source=triage.routing_source,
            routing_confidence=triage.routing_confidence,
            routing_rationale=triage.routing_rationale,
            folder_path=folder_path,
            ttl_days=settings.retention_days,
            recorded_at=recorded_at,
            consultation_date_br=consultation_date_br,
            consultation_time_br=consultation_time_br,
            launched_in_ehr=launched_in_ehr,
        )
        return PipelineItemOutcome(
            recording_id=recording_id,
            status="skipped_disposable",
            session_type=triage.session_type,
            routing_source=triage.routing_source,
            routing_confidence=triage.routing_confidence,
            audio_downloaded=bool(gcs_audio_uri),
        )

    synthesis = engine.synthesize_clinical_session(
        recording_id=recording_id,
        triage=triage,
        transcript_text=transcript_text,
        gcs_audio_uri=gcs_audio_uri,
        audio_mime_type=audio_mime_type,
        recording_title=recording_title or recording_id,
    )

    medicina_direta_text = build_medicina_direta_txt(synthesis).decode("utf-8")
    pdf_bytes = build_prosody_audit_pdf(synthesis)
    pdf_blob = f"deliverables/{recording_id}_{synthesis.session_type}.pdf"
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
        source_transcript=transcript_text,
        prosody_audit=[item.model_dump() for item in synthesis.prosody_audit],
        safety_red_flags=synthesis.safety_red_flags,
        pdf_gcs_uri=pdf_uri,
        model_used=synthesis.model_used,
        thought_signature_preserved=synthesis.thought_signature_preserved,
        routing_source=synthesis.routing_source,
        routing_confidence=synthesis.routing_confidence,
        routing_rationale=synthesis.routing_rationale,
        folder_path=folder_path,
        audio_used=bool(gcs_audio_uri and synthesis.session_type == "consulta_clinica"),
        ttl_days=settings.retention_days,
        recorded_at=recorded_at,
        consultation_date_br=consultation_date_br,
        consultation_time_br=consultation_time_br,
        launched_in_ehr=launched_in_ehr,
    )

    return PipelineItemOutcome(
        recording_id=recording_id,
        status="processed",
        pdf_gcs_uri=pdf_uri,
        session_type=synthesis.session_type,
        routing_source=synthesis.routing_source,
        routing_confidence=synthesis.routing_confidence,
        audio_downloaded=bool(gcs_audio_uri),
        safety_red_flags_count=len(synthesis.safety_red_flags),
        thought_signature_preserved=synthesis.thought_signature_preserved,
    )


def _process_single_session(
    recording_id: str,
    recording_title: Optional[str],
    transcript_text: str,
    gcs_audio_uri: Optional[str],
    audio_mime_type: str,
    cleanup_source_audio: bool,
    settings: Settings,
    infra: GcpInfrastructureClient,
    engine: VertexClinicalEngine,
    folder_path: str = "",
    forced_session_type: Optional[str] = None,
    recorded_at: Optional[datetime] = None,
    duration_seconds: int = 0,
) -> PipelineItemOutcome:
    try:
        if forced_session_type:
            triage = TriageClassification(
                session_type=forced_session_type,
                routing_confidence="alta",
                routing_rationale="Categoria definida manualmente na requisicao.",
                routing_source="manual_override",
                estimated_participants=2,
                requires_raw_audio=(forced_session_type == "consulta_clinica"),
            )
        else:
            det_type, det_source, det_reason = resolve_deterministic_route(folder_path, recording_title or "")
            if det_type == "IGNORE":
                return PipelineItemOutcome(
                    recording_id=recording_id,
                    status="skipped_ignored_folder",
                    routing_source=det_source,
                    routing_confidence="alta",
                )
            if det_type and det_source:
                triage = TriageClassification(
                    session_type=det_type,
                    routing_confidence="alta",
                    routing_rationale=det_reason,
                    routing_source=det_source,
                    estimated_participants=2,
                    requires_raw_audio=(det_type == "consulta_clinica"),
                )
            else:
                triage = engine.classify_session(
                    recording_id=recording_id,
                    transcript_text=transcript_text,
                    gcs_audio_uri=gcs_audio_uri,
                    audio_mime_type=audio_mime_type,
                    recording_title=recording_title or "",
                    folder_path=folder_path,
                    duration_seconds=duration_seconds,
                )

        return _synthesize_and_persist(
            recording_id=recording_id,
            recording_title=recording_title,
            triage=triage,
            transcript_text=transcript_text,
            gcs_audio_uri=gcs_audio_uri,
            audio_mime_type=audio_mime_type,
            folder_path=folder_path,
            settings=settings,
            infra=infra,
            engine=engine,
            recorded_at=recorded_at,
        )
    except Exception as exc:
        logger.exception("Falha ao processar gravacao %s", recording_id)
        infra.save_consultation_record(
            recording_id=recording_id,
            recording_title=recording_title or recording_id,
            status="failed",
            source_transcript=transcript_text,
            folder_path=folder_path,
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
        "model_external_meeting": settings.model_external_meeting,
        "model_quick_note": settings.model_quick_note,
        "retention_days": settings.retention_days,
        "supported_session_types": list(SESSION_SPECS.keys()),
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
    items = infra.list_active_consultations(limit=150)
    return JSONResponse({"items": items}, headers={"Cache-Control": "no-store"})


@app.get("/api/consultations/{recording_id}/txt")
def api_get_medicina_direta_txt(recording_id: str, request: Request) -> Response:
    _, infra, _, auth, _ = _get_runtime_components()
    auth.require_web_session(request)
    record = infra.get_consultation(recording_id)
    if not record or not record.get("medicina_direta_full_text"):
        raise HTTPException(status_code=404, detail="Texto nao encontrado para este registro.")

    stype = record.get("session_type") or "sessao"
    return Response(
        content=record["medicina_direta_full_text"].encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{stype}_{recording_id}.txt"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/consultations/{recording_id}/pdf")
def api_get_prosody_pdf(recording_id: str, request: Request) -> Response:
    _, infra, _, auth, _ = _get_runtime_components()
    auth.require_web_session(request)
    record = infra.get_consultation(recording_id)
    if not record or not record.get("pdf_gcs_uri"):
        raise HTTPException(status_code=404, detail="PDF nao encontrado ou expirado.")

    try:
        pdf_bytes = infra.download_gcs_bytes(record["pdf_gcs_uri"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    stype = record.get("session_type") or "sessao"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{stype}_{recording_id}.pdf"',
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


@app.post("/api/consultations/{recording_id}/reclassify")
def api_reclassify_consultation(recording_id: str, payload: ReclassifyRequest, request: Request) -> JSONResponse:
    settings, infra, engine, auth, _ = _get_runtime_components()
    auth.require_web_session(request)

    raw_doc = infra.get_consultation_raw(recording_id)
    if raw_doc is None:
        raise HTTPException(status_code=404, detail="Registro nao encontrado.")

    source_transcript = (raw_doc.get("source_transcript") or "").strip()
    if not source_transcript:
        raise HTTPException(
            status_code=409,
            detail="Registro sem transcricao salva (gerado antes da v3.0); reclassificacao indisponivel.",
        )

    old_pdf_uri = raw_doc.get("pdf_gcs_uri")
    triage = TriageClassification(
        session_type=payload.session_type,
        routing_confidence="alta",
        routing_rationale="Reclassificacao manual executada no Painel Web.",
        routing_source="manual_override",
        estimated_participants=2,
        requires_raw_audio=False,
    )

    outcome = _synthesize_and_persist(
        recording_id=recording_id,
        recording_title=raw_doc.get("recording_title") or recording_id,
        triage=triage,
        transcript_text=source_transcript,
        gcs_audio_uri=None,
        audio_mime_type="audio/mpeg",
        folder_path=raw_doc.get("folder_path") or "",
        settings=settings,
        infra=infra,
        engine=engine,
        consultation_date_br=raw_doc.get("consultation_date_br"),
        consultation_time_br=raw_doc.get("consultation_time_br"),
        launched_in_ehr=bool(raw_doc.get("launched_in_ehr")),
    )

    if old_pdf_uri and outcome.pdf_gcs_uri and old_pdf_uri != outcome.pdf_gcs_uri:
        infra.delete_gcs_uri(old_pdf_uri)

    updated = infra.get_consultation(recording_id)
    return JSONResponse(updated, headers={"Cache-Control": "no-store"})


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
    active_items = infra.list_active_consultations(limit=150)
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
            detail="Informe gcs_audio_uri ou transcript_text para executar a analise.",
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
        folder_path=payload.folder_path,
        forced_session_type=payload.force_session_type,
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

            folder_path = plaud.resolve_recording_folder_path(rec)
            det_type, det_source, det_reason = resolve_deterministic_route(folder_path, rec.title)
            if det_type == "IGNORE":
                infra.save_consultation_record(
                    recording_id=rec.recording_id,
                    recording_title=rec.title,
                    status="skipped_ignored_folder",
                    session_type="descartavel",
                    routing_source=det_source or "plaud_folder",
                    routing_confidence="alta",
                    routing_rationale=det_reason,
                    folder_path=folder_path,
                    ttl_days=settings.retention_days,
                    recorded_at=rec.created_at,
                )
                outcomes.append(
                    PipelineItemOutcome(
                        recording_id=rec.recording_id,
                        status="skipped_ignored_folder",
                        routing_source=det_source,
                        routing_confidence="alta",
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
            gcs_uri: Optional[str] = None
            audio_mime_type = "audio/mpeg"

            try:
                transcript_text = plaud.fetch_transcript_and_highlights(rec.recording_id, rec_dir)

                if det_type and det_source:
                    triage = TriageClassification(
                        session_type=det_type,
                        routing_confidence="alta",
                        routing_rationale=det_reason,
                        routing_source=det_source,
                        estimated_participants=2,
                        requires_raw_audio=(det_type == "consulta_clinica"),
                    )
                else:
                    if len(transcript_text.strip()) < 80:
                        audio_path, audio_mime_type = plaud.download_audio_file(rec.recording_id, rec_dir)
                        if audio_path is not None:
                            gcs_uri = infra.upload_file_to_gcs(
                                local_path=audio_path,
                                destination_blob=f"raw/{rec.recording_id}/{audio_path.name}",
                                content_type=audio_mime_type,
                            )
                    triage = engine.classify_session(
                        recording_id=rec.recording_id,
                        transcript_text=transcript_text,
                        gcs_audio_uri=gcs_uri,
                        audio_mime_type=audio_mime_type,
                        recording_title=rec.title,
                        folder_path=folder_path,
                        duration_seconds=rec.duration_seconds,
                    )

                if triage.session_type == "consulta_clinica" and gcs_uri is None:
                    audio_path, audio_mime_type = plaud.download_audio_file(rec.recording_id, rec_dir)
                    if audio_path is not None:
                        gcs_uri = infra.upload_file_to_gcs(
                            local_path=audio_path,
                            destination_blob=f"raw/{rec.recording_id}/{audio_path.name}",
                            content_type=audio_mime_type,
                        )

                outcome = _synthesize_and_persist(
                    recording_id=rec.recording_id,
                    recording_title=rec.title,
                    triage=triage,
                    transcript_text=transcript_text,
                    gcs_audio_uri=gcs_uri,
                    audio_mime_type=audio_mime_type,
                    folder_path=folder_path,
                    settings=settings,
                    infra=infra,
                    engine=engine,
                    recorded_at=rec.created_at,
                )
                outcomes.append(outcome)
            except Exception as exc:
                logger.exception("Falha ao processar gravacao %s no lote noturno", rec.recording_id)
                infra.save_consultation_record(
                    recording_id=rec.recording_id,
                    recording_title=rec.title,
                    status="failed",
                    folder_path=folder_path,
                    error_detail=str(exc)[:500],
                    ttl_days=settings.retention_days,
                    recorded_at=rec.created_at,
                )
                outcomes.append(
                    PipelineItemOutcome(
                        recording_id=rec.recording_id,
                        status="failed",
                        error_detail=str(exc)[:500],
                    )
                )
            finally:
                if payload.delete_ephemeral_audio_immediately and gcs_uri:
                    infra.delete_gcs_uri(gcs_uri)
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
