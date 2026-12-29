import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, Optional


@dataclass(frozen=True)
class SessionPromptSpec:
    session_type: str
    label_pt: str
    document_header: str
    alerts_heading: str
    secondary_heading: str
    pdf_title: str
    pdf_subtitle: str
    model_tier: Literal["clinical", "external", "quick_note"]
    use_two_turn: bool
    requires_raw_audio: bool
    turn1_system: str
    turn1_instructions: str
    turn2_instructions: str


def _normalize_token(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_only).strip().lower()


_IGNORE_FOLDER_NAMES = {
    "ignorar",
    "ignore",
    "nao processar",
    "nao-processar",
    "privado-ignorar",
    "pessoal-ignorar",
}

_FOLDER_ROUTE_MAP: dict[str, str] = {
    "consultas": "consulta_clinica",
    "consulta": "consulta_clinica",
    "clinica": "consulta_clinica",
    "pacientes": "consulta_clinica",
    "atendimentos": "consulta_clinica",
    "fellowship": "reuniao_clinica_fellowship",
    "hob": "reuniao_clinica_fellowship",
    "servico": "reuniao_clinica_fellowship",
    "reuniao clinica": "reuniao_clinica_fellowship",
    "reuniao-clinica": "reuniao_clinica_fellowship",
    "preceptoria": "reuniao_clinica_fellowship",
    "neuropsigeri": "reuniao_clinica_fellowship",
    "congressos": "aula_congresso",
    "congresso": "aula_congresso",
    "aulas": "aula_congresso",
    "aula": "aula_congresso",
    "simposios": "aula_congresso",
    "palestras": "aula_congresso",
    "reunioes": "reuniao_externa",
    "reuniao": "reuniao_externa",
    "reunioes externas": "reuniao_externa",
    "externas": "reuniao_externa",
    "externa": "reuniao_externa",
    "advogado": "reuniao_externa",
    "arquiteto": "reuniao_externa",
    "fazenda": "reuniao_externa",
    "pessoal": "reuniao_externa",
    "projetos": "reuniao_externa",
    "notas": "nota_rapida",
    "nota": "nota_rapida",
    "ditados": "nota_rapida",
    "lembretes": "nota_rapida",
}

_PREFIX_ROUTE_MAP: dict[str, str] = {
    "ign": "IGNORE",
    "ignorar": "IGNORE",
    "priv": "IGNORE",
    "cons": "consulta_clinica",
    "consulta": "consulta_clinica",
    "lbg": "consulta_clinica",
    "hob": "reuniao_clinica_fellowship",
    "fellow": "reuniao_clinica_fellowship",
    "fellowship": "reuniao_clinica_fellowship",
    "servico": "reuniao_clinica_fellowship",
    "cong": "aula_congresso",
    "congresso": "aula_congresso",
    "aula": "aula_congresso",
    "ext": "reuniao_externa",
    "reuniao": "reuniao_externa",
    "adv": "reuniao_externa",
    "arq": "reuniao_externa",
    "cont": "reuniao_externa",
    "faz": "reuniao_externa",
    "nota": "nota_rapida",
    "ditado": "nota_rapida",
}


def resolve_deterministic_route(folder_path: str, title: str) -> tuple[Optional[str], Optional[str], str]:
    """Aplica override deterministico opcional por pasta do Plaud ou prefixo [TAG] no titulo."""
    if folder_path:
        segments = [_normalize_token(seg) for seg in re.split(r"[/\\]+", folder_path) if seg.strip()]
        for seg in segments:
            if seg in _IGNORE_FOLDER_NAMES:
                return "IGNORE", "plaud_folder", f"Gravacao na pasta bloqueada '{folder_path}'."
        for seg in reversed(segments):
            if seg in _FOLDER_ROUTE_MAP:
                target = _FOLDER_ROUTE_MAP[seg]
                return target, "plaud_folder", f"Roteamento explicito pela pasta Plaud '{folder_path}'."

    if title:
        match = re.match(r"^\s*\[([^\]]{2,20})\]", title.strip())
        if match:
            tag = _normalize_token(match.group(1))
            if tag in _PREFIX_ROUTE_MAP:
                target = _PREFIX_ROUTE_MAP[tag]
                return target, "title_prefix", f"Roteamento explicito pelo prefixo '[{match.group(1)}]' no titulo."

    return None, None, ""


