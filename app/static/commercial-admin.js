const loginPanel = document.getElementById("login-panel");
const adminPanel = document.getElementById("admin-panel");
const loginForm = document.getElementById("login-form");
const logoutButton = document.getElementById("logout");
const message = document.getElementById("message");
const notice = document.getElementById("notice");
const queryInput = document.getElementById("query");
const tableHead = document.getElementById("table-head");
const tableBody = document.getElementById("table-body");
const exportLink = document.getElementById("export");
const consentFilter = document.getElementById("consent-filter");
const qualificationFilter = document.getElementById("qualification-filter");
const providerFilter = document.getElementById("provider-filter");

const mainResearchView = document.body.classList.contains("commercial-embedded");
let activeKind = "leads";
let authenticatedOperator = "";

function showMessage(text, isError = false) {
  message.textContent = text;
  message.dataset.error = String(isError);
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    credentials: "same-origin",
    cache: "no-store",
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });
  const payload = response.status === 204 ? null : await response.json();
  if (!response.ok) {
    if (mainResearchView && response.status === 401 && authenticatedOperator) {
      setAuthenticated("");
    }
    const detail = payload?.detail;
    const error = new Error(typeof detail === "string" ? detail : JSON.stringify(detail || response.statusText));
    error.status = response.status;
    throw error;
  }
  return payload;
}

function setAuthenticated(operatorId) {
  authenticatedOperator = operatorId || "";
  loginPanel.hidden = Boolean(operatorId);
  adminPanel.hidden = !operatorId;
  logoutButton.hidden = !operatorId;
  showMessage(operatorId ? `Sessão ativa: ${operatorId}` : "");
  if (mainResearchView) {
    resetStandardQuote();
    standardCompanies.replaceChildren();
    standardHistory.replaceChildren(new Option("Selecione um lote", ""));
    standardProgress.replaceChildren();
    standardHeatmap.replaceChildren();
    standardStatus.textContent = "";
    standardRefresh.disabled = true;
    if (operatorId) restoreMainResearch(operatorId);
  } else if (operatorId) {
    loadRecords();
  }
}

function makeCell(value) {
  const cell = document.createElement("td");
  cell.textContent = value === null || value === undefined ? "—" : String(value);
  return cell;
}

function makeContactCell(value, kind) {
  const cell = document.createElement("td");
  if (typeof value !== "string" || !value.trim()) {
    cell.textContent = "Indisponível";
    return cell;
  }
  let href = null;
  if (kind === "phone") {
    const digits = value.replace(/\D/g, "");
    if (digits.length >= 7 && digits.length <= 15) href = `tel:${digits}`;
  } else {
    try {
      const candidate = /^https?:\/\//i.test(value) ? value : `https://${value}`;
      const parsed = new URL(candidate);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        href = parsed.href;
      }
    } catch {
      href = null;
    }
  }
  if (!href) {
    cell.textContent = value;
    return cell;
  }
  const link = document.createElement("a");
  link.href = href;
  link.textContent = value;
  if (kind === "website") {
    link.target = "_blank";
    link.rel = "noopener noreferrer";
  }
  cell.append(link);
  return cell;
}

const selectedExport = document.getElementById("candidate-export-selected");

function updateSelectedExport() {
  const selected = [...tableBody.querySelectorAll("input[data-candidate-id]:checked")];
  const url = new URL(exportLink.href);
  for (const item of selected) url.searchParams.append("selected_ids", item.dataset.candidateId);
  selectedExport.href = url;
  selectedExport.hidden = selected.length === 0;
  selectedExport.textContent = `Exportar selecionados (${selected.length})`;
}

