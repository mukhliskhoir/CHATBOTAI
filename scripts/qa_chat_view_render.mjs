/**
 * Uji render UI "Riwayat Chat" tanpa browser: menjalankan admin.js asli di Node
 * dengan DOM tiruan minimal, lalu memanggil loader-nya terhadap server uji 8010
 * (dengan cookie sesi admin bertanda tangan).
 *
 * Tujuan: memastikan JS benar-benar mengisi tabel/grafik dari respons API asli,
 * bukan hanya lolos `node --check`.
 *
 * Jalankan: node scripts/qa_chat_view_render.mjs
 */
import { readFileSync } from "node:fs";

const BASE = process.env.QA_BASE || "http://127.0.0.1:8002";
const ROOT = "E:/filesharing/AI-RAG-RSMS";
const COOKIE = readFileSync("C:/Users/WaBussines/AppData/Local/Temp/dara_session_cookie.txt", "utf8").trim();

// ---------------------------------------------------------------- DOM tiruan
const elements = new Map();

function makeElement(id) {
    const element = {
        id,
        innerHTML: "",
        textContent: "",
        value: "",
        checked: false,
        disabled: false,
        hidden: false,
        dataset: {},
        classList: { add() {}, remove() {}, contains: () => false },
        addEventListener() {},
        showModal() {},
        close() {},
        reset() {},
        focus() {},
        querySelector: () => makeElement(`${id}-child`),
        querySelectorAll: () => [],
    };
    // innerHTML diset -> simpan juga "log" supaya bisa diperiksa
    return element;
}

function el(id) {
    if (!elements.has(id)) elements.set(id, makeElement(id));
    return elements.get(id);
}

global.document = {
    getElementById: el,
    querySelector: () => makeElement("q"),
    querySelectorAll: () => [],
    createElement: () => makeElement("created"),
    addEventListener() {},
};

global.window = {
    location: { href: "", pathname: "/admin" },
    setTimeout: (fn) => fn,
    addEventListener() {},
};

global.sessionStorage = { getItem: () => null, setItem() {}, removeItem() {} };

// admin.js memakai fetch relatif -> arahkan ke server uji + bawa cookie sesi
const realFetch = global.fetch;
global.fetch = (url, options = {}) =>
    realFetch(`${BASE}${url}`, {
        ...options,
        headers: { ...(options.headers || {}), Cookie: `session=${COOKIE}` },
    });

// isi kontrol yang biasanya dibaca admin.js
el("chat-period").value = "7";
el("chat-mask").value = "true";
el("chat-keyword").value = "";
el("chat-intent-filter").value = "";
el("chat-status-filter").value = "";
el("chat-unique-only").checked = false;

