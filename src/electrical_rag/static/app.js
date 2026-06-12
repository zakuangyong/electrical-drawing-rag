const state = { file: null, result: null, config: null, knowledge: null, skills: null };
const $ = (id) => document.getElementById(id);

const elements = {
  form: $("analysisForm"), pdfInput: $("pdfInput"), dropZone: $("dropZone"),
  dropTitle: $("dropTitle"), dropHint: $("dropHint"), fileCard: $("fileCard"),
  fileName: $("fileName"), fileSize: $("fileSize"), fileIcon: $("fileIcon"),
  removeFile: $("removeFile"),
  submit: $("submitButton"), reset: $("resetButton"), formMessage: $("formMessage"),
  status: $("systemStatus"), modelName: $("modelName"), knowledgeSummary: $("knowledgeSummary"),
  componentCount: $("componentCount"), empty: $("emptyState"), loading: $("loadingState"),
  loadingText: $("loadingText"), content: $("resultContent"), actions: $("resultActions"),
  circuitType: $("circuitType"), circuitConfidence: $("circuitConfidence"),
  attributeTotal: $("attributeTotal"), attributeBreakdown: $("attributeBreakdown"),
  elapsedTime: $("elapsedTime"), providerName: $("providerName"),
  list: $("attributeList"), filter: $("attributeFilter"), visibleCount: $("visibleCount"),
  facts: $("factsGrid"), warningBox: $("warningBox"), warningList: $("warningList"),
  json: $("jsonOutput"), copy: $("copyButton"), download: $("downloadButton"),
  forceRefresh: $("forceRefresh"), toast: $("toast"),
  skillPresets: $("skillPresets"), skillOptions: $("skillOptions")
};

document.addEventListener("DOMContentLoaded", init);

async function init() {
  bindEvents();
  try {
    const [config, knowledge, skills] = await Promise.all([
      fetchJson("/api/config"), fetchJson("/api/knowledge"), fetchJson("/api/skills")
    ]);
    state.config = config; state.knowledge = knowledge; state.skills = skills;
    renderSkillControls(skills);
    elements.status.classList.add("online");
    elements.status.querySelector("span:last-child").textContent = "推理服务在线";
    elements.modelName.textContent = config.model || "离线规则";
    elements.knowledgeSummary.textContent = `${knowledge.circuit_count} 类 / ${knowledge.attribute_count} 属性`;
    elements.componentCount.textContent = `${knowledge.component_count} 张`;
    if (!config.api_key_configured) {
      elements.formMessage.textContent = "未检测到模型密钥，可选择离线规则运行。";
    }
  } catch (error) {
    elements.status.classList.add("error");
    elements.status.querySelector("span:last-child").textContent = "服务连接失败";
    elements.formMessage.textContent = error.message;
  }
}

function bindEvents() {
  elements.pdfInput.addEventListener("change", () => setFile(elements.pdfInput.files[0]));
  ["dragenter", "dragover"].forEach((name) => elements.dropZone.addEventListener(name, (event) => {
    event.preventDefault(); elements.dropZone.classList.add("dragging");
  }));
  ["dragleave", "drop"].forEach((name) => elements.dropZone.addEventListener(name, (event) => {
    event.preventDefault(); elements.dropZone.classList.remove("dragging");
  }));
  elements.dropZone.addEventListener("drop", (event) => setFile(event.dataTransfer.files[0]));
  elements.removeFile.addEventListener("click", clearFile);
  elements.reset.addEventListener("click", resetAll);
  elements.form.addEventListener("submit", runAnalysis);
  elements.filter.addEventListener("input", renderAttributes);
  elements.copy.addEventListener("click", copyJson);
  elements.download.addEventListener("click", downloadJson);
  elements.skillPresets.addEventListener("click", handleSkillPreset);
  elements.skillOptions.addEventListener("change", updateSkillPresetState);
  document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => activateTab(tab.dataset.tab)));
}