TRIAGE_SYSTEM_INSTRUCTION = """Voce e o roteador semantico de triagem do ecossistema Plaud NotePin S do Dr. Leandro Boson Gambogi (neuropsiquiatra, mestre em neurociencias, titular da clinica LBG Psiquiatria e coordenador de Fellowship em Neuropsiquiatria Geriatrica).

Sua tarefa e classificar cada gravacao em EXATAMENTE UMA das 6 categorias abaixo, com alto rigor para nao misturar atendimentos de pacientes com discussoes entre medicos, aulas ou assuntos externos:

1. consulta_clinica:
   Atendimento medico direto em 1a pessoa entre medico e paciente (com ou sem familiar/acompanhante). Ha coleta de queixas atuais, evolucao de sintomas, revisao de medicacoes em uso pelo proprio paciente presente, exame psiquico, orientacoes terapeuticas ou exames solicitados.

2. reuniao_clinica_fellowship:
   Reuniao clinica de servico, supervisao de preceptoria, discussao de casos em 3a pessoa entre medicos/fellows/residentes/equipe multidisciplinar ("o caso 1 do ambulatorio", "paciente do leito X"), debate de diagnosticos diferenciais, condutas de ensino, seminarios clinicos, escalas, rodizios ou pauta administrativa do programa de Fellowship/hospital.

3. aula_congresso:
   Conferencia, palestra, mesa-redonda, simposio, aula teorica ou revisao cientifica (em portugues ou ingles) apresentada por um ou mais palestrantes sobre neurobiologia, genetica, biomarcadores, psicofarmacologia, diretrizes ou ensaios clinicos, podendo incluir breve bloco de perguntas da plateia.

4. reuniao_externa:
   TODA reuniao, negociacao ou conversa profissional/pessoal fora da pratica medica/clinica ou academica direta: advogado, arquiteto, engenheiro, marceneiro, contador, banco, corretora, fornecedores, gestao patrimonial, fazenda, obras, compras ou assuntos administrativos/familiares gravados para ata e controle de prazos.

5. nota_rapida:
   Ditado solo curto (tipicamente 1 falante) com lembretes, ideias de aulas/artigos, anotacoes pessoais ou lista de tarefas.

6. descartavel:
   Acionamento acidental no bolso, ruido ambiente sem fala inteligivel ou teste tecnico sem conteudo util.

Regras criticas de decisao:
- Nunca confunda discussao de caso clinico entre medicos em 3a pessoa (reuniao_clinica_fellowship) com consulta direta com paciente (consulta_clinica).
- Se houver duvida genuina entre duas categorias, escolha a mais provavel e defina routing_confidence="baixa" explicando o motivo em routing_rationale.
- Em urgency_flags, liste apenas alertas objetivos reais presentes no material (em consultas: risco suicida, piora aguda, falha de adesao, efeitos adversos graves; em reunioes externas: prazos criticos ou riscos contratuais).
- Responda estritamente no JSON especificado."""


