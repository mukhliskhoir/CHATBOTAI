const state = {
    categories: [],
    sources: [],
    currentView: "dashboard",
    chat: {days: 7, mask: true, cursor: null, pageStack: [], history: [], total: 0},
};

const viewMeta = {
    dashboard: ["Dashboard", "Ringkasan Knowledge Base AI RAG RSMS."],
    documents: ["Dokumen", "Kelola dokumen Knowledge Base."],
    "add-text": ["Tambah Teks", "Tambahkan knowledge manual melalui teks."],
    "upload-pdf": ["Upload PDF", "Unggah PDF digital dan ekstrak text layer."],
    "import-excel": ["Import Excel", "Import FAQ terstruktur: satu baris menjadi satu informasi KB."],
    categories: ["Kategori", "Kelola kategori Knowledge Base."],
    sources: ["Sumber", "Kelola sumber Knowledge Base."],
    ingestions: ["Status Ingestion", "Pantau status proses dokumen."],
    chat: ["Riwayat Chat", "Analitik dan riwayat pertanyaan pengunjung chatbot AI DARA."],
};

async function api(url, options = {}) {
    const response = await fetch(url, options);
    let payload = null;
    try {
        payload = await response.json();
    } catch (_) {
        payload = null;
    }

    if (response.status === 401) {
        window.location.href = "/admin/login";
        throw new Error("Sesi admin telah berakhir.");
    }

    if (!response.ok) {
        const detail = payload?.detail || `HTTP ${response.status}`;
        throw new Error(detail);
    }
    return payload;
}

function showAlert(message, type = "success") {
    const container = document.getElementById("alert-container");
    container.innerHTML = `<div class="alert alert-${type}">${escapeHtml(String(message))}</div>`;
    window.setTimeout(() => { container.innerHTML = ""; }, 5000);
}

