import hashlib
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from google.api_core.exceptions import GoogleAPICallError, NotFound
from google.cloud import firestore, secretmanager, storage

from src.config import Settings

logger = logging.getLogger(__name__)
BRT_TZ = timezone(timedelta(hours=-3))


class GcpInfrastructureClient:
    """Camada unificada para Secret Manager, Cloud Storage e Firestore com TTL de 14 dias."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._project_id = settings.gcp_project_id
        self._bucket_name = settings.gcs_audio_bucket or f"{settings.gcp_project_id}-audio-ephemeral"
        self._secret_client = secretmanager.SecretManagerServiceClient()
        self._storage_client = storage.Client(project=self._project_id)
        self._firestore_client = firestore.Client(project=self._project_id)
        self._collection = self._firestore_client.collection("consultations")

    @property
    def bucket_name(self) -> str:
        return self._bucket_name

    def get_secret_text(self, secret_id: str) -> str:
        name = f"projects/{self._project_id}/secrets/{secret_id}/versions/latest"
        try:
            response = self._secret_client.access_secret_version(request={"name": name})
            return response.payload.data.decode("utf-8")
        except NotFound as exc:
            raise RuntimeError(f"Segredo '{secret_id}' nao encontrado ou sem versao ativa.") from exc
        except GoogleAPICallError as exc:
            raise RuntimeError(f"Falha ao ler segredo '{secret_id}' no Secret Manager: {exc}") from exc

    def get_optional_secret_text(self, secret_id: str) -> Optional[str]:
        name = f"projects/{self._project_id}/secrets/{secret_id}/versions/latest"
        try:
            response = self._secret_client.access_secret_version(request={"name": name})
            value = response.payload.data.decode("utf-8").strip()
            return value or None
        except NotFound:
            return None
        except GoogleAPICallError as exc:
            logger.warning("Nao foi possivel ler segredo opcional '%s': %s", secret_id, exc)
            return None

    def save_secret_text_if_changed(self, secret_id: str, new_content: str, previous_sha256: Optional[str]) -> bool:
        new_sha256 = hashlib.sha256(new_content.encode("utf-8")).hexdigest()
        if previous_sha256 is not None and new_sha256 == previous_sha256:
            return False

        parent = f"projects/{self._project_id}/secrets/{secret_id}"
        try:
            self._secret_client.add_secret_version(
                request={
                    "parent": parent,
                    "payload": {"data": new_content.encode("utf-8")},
                }
            )
            logger.info("Nova versao do segredo '%s' persistida no Secret Manager.", secret_id)
            return True
        except GoogleAPICallError as exc:
            raise RuntimeError(f"Falha ao rotacionar segredo '{secret_id}': {exc}") from exc

    def upload_file_to_gcs(self, local_path: Path, destination_blob: str, content_type: str) -> str:
        bucket = self._storage_client.bucket(self._bucket_name)
        blob = bucket.blob(destination_blob)
        blob.upload_from_filename(str(local_path), content_type=content_type)
        return f"gs://{self._bucket_name}/{destination_blob}"

    def upload_bytes_to_gcs(self, data: bytes, destination_blob: str, content_type: str) -> str:
        bucket = self._storage_client.bucket(self._bucket_name)
        blob = bucket.blob(destination_blob)
        blob.upload_from_string(data, content_type=content_type)
        return f"gs://{self._bucket_name}/{destination_blob}"

    def download_gcs_bytes(self, gcs_uri: str) -> bytes:
        prefix = f"gs://{self._bucket_name}/"
        if not gcs_uri.startswith(prefix):
            raise ValueError("URI fora do bucket autorizado.")
        blob_name = gcs_uri[len(prefix) :]
        bucket = self._storage_client.bucket(self._bucket_name)
        blob = bucket.blob(blob_name)
        if not blob.exists():
            raise FileNotFoundError(f"Arquivo nao encontrado ou expirado: {blob_name}")
        return blob.download_as_bytes()

    def delete_gcs_uri(self, gcs_uri: Optional[str]) -> None:
        if not gcs_uri:
            return
        prefix = f"gs://{self._bucket_name}/"
        if not gcs_uri.startswith(prefix):
            logger.warning("Ignorando exclusao fora do bucket autorizado: %s", gcs_uri)
            return
        blob_name = gcs_uri[len(prefix) :]
        bucket = self._storage_client.bucket(self._bucket_name)
        blob = bucket.blob(blob_name)
        try:
            blob.delete()
        except NotFound:
            logger.info("Objeto ja removido anteriormente: %s", gcs_uri)

    def is_recording_processed(self, recording_id: str) -> bool:
        snapshot = self._collection.document(recording_id).get()
        if not snapshot.exists:
            return False
        data = snapshot.to_dict() or {}
        return data.get("status") in {"processed", "skipped_disposable", "skipped_ignored_folder"}

    def save_consultation_record(
        self,
        recording_id: str,
        status: str,
        recording_title: Optional[str] = None,
        session_type: Optional[str] = None,
        medicina_direta_full_text: Optional[str] = None,
        source_transcript: Optional[str] = None,
        prosody_audit: Optional[list[dict[str, Any]]] = None,
        safety_red_flags: Optional[list[str]] = None,
        pdf_gcs_uri: Optional[str] = None,
        deliverable_gcs_uri: Optional[str] = None,
        model_used: Optional[str] = None,
        thought_signature_preserved: bool = False,
        routing_source: str = "vertex_semantic",
        routing_confidence: str = "alta",
        routing_rationale: str = "",
        folder_path: str = "",
        audio_used: bool = False,
        error_detail: Optional[str] = None,
        ttl_days: Optional[int] = None,
        recorded_at: Optional[datetime] = None,
        consultation_date_br: Optional[str] = None,
        consultation_time_br: Optional[str] = None,
        launched_in_ehr: Optional[bool] = None,
    ) -> None:
        now_utc = datetime.now(timezone.utc)
        effective_dt = recorded_at.astimezone(BRT_TZ) if recorded_at else now_utc.astimezone(BRT_TZ)
        effective_ttl_days = ttl_days if ttl_days is not None else self._settings.retention_days
        flags = safety_red_flags or []

        payload: dict[str, Any] = {
            "recording_id": recording_id,
            "recording_title": recording_title or recording_id,
            "status": status,
            "session_type": session_type,
            "consultation_date_br": consultation_date_br or effective_dt.strftime("%Y-%m-%d"),
            "consultation_time_br": consultation_time_br or effective_dt.strftime("%H:%M"),
            "medicina_direta_full_text": medicina_direta_full_text,
            "prosody_audit": prosody_audit or [],
            "safety_red_flags": flags,
            "safety_red_flags_count": len(flags),
            "pdf_gcs_uri": pdf_gcs_uri,
            "deliverable_gcs_uri": deliverable_gcs_uri,
            "model_used": model_used,
            "thought_signature_preserved": thought_signature_preserved,
            "routing_source": routing_source,
            "routing_confidence": routing_confidence,
            "routing_rationale": routing_rationale,
            "folder_path": folder_path,
            "audio_used": audio_used,
            "error_detail": error_detail,
            "launched_in_ehr": False if launched_in_ehr is None else launched_in_ehr,
            "updated_at": now_utc,
            "expire_at": now_utc + timedelta(days=effective_ttl_days),
        }

        if source_transcript is not None:
            limit = self._settings.max_stored_transcript_chars
            payload["source_transcript"] = source_transcript[:limit]

        self._collection.document(recording_id).set(payload, merge=True)

    def get_consultation_raw(self, recording_id: str) -> Optional[dict[str, Any]]:
        snapshot = self._collection.document(recording_id).get()
        if not snapshot.exists:
            return None
        return snapshot.to_dict() or {}

    def get_consultation(self, recording_id: str) -> Optional[dict[str, Any]]:
        data = self.get_consultation_raw(recording_id)
        if data is None:
            return None
        return self._serialize_consultation(data)

    def list_active_consultations(self, limit: int = 150) -> list[dict[str, Any]]:
        now_utc = datetime.now(timezone.utc)
        query = self._collection.order_by("updated_at", direction=firestore.Query.DESCENDING).limit(limit)
        items: list[dict[str, Any]] = []
        for snapshot in query.stream():
            data = snapshot.to_dict() or {}
            expire_at = data.get("expire_at")
            if isinstance(expire_at, datetime):
                exp_aware = expire_at if expire_at.tzinfo else expire_at.replace(tzinfo=timezone.utc)
                if exp_aware <= now_utc:
                    continue
            items.append(self._serialize_consultation(data))
        return items

    def set_launched_status(self, recording_id: str, launched: bool) -> bool:
        doc_ref = self._collection.document(recording_id)
        if not doc_ref.get().exists:
            return False
        doc_ref.set(
            {
                "launched_in_ehr": launched,
                "launched_at": datetime.now(timezone.utc) if launched else None,
            },
            merge=True,
        )
        return True

    def delete_consultation_completely(self, recording_id: str) -> bool:
        doc_ref = self._collection.document(recording_id)
        snapshot = doc_ref.get()
        if not snapshot.exists:
            return False
        data = snapshot.to_dict() or {}
        self.delete_gcs_uri(data.get("pdf_gcs_uri"))
        self.delete_gcs_uri(data.get("deliverable_gcs_uri"))
        doc_ref.delete()
        return True

    @staticmethod
    def _serialize_consultation(data: dict[str, Any]) -> dict[str, Any]:
        updated_at = data.get("updated_at")
        expire_at = data.get("expire_at")
        fallback_date = "Sem data"
        fallback_time = "--:--"
        if isinstance(updated_at, datetime):
            dt_br = updated_at.astimezone(BRT_TZ)
            fallback_date = dt_br.strftime("%Y-%m-%d")
            fallback_time = dt_br.strftime("%H:%M")

        return {
            "recording_id": data.get("recording_id", ""),
            "recording_title": data.get("recording_title") or data.get("recording_id", ""),
            "status": data.get("status", "unknown"),
            "session_type": data.get("session_type") or "consulta_clinica",
            "consultation_date_br": data.get("consultation_date_br") or fallback_date,
            "consultation_time_br": data.get("consultation_time_br") or fallback_time,
            "medicina_direta_full_text": data.get("medicina_direta_full_text") or "",
            "prosody_audit": data.get("prosody_audit") or [],
            "safety_red_flags": data.get("safety_red_flags") or [],
            "safety_red_flags_count": int(data.get("safety_red_flags_count") or 0),
            "has_pdf": bool(data.get("pdf_gcs_uri")),
            "pdf_gcs_uri": data.get("pdf_gcs_uri"),
            "deliverable_gcs_uri": data.get("deliverable_gcs_uri"),
            "model_used": data.get("model_used") or "gemini-4-neon",
            "thought_signature_preserved": bool(data.get("thought_signature_preserved")),
            "routing_source": data.get("routing_source") or "vertex_semantic",
            "routing_confidence": data.get("routing_confidence") or "alta",
            "routing_rationale": data.get("routing_rationale") or "",
            "folder_path": data.get("folder_path") or "",
            "audio_used": bool(data.get("audio_used")),
            "can_reclassify": bool((data.get("source_transcript") or "").strip()),
            "launched_in_ehr": bool(data.get("launched_in_ehr")),
            "error_detail": data.get("error_detail"),
            "expire_at_iso": expire_at.isoformat() if isinstance(expire_at, datetime) else None,
        }