let historyRequest = 0;
async function showCandidateHistory(id, offset) {
  const requestNumber = ++historyRequest;
  const dialog = document.getElementById("candidate-history");
  const summary = document.getElementById("candidate-history-summary");
  const records = document.getElementById("candidate-history-records");
  const more = document.getElementById("candidate-history-more");
  const mapLink = document.getElementById("candidate-map-link");
  const presence = document.getElementById("candidate-history-presence");
  if (!dialog.open) dialog.showModal();
  more.hidden = true;
  if (offset === 0) {
    records.replaceChildren();
    presence.replaceChildren();
    mapLink.hidden = true;
    document.getElementById("candidate-history-title").textContent = "Histórico";
  }
  summary.textContent = "Carregando…";
  try {
    const data = await requestJson(`/api/commercial/admin/prospects/${id}/history?offset=${offset}`);
    if (requestNumber !== historyRequest) return;
    document.getElementById("candidate-history-title").textContent = data.name;
    const stats = data.summary;
    const average = stats.mean_position?.toLocaleString("pt-BR", { maximumFractionDigits: 1 }) ?? "—";
    summary.textContent = `${stats.observations} observações · Melhor posição ${stats.best_position ?? "—"} · Média ${average} · Top 3: ${stats.top_3} · Top 10: ${stats.top_10} · Top 20: ${stats.top_20}`;
    if (data.rating) {
      summary.textContent += ` · Avaliação ${data.rating.rating ?? "—"} · ${data.rating.reviews ?? "—"} avaliações`;
    }
    if (data.place_id || /^\d+$/.test(data.cid ?? "")) {
      const url = new URL(data.place_id ? "https://www.google.com/maps/search/" : "https://www.google.com/maps");
      if (data.place_id) {
        url.search = new URLSearchParams({ api: "1", query: data.name, query_place_id: data.place_id });
      } else {
        url.searchParams.set("cid", data.cid);
      }
      mapLink.href = url;
      mapLink.hidden = false;
    }
    presence.replaceChildren(...data.presence.map((grid) => {
      const row = document.createElement("li");
      row.textContent = `Pesquisa ${grid.scan_id} · ${grid.grid_size}×${grid.grid_size} · ${grid.observed_points}/${grid.grid_points} pontos observados · ${grid.diagnostic_points} no Top 20`;
      return row;
    }));
    for (const item of data.items) {
      const row = document.createElement("li");
      row.textContent = `${item.origin_business} · ${item.keyword} · ${item.grid_size}×${item.grid_size} · L${item.point_row + 1}, C${item.point_col + 1} · Ordem ${item.result_rank} · Posição original ${item.provider_position ?? "—"}`;
      records.append(row);
    }
    const next = offset + data.items.length;
    more.hidden = next >= stats.observations || next > 100000;
    more.onclick = () => showCandidateHistory(id, next);
  } catch (error) {
    if (requestNumber === historyRequest) summary.textContent = error.message;
  }
}

function renderTable(items) {
  const columns = activeKind === "leads"
    ? [
      ["Empresa", "business_name"],
      ["Cidade", "city"],
      ["Estado", "state"],
      ["Contato", "contact_name"],
      ["E-mail", "email"],
      ["WhatsApp", "whatsapp"],
      ["Consentimento", "marketing_consent"],
      ["Criado em", "created_at"],
    ]
    : [
      ["Seleção", "selected"],
      ["Empresa candidata", "name"],
      ["Histórico", "details"],
      ["Telefone", "phone"],
      ["Tipo de telefone", "phone_type"],
      ["Website", "website"],
      ["CID", "cid"],
      ["Place ID", "place_id"],
      ["Endereço", "address"],
      ["Categoria", "category"],
      ["Fonte", "source_provider"],
      ["Pesquisa", "scan_id"],
      ["Palavra-chave", "keyword"],
      ["Captura", "captured_at"],
      ["Observações", "observation_count"],
      ["Melhor ordem de resultado em um ponto", "best_rank"],
      ["Posições originais por ponto (JSON)", "provider_positions_by_point"],
      ["Cadastro", "record_status"],
      ["Qualificação geral", "qualification"],
      ["Exportável", "export_eligible"],
      ["Última ocorrência", "last_seen_at"],
    ];
  tableHead.replaceChildren();
  const headerRow = document.createElement("tr");
  for (const [label] of columns) {
    const heading = document.createElement("th");
    heading.scope = "col";
    heading.textContent = label;
    headerRow.append(heading);
  }
  tableHead.append(headerRow);
  tableBody.replaceChildren();
  for (const item of items) {
    const row = document.createElement("tr");
    for (const [, key] of columns) {
      if (key === "details") {
        const cell = document.createElement("td");
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = "Ver observações";
        button.addEventListener("click", () => showCandidateHistory(item.id, 0));
        cell.append(button);
        row.append(cell);
        continue;
      }
      if (key === "selected") {
        const cell = document.createElement("td");
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.dataset.candidateId = item.id;
        checkbox.disabled = !item.export_eligible;
        checkbox.setAttribute("aria-label", `Selecionar ${item.name}`);
        checkbox.addEventListener("change", updateSelectedExport);
        cell.append(checkbox);
        row.append(cell);
        continue;
      }
      let value = item[key];
      if (key === "phone_type") value = { mobile: "Celular", landline: "Fixo", other: "Tipo não classificado" }[value];
      if (key === "marketing_consent" || key === "export_eligible") {
        value = value ? "Sim" : "Não";
      }
      row.append(
        key === "phone" || key === "website"
          ? makeContactCell(value, key)
          : makeCell(value),
      );
    }
    tableBody.append(row);
  }
  selectedExport.hidden = true;
  notice.textContent = `${items.length} registro(s) exibido(s).`;
}