function escapeHtml(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

function dateText(value) {
    if (!value) return "-";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return escapeHtml(value);
    return date.toLocaleString("id-ID");
}

function activeBadge(active) {
    return active
        ? `<span class="badge badge-green">Aktif</span>`
        : `<span class="badge badge-gray">Nonaktif</span>`;
}

function ingestionBadge(status) {
    const map = {
        COMPLETED: "badge-green",
        FAILED: "badge-red",
        UPLOADED: "badge-blue",
        PROCESSING: "badge-yellow",
        EXTRACTING: "badge-yellow",
        CHUNKING: "badge-yellow",
        EMBEDDING: "badge-yellow",
    };
    return `<span class="badge ${map[status] || "badge-gray"}">${escapeHtml(status)}</span>`;
}

async function loadReferenceData() {
    const [categories, sources] = await Promise.all([
        api("/api/admin/categories"),
        api("/api/admin/sources"),
    ]);
    state.categories = categories;
    state.sources = sources;
    fillCategorySelects();
}

function fillCategorySelects() {
    const activeCategories = state.categories.filter(x => x.is_active);
    const options = activeCategories
        .map(x => `<option value="${x.category_id}">${escapeHtml(x.category_name)}</option>`)
        .join("");

    ["text-category", "pdf-category"].forEach(id => {
        const select = document.getElementById(id);
        if (select) select.innerHTML = options;
    });

    const documentFilter = document.getElementById("document-category-filter");
    if (documentFilter) documentFilter.innerHTML =
        `<option value="">Semua kategori</option>` + activeCategories
            .map(x => `<option value="${x.category_id}">${escapeHtml(x.category_name)}</option>`)
            .join("");
}

async function loadDashboard() {
    const data = await api("/api/admin/dashboard");
    const cards = [
        ["Total Dokumen", data.documents_total],
        ["Dokumen Aktif", data.documents_active],
        ["Total Chunk", data.chunks_total],
        ["Kategori Aktif", data.categories_active],
        ["Sumber Aktif", data.sources_active],
        ["Ingestion Pending", data.ingestion_pending],
        ["Ingestion Gagal", data.ingestion_failed],
    ];

    document.getElementById("dashboard-cards").innerHTML = cards
        .map(([label, value]) => `
            <article class="card">
                <div class="label">${escapeHtml(label)}</div>
                <div class="value">${escapeHtml(value ?? 0)}</div>
            </article>
        `).join("");
}

async function loadDocuments() {
    const search = document.getElementById("document-search").value.trim();
    const category = document.getElementById("document-category-filter").value;
    const active = document.getElementById("document-active-filter").value;

    const params = new URLSearchParams();
    if (search) params.set("search", search);
    if (category) params.set("category_id", category);
    if (active) params.set("is_active", active);

    const rows = await api(`/api/admin/documents?${params.toString()}`);
    document.getElementById("documents-table").innerHTML = rows.map(row => `
        <tr>
            <td>${row.document_id}</td>
            <td><strong>${escapeHtml(row.title)}</strong></td>
            <td>${escapeHtml(row.category_name || "-")}</td>
            <td>${escapeHtml(row.source_name || "-")}</td>
            <td>${row.chunk_count ?? 0}</td>
            <td>${activeBadge(row.is_active)}</td>
            <td>${dateText(row.created_at)}</td>
            <td>
                <div class="actions">
                    <button class="btn btn-secondary btn-small" onclick="viewDocument(${row.document_id})">Detail</button>
                    <button class="btn ${row.is_active ? "btn-danger" : "btn-success"} btn-small"
                        onclick="toggleDocument(${row.document_id}, ${!row.is_active})">
                        ${row.is_active ? "Nonaktifkan" : "Aktifkan"}
                    </button>
                </div>
            </td>
        </tr>
    `).join("") || `<tr><td colspan="8" class="muted">Belum ada dokumen.</td></tr>`;
}

async function viewDocument(id) {
    try {
        const row = await api(`/api/admin/documents/${id}`);
        document.getElementById("document-detail-title").textContent = row.title;
        document.getElementById("document-detail-content").textContent = row.raw_text;
        document.getElementById("document-dialog").showModal();
    } catch (err) {
        showAlert(err.message, "error");
    }
}

async function toggleDocument(id, active) {
    try {
        await api(`/api/admin/documents/${id}/active`, {
            method: "PATCH",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({is_active: active}),
        });
        showAlert(active ? "Dokumen diaktifkan." : "Dokumen dinonaktifkan.");
        await Promise.all([loadDocuments(), loadDashboard()]);
    } catch (err) {
        showAlert(err.message, "error");
    }
}

async function loadCategories() {
    const rows = await api("/api/admin/categories");
    state.categories = rows;
    fillCategorySelects();

    document.getElementById("categories-table").innerHTML = rows.map(row => `
        <tr>
            <td>${row.category_id}</td>
            <td>${escapeHtml(row.category_name)}</td>
            <td>${escapeHtml(row.category_code)}</td>
            <td>${row.sort_order}</td>
            <td>${activeBadge(row.is_active)}</td>
            <td>
                <button class="btn ${row.is_active ? "btn-danger" : "btn-success"} btn-small"
                    onclick="toggleCategory(${row.category_id}, ${!row.is_active})">
                    ${row.is_active ? "Nonaktifkan" : "Aktifkan"}
                </button>
            </td>
        </tr>
    `).join("");
}

async function toggleCategory(id, active) {
    try {
        await api(`/api/admin/categories/${id}/active`, {
            method: "PATCH",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({is_active: active}),
        });
        await loadCategories();
        showAlert("Status kategori diperbarui.");
    } catch (err) {
        showAlert(err.message, "error");
    }
}

async function loadSources() {
    const rows = await api("/api/admin/sources");
    state.sources = rows;

    document.getElementById("sources-table").innerHTML = rows.map(row => `
        <tr>
            <td>${row.source_id}</td>
            <td>${escapeHtml(row.source_name)}</td>
            <td><span class="badge badge-blue">${escapeHtml(row.source_type)}</span></td>
            <td>${escapeHtml(row.sync_mode || "-")}</td>
            <td>${activeBadge(row.is_active)}</td>
            <td>
                <button class="btn ${row.is_active ? "btn-danger" : "btn-success"} btn-small"
                    onclick="toggleSource(${row.source_id}, ${!row.is_active})">
                    ${row.is_active ? "Nonaktifkan" : "Aktifkan"}
                </button>
                ${row.source_type === "WEBSITE" ? `
                <button class="btn btn-primary btn-small"
                    onclick="syncSource(${row.source_id}, this)">
                    Sync Website
                </button>` : ""}
            </td>
        </tr>
    `).join("");
}

async function toggleSource(id, active) {
    try {
        await api(`/api/admin/sources/${id}/active`, {
            method: "PATCH",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({is_active: active}),
        });
        await loadSources();
        showAlert("Status sumber diperbarui.");
    } catch (err) {
        showAlert(err.message, "error");
    }
}

async function syncSource(id, btn) {
    if (!confirm("Sinkronisasi konten dari website ini ke Knowledge Base?")) return;
    const originalText = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Syncing...";
    try {
        const result = await api(`/api/admin/sources/${id}/sync`, {method: "POST"});
        if (result.status === "FAILED") {
            showAlert(result.message, "error");
        } else {
            showAlert(result.message || "Sinkronisasi berhasil.");
            // Reload sumber + dokumen + ingestion agar tabel ter-update
            await loadSources();
            await loadDocuments();
            await loadIngestions();
        }
    } catch (err) {
        showAlert(err.message, "error");
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
    }
}

async function loadIngestions() {
    const rows = await api("/api/admin/ingestions");
    document.getElementById("ingestions-table").innerHTML = rows.map(row => `
        <tr>
            <td>${row.ingestion_id}</td>
            <td>${escapeHtml(row.title || `#${row.document_id || "-"}`)}</td>
            <td>${escapeHtml(row.ingestion_type)}</td>
            <td>${ingestionBadge(row.status)}</td>
            <td>${row.progress_percent ?? 0}%</td>
            <td>${dateText(row.created_at)}</td>
            <td>${escapeHtml(row.error_message || "-")}</td>
        </tr>
    `).join("") || `<tr><td colspan="7" class="muted">Belum ada log ingestion.</td></tr>`;
}

// =========================
// Riwayat Chat (chat_audit_logs)
// =========================
const CHAT_KPI_LABELS = [
    ["messages", "Pesan (periode)"],
    ["messages_today", "Pesan Hari Ini"],
    ["sessions", "Sesi (estimasi)"],
    ["messages_per_session", "Pesan / Sesi"],
    ["failed", "Gagal Dijawab"],
    ["unanswered", "Tanpa Konteks KB"],
    ["emergency", "Darurat (EMERGENCY)"],
    ["unique_clients", "Klien Unik"],
];

function chatQuery(extra = {}) {
    const params = new URLSearchParams();
    params.set("days", state.chat.days);
    params.set("mask", state.chat.mask);
    Object.entries(extra).forEach(([key, value]) => {
        if (value !== "" && value !== null && value !== undefined && value !== false) {
            params.set(key, value === true ? "true" : value);
        }
    });
    return params;
}

function chatFilters() {
    return {
        keyword: document.getElementById("chat-keyword").value.trim(),
        intent: document.getElementById("chat-intent-filter").value,
        status: document.getElementById("chat-status-filter").value,
        unique_only: document.getElementById("chat-unique-only").checked,
    };
}

/* ---------- Grafik tren harian (SVG, tanpa library) ---------- */
function trendChart(containerId, legendId, daily) {
    const host = document.getElementById(containerId);
    if (!host) return;
    const legend = document.getElementById(legendId);
    const points = Array.isArray(daily) ? daily : [];
    if (!points.length) {
        host.innerHTML = `<p class="muted small">Belum ada data pada periode ini.</p>`;
        if (legend) legend.innerHTML = "";
        return;
    }

    const W = 760, H = 240;
    const pad = { top: 14, right: 14, bottom: 26, left: 38 };
    const innerW = W - pad.left - pad.right;
    const innerH = H - pad.top - pad.bottom;
    const maxCount = Math.max(1, ...points.map(p => Number(p.count) || 0));
    const maxFailed = Math.max(0, ...points.map(p => Number(p.failed) || 0));
    const scaleMax = Math.max(maxCount, 1);
    const stepX = points.length > 1 ? innerW / (points.length - 1) : 0;
    const x = (i) => pad.left + (points.length > 1 ? i * stepX : innerW / 2);
    const y = (v) => pad.top + innerH - (Number(v) / scaleMax) * innerH;

    const linePath = points.map((p, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(p.count).toFixed(1)}`).join(" ");
    const areaPath = `${linePath} L${x(points.length - 1).toFixed(1)},${pad.top + innerH} L${x(0).toFixed(1)},${pad.top + innerH} Z`;
    const failedPath = points.map((p, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(p.failed).toFixed(1)}`).join(" ");

    const gridCount = 4;
    const gridLines = Array.from({ length: gridCount + 1 }, (_, i) => {
        const value = Math.round((scaleMax / gridCount) * i);
        const gy = y(value).toFixed(1);
        return `<line x1="${pad.left}" y1="${gy}" x2="${W - pad.right}" y2="${gy}" class="tc-grid"/>
                <text x="${pad.left - 6}" y="${Number(gy) + 3}" class="tc-axis" text-anchor="end">${value}</text>`;
    }).join("");

    const labelEvery = Math.max(1, Math.ceil(points.length / 7));
    const xLabels = points.map((p, i) => {
        if (i % labelEvery !== 0 && i !== points.length - 1) return "";
        const [, mm, dd] = String(p.date).split("-");
        const anchor = i === 0 ? "start" : (i === points.length - 1 ? "end" : "middle");
        return `<text x="${x(i).toFixed(1)}" y="${H - 7}" class="tc-axis" text-anchor="${anchor}">${dd}/${mm}</text>`;
    }).join("");

    const dots = points.map((p, i) => `
        <circle cx="${x(i).toFixed(1)}" cy="${y(p.count).toFixed(1)}" r="2.6" class="tc-dot">
            <title>${escapeHtml(p.date)} — ${p.count} pesan, ${p.failed || 0} gagal</title>
        </circle>`).join("");

    // sorot hari dengan puncak
    const peakIndex = points.reduce((best, p, i) => (Number(p.count) > Number(points[best].count) ? i : best), 0);
    const peakMarker = `<circle cx="${x(peakIndex).toFixed(1)}" cy="${y(points[peakIndex].count).toFixed(1)}" r="5" class="tc-peak">
        <title>Puncak: ${escapeHtml(points[peakIndex].date)} — ${points[peakIndex].count} pesan</title></circle>`;

    host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="trend-svg" role="img"
            aria-label="Tren pertanyaan harian, puncak ${points[peakIndex].count} pesan pada ${escapeHtml(points[peakIndex].date)}">
        <defs>
            <linearGradient id="tcArea" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#4f8ef7" stop-opacity="0.38"/>
                <stop offset="100%" stop-color="#4f8ef7" stop-opacity="0.02"/>
            </linearGradient>
        </defs>
        ${gridLines}
        <path d="${areaPath}" fill="url(#tcArea)"/>
        <path d="${linePath}" class="tc-line"/>
        ${maxFailed > 0 ? `<path d="${failedPath}" class="tc-line-failed"/>` : ""}
        ${dots}${peakMarker}
        ${xLabels}
        <line x1="${pad.left}" y1="${pad.top + innerH}" x2="${W - pad.right}" y2="${pad.top + innerH}" class="tc-base"/>
    </svg>`;

    if (legend) {
        legend.innerHTML = `
            <span class="lg"><i class="sw sw-total"></i>Total pesan</span>
            <span class="lg"><i class="sw sw-failed"></i>Gagal dijawab</span>
            <span class="lg muted">Puncak ${escapeHtml(points[peakIndex].date)}: <strong>${points[peakIndex].count}</strong> pesan</span>`;
    }
}

/* ---------- Peta panas jam sibuk (WIB) ---------- */
function hourlyHeatmap(containerId, hourly, hourlyFailed) {
    const host = document.getElementById(containerId);
    if (!host) return;
    const hours = Array.isArray(hourly) ? hourly : [];
    if (hours.length !== 24) {
        host.innerHTML = `<p class="muted small">Belum ada data.</p>`;
        return;
    }
    const failed = Array.isArray(hourlyFailed) ? hourlyFailed : new Array(24).fill(0);
    const max = Math.max(1, ...hours);
    const total = hours.reduce((sum, v) => sum + (Number(v) || 0), 0) || 1;
    const workHours = hours.slice(7, 20).reduce((sum, v) => sum + (Number(v) || 0), 0);
    const workShare = Math.round((workHours / total) * 100);

    const cells = hours.map((count, hour) => {
        const value = Number(count) || 0;
        const ratio = value / max;
        // 5 tingkat intensitas -> mudah dibaca sekilas
        const level = value === 0 ? 0 : Math.min(5, Math.max(1, Math.ceil(ratio * 5)));
        const label = String(hour).padStart(2, "0");
        const title = `${label}:00 — ${value} pesan (${Math.round((value / total) * 100)}% dari periode)` +
            (failed[hour] ? `, ${failed[hour]} gagal` : "");
        const isPeak = value === max && value > 0;
        return `<div class="heat-cell heat-l${level}${isPeak ? " heat-peak" : ""}" title="${escapeHtml(title)}">
            <span class="heat-hour">${label}</span>
            <span class="heat-count">${value || "·"}</span>
        </div>`;
    }).join("");

    host.innerHTML = `
        <div class="heat-grid">${cells}</div>
        <div class="heat-foot">
            <span class="muted small">Skala</span>
            <span class="heat-scale">
                <i class="heat-cell heat-l0"></i><i class="heat-cell heat-l1"></i>
                <i class="heat-cell heat-l2"></i><i class="heat-cell heat-l3"></i>
                <i class="heat-cell heat-l4"></i><i class="heat-cell heat-l5"></i>
            </span>
            <span class="muted small">sedikit → banyak</span>
        </div>
        <p class="muted small heat-note">Jam kerja (07–19): <strong>${workShare}%</strong> pesan ·
            puncak per jam <strong>${max}</strong> pesan</p>`;
}

async function loadChatSummary() {
    const data = await api(`/api/admin/chat/summary?${chatQuery().toString()}`);

    document.getElementById("chat-meta").textContent =
        `Periode ${data.period_days} hari · dibuat ${data.generated_at} WIB · ` +
        `tingkat pertanyaan berulang ${data.kpi.repeat_rate}%`;

    document.getElementById("chat-kpi").innerHTML = CHAT_KPI_LABELS.map(([key, label]) => `
        <article class="card">
            <div class="label">${escapeHtml(label)}</div>
            <div class="value">${escapeHtml(data.kpi[key] ?? 0)}</div>
        </article>
    `).join("");

    trendChart("chat-daily-chart", "chat-daily-legend", data.daily);
    hourlyHeatmap("chat-hourly-chart", data.hourly, data.hourly_failed);

    const stats = data.daily_stats || {};
    const statsHost = document.getElementById("chat-daily-stats");
    if (statsHost) {
        statsHost.textContent = stats.days
            ? `Rata-rata ${stats.avg}/hari · puncak ${stats.peak_count} pada ${stats.peak}`
            : "";
    }
    const hourNote = document.getElementById("chat-hourly-note");
    if (hourNote) {
        hourNote.textContent = "Intensitas pesan per jam, gelap = ramai";
    }

    document.getElementById("chat-busiest").textContent = data.busiest_hours.length
        ? `Puncak: ${data.busiest_hours.map(h => `${String(h.hour).padStart(2, "0")}:00 (${h.count})`).join(", ")} WIB`
        : "Belum ada data.";

    document.getElementById("chat-topics-table").innerHTML = data.topics.map(row => `
        <tr>
            <td>${escapeHtml(row.topic)}</td>
            <td>${row.count}</td>
            <td>${row.percent}%</td>
            <td>${row.failed}</td>
            <td>${row.failed_percent > 0 ? `<span class="badge ${row.failed_percent >= 10 ? "badge-red" : "badge-yellow"}">${row.failed_percent}%</span>` : '<span class="badge badge-green">0%</span>'}</td>
        </tr>
    `).join("") || `<tr><td colspan="5" class="muted">Belum ada data.</td></tr>`;

    document.getElementById("chat-weekend").textContent =
        `Hari kerja: ${data.weekday} pesan · Sabtu-Minggu: ${data.weekend} pesan`;

    document.getElementById("chat-top-questions").innerHTML = data.top_questions.map(item => `
        <li><span>${escapeHtml(item.question)}</span><strong>${item.count}×</strong></li>
    `).join("") || `<li class="muted">Belum ada pertanyaan berulang.</li>`;

    const intentSelect = document.getElementById("chat-intent-filter");
    const current = intentSelect.value;
    intentSelect.innerHTML = `<option value="">Semua intent</option>` + data.intents
        .filter(row => row.intent)
        .map(row => `<option value="${escapeHtml(row.intent)}">${escapeHtml(row.intent)} (${row.count})</option>`)
        .join("");
    if (current) intentSelect.value = current;
}

async function loadChatUnanswered() {
    const params = chatQuery({days: Math.max(state.chat.days, 30), limit: 40});
    const rows = await api(`/api/admin/chat/unanswered?${params.toString()}`);
    document.getElementById("chat-unanswered-table").innerHTML = rows.map(row => `
        <tr>
            <td>${escapeHtml(row.question)}</td>
            <td>${escapeHtml(row.topic)}</td>
            <td><strong>${row.count}</strong></td>
            <td>${escapeHtml(row.last_seen)}</td>
            <td>${Object.entries(row.statuses).map(([status, count]) =>
                `<span class="badge badge-gray">${escapeHtml(status)} ${count}</span>`).join(" ")}</td>
        </tr>
    `).join("") || `<tr><td colspan="5" class="muted">Tidak ada pertanyaan gagal pada periode ini.</td></tr>`;
}

async function loadChatHistory({cursor = null} = {}) {
    const filters = chatFilters();
    const params = chatQuery({limit: 50, ...filters});
    if (cursor) params.set("cursor", cursor);

    const data = await api(`/api/admin/chat/history?${params.toString()}`);
    state.chat.history = data.items;
    state.chat.cursor = data.next_cursor;
    state.chat.pageStart = cursor;

    document.getElementById("chat-history-table").innerHTML = state.chat.history.map(item => `
        <tr>
            <td class="nowrap">${escapeHtml(item.created_at_wib)}</td>
            <td>${escapeHtml(item.question)}</td>
            <td>${escapeHtml(item.topic)}</td>
            <td>${item.intent ? escapeHtml(item.intent) : "-"}</td>
            <td><span class="badge badge-blue">${escapeHtml(item.retrieval_status || "-")}</span></td>
            <td>${item.failed
                ? `<span class="badge badge-red">${escapeHtml(item.response_status || "-")}</span>`
                : `<span class="badge badge-green">${escapeHtml(item.response_status || "-")}</span>`}</td>
            <td>${item.source_count}</td>
            <td class="muted small">${escapeHtml(item.client)}</td>
        </tr>
    `).join("") || `<tr><td colspan="8" class="muted">Tidak ada baris yang cocok.</td></tr>`;

    document.getElementById("chat-history-info").textContent =
        `Halaman ${state.chat.pageStack.length + 1} · ${state.chat.history.length} baris · ` +
        `${data.total_matched} cocok` + (data.masked ? " · nama disamarkan" : " · nama apa adanya");
    document.getElementById("chat-prev").disabled = state.chat.pageStack.length === 0;
    document.getElementById("chat-next").disabled = !data.next_cursor;
}

async function loadChatView() {
    state.chat.pageStack = [];
    try {
        await Promise.all([loadChatSummary(), loadChatUnanswered()]);
        await loadChatHistory();
    } catch (err) {
        showAlert(err.message, "error");
    }
}

function applyChatPeriod() {
    state.chat.days = Number(document.getElementById("chat-period").value);
    state.chat.mask = document.getElementById("chat-mask").value === "true";
    loadChatView();
}

async function switchView(view) {
    state.currentView = view;
    document.querySelectorAll(".view").forEach(el => el.classList.remove("active"));
    document.querySelectorAll(".nav-item").forEach(el => el.classList.remove("active"));

    document.getElementById(`view-${view}`).classList.add("active");
    document.querySelector(`.nav-item[data-view="${view}"]`)?.classList.add("active");

    const [title, subtitle] = viewMeta[view];
    document.getElementById("page-title").textContent = title;
    document.getElementById("page-subtitle").textContent = subtitle;

    await refreshCurrentView();
}

async function refreshCurrentView() {
    try {
        if (state.currentView === "dashboard") await loadDashboard();
        if (state.currentView === "documents") await loadDocuments();
        if (state.currentView === "categories") await loadCategories();
        if (state.currentView === "sources") await loadSources();
        if (state.currentView === "ingestions") await loadIngestions();
        if (state.currentView === "chat") await loadChatView();
        if (state.currentView === "add-text" || state.currentView === "upload-pdf") {
            await loadReferenceData();
        }
    } catch (err) {
        showAlert(err.message, "error");
    }
}

document.querySelectorAll(".nav-item").forEach(button => {
    button.addEventListener("click", () => switchView(button.dataset.view));
});

document.getElementById("refresh-current").addEventListener("click", refreshCurrentView);
document.getElementById("document-filter-button").addEventListener("click", loadDocuments);

// --- Riwayat Chat: kontrol ---
document.getElementById("chat-period").addEventListener("change", applyChatPeriod);
document.getElementById("chat-mask").addEventListener("change", applyChatPeriod);
document.getElementById("chat-refresh").addEventListener("click", loadChatView);
document.getElementById("chat-filter-button").addEventListener("click", () => loadChatView());
document.getElementById("chat-keyword").addEventListener("keydown", event => {
    if (event.key === "Enter") {
        event.preventDefault();
        loadChatView();
    }
});
document.getElementById("chat-next").addEventListener("click", () => {
    if (!state.chat.cursor) return;
    state.chat.pageStack.push(state.chat.pageStart || null);
    loadChatHistory({cursor: state.chat.cursor});
});
document.getElementById("chat-prev").addEventListener("click", () => {
    const previous = state.chat.pageStack.pop();
    loadChatHistory({cursor: previous || null});
});
document.getElementById("chat-export").addEventListener("click", () => {
    const params = chatQuery(chatFilters());
    window.location.href = `/api/admin/chat/export?${params.toString()}`;
});

document.getElementById("text-form").addEventListener("submit", async event => {
    event.preventDefault();
    const payload = {
        category_id: Number(document.getElementById("text-category").value),
        title: document.getElementById("text-title").value,
        raw_text: document.getElementById("text-content").value,
    };

    try {
        const result = await api("/api/admin/documents/text", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(payload),
        });
        event.target.reset();
        await loadReferenceData();
        showAlert(`Dokumen #${result.document_id} berhasil disimpan.`);
    } catch (err) {
        showAlert(err.message, "error");
    }
});

document.getElementById("pdf-form").addEventListener("submit", async event => {
    event.preventDefault();

    const formData = new FormData();
    formData.append("category_id", document.getElementById("pdf-category").value);
    formData.append("title", document.getElementById("pdf-title").value);
    formData.append("file", document.getElementById("pdf-file").files[0]);

    try {
        const result = await api("/api/admin/documents/upload-pdf", {
            method: "POST",
            body: formData,
        });
        event.target.reset();
        await loadReferenceData();
        showAlert(`PDF berhasil disimpan sebagai dokumen #${result.document_id}.`);
    } catch (err) {
        showAlert(err.message, "error");
    }
});

document.getElementById("excel-file").addEventListener("change", () => {
    document.getElementById("excel-import-button").disabled = true;
    document.getElementById("excel-summary").textContent = "File berubah. Jalankan validasi kembali.";
});

function excelFormData() {
    const file = document.getElementById("excel-file").files[0];
    if (!file) throw new Error("Pilih file Excel terlebih dahulu.");
    const data = new FormData();
    data.append("file", file);
    return data;
}

document.getElementById("excel-preview-button").addEventListener("click", async () => {
    const button = document.getElementById("excel-preview-button");
    button.disabled = true;
    try {
        const result = await api("/api/admin/faq/preview", {method: "POST", body: excelFormData()});
        const validRows = result.rows.map(row => `<tr><td>${ingestionBadge("COMPLETED")}</td><td>${row.row}</td><td>${escapeHtml(row.topic)}</td><td>${escapeHtml(row.number)}</td><td>${escapeHtml(row.question)}</td><td>${escapeHtml(row.answer)}</td></tr>`);
        const errorRows = result.errors.map(row => `<tr><td><span class="badge badge-red">ERROR</span></td><td>${row.row}</td><td colspan="4">${escapeHtml(row.error)}</td></tr>`);
        document.getElementById("excel-preview-table").innerHTML = validRows.concat(errorRows).join("");
        document.getElementById("excel-preview-wrap").hidden = false;
        document.getElementById("excel-summary").textContent = `${result.total_valid} baris valid, ${result.total_errors} baris error. Sheet: ${result.sheet}.`;
        document.getElementById("excel-import-button").disabled = result.total_errors > 0 || result.total_valid === 0;
        showAlert(result.total_errors ? "Validasi menemukan error. Perbaiki file sebelum import." : "Validasi berhasil. File siap disinkronkan.", result.total_errors ? "error" : "success");
    } catch (err) {
        document.getElementById("excel-import-button").disabled = true;
        showAlert(err.message, "error");
    } finally {
        button.disabled = false;
    }
});

document.getElementById("excel-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!confirm("Sinkronkan FAQ Excel ke Knowledge Base? Dokumen FAQ RSMS dengan judul yang sama akan diperbarui.")) return;
    const data = excelFormData();
    data.append("title", document.getElementById("excel-title").value);
    const button = document.getElementById("excel-import-button");
    button.disabled = true;
    try {
        const result = await api("/api/admin/faq/import", {method: "POST", body: data});
        showAlert(result.message);
        event.target.reset();
        document.getElementById("excel-title").value = "FAQ RSMS";
        document.getElementById("excel-preview-wrap").hidden = true;
        document.getElementById("excel-summary").textContent = "";
        await Promise.all([loadDocuments(), loadIngestions(), loadDashboard()]);
    } catch (err) {
        showAlert(err.message, "error");
    }
});

