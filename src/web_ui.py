FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="#1e3a5f"/>
  <rect x="4" y="4" width="56" height="56" rx="11" fill="none" stroke="#38bdf8" stroke-opacity="0.35" stroke-width="2"/>
  <g stroke="#ffffff" stroke-width="4.5" stroke-linecap="round">
    <line x1="16" y1="26" x2="16" y2="38"/>
    <line x1="24" y1="19" x2="24" y2="45"/>
    <line x1="32" y1="13" x2="32" y2="51" stroke="#38bdf8"/>
    <line x1="40" y1="19" x2="40" y2="45"/>
    <line x1="48" y1="26" x2="48" y2="38"/>
  </g>
</svg>
"""

LOGIN_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>LBG Psiquiatria — Acesso ao Painel Plaud</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <style>
    :root {
      --bg: #0f172a;
      --card: #ffffff;
      --primary: #1e3a5f;
      --primary-hover: #152b47;
      --text: #0f172a;
      --muted: #64748b;
      --danger: #b91c1c;
      --border: #cbd5e1;
    }
    * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    body {
      margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
      background: linear-gradient(145deg, #0f172a 0%, #1e3a5f 100%); padding: 20px;
    }
    .card {
      width: 100%; max-width: 420px; background: var(--card); border-radius: 14px;
      padding: 32px; box-shadow: 0 20px 50px rgba(0, 0, 0, 0.35);
    }
    .brand { font-size: 12px; letter-spacing: 0.12em; text-transform: uppercase; color: var(--primary); font-weight: 700; }
    h1 { margin: 8px 0 6px; font-size: 22px; color: var(--text); }
    p { margin: 0 0 22px; font-size: 14px; color: var(--muted); line-height: 1.5; }
    label { display: block; font-size: 13px; font-weight: 600; color: var(--text); margin-bottom: 6px; }
    input[type="password"] {
      width: 100%; padding: 12px 14px; font-size: 15px; border: 1px solid var(--border);
      border-radius: 8px; outline: none; margin-bottom: 16px;
    }
    input[type="password"]:focus { border-color: var(--primary); box-shadow: 0 0 0 3px rgba(30, 58, 95, 0.15); }
    button {
      width: 100%; padding: 12px; font-size: 15px; font-weight: 600; color: #fff;
      background: var(--primary); border: none; border-radius: 8px; cursor: pointer;
    }
    button:hover { background: var(--primary-hover); }
    button:disabled { opacity: 0.6; cursor: wait; }
    .error {
      display: none; margin-top: 14px; padding: 10px 12px; border-radius: 8px;
      background: #fef2f2; color: var(--danger); font-size: 13px; border: 1px solid #fecaca;
    }
    .foot { margin-top: 20px; font-size: 12px; color: var(--muted); text-align: center; }
  </style>
</head>
<body>
  <div class="card">
    <div class="brand">LBG Psiquiatria &bull; Painel Privado</div>
    <h1>Acesso Clínico Plaud</h1>
    <p>Digite a frase-senha clínica do Secret Manager para abrir as sessões dos últimos 14 dias. A sessão permanece ativa por 7 dias neste navegador.</p>
    <form id="loginForm">
      <label for="password">Frase-senha clínica</label>
      <input id="password" type="password" autocomplete="current-password" required autofocus placeholder="Digite sua frase-senha..." />
      <button id="submitBtn" type="submit">Entrar no Painel</button>
      <div id="errorBox" class="error"></div>
    </form>
    <div class="foot">Áudio bruto: expurgo em 24h &bull; Textos e PDFs: expurgo automático em 14 dias</div>
  </div>
  <script>
    const form = document.getElementById("loginForm");
    const errorBox = document.getElementById("errorBox");
    const submitBtn = document.getElementById("submitBtn");

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      errorBox.style.display = "none";
      submitBtn.disabled = true;
      submitBtn.textContent = "Validando...";
      try {
        const resp = await fetch("/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password: document.getElementById("password").value })
        });
        if (resp.ok) {
          window.location.href = "/";
          return;
        }
        errorBox.textContent = "Frase-senha inválida. Tente novamente.";
        errorBox.style.display = "block";
      } catch (err) {
        errorBox.textContent = "Erro de conexão com o servidor.";
        errorBox.style.display = "block";
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "Entrar no Painel";
      }
    });
  </script>
</body>
</html>
"""