const previousCandidates = document.getElementById("candidate-prev");
const nextCandidates = document.getElementById("candidate-next");
let recordsRequest = 0;

async function loadRecords(offset = 0) {
  const requestNumber = ++recordsRequest;
  previousCandidates.hidden = true;
  nextCandidates.hidden = true;
  notice.textContent = "Carregando…";
  const params = new URLSearchParams({ q: queryInput.value.trim(), limit: "200" });
  let endpoint = "/api/commercial/admin/leads";
  if (activeKind === "leads") {
    const consent = document.getElementById("marketing-consent").value;
    if (consent) params.set("marketing_consent", consent);
  } else {
    endpoint = "/api/commercial/admin/prospects";
    params.set("offset", String(offset));
    const qualification = document.getElementById("qualification").value;
    const provider = document.getElementById("provider").value.trim();
    if (qualification) params.set("qualification", qualification);
    if (provider) params.set("provider", provider);
    for (const key of ["category", "scan_id", "keyword", "contact"]) {
      const value = document.getElementById(`candidate-${key.replace("_", "-")}`).value.trim();
      if (value) params.set(key, value);
    }
  }
  try {
    const result = await requestJson(`${endpoint}?${params}`);
    if (requestNumber !== recordsRequest) return;
    renderTable(result.items);
    if (activeKind === "prospects") {
      const filters = new URLSearchParams(params);
      filters.delete("offset");
      filters.delete("limit");
      filters.set("excel", "true");
      exportLink.href = `/api/commercial/admin/export/prospects.csv?${filters}`;
      exportLink.hidden = !result.prospecting_export_enabled;
      exportLink.textContent = `Exportar CSV elegível (${result.summary.export_eligible})`;
      previousCandidates.hidden = offset === 0;
      nextCandidates.hidden = offset + result.items.length >= result.summary.unique_companies || offset >= 100000;
      previousCandidates.onclick = () => loadRecords(Math.max(0, offset - 200));
      nextCandidates.onclick = () => loadRecords(offset + 200);
    }
    const summary = document.getElementById("candidate-summary");
    summary.hidden = activeKind !== "prospects";
    if (result.summary) {
      const totals = result.summary;
      summary.textContent = `Brutos Live (total): ${totals.live_raw_records} · Empresas únicas: ${totals.unique_companies} · Telefones: ${totals.with_phone} · Celulares: ${totals.mobile} · Fixos: ${totals.landline} · Websites: ${totals.with_website} · Exportáveis: ${totals.export_eligible} · Inelegíveis: ${totals.unique_companies - totals.export_eligible}`;
    }
    if (activeKind === "prospects" && !result.prospecting_export_enabled) {
      notice.textContent += " Exportação bloqueada até aprovação de uso da fonte.";
    }
    showMessage(`Sessão ativa: ${result.operator_id}`);
  } catch (error) {
    if (requestNumber !== recordsRequest) return;
    notice.textContent = "";
    showMessage(error.message, true);
    if (error.message.includes("session")) setAuthenticated("");
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const operatorId = document.getElementById("operator-id").value.trim();
  const operatorToken = document.getElementById("operator-token").value;
  try {
    const result = await requestJson("/api/commercial/admin/login", {
      method: "POST",
      body: JSON.stringify({ operator_id: operatorId, operator_token: operatorToken }),
    });
    document.getElementById("operator-token").value = "";
    setAuthenticated(result.operator_id);
  } catch (error) {
    showMessage(error.message, true);
  }
});

logoutButton.addEventListener("click", async () => {
  try {
    await requestJson("/api/commercial/admin/logout", { method: "POST", body: "{}" });
    setAuthenticated("");
  } catch (error) {
    showMessage(error.message, true);
  }
});

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    activeKind = tab.dataset.kind;
    document.querySelectorAll(".tab").forEach((item) => {
      item.classList.toggle("active", item === tab);
    });
    consentFilter.hidden = activeKind !== "leads";
    qualificationFilter.hidden = activeKind !== "prospects";
    providerFilter.hidden = activeKind !== "prospects";
    document.getElementById("candidate-filters").hidden = activeKind !== "prospects";
    document.getElementById("candidate-summary").hidden = true;
    exportLink.href = `/api/commercial/admin/export/${activeKind}.csv?excel=true`;
    exportLink.hidden = activeKind === "prospects";
    exportLink.textContent = "Exportar CSV elegível";
    loadRecords();
  });
});

document.getElementById("search").addEventListener("click", () => loadRecords());
queryInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") loadRecords();
});

requestJson("/api/commercial/admin/session")
  .then((result) => setAuthenticated(result.operator_id))
  .catch(() => setAuthenticated(""));

