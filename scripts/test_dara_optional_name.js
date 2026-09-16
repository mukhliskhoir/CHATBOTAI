/* Regresi frontend: parser nama opsional DARA (tanpa browser/network). */
const fs = require("fs");
const vm = require("vm");

const source = fs.readFileSync("app/static/js/chat.js", "utf8");
const start = source.indexOf("const NAME_STORAGE_KEY");
const end = source.indexOf("function appendMessage");
if (start < 0 || end < 0) throw new Error("Blok parser nama tidak ditemukan");

const memory = new Map();
const context = {
    sessionStorage: {
        getItem: (key) => memory.has(key) ? memory.get(key) : null,
        setItem: (key, value) => memory.set(key, String(value)),
        removeItem: (key) => memory.delete(key),
    },
};
vm.createContext(context);
vm.runInContext(
    source.slice(start, end) +
    ";this.extractOptionalName=extractOptionalName;this.SKIP_NAME_PATTERN=SKIP_NAME_PATTERN;",
    context
);

const cases = [
    ["Andi", "Andi"],
    ["nama saya andi", "Andi"],
    ["Andi Saputra", "Andi Saputra"],
    ["jam IGD", null],
    ["dokter anak", null],
    ["Halo", null],
    ["berapa tarif parkir?", null],
    ["langsung saja", null],
    ["tidak perlu", null],
    ["Andi mau tanya jadwal", null],
];

for (const [input, expected] of cases) {
    const actual = context.extractOptionalName(input);
    if (actual !== expected) {
        throw new Error(`${input} => ${actual}; diharapkan ${expected}`);
    }
    console.log("PASS", input, "=>", actual);
}

if (!context.SKIP_NAME_PATTERN.test("tidak perlu")) {
    throw new Error("Frasa lewati tidak dikenali");
}
if (!(source.indexOf("handleOptionalName(message)") < source.indexOf("fetch(\"/api/chat\""))) {
    throw new Error("Nama harus diproses sebelum request API");
}
const resetOccurrences = (source.match(/sessionStorage\.removeItem\(NAME_STORAGE_KEY\)/g) || []).length;
if (resetOccurrences < 2) {
    throw new Error(
        "State nama harus dihapus saat halaman mulai dan saat Percakapan Baru; " +
        `ditemukan ${resetOccurrences} reset`
    );
}

console.log("Semua regresi nama opsional lulus.");
