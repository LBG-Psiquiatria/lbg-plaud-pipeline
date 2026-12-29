import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx

from src.schemas import PlaudRecordingMetadata

logger = logging.getLogger(__name__)

_MANAGED_PLAUD_FILES = ("tokens.json", "oauth-client.json", "cli.yaml")
_PENDING_STATUS_VALUES = {
    "processing",
    "pending",
    "queued",
    "running",
    "in_progress",
    "uploading",
    "transcribing",
}


class PlaudCliError(RuntimeError):
    """Erro operacional na execucao do @plaud-ai/cli."""


def _parse_timestamp(raw_value: Any) -> Optional[datetime]:
    if raw_value is None:
        return None
    if isinstance(raw_value, (int, float)) and raw_value > 0:
        ts = float(raw_value)
        if ts > 1e12:
            ts = ts / 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    if isinstance(raw_value, str):
        cleaned = raw_value.strip()
        if not cleaned:
            return None
        if re.fullmatch(r"\d+(\.\d+)?", cleaned):
            ts = float(cleaned)
            if ts > 1e12:
                ts = ts / 1000.0
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        try:
            dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _detect_audio_mime_and_ext(file_path: Path) -> tuple[str, str]:
    with file_path.open("rb") as fh:
        header = fh.read(16)
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        return "audio/wav", ".wav"
    if header[:4] == b"OggS":
        return "audio/ogg", ".ogg"
    if header[:4] == b"fLaC":
        return "audio/flac", ".flac"
    if len(header) >= 8 and header[4:8] == b"ftyp":
        return "audio/mp4", ".m4a"
    if header[:3] == b"ID3" or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        return "audio/mpeg", ".mp3"
    return "audio/mpeg", ".mp3"


def _extract_recordings_list(parsed: Any) -> list[dict[str, Any]]:
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    if not isinstance(parsed, dict):
        return []
    for key in ("recordings", "items", "files", "data", "results"):
        candidate = parsed.get(key)
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, dict)]
        if isinstance(candidate, dict):
            nested = _extract_recordings_list(candidate)
            if nested:
                return nested
    return []