const financePanel = document.getElementById("finance-panel");
const financeStatus = document.getElementById("finance-status");
const financeBalances = document.getElementById("finance-balances");

async function loadFinance() {
  financeBalances.replaceChildren();
  financeStatus.textContent = "Carregando saldos…";
  try {
    const data = await requestJson("/api/commercial/admin/finance");
    if (adminPanel.hidden || !financePanel.open) return;
    const amount = (value) => value == null ? "indisponível" : new Intl.NumberFormat("pt-BR", {
      style: "currency", currency: "USD", maximumFractionDigits: 6,
    }).format(value);
    const rows = [
      ["Limite de tarefas Standard pendentes", data.control.max_pending_tasks ?? "indisponível"],
      ["Lotes Live ativos", data.live_scans.active],
      ["Lotes Live aguardando reconciliação", data.live_scans.held],
      ["Consultas Live autorizadas", data.live_queries.authorized],
      ["Consultas Live incertas", data.live_queries.uncertain],
    ];
    for (const [key, name] of [["daily", "Dia UTC"], ["manual_live", "Evento manual Live"]]) {
      const pool = data.balances[key];
      for (const [field, label] of [
        ["limit_usd", "limite"], ["available_usd", "disponível"],
        ["reserved_usd", "reservado"], ["spent_usd", "consumido"],
      ]) rows.push([`${name} · ${label}`, amount(pool[field])]);
    }
    for (const [label, value] of rows) {
      const title = document.createElement("dt");
      const definition = document.createElement("dd");
      title.textContent = label;
      definition.textContent = value;
      financeBalances.append(title, definition);
    }
    financeStatus.textContent = data.control.enabled ? "Ledger habilitado" : "Ledger desabilitado";
  } catch (error) {
    financeStatus.textContent = error.message;
  }
}

financePanel.addEventListener("toggle", () => { if (financePanel.open) loadFinance(); });
document.getElementById("finance-refresh").addEventListener("click", loadFinance);
logoutButton.addEventListener("click", () => {
  financePanel.open = false;
  financeBalances.replaceChildren();
  financeStatus.textContent = "";
});

const standardForm = document.getElementById("standard-batch");
const standardMode = document.getElementById("standard-modality");
const standardCsv = document.getElementById("standard-csv");
const standardStatus = document.getElementById("standard-status");
const standardProgress = document.getElementById("standard-progress");
const standardCompanies = document.getElementById("standard-companies");
const standardKeywords = document.getElementById("standard-keywords");
const standardGrid = document.getElementById("standard-grid");
const standardSpacing = document.getElementById("standard-spacing");
const standardHistory = document.getElementById("standard-history");
const standardHeatmap = document.getElementById("standard-heatmap");
const manualHeaders = mainResearchView
  ? { "X-GeoGrid-Manual": "1", "X-GeoGrid-Main": "1" }
  : { "X-GeoGrid-Manual": "1" };
const standardConfirm = document.getElementById("standard-confirm");
const standardRefresh = document.getElementById("standard-refresh");
const standardPath = "/api/commercial/admin/standard-scans";
const standardStorage = "geogrid.standard-batch";
let mainContext;

function applyMainContext() {
  if (!mainContext || !authenticatedOperator ||
      JSON.parse(sessionStorage.getItem(standardStorageKey()) || "null")?.batch_id === null) return;
  standardCompanies.value = String(mainContext.businessId || "");
  if (!standardCompanies.value) standardCompanies.value = "";
  standardKeywords.value = mainContext.keywords.join(" | ");
  resetStandardQuote();
}

if (mainResearchView) {
  window.addEventListener("message", (event) => {
    if (event.origin !== location.origin || event.source !== window.parent ||
        event.data?.type !== "geogrid-research-context") return;
    mainContext = event.data;
    applyMainContext();
  });
}
let proposedStandard;
let standardSubmitting = false;

function standardStorageKey() {
  return mainResearchView ? `${standardStorage}.3x3.${authenticatedOperator}` : standardStorage;
}

if (mainResearchView) {
  document.querySelector(".standard-3x3-label").hidden = false;
  standardForm.closest("details").open = true;
}

function resetStandardQuote() {
  document.getElementById("standard-plan").hidden = true;
  proposedStandard = undefined;
  standardConfirm.disabled = true;
}

async function loadStandardCompanies(selected) {
  const operator = authenticatedOperator;
  const companies = await requestJson("/api/businesses");
  if (mainResearchView && authenticatedOperator !== operator) return;
  const placeholder = mainResearchView ? [new Option("Selecione uma empresa", "")] : [];
  standardCompanies.replaceChildren(...placeholder, ...companies.map((company) => new Option(company.name, company.id)));
  if (selected) standardCompanies.value = String(selected);
}

