const state = { file: null, result: null, config: null, knowledge: null };
const $ = (id) => document.getElementById(id);

const elements = {
  form: $("analysisForm"), pdfInput: $("pdfInput"), dropZone: $("dropZone"),
  dropTitle: $("dropTitle"), dropHint: $("dropHint"), fileCard: $("fileCard"),
  fileName: $("fileName"), fileSize: $("fileSize"), removeFile: $("removeFile"),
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
  forceRefresh: $("forceRefresh"), toast: $("toast")
};

document.addEventListener("DOMContentLoaded", init);

async function init() {
  bindEvents();
  try {
    const [config, knowledge] = await Promise.all([
      fetchJson("/api/config"), fetchJson("/api/knowledge")
    ]);
    state.config = config; state.knowledge = knowledge;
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
  document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => activateTab(tab.dataset.tab)));
}

function setFile(file) {
  if (!file) return;
  if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
    elements.formMessage.textContent = "请选择 PDF 格式的图纸。"; return;
  }
  clearResult();
  state.file = file; elements.formMessage.textContent = "";
  elements.fileName.textContent = file.name;
  elements.fileSize.textContent = formatBytes(file.size);
  elements.fileCard.classList.remove("hidden");
  elements.dropZone.classList.add("hidden");
  elements.submit.disabled = false;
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
  const data = new FormData();
  data.append("pdf", state.file);
  data.append("provider", new FormData(elements.form).get("provider"));
  data.append("force_refresh", elements.forceRefresh.checked ? "true" : "false");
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
  elements.submit.disabled = active || !state.file;
  elements.submit.classList.toggle("loading", active);
  elements.submit.querySelector(".button-label").textContent = active ? "推理执行中" : "开始推理";
  if (active) {
    elements.formMessage.textContent = ""; elements.empty.classList.add("hidden");
    elements.content.classList.add("hidden"); elements.actions.classList.add("hidden");
    elements.loading.classList.remove("hidden");
    const messages = ["渲染页面并提取文本层...", "检索回路类型与元器件样本...", "调用多模态模型进行属性抽取..."];
    let index = 0; elements.loadingText.textContent = messages[0];
    state.loadingTimer = setInterval(() => { index = Math.min(index + 1, messages.length - 1); elements.loadingText.textContent = messages[index]; }, 12000);
  } else if (state.loadingTimer) {
    clearInterval(state.loadingTimer); state.loadingTimer = null;
  }
}

function renderResult(result) {
  elements.loading.classList.add("hidden"); elements.empty.classList.add("hidden");
  elements.content.classList.remove("hidden"); elements.actions.classList.remove("hidden");
  elements.circuitType.textContent = result.circuit_type;
  elements.circuitConfidence.textContent = percent(result.circuit_confidence);
  const matched = result.attributes.filter((item) => ["matched", "normalized"].includes(item.status)).length;
  const missing = result.attributes.filter((item) => item.status === "missing").length;
  elements.attributeTotal.textContent = result.attributes.length;
  elements.attributeBreakdown.textContent = `${matched} 已识别 · ${missing} 未提供`;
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
  elements.visibleCount.textContent = `${items.length} / ${state.result.attributes.length}`;
  elements.list.innerHTML = items.map((item) => {
    const evidence = item.evidence?.length
      ? item.evidence.map((entry) => `<p><strong>第 ${entry.page} 页</strong> ${escapeHtml(entry.text)}</p>`).join("")
      : `<p>${escapeHtml(item.notes || "无可定位证据")}</p>`;
    return `<article class="attribute-card">
      <div class="attribute-main">
        <div class="attribute-label"><strong>${escapeHtml(item.label)}</strong><code>${escapeHtml(item.code)}</code></div>
        <div class="attribute-value ${item.status}">${escapeHtml(item.value)}</div>
        <div class="confidence-badge ${item.confidence < .7 ? "low" : ""}">${percent(item.confidence)}</div>
      </div>
      <div class="evidence"><strong>识别依据</strong>${evidence}</div>
    </article>`;
  }).join("") || `<div class="empty-state"><p>没有符合筛选条件的属性。</p></div>`;
}

function renderFacts(result) {
  const entries = Object.entries(result.extracted_facts || {});
  const components = result.detected_components || [];
  const componentCards = components.map((item) => `<article class="fact-card detected-component">
    <span>${escapeHtml(item.component_type || "图形 / 元器件")}</span>
    <strong>${escapeHtml(item.label || "未命名")}</strong>
    <small>第 ${Number(item.page) || 1} 页 · ${percent(item.confidence)}</small>
    <p>${escapeHtml(item.evidence || "视觉匹配知识库参考图片")}</p>
  </article>`).join("");
  const factCards = entries.map(([key, value]) =>
    `<article class="fact-card"><span>${escapeHtml(key)}</span><strong>${escapeHtml(formatFactValue(value))}</strong></article>`
  ).join("");
  elements.facts.innerHTML = components.length || entries.length
    ? `${components.length ? `<h3 class="facts-title">识别到的图形 / 元器件</h3>${componentCards}` : ""}${entries.length ? `<h3 class="facts-title">其他信息</h3>${factCards}` : ""}`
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
  link.download = `${state.result.document.replace(/\.pdf$/i, "")}-result.json`; link.click();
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
function formatFactValue(value) { return typeof value === "string" ? value : JSON.stringify(value); }
function formatBytes(value) { if (value < 1024) return `${value} B`; if (value < 1048576) return `${(value / 1024).toFixed(1)} KB`; return `${(value / 1048576).toFixed(1)} MB`; }
function escapeHtml(value) { return String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" }[char])); }