function renderSkillControls(catalog) {
  elements.skillPresets.innerHTML = catalog.presets.map((preset) =>
    `<button class="preset-button" type="button" data-skills="${escapeHtml(preset.skills.join(","))}">${escapeHtml(preset.name)}</button>`
  ).join("");
  const defaults = new Set(catalog.default_skills || []);
  elements.skillOptions.innerHTML = catalog.skills.map((skill) =>
    `<label class="skill-card">
      <input type="checkbox" name="selected_skill" value="${escapeHtml(skill.id)}" ${defaults.has(skill.id) ? "checked" : ""} />
      <span class="skill-card-copy">
        <strong>${escapeHtml(skill.name)}</strong>
        <small>${escapeHtml(skill.description)}</small>
      </span>
      <span class="skill-call-count">${Number(skill.model_calls) ? `${Number(skill.model_calls)} 次模型` : "规则执行"}</span>
    </label>`
  ).join("");
  updateSkillPresetState();
}

function handleSkillPreset(event) {
  const button = event.target.closest("[data-skills]");
  if (!button) return;
  const selected = new Set(button.dataset.skills.split(",").filter(Boolean));
  elements.skillOptions.querySelectorAll('input[name="selected_skill"]').forEach((input) => {
    input.checked = selected.has(input.value);
  });
  updateSkillPresetState();
}

function selectedSkills() {
  return [...elements.skillOptions.querySelectorAll('input[name="selected_skill"]:checked')].map((input) => input.value);
}

function updateSkillPresetState() {
  const selected = selectedSkills().sort().join(",");
  elements.skillPresets.querySelectorAll("[data-skills]").forEach((button) => {
    button.classList.toggle("active", button.dataset.skills.split(",").sort().join(",") === selected);
  });
  elements.submit.disabled = !state.file || selectedSkills().length === 0;
  elements.formMessage.textContent = selectedSkills().length ? "" : "请至少选择一个 Skill。";
}

function setFile(file) {
  if (!file) return;
  const extension = file.name.toLowerCase().split(".").pop();
  if (!["pdf", "png"].includes(extension)) {
    elements.formMessage.textContent = "请选择 PDF 或 PNG 格式的图纸。"; return;
  }
  clearResult();
  state.file = file; elements.formMessage.textContent = "";
  elements.fileName.textContent = file.name;
  elements.fileSize.textContent = formatBytes(file.size);
  elements.fileIcon.textContent = extension.toUpperCase();
  elements.fileCard.classList.remove("hidden");
  elements.dropZone.classList.add("hidden");
  elements.submit.disabled = selectedSkills().length === 0;
}

function clearFile() {
  state.file = null; elements.pdfInput.value = "";
  elements.fileCard.classList.add("hidden"); elements.dropZone.classList.remove("hidden");
  elements.submit.disabled = true;
}

function resetAll() {
  clearFile(); clearResult(); elements.formMessage.textContent = "";
  elements.filter.value = ""; activateTab("attributes");
}

function clearResult() {
  state.result = null;
  elements.content.classList.add("hidden"); elements.loading.classList.add("hidden");
  elements.actions.classList.add("hidden"); elements.empty.classList.remove("hidden");
  elements.json.textContent = "";
}

async function runAnalysis(event) {
  event.preventDefault();
  if (!state.file) return;
  setLoading(true);
  const skills = selectedSkills();
  if (!skills.length) {
    elements.formMessage.textContent = "请至少选择一个 Skill。";
    setLoading(false);
    return;
  }
  const data = new FormData();
  data.append("drawing", state.file);
  data.append("provider", new FormData(elements.form).get("provider"));
  data.append("force_refresh", elements.forceRefresh.checked ? "true" : "false");
  data.append("selected_skills", JSON.stringify(skills));
  try {
    const response = await fetch("/analyze", { method: "POST", body: data });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || `请求失败 (${response.status})`);
    state.result = payload; renderResult(payload);
  } catch (error) {
    elements.formMessage.textContent = error.message;
    elements.loading.classList.add("hidden"); elements.empty.classList.remove("hidden");
  } finally {
    setLoading(false);
  }
}