async function loadStandardHistory(selected) {
  const operator = authenticatedOperator;
  const { batches } = await requestJson(standardPath);
  if (mainResearchView && authenticatedOperator !== operator) return;
  standardHistory.replaceChildren(new Option("Selecione um lote", ""), ...batches.map((batch) =>
    new Option(`${new Date(batch.created_at).toLocaleString("pt-BR")} · ${batch.batch_id}`, batch.batch_id)
  ));
  if (selected) standardHistory.value = selected;
}

async function restoreMainResearch(operatorId) {
  try {
    const pending = JSON.parse(sessionStorage.getItem(standardStorageKey()) || "null");
    const proposal = pending && !pending.batch_id ? JSON.parse(pending.body) : null;
    const company = proposal?.companies?.[0];
    await Promise.all([loadStandardCompanies(company?.business_id), loadStandardHistory(pending?.batch_id)]);
    if (authenticatedOperator !== operatorId) return;
    standardRefresh.disabled = !standardHistory.value;
    if (standardHistory.value) await refreshStandard();
    if (!company) applyMainContext();
    if (company && standardCompanies.value) {
      standardKeywords.value = company.keywords.join(" | ");
      standardSpacing.value = company.spacing_km;
      proposedStandard = proposal;
      standardConfirm.disabled = false;
      standardStatus.textContent = `Envio sem confirmação. Recupere-o com o mesmo custo aprovado (US$ ${proposal.approved_total_usd}).`;
    }
  } catch (error) {
    if (authenticatedOperator === operatorId) standardStatus.textContent = error.message;
  }
}

standardForm.closest("details").addEventListener("toggle", async (event) => {
  if (mainResearchView || !event.currentTarget.open) return;
  try {
    const pending = JSON.parse(sessionStorage.getItem(standardStorageKey()) || "null");
    await Promise.all([loadStandardCompanies(), loadStandardHistory(pending?.batch_id)]);
    standardRefresh.disabled = !standardHistory.value;
  } catch (error) {
    standardStatus.textContent = error.message;
  }
});