document.getElementById("category-form").addEventListener("submit", async event => {
    event.preventDefault();
    const payload = {
        category_name: document.getElementById("category-name").value,
        category_code: document.getElementById("category-code").value,
        description: document.getElementById("category-description").value || null,
        sort_order: Number(document.getElementById("category-order").value || 0),
    };

    try {
        await api("/api/admin/categories", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(payload),
        });
        event.target.reset();
        document.getElementById("category-order").value = "0";
        await loadCategories();
        showAlert("Kategori berhasil ditambahkan.");
    } catch (err) {
        showAlert(err.message, "error");
    }
});

document.getElementById("source-form").addEventListener("submit", async event => {
    event.preventDefault();
    const payload = {
        source_name: document.getElementById("source-name").value,
        source_type: document.getElementById("source-type").value,
        source_location: document.getElementById("source-location").value || null,
        description: document.getElementById("source-description").value || null,
        sync_mode: document.getElementById("source-sync").value || null,
    };

    try {
        await api("/api/admin/sources", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(payload),
        });
        event.target.reset();
        await loadSources();
        showAlert("Sumber berhasil ditambahkan.");
    } catch (err) {
        showAlert(err.message, "error");
    }
});

window.viewDocument = viewDocument;
window.toggleDocument = toggleDocument;
window.toggleCategory = toggleCategory;
window.toggleSource = toggleSource;

(async function init() {
    try {
        await loadReferenceData();
        await loadDashboard();
    } catch (err) {
        showAlert(err.message, "error");
    }
})();
