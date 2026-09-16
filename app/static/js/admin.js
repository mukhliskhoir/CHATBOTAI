const state = {
    categories: [],
    sources: [],
    currentView: "dashboard",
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