function setLoading(active) {
  elements.submit.disabled = active || !state.file || selectedSkills().length === 0;
  elements.submit.classList.toggle("loading", active);
  elements.submit.querySelector(".button-label").textContent = active ? "推理执行中" : "开始推理";
  if (active) {
    elements.formMessage.textContent = ""; elements.empty.classList.add("hidden");
    elements.content.classList.add("hidden"); elements.actions.classList.add("hidden");
    elements.loading.classList.remove("hidden");
    const messages = ["解析图纸并提取文本层...", "检索回路类型与元器件样本...", "调用多模态模型进行属性抽取..."];
    let index = 0; elements.loadingText.textContent = messages[0];
    state.loadingTimer = setInterval(() => { index = Math.min(index + 1, messages.length - 1); elements.loadingText.textContent = messages[index]; }, 12000);
  } else if (state.loadingTimer) {
    clearInterval(state.loadingTimer); state.loadingTimer = null;
  }
}

function renderResult(result) {
  elements.loading.classList.add("hidden"); elements.empty.classList.add("hidden");
  elements.content.classList.remove("hidden"); elements.actions.classList.remove("hidden");
  elements.circuitType.textContent = result.circuit_type || "未执行";
  elements.circuitConfidence.textContent = result.circuit_type ? percent(result.circuit_confidence) : "--";
  const matched = result.attributes.filter((item) => ["matched", "normalized", "raw"].includes(item.status)).length;
  const missing = result.attributes.filter((item) => item.status === "missing").length;
  elements.attributeTotal.textContent = result.attributes.length;
  elements.attributeBreakdown.textContent = result.attributes.length ? `${matched} 已识别 · ${missing} 未提供` : "本次未执行标签抽取";
  elements.elapsedTime.textContent = `${result.meta?.elapsed_seconds ?? "--"} s`;
  const meta = result.meta || {};
  if (meta.provider === "heuristic") {
    elements.providerName.textContent = "离线规则 · 未调用模型";
  } else if (meta.model_requests > 0) {
    elements.providerName.textContent = `${meta.model} · 调用 ${meta.model_requests} 次`;
  } else if (meta.cache_hits > 0) {
    elements.providerName.textContent = `${meta.model} · 模型缓存`;
  } else {
    elements.providerName.textContent = meta.model || "模型状态未知";
  }
  elements.json.textContent = JSON.stringify(result, null, 2);
  renderAttributes(); renderFacts(result);
}

function renderAttributes() {
  if (!state.result) return;
  const query = elements.filter.value.trim().toLowerCase();
  const items = state.result.attributes.filter((item) =>
    !query || `${item.label} ${item.value} ${item.code}`.toLowerCase().includes(query)
  );
  const showCircuitType = !query || `回路类型 ${state.result.circuit_type}`.toLowerCase().includes(query);
  const visibleRows = items.length + (showCircuitType ? 1 : 0);
  const totalRows = state.result.attributes.length + 1;
  elements.visibleCount.textContent = `${visibleRows} / ${totalRows}`;
  const circuitRow = showCircuitType
    ? `<tr>
        <td class="attribute-table-label">回路类型</td>
        <td class="attribute-table-value">${escapeHtml(state.result.circuit_type || "-")}</td>
      </tr>`
    : "";
  const attributeRows = items.map((item) => {
    return `<tr>
      <td class="attribute-table-label">${escapeHtml(item.label)}</td>
      <td class="attribute-table-value ${escapeHtml(item.status)}">
        <span>${escapeHtml(formatAttributeValue(item))}</span>
      </td>
    </tr>`;
  }).join("");
  elements.list.innerHTML = visibleRows
    ? `<div class="attribute-table-wrap">
        <table class="attribute-table">
          <colgroup><col class="label-column" /><col /></colgroup>
          <thead><tr><th scope="col">标签</th><th scope="col">标签值</th></tr></thead>
          <tbody>${circuitRow}${attributeRows}</tbody>
        </table>
      </div>`
    : `<div class="attribute-empty"><p>没有符合筛选条件的标签。</p></div>`;
}