document.getElementById("standard-new-business").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const name = document.getElementById("standard-new-name").value.trim();
  const latitude = document.getElementById("standard-new-lat").value;
  const longitude = document.getElementById("standard-new-lng").value;
  if (!name || !latitude || !longitude) {
    standardStatus.textContent = "Informe o nome e as duas coordenadas.";
    return;
  }
  button.disabled = true;
  try {
    const company = await requestJson(`${standardPath}/businesses`, {
      method: "POST", headers: manualHeaders,
      body: JSON.stringify({ name, lat: Number(latitude), lng: Number(longitude) }),
    });
    await loadStandardCompanies(company.id);
    resetStandardQuote();
    standardStatus.textContent = "Empresa cadastrada.";
  } catch (error) {
    standardStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

const standardDepth = document.getElementById("standard-depth");
const planningOnly = document.getElementById("standard-planning-only");

document.getElementById("standard-plan-add").addEventListener("click", () => {
  const business = Number(standardCompanies.value);
  const keywords = standardKeywords.value.split("|").map((word) => word.trim()).filter(Boolean);
  const spacing = Number(standardSpacing.value);
  if (!business || !keywords.length || !Number.isFinite(spacing) || spacing <= 0) {
    standardStatus.textContent = "Selecione empresa, palavras-chave e espaçamento para adicionar ao plano.";
    return;
  }
  const cells = [business, keywords.join("|"), standardGrid.value, spacing];
  const row = cells.map((value) => `"${String(value).replaceAll('"', '""')}"`).join(",");
  const csv = standardCsv.value.trim() || "business_id,keywords,grid_size,spacing_km";
  standardCsv.value = `${csv}\n${row}`;
  planningOnly.checked = true;
  resetStandardQuote();
  standardStatus.textContent = "Empresa adicionada. Calcule a estimativa para revisar o plano.";
});

function standardPayload() {
  const depth = standardDepth.value === "100" ? { prospecting_depth: 100 } : {};
  if (!mainResearchView && standardCsv.value.trim()) {
    return { ...depth, modality: standardMode.value, csv_text: standardCsv.value };
  }
  return { ...depth, modality: mainResearchView ? "normal" : standardMode.value, companies: [{
    business_id: Number(standardCompanies.value),
    keywords: standardKeywords.value.split("|").map((word) => word.trim()).filter(Boolean),
    grid_size: mainResearchView ? 3 : Number(standardGrid.value),
    spacing_km: Number(standardSpacing.value),
  }] };
}

standardMode.addEventListener("change", async () => {
  resetStandardQuote();
  const isLive = standardMode.value === "live";
  document.getElementById("standard-fields").hidden = isLive;
  document.getElementById("manual-live-link").hidden = !isLive;
  if (!isLive) {
    standardStatus.textContent = "";
    return;
  }
  standardStatus.textContent = "Consultando a tarifa Live…";
  try {
    const data = await requestJson("/api/commercial/admin/finance");
    if (standardMode.value !== "live") return;
    const price = data.control.estimated_live_task_cost_usd;
    standardStatus.textContent = price == null
      ? "Tarifa Live indisponível."
      : `Reserva Live estimada: US$ ${price} por ponto. O painel Live mantém autorização e orçamento próprios.`;
  } catch (error) {
    if (standardMode.value === "live") standardStatus.textContent = error.message;
  }
});
for (const field of [standardCsv, standardCompanies, standardKeywords, standardGrid, standardSpacing, standardDepth, planningOnly]) {
  field.addEventListener("input", resetStandardQuote);
}
document.getElementById("standard-csv-file").addEventListener("change", async (event) => {
  resetStandardQuote();
  const file = event.target.files[0];
  if (!file || file.size > 24000) {
    standardStatus.textContent = "Selecione um arquivo CSV de até 24 KB.";
    return;
  }
  standardCsv.value = await file.text();
});

standardForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  resetStandardQuote();
  const payload = standardPayload();
  try {
    const quote = await requestJson(`${standardPath}/quote`, {
      method: "POST", headers: manualHeaders, body: JSON.stringify(payload),
    });
    if (JSON.stringify(payload) !== JSON.stringify(standardPayload())) return;
    const cost = quote.total_usd == null ? "indisponível" : `US$ ${quote.total_usd}`;
    const displayCost = quote.total_usd == null ? cost : `US$ ${Number(quote.total_usd).toLocaleString("pt-BR", {
      minimumFractionDigits: 4, maximumFractionDigits: 6,
    })}`;
    standardStatus.textContent = `${quote.researches} ${quote.researches === 1 ? "pesquisa" : "pesquisas"} · ${quote.queries} consultas · estimativa ${displayCost}.`;
    const plan = document.getElementById("standard-plan");
    plan.replaceChildren(...(quote.research_plan ?? []).map((research) => {
      const item = document.createElement("li");
      item.textContent = `${research.business_name} · ${research.keyword} · ${research.spacing_km} km · ${research.queries} pontos · ${research.estimated_usd == null ? "Custo indisponível" : "US$ " + Number(research.estimated_usd).toLocaleString("pt-BR", { minimumFractionDigits: 4, maximumFractionDigits: 6 })}`;
      return item;
    }));
    plan.hidden = !plan.childElementCount;
    const budget = quote.available_budget;
    if (budget) {
      const usd = (value) => value == null ? "indisponível" : Number(value).toLocaleString("pt-BR", {
        style: "currency", currency: "USD", minimumFractionDigits: 3, maximumFractionDigits: 6,
      });
      standardStatus.textContent += ` Saldo diário ${usd(budget.daily_free)} de ${usd(budget.daily_cap)}. Saldo do evento ${usd(budget.event_free)} de ${usd(budget.event_cap)}.`;
    }
    if (quote.enabled && payload.csv_text && planningOnly.checked) {
      standardStatus.textContent += " Prévia de planejamento.";
    } else if (quote.enabled) {
      proposedStandard = { ...payload, approved_total_usd: quote.total_usd };
      standardConfirm.disabled = false;
    } else {
      const capacityBlocked = quote.max_pending_tasks !== null && quote.required_capacity > quote.max_pending_tasks;
      standardStatus.textContent += capacityBlocked
        ? ` Esta grade precisa de ${quote.required_capacity} vagas por pesquisa. A fila tem limite de ${quote.max_pending_tasks}.`
        : ` ${quote.blocked_reason || "Modalidade indisponível no momento."}`;
    }
  } catch (error) {
    standardStatus.textContent = error.message;
  }
});

async function showStandardHeatmap(path) {
  try {
    const scan = await requestJson(path);
    const grid = document.createElement("div");
    grid.className = "standard-heatmap";
    grid.style.gridTemplateColumns = `repeat(${scan.grid_size}, minmax(0, 1fr))`;
    const positions = new Map(scan.points.map((point) => [point.row * scan.grid_size + point.col, point]));
    for (let index = 0; index < scan.total; index++) {
      const point = positions.get(index);
      const cell = document.createElement("span");
      const rank = point?.rank;
      const ranked = Number.isInteger(rank) && rank > 0 && rank <= 20;
      cell.textContent = ranked ? String(rank) : ["error", "failed"].includes(point?.status) ? "Erro" :
        point?.status === "no_results" ? "Sem resultado" :
        point?.status === "ok" ? "Fora do Top 20" : "Pendente";
      cell.dataset.rank = ranked ? (rank <= 3 ? "top" : rank <= 10 ? "mid" : "low") :
        point?.status === "ok" ? "outside" : "none";
      cell.title = `Linha ${Math.floor(index / scan.grid_size) + 1}, coluna ${index % scan.grid_size + 1}`;
      grid.append(cell);
    }
    const title = document.createElement("h3");
    title.textContent = scan.keyword;
    standardHeatmap.replaceChildren(title, grid);
  } catch (error) {
    standardStatus.textContent = error.message;
  }
}