PANEL_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>LBG Psiquiatria — Painel Inteligente Plaud</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <style>
    :root {
      --bg: #f1f5f9;
      --surface: #ffffff;
      --primary: #1e3a5f;
      --primary-light: #e0eaf5;
      --text: #0f172a;
      --muted: #64748b;
      --border: #e2e8f0;
      --danger: #b91c1c;
      --danger-bg: #fef2f2;
      --danger-border: #fecaca;
      --success: #15803d;
      --success-bg: #f0fdf4;
      --warn: #b45309;
      --warn-bg: #fffbeb;
    }
    * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    body { margin: 0; background: var(--bg); color: var(--text); }
    header {
      background: var(--primary); color: #fff; padding: 16px 24px;
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
      position: sticky; top: 0; z-index: 20; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.2);
    }
    .title-wrap h1 { margin: 0; font-size: 19px; font-weight: 700; }
    .title-wrap .sub { font-size: 12px; color: #cbd5e1; margin-top: 2px; }
    .top-actions { display: flex; gap: 8px; align-items: center; }
    .btn {
      border: 1px solid transparent; border-radius: 8px; padding: 8px 13px;
      font-size: 13px; font-weight: 600; cursor: pointer; transition: 0.15s;
      display: inline-flex; align-items: center; gap: 6px; text-decoration: none;
    }
    .btn:disabled { opacity: 0.6; cursor: wait; }
    .btn-primary { background: var(--primary); color: #fff; }
    .btn-primary:hover { background: #142843; }
    .btn-light { background: rgba(255,255,255,0.14); color: #fff; border-color: rgba(255,255,255,0.22); }
    .btn-light:hover { background: rgba(255,255,255,0.24); }
    .btn-outline { background: #fff; color: var(--text); border-color: #cbd5e1; }
    .btn-outline:hover { background: #f8fafc; }
    .btn-success { background: var(--success); color: #fff; }
    .btn-danger-outline { background: #fff; color: var(--danger); border-color: #fca5a5; }
    .btn-danger-outline:hover { background: var(--danger-bg); }
    main { max-width: 1120px; margin: 20px auto; padding: 0 18px 48px; }
    .category-tabs {
      display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px;
    }
    .tab-btn {
      padding: 9px 14px; border-radius: 10px; font-size: 13px; font-weight: 700;
      border: 1px solid #cbd5e1; background: #fff; color: var(--muted); cursor: pointer;
      display: inline-flex; align-items: center; gap: 7px;
    }
    .tab-btn.active { background: var(--primary); color: #fff; border-color: var(--primary); }
    .tab-count {
      font-size: 11px; padding: 1px 7px; border-radius: 999px;
      background: rgba(15, 23, 42, 0.08); color: inherit;
    }
    .tab-btn.active .tab-count { background: rgba(255,255,255,0.22); color: #fff; }
    .toolbar {
      display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between;
      margin-bottom: 18px; background: var(--surface); padding: 12px 14px;
      border-radius: 12px; border: 1px solid var(--border);
    }
    .filters { display: flex; flex-wrap: wrap; gap: 6px; }
    .pill {
      padding: 6px 12px; border-radius: 999px; font-size: 13px; font-weight: 600;
      border: 1px solid var(--border); background: #fff; color: var(--muted); cursor: pointer;
    }
    .pill.active { background: #334155; color: #fff; border-color: #334155; }
    .search {
      padding: 8px 12px; border: 1px solid #cbd5e1; border-radius: 8px;
      font-size: 13px; min-width: 240px; outline: none;
    }
    .day-group { margin-top: 22px; }
    .day-header {
      display: flex; align-items: center; justify-content: space-between;
      font-size: 14px; font-weight: 700; color: var(--primary);
      text-transform: uppercase; letter-spacing: 0.04em;
      padding-bottom: 8px; border-bottom: 2px solid #cbd5e1; margin-bottom: 12px;
    }
    .card {
      background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
      padding: 18px; margin-bottom: 14px; box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
    }
    .card.has-flags { border-left: 5px solid var(--danger); }
    .card.launched { opacity: 0.78; border-left: 5px solid var(--success); }
    .card-top {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px;
      margin-bottom: 12px;
    }
    .meta-title { font-size: 16px; font-weight: 700; margin: 0; }
    .meta-sub { font-size: 12px; color: var(--muted); margin-top: 4px; }
    .badges { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .badge {
      font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 999px; text-transform: uppercase;
    }
    .badge-consulta_clinica { background: #dbeafe; color: #1e40af; }
    .badge-reuniao_clinica_fellowship { background: #ede9fe; color: #5b21b6; }
    .badge-aula_congresso { background: #ccfbf1; color: #0f766e; }
    .badge-reuniao_externa { background: #ffedd5; color: #9a3412; }
    .badge-nota_rapida { background: #e2e8f0; color: #334155; }
    .badge-route { background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; text-transform: none; }
    .badge-route-low { background: #fef3c7; color: #92400e; border: 1px solid #f59e0b; text-transform: none; }
    .badge-flag { background: var(--danger-bg); color: var(--danger); border: 1px solid var(--danger-border); }
    .badge-done { background: var(--success-bg); color: var(--success); border: 1px solid #bbf7d0; }
    .badge-pending { background: var(--warn-bg); color: var(--warn); border: 1px solid #fde68a; }
    .flags-box {
      background: var(--danger-bg); border: 1px solid var(--danger-border); color: #7f1d1d;
      border-radius: 8px; padding: 10px 14px; margin-bottom: 12px; font-size: 13px;
    }
    .flags-box strong { display: block; margin-bottom: 4px; }
    .flags-box ul { margin: 4px 0 0 18px; padding: 0; }
    .card-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; align-items: center; }
    .reclassify-wrap {
      display: inline-flex; align-items: center; gap: 6px; padding: 4px 8px;
      background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 8px;
    }
    .reclassify-select {
      border: 1px solid #cbd5e1; border-radius: 6px; padding: 5px 8px; font-size: 12px;
      background: #fff; color: var(--text);
    }
    details { border: 1px solid var(--border); border-radius: 8px; background: #f8fafc; }
    summary {
      padding: 10px 12px; cursor: pointer; font-size: 13px; font-weight: 600; color: var(--primary);
      user-select: none;
    }
    .plain-preview {
      margin: 0; padding: 12px 14px; border-top: 1px solid var(--border);
      white-space: pre-wrap; font-family: "SFMono-Regular", Consolas, monospace;
      font-size: 12.5px; line-height: 1.55; color: #1e293b; max-height: 420px; overflow-y: auto;
    }
    .prosody-list { padding: 10px 14px; border-top: 1px solid var(--border); font-size: 13px; }
    .prosody-item { padding: 6px 0; border-bottom: 1px dashed #cbd5e1; }
    .prosody-item:last-child { border-bottom: none; }
    .empty {
      text-align: center; padding: 48px 20px; background: #fff; border-radius: 12px;
      border: 1px dashed #cbd5e1; color: var(--muted);
    }
    .toast {
      position: fixed; bottom: 20px; right: 20px; background: #0f172a; color: #fff;
      padding: 12px 16px; border-radius: 10px; font-size: 13px; font-weight: 600;
      box-shadow: 0 10px 25px rgba(0,0,0,0.25); display: none; z-index: 50;
    }
  </style>
</head>
<body>
  <header>
    <div class="title-wrap">
      <h1>LBG Psiquiatria &mdash; Painel Inteligente Plaud</h1>
      <div class="sub">Roteamento automático multi-contexto | Retenção: áudio bruto 24h &bull; textos e PDFs 14 dias</div>
    </div>
    <div class="top-actions">
      <button class="btn btn-light" id="refreshBtn" type="button">Atualizar</button>
      <button class="btn btn-light" id="logoutBtn" type="button">Sair</button>
    </div>
  </header>

  <main>
    <div class="category-tabs" id="categoryTabs"></div>

    <div class="toolbar">
      <div class="filters" id="filterBar">
        <button class="pill active" data-filter="pending">Pendentes</button>
        <button class="pill" data-filter="all">Todos Status</button>
        <button class="pill" data-filter="alerts">Com Alertas</button>
        <button class="pill" data-filter="launched">Lançadas / Revisadas</button>
      </div>
      <input class="search" id="searchInput" type="search" placeholder="Filtrar por ID, título ou texto..." />
    </div>

    <div id="contentArea">
      <div class="empty">Carregando sessões...</div>
    </div>
  </main>

  <div id="toast" class="toast"></div>

  <script>
    const CATEGORY_META = {
      all: { label: "Todas (14 dias)", pdfLabel: "Abrir PDF", copyLabel: "Copiar Texto" },
      consulta_clinica: { label: "Consultas", pdfLabel: "Abrir PDF de Prosódia", copyLabel: "Copiar para Medicina Direta" },
      reuniao_clinica_fellowship: { label: "Fellowship", pdfLabel: "Abrir PDF (Ata Clínica)", copyLabel: "Copiar Ata Clínica" },
      aula_congresso: { label: "Congressos", pdfLabel: "Abrir PDF (Fichamento)", copyLabel: "Copiar Fichamento" },
      reuniao_externa: { label: "Reuniões Externas", pdfLabel: "Abrir PDF (Ata Executiva)", copyLabel: "Copiar Ata Executiva" },
      nota_rapida: { label: "Notas", pdfLabel: "Abrir PDF (Nota)", copyLabel: "Copiar Nota" }
    };

    const ACTIVE_CATEGORIES = [
      "consulta_clinica",
      "reuniao_clinica_fellowship",
      "aula_congresso",
      "reuniao_externa",
      "nota_rapida"
    ];

    let allItems = [];
    let activeCategory = "all";
    let activeStatusFilter = "pending";

    function showToast(msg) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.style.display = "block";
      clearTimeout(window.__toastTimer);
      window.__toastTimer = setTimeout(() => { el.style.display = "none"; }, 3400);
    }

    function escapeHtml(str) {
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    function formatDateHeading(isoDate) {
      if (!isoDate || isoDate === "Sem data") return "Sem data registrada";
      const parts = isoDate.split("-");
      if (parts.length !== 3) return isoDate;
      const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
      const weekday = dt.toLocaleDateString("pt-BR", { weekday: "long" });
      return `${parts[2]}/${parts[1]}/${parts[0]} (${weekday})`;
    }

    function formatRoutingBadge(item) {
      const srcMap = {
        plaud_folder: "Pasta Plaud",
        title_prefix: "Prefixo Título",
        vertex_semantic: "IA",
        manual_override: "Manual"
      };
      const srcLabel = srcMap[item.routing_source] || item.routing_source || "IA";
      const conf = item.routing_confidence || "alta";
      const isLow = item.routing_source === "vertex_semantic" && conf === "baixa";
      const cls = isLow ? "badge badge-route-low" : "badge badge-route";
      const text = item.routing_source === "vertex_semantic" ? `${srcLabel} (${conf})` : srcLabel;
      const title = item.routing_rationale ? ` title="${escapeHtml(item.routing_rationale)}"` : "";
      return `<span class="${cls}"${title}>${escapeHtml(text)}</span>`;
    }

    function getVisibleItems() {
      return allItems.filter(item => item.status !== "skipped_disposable" && item.status !== "skipped_ignored_folder");
    }

    function renderTabs() {
      const visible = getVisibleItems();
      const counts = { all: visible.length };
      for (const cat of ACTIVE_CATEGORIES) counts[cat] = 0;
      for (const item of visible) {
        if (counts[item.session_type] !== undefined) counts[item.session_type]++;
      }

      const tabsEl = document.getElementById("categoryTabs");
      const keys = ["all", ...ACTIVE_CATEGORIES];
      tabsEl.innerHTML = keys.map(k => {
        const activeCls = activeCategory === k ? "active" : "";
        return `<button class="tab-btn ${activeCls}" type="button" data-cat="${k}">${escapeHtml(CATEGORY_META[k].label)} <span class="tab-count">${counts[k] || 0}</span></button>`;
      }).join("");
    }

    async function copyPlainText(recordingId, btn) {
      const item = allItems.find(x => x.recording_id === recordingId);
      if (!item || !item.medicina_direta_full_text) {
        showToast("Texto indisponível neste registro.");
        return;
      }
      try {
        await navigator.clipboard.writeText(item.medicina_direta_full_text);
      } catch (_) {
        const ta = document.createElement("textarea");
        ta.value = item.medicina_direta_full_text;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      const prev = btn.textContent;
      btn.textContent = "Copiado! Use Ctrl+Shift+V";
      btn.classList.remove("btn-primary");
      btn.classList.add("btn-success");
      showToast("Texto puro copiado para a área de transferência.");
      setTimeout(() => {
        btn.textContent = prev;
        btn.classList.remove("btn-success");
        btn.classList.add("btn-primary");
      }, 2400);
    }

    async function toggleLaunched(recordingId, nextState) {
      const resp = await fetch(`/api/consultations/${encodeURIComponent(recordingId)}/launched`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ launched: nextState })
      });
      if (resp.status === 401) { window.location.href = "/login"; return; }
      if (!resp.ok) { showToast("Erro ao atualizar status."); return; }
      const item = allItems.find(x => x.recording_id === recordingId);
      if (item) item.launched_in_ehr = nextState;
      render();
      showToast(nextState ? "Sessão marcada como concluída." : "Retornada para pendentes.");
    }

    async function reclassifyRecord(recordingId, newType, btn) {
      const item = allItems.find(x => x.recording_id === recordingId);
      if (!item) return;
      if (item.session_type === newType) {
        showToast("Selecione uma categoria diferente da atual.");
        return;
      }
      const prevLabel = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Reprocessando...";
      try {
        const resp = await fetch(`/api/consultations/${encodeURIComponent(recordingId)}/reclassify`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_type: newType })
        });
        if (resp.status === 401) { window.location.href = "/login"; return; }
        if (!resp.ok) {
          const err = await resp.json().catch(() => ({}));
          showToast(err.detail || "Falha ao reclassificar sessão.");
          return;
        }
        const updated = await resp.json();
        const idx = allItems.findIndex(x => x.recording_id === recordingId);
        if (idx >= 0) allItems[idx] = updated;
        render();
        showToast(`Reclassificada para ${CATEGORY_META[newType].label} com novo prompt e PDF.`);
      } catch (_) {
        showToast("Erro de rede ao reclassificar.");
      } finally {
        btn.disabled = false;
        btn.textContent = prevLabel;
      }
    }

    async function deleteRecord(recordingId) {
      const ok = window.confirm(
        `Excluir definitivamente o registro '${recordingId}' e os arquivos associados agora? Esta ação não pode ser desfeita.`
      );
      if (!ok) return;
      const resp = await fetch(`/api/consultations/${encodeURIComponent(recordingId)}`, { method: "DELETE" });
      if (resp.status === 401) { window.location.href = "/login"; return; }
      if (!resp.ok) { showToast("Erro ao excluir registro."); return; }
      allItems = allItems.filter(x => x.recording_id !== recordingId);
      render();
      showToast("Registro e arquivos apagados permanentemente.");
    }

    function render() {
      renderTabs();
      const query = (document.getElementById("searchInput").value || "").trim().toLowerCase();
      const filtered = getVisibleItems().filter(item => {
        if (activeCategory !== "all" && item.session_type !== activeCategory) return false;
        if (activeStatusFilter === "pending" && item.launched_in_ehr) return false;
        if (activeStatusFilter === "launched" && !item.launched_in_ehr) return false;
        if (activeStatusFilter === "alerts" && (!item.safety_red_flags || item.safety_red_flags.length === 0)) return false;
        if (query) {
          const hay = `${item.recording_id} ${item.recording_title} ${item.medicina_direta_full_text}`.toLowerCase();
          if (!hay.includes(query)) return false;
        }
        return true;
      });

      const container = document.getElementById("contentArea");
      if (filtered.length === 0) {
        container.innerHTML = `<div class="empty">Nenhuma sessão encontrada para este filtro nos últimos 14 dias.</div>`;
        return;
      }

      const grouped = new Map();
      for (const item of filtered) {
        const day = item.consultation_date_br || "Sem data";
        if (!grouped.has(day)) grouped.set(day, []);
        grouped.get(day).push(item);
      }

      const sortedDays = Array.from(grouped.keys()).sort((a, b) => b.localeCompare(a));
      let html = "";

      for (const day of sortedDays) {
        const dayItems = grouped.get(day);
        html += `<section class="day-group">`;
        html += `<div class="day-header"><span>${escapeHtml(formatDateHeading(day))}</span><span>${dayItems.length} sessão(ões)</span></div>`;

        for (const item of dayItems) {
          const meta = CATEGORY_META[item.session_type] || CATEGORY_META.consulta_clinica;
          const hasFlags = item.safety_red_flags && item.safety_red_flags.length > 0;
          const cardClass = `card ${item.launched_in_ehr ? "launched" : ""} ${hasFlags && !item.launched_in_ehr ? "has-flags" : ""}`;
          const recIdAttr = escapeHtml(item.recording_id);
          const recIdUrl = encodeURIComponent(item.recording_id);
          const sourceBadge = item.audio_used ? "Áudio + Prosódia" : "Transcrição";
          const doneLabel = item.session_type === "consulta_clinica" ? "Lançada" : "Revisada";
          const markLabel = item.session_type === "consulta_clinica" ? "Marcar como Lançada" : "Marcar como Revisada";

          html += `<article class="${cardClass}" data-card-id="${recIdAttr}">`;
          html += `<div class="card-top">`;
          html += `<div>`;
          html += `<h2 class="meta-title">${escapeHtml(item.recording_title || item.recording_id)}</h2>`;
          html += `<div class="meta-sub">Hora: ${escapeHtml(item.consultation_time_br)} BRT &bull; ID: ${recIdAttr} &bull; Modelo: ${escapeHtml(item.model_used)} &bull; Fonte: ${sourceBadge}${item.folder_path ? ` &bull; Pasta: ${escapeHtml(item.folder_path)}` : ""}</div>`;
          html += `</div>`;
          html += `<div class="badges">`;
          html += `<span class="badge badge-${escapeHtml(item.session_type)}">${escapeHtml(meta.label)}</span>`;
          html += formatRoutingBadge(item);
          if (hasFlags) {
            html += `<span class="badge badge-flag">${item.safety_red_flags.length} Alerta(s)</span>`;
          }
          html += item.launched_in_ehr
            ? `<span class="badge badge-done">${doneLabel}</span>`
            : `<span class="badge badge-pending">Pendente</span>`;
          html += `</div></div>`;

          if (hasFlags) {
            const flagHeading = item.session_type === "consulta_clinica"
              ? "Alertas de Segurança Sinalizados:"
              : "Pontos Críticos e Riscos Identificados:";
            html += `<div class="flags-box"><strong>${flagHeading}</strong><ul>`;
            for (const f of item.safety_red_flags) {
              html += `<li>${escapeHtml(f)}</li>`;
            }
            html += `</ul></div>`;
          }

          if (item.error_detail) {
            html += `<div class="flags-box"><strong>Erro de Processamento:</strong> ${escapeHtml(item.error_detail)}</div>`;
          }

          html += `<div class="card-actions">`;
          if (item.medicina_direta_full_text) {
            html += `<button class="btn btn-primary" type="button" data-action="copy" data-id="${recIdAttr}">${escapeHtml(meta.copyLabel)}</button>`;
            html += `<a class="btn btn-outline" href="/api/consultations/${recIdUrl}/txt">Baixar .txt</a>`;
          }
          if (item.has_pdf) {
            html += `<a class="btn btn-outline" href="/api/consultations/${recIdUrl}/pdf" target="_blank" rel="noopener">${escapeHtml(meta.pdfLabel)}</a>`;
          }
          if (item.deliverable_gcs_uri && !item.has_pdf) {
            html += `<a class="btn btn-outline" href="/api/consultations/${recIdUrl}/zip">Baixar ZIP Legado</a>`;
          }
          html += item.launched_in_ehr
            ? `<button class="btn btn-outline" type="button" data-action="unlaunch" data-id="${recIdAttr}">Retornar Pendente</button>`
            : `<button class="btn btn-outline" type="button" data-action="launch" data-id="${recIdAttr}">${markLabel}</button>`;

          if (item.can_reclassify) {
            const optionsHtml = ACTIVE_CATEGORIES.map(cat => {
              const sel = cat === item.session_type ? " selected" : "";
              return `<option value="${cat}"${sel}>${escapeHtml(CATEGORY_META[cat].label)}</option>`;
            }).join("");
            html += `<span class="reclassify-wrap">`;
            html += `<select class="reclassify-select" data-select-for="${recIdAttr}" aria-label="Categoria">${optionsHtml}</select>`;
            html += `<button class="btn btn-outline" style="padding:5px 9px;font-size:12px;" type="button" data-action="reclassify" data-id="${recIdAttr}">Reclassificar</button>`;
            html += `</span>`;
          }

          html += `<button class="btn btn-danger-outline" type="button" data-action="delete" data-id="${recIdAttr}">Excluir Agora</button>`;
          html += `</div>`;

          if (item.medicina_direta_full_text) {
            html += `<details><summary>Visualizar texto puro</summary><pre class="plain-preview">${escapeHtml(item.medicina_direta_full_text)}</pre></details>`;
          } else {
            html += `<div class="meta-sub">Registro legado da v1 (sem texto em cache no Firestore).</div>`;
          }

          if (item.prosody_audit && item.prosody_audit.length > 0) {
            html += `<details style="margin-top:8px;"><summary>Marcadores de Prosódia (${item.prosody_audit.length})</summary><div class="prosody-list">`;
            for (const p of item.prosody_audit) {
              html += `<div class="prosody-item"><strong>[${escapeHtml(p.timestamp_mmss)}] ${escapeHtml(p.speaker_label)}</strong> &mdash; <em>${escapeHtml(p.vocal_marker)} (${escapeHtml(p.confidence)})</em>: ${escapeHtml(p.clinical_interpretation)}</div>`;
            }
            html += `</div></details>`;
          }

          html += `</article>`;
        }
        html += `</section>`;
      }

      container.innerHTML = html;
    }

    async function loadConsultations() {
      const resp = await fetch("/api/consultations", { cache: "no-store" });
      if (resp.status === 401) {
        window.location.href = "/login";
        return;
      }
      if (!resp.ok) {
        document.getElementById("contentArea").innerHTML = `<div class="empty">Erro ao carregar sessões.</div>`;
        return;
      }
      const data = await resp.json();
      allItems = data.items || [];
      render();
    }

    document.getElementById("categoryTabs").addEventListener("click", (e) => {
      const btn = e.target.closest(".tab-btn");
      if (!btn) return;
      activeCategory = btn.dataset.cat;
      render();
    });

    document.getElementById("filterBar").addEventListener("click", (e) => {
      if (!e.target.classList.contains("pill")) return;
      document.querySelectorAll(".pill").forEach(b => b.classList.remove("active"));
      e.target.classList.add("active");
      activeStatusFilter = e.target.dataset.filter;
      render();
    });

    document.getElementById("contentArea").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn) return;
      const action = btn.dataset.action;
      const recId = btn.dataset.id;
      if (action === "copy") copyPlainText(recId, btn);
      else if (action === "launch") toggleLaunched(recId, true);
      else if (action === "unlaunch") toggleLaunched(recId, false);
      else if (action === "delete") deleteRecord(recId);
      else if (action === "reclassify") {
        const card = btn.closest("[data-card-id]");
        const sel = card ? card.querySelector(".reclassify-select") : null;
        if (sel) reclassifyRecord(recId, sel.value, btn);
      }
    });

    document.getElementById("searchInput").addEventListener("input", render);
    document.getElementById("refreshBtn").addEventListener("click", loadConsultations);
    document.getElementById("logoutBtn").addEventListener("click", async () => {
      await fetch("/auth/logout", { method: "POST" });
      window.location.href = "/login";
    });

    loadConsultations();
  </script>
</body>
</html>
"""
