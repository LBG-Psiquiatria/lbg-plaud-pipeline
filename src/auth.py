import hashlib
import hmac
import logging
import secrets
import time
from typing import Optional

from fastapi import HTTPException, Request
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from src.config import Settings
from src.gcp_services import GcpInfrastructureClient

logger = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "lbg_plaud_session"


class PanelAuthManager:
    """Autenticacao por frase-senha (cookie HMAC-SHA256) e verificacao OIDC Google."""

    def __init__(self, settings: Settings, infra: GcpInfrastructureClient) -> None:
        self._settings = settings
        self._infra = infra
        self._cached_passphrase: Optional[str] = None
        self._cache_expires_at: float = 0.0

    def _get_passphrase(self) -> str:
        now = time.monotonic()
        if self._cached_passphrase is not None and now < self._cache_expires_at:
            return self._cached_passphrase
        passphrase = self._infra.get_secret_text(self._settings.zip_password_secret_id)
        self._cached_passphrase = passphrase
        self._cache_expires_at = now + 300.0
        return passphrase

    def _signing_key(self) -> bytes:
        passphrase = self._get_passphrase()
        return hashlib.sha256(f"lbg-plaud-panel-session-v1:{passphrase}".encode("utf-8")).digest()

    def verify_passphrase(self, candidate: str) -> bool:
        expected = self._get_passphrase()
        is_valid = hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))
        if not is_valid:
            time.sleep(0.45)
        return is_valid

    def create_session_token(self) -> str:
        expires_at = int(time.time()) + (self._settings.session_ttl_days * 86400)
        nonce = secrets.token_hex(16)
        payload = f"{expires_at}.{nonce}"
        signature = hmac.new(self._signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{payload}.{signature}"

    def is_valid_session_cookie(self, request: Request) -> bool:
        raw_token = request.cookies.get(SESSION_COOKIE_NAME)
        if not raw_token:
            return False
        parts = raw_token.split(".")
        if len(parts) != 3:
            return False
        exp_str, nonce, provided_sig = parts
        try:
            exp_ts = int(exp_str)
        except ValueError:
            return False
        if exp_ts <= int(time.time()):
            return False

        payload = f"{exp_str}.{nonce}"
        expected_sig = hmac.new(self._signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(provided_sig, expected_sig)

    def is_valid_google_oidc_request(self, request: Request) -> bool:
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return False
        token = auth_header[7:].strip()
        if not token:
            return False

        try:
            claims = id_token.verify_oauth2_token(token, google_requests.Request(), audience=None)
        except Exception as exc:
            logger.warning("Token OIDC invalido rejeitado: %s", exc)
            return False

        issuer = str(claims.get("iss") or "")
        if issuer not in {"https://accounts.google.com", "accounts.google.com"}:
            return False
        if not claims.get("email_verified"):
            return False

        caller_email = str(claims.get("email") or "").lower()
        allowed = self._settings.allowed_oidc_email_set
        if caller_email not in allowed:
            logger.warning("Email OIDC nao autorizado: %s", caller_email)
            return False
        return True

    def require_web_session(self, request: Request) -> None:
        if not self.is_valid_session_cookie(request):
            raise HTTPException(status_code=401, detail="Sessao expirada ou nao autenticada.")

    def require_pipeline_authorization(self, request: Request) -> None:
        if self.is_valid_session_cookie(request) or self.is_valid_google_oidc_request(request):
            return
        raise HTTPException(
            status_code=401,
            detail="Autorizacao obrigatoria: forneca token Google OIDC autorizado ou sessao ativa do painel.",
        )