async function refreshStandard() {
  try {
    const batchId = standardHistory.value;
    if (!batchId) return;
    const result = await requestJson(`${standardPath}/${batchId}`);
    if (standardHistory.value !== batchId) return;
    const rows = result.researches.map((research) => {
      const item = document.createElement("li");
      item.textContent = `${research.company_name} · ${research.keyword} · ${research.status} · ${research.completed_points}/${research.total_points} `;
      if (research.scan_id) {
        const path = `${standardPath}/${batchId}/researches/${research.request_id}`;
        const view = document.createElement("button");
        view.type = "button";
        view.textContent = "Ver grade";
        view.addEventListener("click", () => showStandardHeatmap(path));
        item.append(view);
        if (["done", "partial"].includes(research.status)) {
          const report = document.createElement("a");
          report.href = `${path}/pdf`;
          report.dataset.downloadReport = "";
          report.textContent = " PDF";
          item.append(report);
        }
      }
      return item;
    });
    const completed = new Map();
    for (const research of result.researches) {
      const group = completed.get(research.manual_business_id) || [];
      group.push(research);
      completed.set(research.manual_business_id, group);
    }
    for (const [business, group] of completed) {
      if (group.length < 3 || group.some((research) => research.status !== "done")) continue;
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = `${standardPath}/${batchId}/companies/${business}/pdf`;
          link.dataset.downloadReport = "";
      link.textContent = `PDF consolidado · ${group[0].company_name}`;
      item.append(link);
      rows.push(item);
    }
    standardProgress.replaceChildren(...rows);
    standardStatus.textContent = `Lote ${result.batch_id}`;
  } catch (error) {
    standardStatus.textContent = error.message;
  }
}

standardConfirm.addEventListener("click", async () => {
  if (!proposedStandard || standardSubmitting) return;
  const body = JSON.stringify(proposedStandard);
  const storageKey = standardStorageKey();
  let awaitingResponse = false;
  standardSubmitting = true;
  standardConfirm.disabled = true;
  try {
    const previous = JSON.parse(sessionStorage.getItem(storageKey) || "null");
    if (previous && !previous.batch_id && previous.body !== body) {
      throw new Error("Existe um envio pendente. Reenvie o mesmo lote para recuperar o identificador.");
    }
    const replay = previous?.body === body && (!mainResearchView || !previous.batch_id);
    const key = replay ? previous.key : crypto.randomUUID();
    sessionStorage.setItem(storageKey, JSON.stringify({ body, key, batch_id: replay ? previous.batch_id : null }));
    awaitingResponse = true;
    const result = await requestJson(standardPath, {
      method: "POST", body, headers: { ...manualHeaders, "Idempotency-Key": key },
    });
    awaitingResponse = false;
    sessionStorage.setItem(storageKey, JSON.stringify({ body, key, batch_id: result.batch_id }));
    resetStandardQuote();
    await loadStandardHistory(result.batch_id);
    standardRefresh.disabled = false;
    await refreshStandard();
  } catch (error) {
    if (mainResearchView && awaitingResponse && [400, 403, 409, 422, 429].includes(error.status)) {
      sessionStorage.removeItem(storageKey);
      resetStandardQuote();
    }
    standardStatus.textContent = mainResearchView && awaitingResponse && error instanceof TypeError
      ? "Envio sem confirmação. Tente recuperar com a mesma chave."
      : error.message;
    standardConfirm.disabled = !proposedStandard;
  } finally {
    standardSubmitting = false;
  }
});
standardProgress.addEventListener("click", async (event) => {
  const link = event.target.closest("a[data-download-report]");
  if (!link) return;
  event.preventDefault();
  if (link.getAttribute("aria-busy") === "true") return;
  link.setAttribute("aria-busy", "true");
  const label = link.textContent;
  link.textContent = "Gerando PDF…";
  try {
    const response = await fetch(link.href, { credentials: "same-origin", cache: "no-store" });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      const retry = response.headers.get("Retry-After");
      const message = typeof body.detail === "string" ? body.detail : "Não foi possível gerar o PDF.";
      throw new Error(retry ? `${message} Aguarde ${retry} segundos.` : message);
    }
    if (!response.headers.get("Content-Type")?.startsWith("application/pdf")) {
      throw new Error("O servidor não retornou um PDF.");
    }
    const file = URL.createObjectURL(await response.blob());
    const download = document.createElement("a");
    download.href = file;
    download.download = "smart-grid-zuri.pdf";
    download.click();
    setTimeout(() => URL.revokeObjectURL(file), 10000);
    standardStatus.textContent = "PDF gerado.";
  } catch (error) {
    standardStatus.textContent = error.message;
  } finally {
    link.textContent = label;
    link.removeAttribute("aria-busy");
  }
});
standardRefresh.addEventListener("click", refreshStandard);
standardHistory.addEventListener("change", () => {
  standardProgress.replaceChildren();
  standardHeatmap.replaceChildren();
  standardRefresh.disabled = !standardHistory.value;
  if (standardHistory.value) refreshStandard();
});