def _extract_folder_path_from_payload(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    containers = [payload]
    if isinstance(payload.get("data"), dict):
        containers.append(payload["data"])
    if isinstance(payload.get("node"), dict):
        containers.append(payload["node"])

    for obj in containers:
        for key in ("folder_path", "path", "folder_name", "parent_name"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip().strip("/")
        for list_key in ("ancestors", "ancestor_path", "parents", "breadcrumbs"):
            items = obj.get(list_key)
            if isinstance(items, list) and items:
                names = []
                for entry in items:
                    if isinstance(entry, str) and entry.strip():
                        names.append(entry.strip())
                    elif isinstance(entry, dict):
                        nm = str(entry.get("name") or entry.get("title") or "").strip()
                        if nm and nm.lower() not in {"root", "my files", "all files"}:
                            names.append(nm)
                if names:
                    return "/".join(names)
    return ""


class PlaudCliAdapter:
    """Adaptador V2 para @plaud-ai/cli sem telemetria, com leitura de pastas e download seletivo."""

    def __init__(self, secret_content: str) -> None:
        self._runtime_home = Path(tempfile.mkdtemp(prefix="plaud_home_"))
        self._plaud_dir = self._runtime_home / ".plaud"
        self._plaud_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self._plaud_dir, 0o700)

        self._was_bundle = False
        self._hydrate_credentials(secret_content)
        self._initial_serialized = self._serialize_current_state()
        self._initial_sha256 = hashlib.sha256(self._initial_serialized.encode("utf-8")).hexdigest()

    def _hydrate_credentials(self, secret_content: str) -> None:
        try:
            parsed = json.loads(secret_content)
        except json.JSONDecodeError:
            parsed = None

        if isinstance(parsed, dict) and parsed.get("__lbg_plaud_bundle__") is True and isinstance(parsed.get("files"), dict):
            self._was_bundle = True
            for filename, content in parsed["files"].items():
                if filename not in _MANAGED_PLAUD_FILES or not isinstance(content, str):
                    continue
                target = self._plaud_dir / filename
                target.write_text(content, encoding="utf-8")
                os.chmod(target, 0o600)
            return

        token_path = self._plaud_dir / "tokens.json"
        token_path.write_text(secret_content, encoding="utf-8")
        os.chmod(token_path, 0o600)

    def _serialize_current_state(self) -> str:
        existing: dict[str, str] = {}
        for filename in _MANAGED_PLAUD_FILES:
            path = self._plaud_dir / filename
            if path.exists():
                existing[filename] = path.read_text(encoding="utf-8")

        if not existing:
            return ""
        if self._was_bundle or len(existing) > 1 or "tokens.json" not in existing:
            return json.dumps(
                {"__lbg_plaud_bundle__": True, "files": existing},
                ensure_ascii=False,
                sort_keys=True,
            )
        return existing["tokens.json"]

    def _run_cli(self, args: list[str], timeout_seconds: int = 180) -> str:
        env = os.environ.copy()
        env["HOME"] = str(self._runtime_home)
        env["PLAUD_TELEMETRY_DISABLED"] = "1"
        env["DO_NOT_TRACK"] = "1"
        env["NO_COLOR"] = "1"
        try:
            completed = subprocess.run(
                ["plaud", *args],
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise PlaudCliError("Binario 'plaud' nao encontrado no PATH do container.") from exc
        except subprocess.TimeoutExpired as exc:
            raise PlaudCliError(f"Timeout ao executar comando Plaud CLI: {' '.join(args)}") from exc

        if completed.returncode != 0:
            stderr_clean = completed.stderr.strip() or completed.stdout.strip()
            raise PlaudCliError(f"Plaud CLI retornou codigo {completed.returncode}: {stderr_clean[:400]}")

        return completed.stdout

    def list_recent_recordings(self, limit: int = 15) -> list[PlaudRecordingMetadata]:
        safe_limit = max(1, min(limit, 100))
        raw_output = self._run_cli(["recordings", "list", "--limit", str(safe_limit), "--json"], timeout_seconds=60)
        try:
            parsed: Any = json.loads(raw_output)
        except json.JSONDecodeError as exc:
            raise PlaudCliError("Saida JSON inesperada ao listar gravacoes via 'plaud recordings list --json'.") from exc

        items = _extract_recordings_list(parsed)
        recordings: list[PlaudRecordingMetadata] = []
        for entry in items[:safe_limit]:
            rec_id = str(entry.get("file_id") or entry.get("id") or entry.get("recording_id") or "").strip()
            if not rec_id:
                continue

            raw_duration = entry.get("duration_seconds")
            if raw_duration is None:
                raw_ms = entry.get("duration_ms")
                if raw_ms is not None:
                    raw_duration = int(float(raw_ms) / 1000.0)
                else:
                    fallback_dur = entry.get("duration") or 0
                    raw_duration = int(float(fallback_dur) / 1000.0) if float(fallback_dur) > 86400 else int(float(fallback_dur))

            created_at = (
                _parse_timestamp(entry.get("start_time"))
                or _parse_timestamp(entry.get("recorded_at"))
                or _parse_timestamp(entry.get("created_at"))
                or _parse_timestamp(entry.get("create_time"))
            )

            folder_path = _extract_folder_path_from_payload(entry)
            parent_node_id = str(entry.get("parent_id") or entry.get("folder_id") or entry.get("node_id") or "").strip() or None

            recordings.append(
                PlaudRecordingMetadata(
                    recording_id=rec_id,
                    title=str(entry.get("title") or entry.get("name") or entry.get("filename") or "Gravacao Plaud"),
                    duration_seconds=max(0, int(raw_duration)),
                    created_at=created_at,
                    folder_path=folder_path,
                    parent_node_id=parent_node_id,
                )
            )
        return recordings

    def resolve_recording_folder_path(self, rec: PlaudRecordingMetadata) -> str:
        if rec.folder_path:
            return rec.folder_path
        lookup_id = rec.parent_node_id or rec.recording_id
        try:
            raw_output = self._run_cli(["recordings", "node", lookup_id, "--json"], timeout_seconds=20)
            parsed = json.loads(raw_output)
            return _extract_folder_path_from_payload(parsed)
        except Exception as exc:
            logger.debug("Consulta de pasta opcional via 'recordings node' indisponivel para %s: %s", rec.recording_id, exc)
            return ""

    def is_recording_ready(self, recording_id: str) -> bool:
        try:
            raw_output = self._run_cli(["recordings", "status", recording_id, "--json"], timeout_seconds=30)
            parsed = json.loads(raw_output)
        except (PlaudCliError, json.JSONDecodeError) as exc:
            logger.warning("Nao foi possivel consultar status V2 de %s (%s). Prosseguindo.", recording_id, exc)
            return True

        status_candidates: list[str] = []
        if isinstance(parsed, dict):
            containers = [parsed]
            if isinstance(parsed.get("data"), dict):
                containers.append(parsed["data"])
            for obj in containers:
                for key in ("status", "state", "processing_status", "transcribe_status"):
                    val = obj.get(key)
                    if isinstance(val, str):
                        status_candidates.append(val.strip().lower())

        return not any(status in _PENDING_STATUS_VALUES for status in status_candidates)

    def download_audio_file(self, recording_id: str, output_dir: Path) -> tuple[Optional[Path], str]:
        output_dir.mkdir(parents=True, exist_ok=True)
        raw_target = output_dir / f"{recording_id}.audio"
        try:
            self._run_cli(
                ["recordings", "get", recording_id, "-o", str(raw_target)],
                timeout_seconds=300,
            )
        except PlaudCliError as exc:
            logger.warning("Falha em 'recordings get -o' para %s (%s). Tentando fallback 'plaud audio'.", recording_id, exc)
            try:
                audio_out = self._run_cli(["audio", recording_id], timeout_seconds=60)
                match = re.search(r"https?://[^\s\"'<>]+", audio_out)
                if match:
                    with httpx.Client(follow_redirects=True, timeout=240.0) as client:
                        resp = client.get(match.group(0))
                        resp.raise_for_status()
                        raw_target.write_bytes(resp.content)
            except Exception as fallback_exc:
                logger.warning("Fallback 'plaud audio' tambem falhou para %s: %s", recording_id, fallback_exc)

        if not raw_target.exists() or raw_target.stat().st_size == 0:
            return None, "audio/mpeg"

        mime_type, ext = _detect_audio_mime_and_ext(raw_target)
        final_audio = output_dir / f"{recording_id}{ext}"
        raw_target.rename(final_audio)
        return final_audio, mime_type

    def fetch_transcript_and_highlights(self, recording_id: str, output_dir: Path) -> str:
        output_dir.mkdir(parents=True, exist_ok=True)
        transcript_target = output_dir / f"{recording_id}_transcript.txt"
        highlights_target = output_dir / f"{recording_id}_highlights.json"

        transcript_text = ""
        for extra_flags in (["--polished"], []):
            try:
                self._run_cli(
                    ["transcript", recording_id, *extra_flags, "-o", str(transcript_target)],
                    timeout_seconds=120,
                )
                if transcript_target.exists():
                    content = transcript_target.read_text(encoding="utf-8", errors="replace").strip()
                    if content:
                        transcript_text = content
                        break
            except PlaudCliError as exc:
                logger.warning("Transcricao (%s) indisponivel para %s: %s", extra_flags or "raw", recording_id, exc)

        highlights_text = ""
        try:
            self._run_cli(
                ["transcript", recording_id, "--highlights", "-o", str(highlights_target)],
                timeout_seconds=60,
            )
            if highlights_target.exists():
                raw_hl = highlights_target.read_text(encoding="utf-8", errors="replace").strip()
                if raw_hl and raw_hl not in {"[]", "{}", "null"}:
                    highlights_text = raw_hl
        except PlaudCliError:
            pass

        if highlights_text and transcript_text:
            return (
                "=== MARCACOES FISICAS DO BOTAO NOTEPIN S (HIGHLIGHTS — PRIORIDADE NA AUDITORIA) ===\n"
                f"{highlights_text}\n\n"
                "=== TRANSCRICAO DIARIZADA ===\n"
                f"{transcript_text}"
            )
        if highlights_text:
            return (
                "=== MARCACOES FISICAS DO BOTAO NOTEPIN S (HIGHLIGHTS) ===\n"
                f"{highlights_text}"
            )
        return transcript_text

    def download_recording_assets(self, recording_id: str, output_dir: Path) -> tuple[Optional[Path], str, str]:
        transcript_text = self.fetch_transcript_and_highlights(recording_id, output_dir)
        audio_path, audio_mime_type = self.download_audio_file(recording_id, output_dir)
        return audio_path, audio_mime_type, transcript_text

    def export_current_token_state(self) -> tuple[str, str]:
        current_serialized = self._serialize_current_state()
        if not current_serialized:
            return self._initial_serialized, self._initial_sha256
        return current_serialized, self._initial_sha256

    def cleanup(self) -> None:
        shutil.rmtree(self._runtime_home, ignore_errors=True)