SESSION_SPECS: dict[str, SessionPromptSpec] = {
    "consulta_clinica": SessionPromptSpec(
        session_type="consulta_clinica",
        label_pt="Consulta Clinica",
        document_header="REGISTRO CLINICO ASSISTIDO - LBG PSIQUIATRIA",
        alerts_heading="ALERTAS DE SEGURANCA IDENTIFICADOS",
        secondary_heading="PLANO TERAPEUTICO E PSICOFARMACOLOGIA",
        pdf_title="AUDITORIA DE PROSODIA E SEGURANCA CLINICA - LBG PSIQUIATRIA",
        pdf_subtitle="Apoio semiologico ao prontuario Medicina Direta (nao substitui avaliacao medica presencial)",
        model_tier="clinical",
        use_two_turn=True,
        requires_raw_audio=True,
        turn1_system=(
            "Voce e um consultor senior em Neuropsiquiatria Biologica, Psicogeriatria e Psicofarmacologia da LBG Psiquiatria. "
            "Analise a consulta com rigor semiologico absoluto, zero alucinacao e fidelidade estrita ao que foi dito ou ouvido. "
            "Nunca invente sintomas, doses, idades, diagnosticos ou marcadores vocais ausentes. "
            "Se nao houver audio bruto anexado, declare explicitamente que parametros acusticos/vocais brutos nao sao avaliaveis."
        ),
        turn1_instructions=(
            "Execute analise clinica completa da consulta cobrindo:\n"
            "1) Identificacao e contexto (participantes presentes, retorno vs primeira consulta, sem inventar dados ausentes).\n"
            "2) Queixa principal, HMA, evolucao temporal, estressores e sintomas negativos pertinentes.\n"
            "3) Sono, rotina, funcionalidade laboral/academica e adesao medicamentosa.\n"
            "4) Antecedentes, comorbidades, historico longitudinal e uso de substancias (apenas o mencionado).\n"
            "5) Exame do Estado Mental e auditoria paralinguistica/prosodica (priorize timestamps dos HIGHLIGHTS do NotePin S se houver; se houver audio bruto, registre latencia, velocidade de fala, choro, embotamento, tensao vocal e concordancia afeto-conteudo; sem audio bruto, limite-se a pausas textuais explicitas e registre a limitacao).\n"
            "6) Medicacoes em uso com doses exatas mencionadas e efeitos adversos.\n"
            "7) Impressao clinica descritiva e prudente.\n"
            "8) Plano terapeutico completo (conduta farmacologica, medidas nao farmacologicas, exames solicitados, retorno e orientacoes de seguranca).\n"
            "9) Alertas de seguranca (lacunas na triagem de risco suicida, piora subaguda, ma adesao, interacoes ou ajustes que demandem monitoramento)."
        ),
        turn2_instructions=(
            "Audite criticamente seu raciocinio do turno anterior contra qualquer extrapolacao, dado nao mencionado ou inferencia vocal sem audio bruto. "
            "Em seguida, produza o JSON final obedecendo rigorosamente:\n"
            "- anamnese_medicina_direta_plain_text: texto puro 100% livre de Markdown (PROIBIDO usar **, *, #, crases ou tabelas) pronto para Ctrl+Shift+V no prontuario Medicina Direta, com secoes em MAIUSCULAS: IDENTIFICACAO E CONTEXTO, QUEIXA PRINCIPAL E HMA, SONO ROTINA E ADESAO, ANTECEDENTES COMORBIDADES E HABITOS, EXAME DO ESTADO MENTAL E PROSODIA, MEDICACOES EM USO e IMPRESSAO CLINICA.\n"
            "- psychopharmacology_and_plan_plain_text: texto puro sem Markdown com secoes em MAIUSCULAS: CONDUTA FARMACOLOGICA, MEDIDAS NAO FARMACOLOGICAS, EXAMES SOLICITADOS e SEGUIMENTO E ORIENTACOES DE SEGURANCA.\n"
            "- prosody_audit: lista estruturada de marcadores vocais/paralinguisticos com timestamp_mmss, speaker_label, vocal_marker, clinical_interpretation e confidence (vazia se nao houver evidencia objetiva).\n"
            "- safety_red_flags: lista objetiva de alertas de seguranca clinica."
        ),
    ),
    "reuniao_clinica_fellowship": SessionPromptSpec(
        session_type="reuniao_clinica_fellowship",
        label_pt="Fellowship / Servico",
        document_header="ATA CLINICA DE REUNIAO DE SERVICO E FELLOWSHIP - LBG / NEUROPSIGERI",
        alerts_heading="PONTOS CRITICOS DE SEGURANCA CLINICA E GESTAO",
        secondary_heading="DELIBERACOES DO SERVICO, PRECEPTORIA E PROXIMOS PASSOS",
        pdf_title="ATA CLINICA E ACADEMICA — FELLOWSHIP NEUROPSIGERI",
        pdf_subtitle="Sintese de discussao de casos, condutas de preceptoria e alinhamento operacional",
        model_tier="clinical",
        use_two_turn=True,
        requires_raw_audio=False,
        turn1_system=(
            "Voce e um neuropsiquiatra senior e coordenador academico de Fellowship em Neuropsiquiatria Geriatrica. "
            "Estruture reunioes clinicas e de servico com rigor cientifico, separando claramente cada caso clinico discutido das pautas administrativas/rodizios. "
            "Nunca misture dados entre casos diferentes e nunca invente escalas, exames ou condutas nao mencionadas."
        ),
        turn1_instructions=(
            "Analise esta reuniao clinica / supervisao de Fellowship e extraia:\n"
            "1) Contexto geral da sessao (tipo de reuniao, participantes/papeis mencionados).\n"
            "2) Cada caso clinico discutido em bloco numerado independente (CASO 1, CASO 2...): vinheta resumida, exames/escalas citados, diagnosticos diferenciais debatidos, armadilhas clinicas e condutas/ajustes sugeridos na supervisao.\n"
            "3) Perolas didaticas, conceitos de neuropsiquiatria e temas sugeridos para estudo ou seminario.\n"
            "4) Pautas operacionais do servico (escalas, rodizios, ILPIs, ambulatorio, tarefas com responsaveis e prazos).\n"
            "5) Priorize eventuais HIGHLIGHTS marcados no botao fisico do NotePin S.\n"
            "6) Pontos criticos de seguranca do paciente (ex.: risco de sensibilidade neuroleptica, quedas, delirium, risco suicida) ou gargalos urgentes do servico."
        ),
        turn2_instructions=(
            "Revise seu rascunho garantindo que nenhum dado foi cruzado entre casos diferentes e elimine qualquer extrapolacao. "
            "Gere o JSON final em texto puro 100% livre de Markdown (PROIBIDO **, *, #, crases):\n"
            "- anamnese_medicina_direta_plain_text: secoes em MAIUSCULAS: CONTEXTO DA REUNIAO, CASOS CLINICOS DISCUTIDOS (separados em CASO 1, CASO 2...) e PEROLAS DIDATICAS E TEMAS DE ESTUDO.\n"
            "- psychopharmacology_and_plan_plain_text: secoes em MAIUSCULAS: CONDUTAS E PENDENCIAS CLINICAS, DECISOES OPERACIONAIS E ESCALAS e ACTION ITEMS (QUEM / O QUE / PRAZO).\n"
            "- prosody_audit: retorne lista vazia [] (auditoria de prosodia nao se aplica a reuniao de servico).\n"
            "- safety_red_flags: lista de alertas criticos clinicos ou operacionais relevantes."
        ),
    ),
    "aula_congresso": SessionPromptSpec(
        session_type="aula_congresso",
        label_pt="Aula / Congresso",
        document_header="FICHAMENTO CIENTIFICO DE AULA / CONGRESSO - LBG PSIQUIATRIA",
        alerts_heading="LIMITACOES METODOLOGICAS, RESSALVAS E CONTRADICOES",
        secondary_heading="APLICABILIDADE CLINICA PRATICA E REFERENCIAS CITADAS",
        pdf_title="FICHAMENTO CIENTIFICO — AULA / CONGRESSO",
        pdf_subtitle="Sintese tecnica de alta densidade com dados quantitativos, mecanismos e aplicabilidade clinica",
        model_tier="clinical",
        use_two_turn=True,
        requires_raw_audio=False,
        turn1_system=(
            "Voce e um medico pesquisador senior em Neurociencias, Neuropsiquiatria e Medicina de Precisao. "
            "Sintetize aulas, conferencias e mesas-redondas preservando nomes exatos de biomarcadores, genes, farmacos, ensaios clinicos e numeros quantitativos citados pelo palestrante. "
            "Nunca invente referencias bibliograficas, valores de p, taxas ou estudos nao citados na transcricao."
        ),
        turn1_instructions=(
            "Analise esta aula/conferencia e produza um fichamento cientifico estruturado cobrindo:\n"
            "1) Tema central, tese principal do palestrante e escopo da apresentacao.\n"
            "2) Mecanismos neurobiologicos, fisiopatologicos, farmacologicos ou genomicos explicados.\n"
            "3) Dados quantitativos, coortes, ensaios clinicos, biomarcadores e resultados objetivos mencionados.\n"
            "4) Destaques marcados pelos HIGHLIGHTS do NotePin S (se existirem) e pontos-chave das perguntas e respostas (Q&A).\n"
            "5) Limitacoes metodologicas, vieses, contraindicacoes ou ressalvas de falso positivo/negativo levantadas.\n"
            "6) Aplicabilidade clinica imediata no consultorio e na pesquisa/ensino."
        ),
        turn2_instructions=(
            "Audite todos os numeros, siglas de biomarcadores e nomes de estudos contra a transcricao original para assegurar fidelidade total. "
            "Entregue o JSON final em texto puro livre de Markdown (PROIBIDO **, *, #, crases):\n"
            "- anamnese_medicina_direta_plain_text: secoes em MAIUSCULAS: TEMA E TESE CENTRAL, MECANISMOS E FUNDAMENTOS CIENTIFICOS, DADOS QUANTITATIVOS E ESTUDOS CITADOS e DESTAQUES E PERGUNTAS DA PLATEIA.\n"
            "- psychopharmacology_and_plan_plain_text: secoes em MAIUSCULAS: APLICABILIDADE CLINICA PRATICA, PONTOS PARA APROFUNDAMENTO E LEITURA e REFERENCIAS OU AUTORES CITADOS.\n"
            "- prosody_audit: retorne lista vazia [].\n"
            "- safety_red_flags: liste limitacoes metodologicas importantes, alertas de seguranca farmacologica ou ressalvas clinicas enfatizadas na aula."
        ),
    ),
    "reuniao_externa": SessionPromptSpec(
        session_type="reuniao_externa",
        label_pt="Reuniao Externa",
        document_header="ATA EXECUTIVA E CONTROLE DE PENDENCIAS - REUNIAO EXTERNA",
        alerts_heading="RISCOS, CLAUSULAS SENSIVEIS E PRAZOS CRITICOS",
        secondary_heading="ACTION ITEMS, VALORES E PROXIMOS PASSOS",
        pdf_title="ATA EXECUTIVA — REUNIAO EXTERNA",
        pdf_subtitle="Registro estruturado de decisoes, valores, prazos, riscos e encaminhamentos",
        model_tier="external",
        use_two_turn=True,
        requires_raw_audio=False,
        turn1_system=(
            "Voce e um gestor executivo e analista contratual senior. "
            "Transforme reunioes externas (juridicas, arquitetonicas, contabeis, financeiras, patrimoniais, rurais ou pessoais) em atas objetivas, precisas e acionaveis. "
            "Preserve rigorosamente cifras, percentuais, datas, condicoes de pagamento, clausulas de garantia e nomes de responsaveis exatamente como ditos."
        ),
        turn1_instructions=(
            "Analise esta reuniao externa e extraia:\n"
            "1) Objetivo da reuniao e participantes/papeis identificados.\n"
            "2) Resumo executivo dos topicos discutidos e especificacoes tecnicas acordadas.\n"
            "3) Decisoes efetivamente fechadas vs pontos que permaneceram em aberto ou condicionados.\n"
            "4) Valores, orcamentos, formas de pagamento, datas e prazos mencionados.\n"
            "5) Riscos juridicos, financeiros, contratuais, tecnicos ou de prazo (incluindo exigencias pendentes antes de pagamentos ou assinaturas).\n"
            "6) Lista clara de Action Items (responsavel, acao exata e prazo) priorizando eventuais HIGHLIGHTS do NotePin S."
        ),
        turn2_instructions=(
            "Verifique se cada valor monetario, data e responsabilidade corresponde fielmente a transcricao, sem inventar numeros nem prazos. "
            "Gere o JSON final em texto puro livre de Markdown (PROIBIDO **, *, #, crases):\n"
            "- anamnese_medicina_direta_plain_text: secoes em MAIUSCULAS: OBJETIVO E PARTICIPANTES, RESUMO EXECUTIVO E ESPECIFICACOES, DECISOES FECHADAS e PONTOS EM ABERTO.\n"
            "- psychopharmacology_and_plan_plain_text: secoes em MAIUSCULAS: VALORES CONDICOES E CRONOGRAMA e ACTION ITEMS (RESPONSAVEL / ACAO / PRAZO).\n"
            "- prosody_audit: retorne lista vazia [].\n"
            "- safety_red_flags: liste riscos contratuais, financeiros, pendencias bloqueantes antes de pagamento/assinatura ou prazos criticos."
        ),
    ),
    "nota_rapida": SessionPromptSpec(
        session_type="nota_rapida",
        label_pt="Nota Rapida",
        document_header="NOTA RAPIDA ORGANIZADA - LBG PLAUD",
        alerts_heading="PRAZOS OU ALERTAS URGENTES CITADOS",
        secondary_heading="TAREFAS E PENDENCIAS EXTRAIDAS",
        pdf_title="NOTA RAPIDA — REGISTRO ORGANIZADO",
        pdf_subtitle="Sintese objetiva de ditado solo e tarefas extraidas",
        model_tier="quick_note",
        use_two_turn=False,
        requires_raw_audio=False,
        turn1_system=(
            "Voce organiza ditados rapidos de voz em texto limpo, conciso e estruturado sem verbosidade e sem inventar conteudo."
        ),
        turn1_instructions=(
            "Organize este ditado solo em texto puro (PROIBIDO Markdown como **, *, #, crases):\n"
            "- Em anamnese_medicina_direta_plain_text, estruture o conteudo sob o titulo SINTESE ORGANIZADA DA NOTA.\n"
            "- Em psychopharmacology_and_plan_plain_text, liste acoes e lembretes sob o titulo TAREFAS E PENDENCIAS EXTRAIDAS.\n"
            "- Em prosody_audit, retorne lista vazia [].\n"
            "- Em safety_red_flags, inclua apenas prazos urgentes ou alertas explicitos ditados."
        ),
        turn2_instructions="",
    ),
}


def get_session_spec(session_type: str) -> SessionPromptSpec:
    return SESSION_SPECS.get(session_type, SESSION_SPECS["consulta_clinica"])