// ------------------------------------------------------------- jalankan admin.js
const source = readFileSync(`${ROOT}/app/static/js/admin.js`, "utf8");
// buang init() otomatis di akhir berkas; kita panggil manual
const sandboxSource = source.replace(/\(async function init\(\)[\s\S]*$/, "") + `
globalThis.__api = { loadChatView, loadChatHistory, loadChatSummary, loadChatUnanswered, state, loadDashboard };
`;
const asyncWrapper = new Function(`return (async () => {${sandboxSource}})();`);
await asyncWrapper();
const api = globalThis.__api;

const checks = [];
function check(label, ok, detail = "") {
    checks.push({ label, ok, detail });
    console.log(`[${ok ? "OK " : "FAIL"}] ${label}${detail ? ` — ${detail}` : ""}`);
}

// ------------------------------------------------------------------ uji render
await api.loadChatView();

const kpiHtml = el("chat-kpi").innerHTML;
check("KPI terisi 8 kartu", (kpiHtml.match(/<article class="card">/g) || []).length === 8);
check("KPI memuat angka pesan", /Pesan \(periode\)[\s\S]*?<div class="value">\d+/.test(kpiHtml));

const dailyHtml = el("chat-daily-chart").innerHTML;
check("grafik harian berupa SVG garis", dailyHtml.includes("<svg") && dailyHtml.includes("tc-line"),
    `${(dailyHtml.match(/<circle/g) || []).length} titik`);
check("grafik harian punya area & skala sumbu", dailyHtml.includes("url(#tcArea)") && dailyHtml.includes("tc-axis"));
check("garis gagal ditampilkan", dailyHtml.includes("tc-line-failed"));
check("legenda tren terisi", el("chat-daily-legend").innerHTML.includes("Total pesan"));
check("ringkasan tren harian", el("chat-daily-stats").textContent.includes("Rata-rata"),
    el("chat-daily-stats").textContent);

const hourlyHtml = el("chat-hourly-chart").innerHTML;
const heatCells = (hourlyHtml.match(/class="heat-cell/g) || []).length;
check("peta panas 24 jam + skala", heatCells === 24 + 6, `${heatCells} sel`);
check("sel jam kerja & puncak ditandai", hourlyHtml.includes("heat-l5") && hourlyHtml.includes("heat-peak"));
check("ringkasan jam kerja", hourlyHtml.includes("Jam kerja (07–19)"));

const topicsHtml = el("chat-topics-table").innerHTML;
check("tabel topik terisi", topicsHtml.includes("<td>") && !topicsHtml.includes("Belum ada data"));
check("kolom % gagal ada", topicsHtml.includes("badge-green") || topicsHtml.includes("badge-red"));

const topQHtml = el("chat-top-questions").innerHTML;
check("pertanyaan berulang terisi", (topQHtml.match(/<li>/g) || []).length > 3);

const unansweredHtml = el("chat-unanswered-table").innerHTML;
check("daftar pertanyaan gagal terisi", unansweredHtml.includes("<td>") && !unansweredHtml.includes("Tidak ada pertanyaan gagal"));

const historyHtml = el("chat-history-table").innerHTML;
const rows = (historyHtml.match(/<tr>/g) || []).length;
check("tabel riwayat 50 baris", rows === 50, `${rows} baris`);
check("waktu WIB tampil", /<td class="nowrap">2026-12-0\d \d\d:\d\d:\d\d<\/td>/.test(historyHtml));
check("nama disamarkan", historyHtml.includes("a****"));
check("badge status tampil", historyHtml.includes("badge-green") && historyHtml.includes("badge-blue"));
check("info pager terisi", el("chat-history-info").textContent.includes("Halaman 1"),
    el("chat-history-info").textContent);
check("tombol next aktif", el("chat-next").disabled === false);
check("tombol prev nonaktif di halaman 1", el("chat-prev").disabled === true);

// pagination
const firstPageLastId = api.state.chat.history.at(-1).audit_id;
await api.loadChatHistory({ cursor: api.state.chat.cursor });
const secondFirstId = api.state.chat.history[0].audit_id;
check("halaman 2 melanjutkan keyset", secondFirstId < firstPageLastId, `${secondFirstId} < ${firstPageLastId}`);

// filter
el("chat-status-filter").value = "gagal";
await api.loadChatView();
check("filter gagal hanya baris merah",
    el("chat-history-table").innerHTML.includes("badge-red") &&
    !el("chat-history-table").innerHTML.includes("badge-green"));
el("chat-status-filter").value = "";

// periode 90 hari
el("chat-period").value = "90";
api.state.chat.days = 90;
await api.loadChatView();
check("periode 90 hari memuat lebih banyak hari",
    (el("chat-daily-chart").innerHTML.match(/class="tc-dot"/g) || []).length > 60,
    `${(el("chat-daily-chart").innerHTML.match(/class="tc-dot"/g) || []).length} titik`);

// regresi dashboard KB tetap jalan
await api.loadDashboard();
check("dashboard KB tetap terisi", el("dashboard-cards").innerHTML.includes("Total Dokumen"));

const passed = checks.filter((c) => c.ok).length;
console.log(`\nHASIL RENDER: ${passed}/${checks.length} uji lolos`);
process.exit(passed === checks.length ? 0 : 1);
