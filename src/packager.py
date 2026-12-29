import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape

import pyzipper
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.prompt_registry import get_session_spec
from src.schemas import ClinicalSynthesisResult


def build_medicina_direta_txt(synthesis: ClinicalSynthesisResult) -> bytes:
    """Gera texto puro livre de Markdown adaptado a cada categoria de sessao."""
    spec = get_session_spec(synthesis.session_type)
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        spec.document_header,
        f"ID DA GRAVACAO: {synthesis.recording_id}",
        f"CATEGORIA: {synthesis.session_type} ({spec.label_pt})",
        f"ROTEAMENTO: {synthesis.routing_source} (confianca: {synthesis.routing_confidence})",
        f"GERADO EM (UTC): {now_str}",
        f"MODELO: {synthesis.model_used}",
        "=" * 60,
        "",
    ]

    if synthesis.safety_red_flags:
        lines.append(spec.alerts_heading)
        for flag in synthesis.safety_red_flags:
            lines.append(f"- {flag}")
        lines.append("")

    if synthesis.anamnese_medicina_direta_plain_text.strip():
        lines.append(synthesis.anamnese_medicina_direta_plain_text.strip())
        lines.append("")

    if synthesis.psychopharmacology_and_plan_plain_text.strip():
        lines.append(spec.secondary_heading)
        lines.append(synthesis.psychopharmacology_and_plan_plain_text.strip())
        lines.append("")

    return "\n".join(lines).encode("utf-8")


def _render_plain_block_to_story(text: str, story: list, heading_style: ParagraphStyle, body_style: ParagraphStyle) -> None:
    for block in (text or "").split("\n\n"):
        cleaned = block.strip()
        if not cleaned:
            continue
        lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
        if len(lines) == 1 and lines[0].isupper() and len(lines[0]) <= 80:
            story.append(Spacer(1, 3 * mm))
            story.append(Paragraph(escape(lines[0]), heading_style))
            continue

        if lines and lines[0].isupper() and len(lines[0]) <= 80:
            story.append(Spacer(1, 3 * mm))
            story.append(Paragraph(escape(lines[0]), heading_style))
            body_lines = lines[1:]
        else:
            body_lines = lines

        if body_lines:
            html_body = "<br/>".join(escape(line) for line in body_lines)
            story.append(Paragraph(html_body, body_style))
            story.append(Spacer(1, 2 * mm))


def build_prosody_audit_pdf(synthesis: ClinicalSynthesisResult) -> bytes:
    """Gera PDF editorial especializado: Prosodia em consultas ou Ata/Fichamento nas demais categorias."""
    spec = get_session_spec(synthesis.session_type)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=spec.pdf_title,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "LbgTitle",
        parent=styles["Heading1"],
        fontSize=14,
        leading=18,
        textColor=colors.HexColor("#1e3a5f"),
        spaceAfter=2 * mm,
    )
    subtitle_style = ParagraphStyle(
        "LbgSubtitle",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#475569"),
        spaceAfter=4 * mm,
    )
    meta_style = ParagraphStyle(
        "LbgMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#334155"),
        spaceAfter=5 * mm,
    )
    section_style = ParagraphStyle(
        "LbgSection",
        parent=styles["Heading2"],
        fontSize=10.5,
        leading=14,
        textColor=colors.HexColor("#1e3a5f"),
        spaceBefore=3 * mm,
        spaceAfter=2 * mm,
    )
    alert_style = ParagraphStyle(
        "LbgAlert",
        parent=styles["Normal"],
        fontSize=9.2,
        leading=13,
        textColor=colors.HexColor("#7f1d1d"),
    )
    body_style = ParagraphStyle(
        "LbgBody",
        parent=styles["Normal"],
        fontSize=9.3,
        leading=13.5,
        textColor=colors.HexColor("#0f172a"),
    )

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    story = [
        Paragraph(escape(spec.pdf_title), title_style),
        Paragraph(escape(spec.pdf_subtitle), subtitle_style),
        Paragraph(
            escape(
                f"ID: {synthesis.recording_id} | Categoria: {spec.label_pt} | "
                f"Roteamento: {synthesis.routing_source} ({synthesis.routing_confidence}) | "
                f"Modelo: {synthesis.model_used} | Gerado em: {now_str}"
            ),
            meta_style,
        ),
    ]

    if synthesis.safety_red_flags:
        story.append(Paragraph(escape(spec.alerts_heading), section_style))
        alert_lines = "<br/>".join(f"&bull; {escape(flag)}" for flag in synthesis.safety_red_flags)
        alert_table = Table([[Paragraph(alert_lines, alert_style)]], colWidths=[174 * mm])
        alert_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef2f2")),
                    ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#fca5a5")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(alert_table)
        story.append(Spacer(1, 4 * mm))

    if synthesis.session_type == "consulta_clinica":
        story.append(Paragraph("MARCADORES DE PROSODIA E PARALINGUISTICA", section_style))
        if synthesis.prosody_audit:
            table_data = [
                [
                    Paragraph("<b>Tempo</b>", body_style),
                    Paragraph("<b>Falante</b>", body_style),
                    Paragraph("<b>Marcador Vocal</b>", body_style),
                    Paragraph("<b>Interpretacao Semiologica</b>", body_style),
                    Paragraph("<b>Conf.</b>", body_style),
                ]
            ]
            for item in synthesis.prosody_audit:
                table_data.append(
                    [
                        Paragraph(escape(item.timestamp_mmss), body_style),
                        Paragraph(escape(item.speaker_label), body_style),
                        Paragraph(escape(item.vocal_marker), body_style),
                        Paragraph(escape(item.clinical_interpretation), body_style),
                        Paragraph(escape(item.confidence), body_style),
                    ]
                )
            prosody_table = Table(
                table_data,
                colWidths=[18 * mm, 24 * mm, 38 * mm, 78 * mm, 16 * mm],
                repeatRows=1,
            )
            prosody_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e0eaf5")),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(prosody_table)
        else:
            story.append(
                Paragraph(
                    "Nenhum marcador vocal objetivo registrado (ou avaliacao conduzida exclusivamente sobre transcricao sem audio bruto).",
                    body_style,
                )
            )
    else:
        _render_plain_block_to_story(synthesis.anamnese_medicina_direta_plain_text, story, section_style, body_style)
        if synthesis.psychopharmacology_and_plan_plain_text.strip():
            story.append(Spacer(1, 3 * mm))
            story.append(Paragraph(escape(spec.secondary_heading), section_style))
            _render_plain_block_to_story(
                synthesis.psychopharmacology_and_plan_plain_text, story, section_style, body_style
            )

    doc.build(story)
    return buf.getvalue()


def package_encrypted_zip(synthesis: ClinicalSynthesisResult, zip_password: str) -> bytes:
    """Mantido para retrocompatibilidade caso seja necessario gerar pacote AES-256."""
    txt_bytes = build_medicina_direta_txt(synthesis)
    pdf_bytes = build_prosody_audit_pdf(synthesis)
    buf = io.BytesIO()
    with pyzipper.AESZipFile(buf, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES) as zf:
        zf.setpassword(zip_password.encode("utf-8"))
        zf.writestr(f"prontuario_medicina_direta_{synthesis.recording_id}.txt", txt_bytes)
        zf.writestr(f"auditoria_prosodia_{synthesis.recording_id}.pdf", pdf_bytes)
    return buf.getvalue()
