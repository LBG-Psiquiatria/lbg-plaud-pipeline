import hashlib
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from google.api_core.exceptions import GoogleAPICallError, NotFound
from google.cloud import firestore, secretmanager, storage

from src.config import Settings

logger = logging.getLogger(__name__)


class GcpInfrastructureClient:
    """Camada unificada para Secret Manager, Cloud Storage efemero e Firestore com TTL."""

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

    def delete_gcs_uri(self, gcs_uri: str) -> None:
        prefix = f"gs://{self._bucket_name}/"
        if not gcs_uri.startswith(prefix):
            logger.warning("Ignorando exclusao fora do bucket efemero: %s", gcs_uri)
            return
        blob_name = gcs_uri[len(prefix) :]
        bucket = self._storage_client.bucket(self._bucket_name)
        blob = bucket.blob(blob_name)
        try:
            blob.delete()
        except NotFound:
            logger.info("Objeto efemero ja removido anteriormente: %s", gcs_uri)

    def is_recording_processed(self, recording_id: str) -> bool:
        snapshot = self._collection.document(recording_id).get()
        if not snapshot.exists:
            return False
        data = snapshot.to_dict() or {}
        return data.get("status") in {"processed", "skipped_disposable"}

    def mark_recording_status(
        self,
        recording_id: str,
        status: str,
        session_type: Optional[str] = None,
        deliverable_gcs_uri: Optional[str] = None,
        safety_red_flags_count: int = 0,
        error_detail: Optional[str] = None,
        ttl_hours: int = 24,
    ) -> None:
        now_utc = datetime.now(timezone.utc)
        payload = {
            "recording_id": recording_id,
            "status": status,
            "session_type": session_type,
            "deliverable_gcs_uri": deliverable_gcs_uri,
            "safety_red_flags_count": safety_red_flags_count,
            "error_detail": error_detail,
            "updated_at": now_utc,
            "expire_at": now_utc + timedelta(hours=ttl_hours),
        }
        self._collection.document(recording_id).set(payload, merge=True)
