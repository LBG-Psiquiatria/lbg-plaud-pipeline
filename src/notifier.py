import logging
import smtplib
from email.message import EmailMessage

from src.config import Settings
from src.gcp_services import GcpInfrastructureClient
from src.schemas import PipelineItemOutcome

logger = logging.getLogger(__name__)


class HybridEmailNotifier:
    """Envia aviso operacional sem PHI para o Workspace com link direto ao Painel Web."""

    def __init__(self, settings: Settings, infra: GcpInfrastructureClient) -> None:
        self._settings = settings
        self._infra = infra

    def send_nightly_digest(self, outcomes: list[PipelineItemOutcome], fallback_panel_url: str = "") -> bool:
        processed = [item for item in outcomes if item.status == "processed"]
        if not processed:
            return False

        smtp_password = self._infra.get_optional_secret_text(self._settings.smtp_password_secret_id)
        if not smtp_password:
            logger.info(
                "Segredo '%s' nao configurado; pulando envio de e-mail matinal (dados disponiveis no Painel Web).",
                self._settings.smtp_password_secret_id,
            )
            return False

        panel_url = self._settings.panel_public_url or fallback_panel_url or "(URL do Painel Cloud Run)"
        total_flags = sum(item.safety_red_flags_count for item in processed)
        consultas_com_alerta = sum(1 for item in processed if item.safety_red_flags_count > 0)

        subject_prefix = "[ALERTA CLINICO] " if total_flags > 0 else ""
        subject = (
            f"{subject_prefix}LBG Plaud: {len(processed)} sessao(oes) pronta(s) para o Medicina Direta"
        )

        lines = [
            "Resumo operacional automatico - LBG Psiquiatria (sem dados identificaveis de pacientes).",
            "",
            f"Novas gravacoes processadas: {len(processed)}",
            f"Sessoes com alertas de seguranca sinalizados pela IA: {consultas_com_alerta} ({total_flags} alerta(s))",
            f"Retencao no Painel Web: {self._settings.retention_days} dias (audio bruto excluido em D+0).",
            "",
            f"Acesse o Painel Web para copiar em 1 clique e abrir os PDFs de prosodia:",
            panel_url,
        ]

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self._settings.destination_email
        msg["To"] = self._settings.destination_email
        msg.set_content("\n".join(lines))

        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
                smtp.login(self._settings.destination_email, smtp_password)
                smtp.send_message(msg)
            logger.info("Resumo matinal sem PHI enviado para %s.", self._settings.destination_email)
            return True
        except Exception as exc:
            logger.error("Falha ao enviar e-mail matinal via Workspace SMTP: %s", exc)
            return False
