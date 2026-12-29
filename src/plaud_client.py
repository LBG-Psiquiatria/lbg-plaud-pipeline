import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

from src.schemas import PlaudRecordingMetadata

logger = logging.getLogger(__name__)


class PlaudCliError(RuntimeError):
    """Erro operacional na execucao do @plaud-ai/cli."""


class PlaudCliAdapter:
    """Adaptador seguro para execucao do @plaud-ai/cli com hidratacao de tokens em runtime."""

    def __init__(self, token_json_content: str) -> None:
        self._initial_token_content = token_json_content
        self._initial_sha256 = hashlib.sha256(token_json_content.encode("utf-8")).hexdigest()
        self._runtime_home = Path(tempfile.mkdtemp(prefix="plaud_home_"))
        self._token_path = self._runtime_home / ".plaud" / "tokens.json"
        self._token_path.parent.mkdir(parents=True, exist_ok=True)
        self._token_path.write_text(token_json_content, encoding="utf-8")
        os.chmod(self._token_path, 0o600)

    def _run_cli(self, args: list[str], timeout_seconds: int = 180) -> str:
        env = os.environ.copy()
        env["HOME"] = str(self._runtime_home)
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

    def list_recent_recordings(self, limit: int = 10) -> list[PlaudRecordingMetadata]:
        raw_output = self._run_cli(["files", "list", "--json", "--limit", str(limit)], timeout_seconds=60)
        try:
            parsed: Any = json.loads(raw_output)
        except json.JSONDecodeError as exc:
            raise PlaudCliError("Saida JSON inesperada ao listar gravacoes no Plaud CLI.") from exc

        items = parsed if isinstance(parsed, list) else parsed.get("files", parsed.get("data", []))
        recordings: list[PlaudRecordingMetadata] = []
        for entry in items[:limit]:
            rec_id = str(entry.get("id") or entry.get("file_id") or "")
            if not rec_id:
                continue
            recordings.append(
                PlaudRecordingMetadata(
                    recording_id=rec_id,
                    title=str(entry.get("title") or entry.get("name") or "Gravacao Plaud"),
                    duration_seconds=int(entry.get("duration") or entry.get("duration_seconds") or 0),
                )
            )
        return recordings

    def download_recording_assets(self, recording_id: str, output_dir: Path) -> tuple[Optional[Path], str]:
        output_dir.mkdir(parents=True, exist_ok=True)
        audio_target = output_dir / f"{recording_id}.mp3"
        transcript_target = output_dir / f"{recording_id}.txt"

        self._run_cli(
            ["files", "download", recording_id, "--output", str(audio_target)],
            timeout_seconds=300,
        )

        transcript_text = ""
        try:
            self._run_cli(
                ["files", "transcript", recording_id, "--output", str(transcript_target)],
                timeout_seconds=120,
            )
            if transcript_target.exists():
                transcript_text = transcript_target.read_text(encoding="utf-8", errors="replace")
        except PlaudCliError as exc:
            logger.warning("Transcricao indisponivel para %s (%s). Seguindo apenas com audio bruto.", recording_id, exc)

        resolved_audio = audio_target if audio_target.exists() else None
        return resolved_audio, transcript_text

    def export_current_token_state(self) -> tuple[str, str]:
        if not self._token_path.exists():
            return self._initial_token_content, self._initial_sha256
        current_content = self._token_path.read_text(encoding="utf-8")
        return current_content, self._initial_sha256

    def cleanup(self) -> None:
        shutil.rmtree(self._runtime_home, ignore_errors=True)
