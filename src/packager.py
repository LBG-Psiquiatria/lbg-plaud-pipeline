import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape

import pyzipper
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.schemas import ClinicalSynthesisResult


def build_medicina_direta_txt(result: ClinicalSynthesisResult) -> bytes:
    header = (
        f"REGISTRO CLINICO ASSISTIDO - LBG PSIQUIATRIA\n"
        f"ID DA GRAVACAO: {result.recording_id}\n"
        f"TIPO DE SESSAO: {result.session_type}\n"
        f"GERADO EM (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"MODELO: {result.model_used}\n"
        f"============================================================\n\n"
    )
    red_flags_block = ""
    if result.safety_red_flags:
        flags_joined = "\n".join(f"- {flag}" for flag in result.safety_red_flags)
        red_flags_block = f"ALERTAS DE SEGURANCA IDENTIFICADOS\n{flags_joined}\n\n"

    body = (
        f"{red_flags_block}"
        f"{result.anamnese_medicina_direta_plain_text}\n\n"
        f"PLANO TERAPEUTICO E PSICOFARMACOLOGIA\n"
        f"{result.psychopharmacology_and_plan_plain_text}\n"
    )
    return (header + body).encode("utf-8")


def build_prosody_audit_pdf(result: ClinicalSynthesisResult) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2.0 * cm,
        rightMargin=2.0 * cm,
        topMargin=2.0 * cm,
        bottomMargin=2.0 * cm,
    )
    styles = getSampleStyleSheet()
    title_style = styles["Title"]
    heading_style = styles["Heading2"]
    body_style = ParagraphStyle(
        "ClinicalBody",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13.5,
        spaceAfter=6,
    )

    story = [
        Paragraph(escape("LBG Psiquiatria - Auditoria Multimodal e Prosodia"), title_style),
        Spacer(1, 0.3 * cm),
        Paragraph(
            escape(
                f"Gravacao: {result.recording_id} | Tipo: {result.session_type} | "
                f"Modelo: {result.model_used} | Thought Signature: {result.thought_signature_preserved}"
            ),
            body_style,
        ),
        Spacer(1, 0.4 * cm),
    ]

    if result.safety_red_flags:
        story.append(Paragraph(escape("Alertas de Seguranca (Red Flags)"), heading_style))
        for flag in result.safety_red_flags:
            story.append(Paragraph(escape(f"- {flag}"), body_style))
        story.append(Spacer(1, 0.3 * cm))

    story.append(Paragraph(escape("Auditoria de Prosodia e Paralinguagem"), heading_style))
    if result.prosody_audit:
        table_data: list[list[Paragraph]] = [
            [
                Paragraph("<b>Tempo</b>", body_style),
                Paragraph("<b>Falante</b>", body_style),
                Paragraph("<b>Marcador Vocal</b>", body_style),
                Paragraph("<b>Correlacao Semiologica</b>", body_style),
            ]
        ]
        for item in result.prosody_audit:
            table_data.append(
                [
                    Paragraph(escape(item.timestamp_mmss), body_style),
                    Paragraph(escape(item.speaker_label), body_style),
                    Paragraph(escape(f"{item.vocal_marker} ({item.confidence})"), body_style),
                    Paragraph(escape(item.clinical_interpretation), body_style),
                ]
            )
        table = Table(table_data, colWidths=[2.0 * cm, 2.8 * cm, 4.2 * cm, 8.0 * cm])
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF5")),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B8C4D4")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(table)
    else:
        story.append(Paragraph(escape("Nenhum marcador prosodico critico destacado nesta gravacao."), body_style))

    story.append(Spacer(1, 0.5 * cm))
    story.append(Paragraph(escape("Texto Estruturado (Copia de Conferencia)"), heading_style))
    for paragraph_text in result.anamnese_medicina_direta_plain_text.split("\n"):
        if paragraph_text.strip():
            story.append(Paragraph(escape(paragraph_text), body_style))

    doc.build(story)
    return buffer.getvalue()


def create_encrypted_clinical_zip(result: ClinicalSynthesisResult, zip_password: str) -> bytes:
    """Empacota texto puro Medicina Direta e PDF de prosodia em ZIP cifrado com AES-256."""
    if not zip_password:
        raise ValueError("A frase-senha AES-256 nao pode ser vazia.")

    txt_bytes = build_medicina_direta_txt(result)
    pdf_bytes = build_prosody_audit_pdf(result)

    zip_buffer = io.BytesIO()
    with pyzipper.AESZipFile(
        zip_buffer,
        mode="w",
        compression=pyzipper.ZIP_DEFLATED,
        encryption=pyzipper.WZ_AES,
    ) as archive:
        archive.setpassword(zip_password.encode("utf-8"))
        archive.setencryption(pyzipper.WZ_AES, nbits=256)
        archive.writestr(f"prontuario_medicina_direta_{result.recording_id}.txt", txt_bytes)
        archive.writestr(f"auditoria_prosodia_{result.recording_id}.pdf", pdf_bytes)

    return zip_buffer.getvalue()