const depthStatus = document.getElementById("live-depth-status");
const depthInput = document.getElementById("live-depth");
const depthPath = "/api/commercial/admin/prospects/live-depth";
function showDepth(config) {
  depthInput.value = config.depth;
  depthStatus.textContent = config.operator_id
    ? `Última alteração: ${config.operator_id} · ${new Date(config.changed_at).toLocaleString("pt-BR")}`
    : "Configuração padrão de 20 resultados.";
}
document.getElementById("prospect-settings").addEventListener("toggle", async (event) => {
  if (!event.currentTarget.open) return;
  try { showDepth(await requestJson(depthPath)); }
  catch (error) { depthStatus.textContent = error.message; }
});
document.getElementById("live-depth-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    showDepth(await requestJson(depthPath, {
      method: "PUT", body: JSON.stringify({ depth: Number(depthInput.value) }),
    }));
  } catch (error) { depthStatus.textContent = error.message; }
});
document.getElementById("prospect-reprocess").addEventListener("submit", async (event) => {
  event.preventDefault();
  const status = document.getElementById("prospect-reprocess-status");
  const id = document.getElementById("prospect-reprocess-id").value;
  const button = event.submitter;
  button.disabled = true;
  try {
    const dryRun = button.value !== "apply";
    const result = await requestJson(`/api/commercial/admin/prospects/reprocess/${encodeURIComponent(id)}?dry_run=${dryRun}`, {
      method: "POST", body: "{}",
    });
    if (dryRun) {
      status.textContent = `Prévia: ${result.distinct_candidate_keys} chaves de empresas · ${result.raw_candidates} ocorrências · ${result.with_phone} com telefone.`;
      return;
    }
    status.textContent = `Empresas encontradas: ${result.unique_candidates} · Novas observações: ${result.captured} · Conflitos: ${result.identity_conflicts}.`;
    if (activeKind === "prospects") await loadRecords();
  } catch (error) { status.textContent = error.message; }
  finally { button.disabled = false; }
});

const standardRecoverForm = document.getElementById("standard-recover");
const standardRecoverId = document.getElementById("standard-recover-id");
const standardRecoverApply = document.getElementById("standard-recover-apply");
let recoveryPreview = null;
standardRecoverId.addEventListener("input", () => {
  recoveryPreview = null;
  standardRecoverApply.disabled = true;
});
standardRecoverForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const status = document.getElementById("standard-recover-status");
  const id = standardRecoverId.value.trim();
  const dryRun = event.submitter.value !== "apply";
  if (!dryRun && recoveryPreview?.id !== id) return;
  try {
    event.submitter.disabled = true;
    const result = await requestJson(`${standardPath}/recover`, {
      method: "POST", headers: manualHeaders,
      body: JSON.stringify({ request_ids: [id], dry_run: dryRun,
        through_id: dryRun ? null : recoveryPreview.through_id }),
    });
    if (id !== standardRecoverId.value.trim()) return;
    const item = result.items[0];
    recoveryPreview = dryRun && item?.distinct_candidate_keys > 0 ? { id, through_id: result.through_id } : null;
    status.textContent = dryRun
      ? (item?.dry_run ? `${item.distinct_candidate_keys} chaves encontradas na prévia.` : "Nenhuma pesquisa elegível encontrada.")
      : `${item?.captured ?? 0} novas observações importadas.`;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    if (dryRun) event.submitter.disabled = false;
    standardRecoverApply.disabled = !recoveryPreview;
  }
});
if (location.hash === "#prospects") {
  const scanId = new URLSearchParams(location.search).get("scan_id");
  if (/^[1-9]\d*$/.test(scanId ?? "")) document.getElementById("candidate-scan-id").value = scanId;
  document.querySelector('[data-kind="prospects"]').click();
}
