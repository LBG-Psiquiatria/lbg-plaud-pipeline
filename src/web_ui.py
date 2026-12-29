LOGIN_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>LBG Psiquiatria — Acesso ao Painel Plaud</title>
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
    <h1>Acesso Clinico Plaud</h1>
    <p>Digite a frase-senha clinica do Secret Manager para abrir as evolucoes dos ultimos 14 dias. A sessao permanece ativa por 7 dias neste navegador.</p>
    <form id="loginForm">
      <label for="password">Frase-senha clinica</label>
      <input id="password" type="password" autocomplete="current-password" required autofocus placeholder="Digite sua frase-senha..." />
      <button id="submitBtn" type="submit">Entrar no Painel</button>
      <div id="errorBox" class="error"></div>
    </form>
    <div class="foot">Audio bruto: expurgo em 24h &bull; Textos e PDFs: expurgo automatico em 14 dias</div>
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
        errorBox.textContent = "Frase-senha invalida. Tente novamente.";
        errorBox.style.display = "block";
      } catch (err) {
        errorBox.textContent = "Erro de conexao com o servidor.";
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
  <title>LBG Psiquiatria — Painel Clinico Plaud</title>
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
    .btn-primary { background: var(--primary); color: #fff; }
    .btn-primary:hover { background: #142843; }
    .btn-light { background: rgba(255,255,255,0.14); color: #fff; border-color: rgba(255,255,255,0.22); }
    .btn-light:hover { background: rgba(255,255,255,0.24); }
    .btn-outline { background: #fff; color: var(--text); border-color: #cbd5e1; }
    .btn-outline:hover { background: #f8fafc; }
    .btn-success { background: var(--success); color: #fff; }
    .btn-danger-outline { background: #fff; color: var(--danger); border-color: #fca5a5; }
    .btn-danger-outline:hover { background: var(--danger-bg); }
    main { max-width: 1080px; margin: 22px auto; padding: 0 18px 48px; }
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
    .pill.active { background: var(--primary); color: #fff; border-color: var(--primary); }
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
    .meta-sub { font-size: 12px; color: var(--muted); margin-top: 3px; }
    .badges { display: flex; flex-wrap: wrap; gap: 6px; }
    .badge {
      font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 999px; text-transform: uppercase;
    }
    .badge-type { background: var(--primary-light); color: var(--primary); }
    .badge-flag { background: var(--danger-bg); color: var(--danger); border: 1px solid var(--danger-border); }
    .badge-done { background: var(--success-bg); color: var(--success); border: 1px solid #bbf7d0; }
    .badge-pending { background: var(--warn-bg); color: var(--warn); border: 1px solid #fde68a; }
    .flags-box {
      background: var(--danger-bg); border: 1px solid var(--danger-border); color: #7f1d1d;
      border-radius: 8px; padding: 10px 14px; margin-bottom: 12px; font-size: 13px;
    }
    .flags-box strong { display: block; margin-bottom: 4px; }
    .flags-box ul { margin: 4px 0 0 18px; padding: 0; }
    .card-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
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
      <h1>LBG Psiquiatria &mdash; Painel Clinico Plaud</h1>
      <div class="sub">Textos Medicina Direta e PDFs de Prosodia (retencao automatica de 14 dias | audio bruto 24h)</div>
    </div>
    <div class="top-actions">
      <button class="btn btn-light" id="refreshBtn" type="button">Atualizar</button>
      <button class="btn btn-light" id="logoutBtn" type="button">Sair</button>
    </div>
  </header>

  <main>
    <div class="toolbar">
      <div class="filters" id="filterBar">
        <button class="pill active" data-filter="pending">Pendentes</button>
        <button class="pill" data-filter="all">Todas (14 dias)</button>
        <button class="pill" data-filter="alerts">Com Alertas</button>
        <button class="pill" data-filter="launched">Lancadas</button>
      </div>
      <input class="search" id="searchInput" type="search" placeholder="Filtrar por ID, titulo ou texto..." />
    </div>

    <div id="contentArea">
      <div class="empty">Carregando sessoes clinicas...</div>
    </div>
  </main>

  <div id="toast" class="toast"></div>

  <script>
    let allItems = [];
    let activeFilter = "pending";

    function showToast(msg) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.style.display = "block";
      clearTimeout(window.__toastTimer);
      window.__toastTimer = setTimeout(() => { el.style.display = "none"; }, 3000);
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

    async function copyPlainText(recordingId, btn) {
      const item = allItems.find(x => x.recording_id === recordingId);
      if (!item || !item.medicina_direta_full_text) {
        showToast("Texto indisponivel neste registro.");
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
      showToast("Texto puro copiado para colar no Medicina Direta.");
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
      showToast(nextState ? "Marcada como lancada no Medicina Direta." : "Retornada para pendentes.");
    }

    async function deleteRecord(recordingId) {
      const ok = window.confirm(
        `Excluir definitivamente o registro '${recordingId}' e o PDF de prosodia agora? Esta acao nao pode ser desfeita.`
      );
      if (!ok) return;
      const resp = await fetch(`/api/consultations/${encodeURIComponent(recordingId)}`, { method: "DELETE" });
      if (resp.status === 401) { window.location.href = "/login"; return; }
      if (!resp.ok) { showToast("Erro ao excluir registro."); return; }
      allItems = allItems.filter(x => x.recording_id !== recordingId);
      render();
      showToast("Registro e PDF apagados permanentemente.");
    }

    function render() {
      const query = (document.getElementById("searchInput").value || "").trim().toLowerCase();
      const filtered = allItems.filter(item => {
        if (item.status === "skipped_disposable") return false;
        if (activeFilter === "pending" && item.launched_in_ehr) return false;
        if (activeFilter === "launched" && !item.launched_in_ehr) return false;
        if (activeFilter === "alerts" && (!item.safety_red_flags || item.safety_red_flags.length === 0)) return false;
        if (query) {
          const hay = `${item.recording_id} ${item.recording_title} ${item.medicina_direta_full_text}`.toLowerCase();
          if (!hay.includes(query)) return false;
        }
        return true;
      });

      const container = document.getElementById("contentArea");
      if (filtered.length === 0) {
        container.innerHTML = `<div class="empty">Nenhuma sessao encontrada para este filtro nos ultimos 14 dias.</div>`;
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
        html += `<div class="day-header"><span>${escapeHtml(formatDateHeading(day))}</span><span>${dayItems.length} sessao(oes)</span></div>`;

        for (const item of dayItems) {
          const hasFlags = item.safety_red_flags && item.safety_red_flags.length > 0;
          const cardClass = `card ${item.launched_in_ehr ? "launched" : ""} ${hasFlags && !item.launched_in_ehr ? "has-flags" : ""}`;
          const recIdAttr = escapeHtml(item.recording_id);

          html += `<article class="${cardClass}">`;
          html += `<div class="card-top">`;
          html += `<div>`;
          html += `<h2 class="meta-title">${escapeHtml(item.recording_title || item.recording_id)}</h2>`;
          html += `<div class="meta-sub">Hora: ${escapeHtml(item.consultation_time_br)} BRT &bull; ID: ${recIdAttr} &bull; Modelo: ${escapeHtml(item.model_used)}</div>`;
          html += `</div>`;
          html += `<div class="badges">`;
          html += `<span class="badge badge-type">${escapeHtml(item.session_type)}</span>`;
          if (hasFlags) {
            html += `<span class="badge badge-flag">${item.safety_red_flags.length} Alerta(s)</span>`;
          }
          html += item.launched_in_ehr
            ? `<span class="badge badge-done">Lancada</span>`
            : `<span class="badge badge-pending">Pendente</span>`;
          html += `</div></div>`;

          if (hasFlags) {
            html += `<div class="flags-box"><strong>Alertas de Seguranca Sinalizados:</strong><ul>`;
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
            html += `<button class="btn btn-primary" type="button" onclick="copyPlainText('${recIdAttr}', this)">Copiar para Medicina Direta</button>`;
          }
          if (item.has_pdf) {
            html += `<a class="btn btn-outline" href="/api/consultations/${encodeURIComponent(item.recording_id)}/pdf" target="_blank" rel="noopener">Abrir PDF de Prosodia</a>`;
          }
          html += item.launched_in_ehr
            ? `<button class="btn btn-outline" type="button" onclick="toggleLaunched('${recIdAttr}', false)">Desmarcar Lancamento</button>`
            : `<button class="btn btn-outline" type="button" onclick="toggleLaunched('${recIdAttr}', true)">Marcar como Lancada</button>`;
          html += `<button class="btn btn-danger-outline" type="button" onclick="deleteRecord('${recIdAttr}')">Excluir Agora</button>`;
          html += `</div>`;

          if (item.medicina_direta_full_text) {
            html += `<details><summary>Visualizar texto puro (Medicina Direta)</summary><pre class="plain-preview">${escapeHtml(item.medicina_direta_full_text)}</pre></details>`;
          } else {
            html += `<div class="meta-sub">Registro legado anterior ao Painel Web (sem texto em cache no Firestore).</div>`;
          }

          if (item.prosody_audit && item.prosody_audit.length > 0) {
            html += `<details style="margin-top:8px;"><summary>Marcadores de Prosodia (${item.prosody_audit.length})</summary><div class="prosody-list">`;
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
        document.getElementById("contentArea").innerHTML = `<div class="empty">Erro ao carregar consultas.</div>`;
        return;
      }
      const data = await resp.json();
      allItems = data.items || [];
      render();
    }

    document.getElementById("filterBar").addEventListener("click", (e) => {
      if (!e.target.classList.contains("pill")) return;
      document.querySelectorAll(".pill").forEach(b => b.classList.remove("active"));
      e.target.classList.add("active");
      activeFilter = e.target.dataset.filter;
      render();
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
