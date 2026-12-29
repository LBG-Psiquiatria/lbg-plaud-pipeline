import logging
import smtplib
from collections import Counter
from email.message import EmailMessage
from typing import Any

from src.config import Settings
from src.gcp_services import GcpInfrastructureClient
from src.prompt_registry import get_session_spec
from src.schemas import PipelineItemOutcome

logger = logging.getLogger(__name__)


class HybridEmailNotifier:
    """Envia aviso operacional estritamente sem PHI para o Workspace com link direto ao Painel Web."""

    def __init__(self, settings: Settings, infra: GcpInfrastructureClient) -> None:
        self._settings = settings
        self._infra = infra

    def _load_clean_smtp_password(self) -> str | None:
        raw_password = self._infra.get_optional_secret_text(self._settings.smtp_password_secret_id)
        if not raw_password:
            return None
        cleaned = "".join(raw_password.split())
        return cleaned or None

    def _send_workspace_email(self, subject: str, body: str) -> tuple[bool, str]:
        smtp_password = self._load_clean_smtp_password()
        if not smtp_password:
            msg = f"Segredo '{self._settings.smtp_password_secret_id}' nao configurado."
            logger.info("%s Pulando envio de e-mail.", msg)
            return False, msg

        email_msg = EmailMessage()
        email_msg["Subject"] = subject
        email_msg["From"] = self._settings.destination_email
        email_msg["To"] = self._settings.destination_email
        email_msg.set_content(body)

        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
                smtp.login(self._settings.destination_email, smtp_password)
                smtp.send_message(email_msg)
            logger.info("Aviso operacional sem PHI enviado para %s.", self._settings.destination_email)
            return True, f"E-mail enviado com sucesso para {self._settings.destination_email}."
        except smtplib.SMTPAuthenticationError as exc:
            err = "Falha de autenticacao SMTP no Workspace. Verifique a Senha de App e a 2FA."
            logger.error("%s (%s)", err, exc)
            return False, err
        except Exception as exc:
            err = f"Falha ao enviar e-mail via Workspace SMTP: {exc}"
            logger.error(err)
            return False, err

    def send_nightly_digest(self, outcomes: list[PipelineItemOutcome], fallback_panel_url: str = "") -> bool:
        processed = [item for item in outcomes if item.status == "processed"]
        if not processed:
            return False

        panel_url = self._settings.panel_public_url or fallback_panel_url or "(URL do Painel Cloud Run)"
        total_flags = sum(item.safety_red_flags_count for item in processed)
        type_counts = Counter(item.session_type or "consulta_clinica" for item in processed)
        type_lines = [
            f"- {get_session_spec(stype).label_pt}: {count}"
            for stype, count in sorted(type_counts.items())
        ]

        subject_prefix = "[ALERTA CLINICO] " if total_flags > 0 else ""
        subject = f"{subject_prefix}LBG Plaud: {len(processed)} nova(s) sessao(oes) processada(s)"

        lines = [
            "Aviso operacional automatico - LBG Psiquiatria (sem dados identificaveis de pacientes).",
            "",
            f"Novas gravacoes processadas no lote: {len(processed)}",
            f"Total de alertas sinalizados pela IA: {total_flags}",
            "",
            "Distribuicao por categoria:",
            *type_lines,
            "",
            f"Retencao no Painel Web: {self._settings.retention_days} dias (audio bruto excluido em 24h).",
            "",
            "Acesse o Painel Web:",
            panel_url,
        ]
        sent, _ = self._send_workspace_email(subject, "\n".join(lines))
        return sent

    def send_pending_morning_digest(
        self,
        active_items: list[dict[str, Any]],
        fallback_panel_url: str = "",
        send_if_empty: bool = False,
    ) -> dict[str, Any]:
        pending = [
            item
            for item in active_items
            if item.get("status") == "processed" and not item.get("launched_in_ehr")
        ]
        pending_count = len(pending)
        sessions_with_alerts = sum(1 for item in pending if int(item.get("safety_red_flags_count") or 0) > 0)
        total_alerts = sum(int(item.get("safety_red_flags_count") or 0) for item in pending)
        type_counts = dict(Counter(str(item.get("session_type") or "consulta_clinica") for item in pending))

        if pending_count == 0 and not send_if_empty:
            return {
                "email_sent": False,
                "pending_count": 0,
                "sessions_with_alerts": 0,
                "total_alerts": 0,
                "counts_by_type": {},
                "detail": "Nenhuma sessao pendente; envio matinal dispensado.",
            }

        panel_url = self._settings.panel_public_url or fallback_panel_url or "(URL do Painel Cloud Run)"

        if pending_count == 0:
            subject = "LBG Plaud (Resumo Matinal): Nenhuma sessao pendente no Painel"
            lines = [
                "Resumo matinal automatico - LBG Psiquiatria (sem dados identificaveis de pacientes).",
                "",
                "Status: Todas as sessoes dos ultimos 14 dias ja foram revisadas/lancadas ou nao ha novos registros.",
                "",
                "Link do Painel Web:",
                panel_url,
            ]
        else:
            date_counts = Counter(str(item.get("consultation_date_br") or "Sem data") for item in pending)
            date_breakdown = []
            for iso_date in sorted(date_counts.keys(), reverse=True):
                parts = iso_date.split("-")
                formatted = f"{parts[2]}/{parts[1]}/{parts[0]}" if len(parts) == 3 else iso_date
                date_breakdown.append(f"- {formatted}: {date_counts[iso_date]} sessao(oes) pendente(s)")

            type_order = [
                "consulta_clinica",
                "reuniao_clinica_fellowship",
                "aula_congresso",
                "reuniao_externa",
                "nota_rapida",
            ]
            type_breakdown = [
                f"- {get_session_spec(st).label_pt}: {type_counts[st]}"
                for st in type_order
                if type_counts.get(st, 0) > 0
            ]

            subject_prefix = "[ALERTA CLINICO] " if total_alerts > 0 else ""
            subject = f"{subject_prefix}LBG Plaud (Resumo Matinal): {pending_count} sessao(oes) pendente(s)"

            lines = [
                "Resumo matinal automatico - LBG Psiquiatria (sem dados identificaveis de pacientes).",
                "",
                f"Total de sessoes pendentes no Painel Web: {pending_count}",
                f"Sessoes com alertas/pontos criticos sinalizados: {sessions_with_alerts} ({total_alerts} alerta(s))",
                "",
                "Distribuicao por categoria:",
                *type_breakdown,
                "",
                "Distribuicao por data de gravacao:",
                *date_breakdown,
                "",
                f"Politica de retencao: audio bruto 24h | textos e PDFs {self._settings.retention_days} dias.",
                "",
                "Acesse o Painel Web para revisao, copia em 1 clique e abertura dos PDFs:",
                panel_url,
            ]

        sent, detail = self._send_workspace_email(subject, "\n".join(lines))
        return {
            "email_sent": sent,
            "pending_count": pending_count,
            "sessions_with_alerts": sessions_with_alerts,
            "total_alerts": total_alerts,
            "counts_by_type": type_counts,
            "detail": detail,
        }