function renderFacts(result) {
  const entries = Object.entries(result.extracted_facts || {});
  const components = result.detected_components || [];
  const corrections = result.label_corrections || [];
  const trace = result.skill_trace || [];
  const componentCards = components.map((item) => `<article class="fact-card detected-component">
    <span>${escapeHtml(item.component_type || "图形 / 元器件")}</span>
    <strong>${escapeHtml(item.label || "未命名")}</strong>
    <small>第 ${Number(item.page) || 1} 页 · ${percent(item.confidence)}</small>
    <p>${escapeHtml(item.evidence || "视觉匹配知识库参考图片")}</p>
  </article>`).join("");
  const factCards = entries.map(([key, value]) =>
    `<article class="fact-card"><span>${escapeHtml(key)}</span><strong>${escapeHtml(formatFactValue(value))}</strong></article>`
  ).join("");
  const correctionCards = corrections.map((item) => `<article class="fact-card correction-card">
    <span>${escapeHtml((item.changes || []).join(" + ") || "correction")}</span>
    <strong>${escapeHtml(item.corrected_label || item.original_label || "标签")}</strong>
    <p>${escapeHtml(item.original_label || "-")}：${escapeHtml(item.original_value || "-")} → ${escapeHtml(item.corrected_value || "-")}</p>
  </article>`).join("");
  const traceCards = trace.map((item) => `<article class="fact-card skill-trace-card">
    <span>${escapeHtml(item.status || "unknown")}</span>
    <strong>${escapeHtml(item.name || "skill")}</strong>
    <small>${Number(item.elapsed_ms || 0).toFixed(2)} ms</small>
  </article>`).join("");
  elements.facts.innerHTML = components.length || corrections.length || entries.length || trace.length
    ? `${components.length ? `<h3 class="facts-title">识别到的图形 / 元器件</h3>${componentCards}` : ""}${corrections.length ? `<h3 class="facts-title">标签纠错</h3>${correctionCards}` : ""}${entries.length ? `<h3 class="facts-title">其他信息</h3>${factCards}` : ""}${trace.length ? `<h3 class="facts-title">Skill 执行轨迹</h3>${traceCards}` : ""}`
    : `<p>没有识别到额外图形或补充信息。</p>`;
  const warnings = result.warnings || [];
  elements.warningBox.classList.toggle("hidden", !warnings.length);
  elements.warningList.innerHTML = warnings.map((warning) => `<li>${escapeHtml(warning)}</li>`).join("");
}

function activateTab(name) {
  document.querySelectorAll(".tab").forEach((tab) => tab.classList.toggle("active", tab.dataset.tab === name));
  ["attributes", "facts", "json"].forEach((tabName) => {
    $(`${tabName}Panel`).classList.toggle("hidden", tabName !== name);
  });
}

async function copyJson() {
  await navigator.clipboard.writeText(JSON.stringify(state.result, null, 2)); showToast("JSON 已复制");
}

function downloadJson() {
  const blob = new Blob([JSON.stringify(state.result, null, 2)], { type: "application/json;charset=utf-8" });
  const link = document.createElement("a"); link.href = URL.createObjectURL(blob);
  link.download = `${state.result.document.replace(/\.(pdf|png)$/i, "")}-result.json`; link.click();
  URL.revokeObjectURL(link.href); showToast("结果已下载");
}

async function fetchJson(url) {
  const response = await fetch(url); const payload = await response.json();
  if (!response.ok) throw new Error(payload.detail || `请求失败 (${response.status})`);
  return payload;
}

function showToast(message) {
  elements.toast.textContent = message; elements.toast.classList.add("show");
  clearTimeout(state.toastTimer); state.toastTimer = setTimeout(() => elements.toast.classList.remove("show"), 2600);
}
function percent(value) { return `${Math.round((Number(value) || 0) * 100)}%`; }
function formatAttributeValue(item) {
  const value = String(item.value || "").trim();
  if (item.status === "missing" || !value || value === "图纸未提供" || value === "未识别") return "-";
  const prefix = "属性值库未收录:";
  if (value.startsWith(prefix)) return `${value.slice(prefix.length).trim()}（属性值库未收录）`;
  return value;
}
function formatFactValue(value) { return typeof value === "string" ? value : JSON.stringify(value); }
function formatBytes(value) { if (value < 1024) return `${value} B`; if (value < 1048576) return `${(value / 1024).toFixed(1)} KB`; return `${(value / 1048576).toFixed(1)} MB`; }
function escapeHtml(value) { return String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" }[char])); }
