const form = document.getElementById("chatForm");
const input = document.getElementById("messageInput");
const messages = document.getElementById("messages");
const sendButton = document.getElementById("sendButton");
const newChatButton = document.getElementById("newChatButton");

const NAME_STORAGE_KEY = "dara_preferred_name";

const GREETING = `Halo! 👋 Selamat datang di layanan chat RS Margono.
Saya DARA, asisten virtual untuk membantu menemukan informasi RS Margono.

Saya dapat membantu informasi tentang:
🕐 Jam pelayanan
📝 Pendaftaran online
🚑 IGD, rawat jalan dan rawat inap
👨‍⚕️ Jadwal dokter dan poliklinik
💰 Tarif pelayanan dan layanan BPJS
📢 Kanal pengaduan
📍 Lokasi dan parkir RS
🤖 Informasi RS Margono lainnya

Agar percakapan lebih nyaman, boleh saya tahu nama panggilan Anda? Anda juga bisa langsung menuliskan pertanyaan jika ingin melewati bagian ini.`;

const SKIP_NAME_PATTERN = /^(lewati|skip|langsung(?: saja)?|tidak perlu|ga perlu|gak perlu|nggak perlu|tanpa nama)$/i;
const QUESTION_WORDS = new Set([
    "apa", "apakah", "bagaimana", "berapa", "dimana", "mana", "kapan", "siapa",
    "jam", "jadwal", "dokter", "klinik", "poli", "poliklinik", "igd", "bpjs",
    "tarif", "biaya", "parkir", "lokasi", "alamat", "daftar", "pendaftaran",
    "rawat", "kunjung", "besuk", "layanan", "pelayanan", "pengaduan", "nomor",
    "kontak", "buka", "tutup", "boleh", "bisa", "cara", "syarat", "pasien",
    "halo", "hai", "hi", "pagi", "siang", "sore", "malam", "permisi", "terima", "kasih"
]);
const NAME_SKIPPED = "__skipped__";

// Halaman selalu dimulai dari greeting yang meminta nama opsional. Bersihkan
// state lama (termasuk __skipped__) agar refresh tidak membuat UI dan state
// berbeda: UI meminta nama tetapi pesan nama malah dikirim ke backend.
sessionStorage.removeItem(NAME_STORAGE_KEY);

function scrollToBottom() {
    messages.scrollTop = messages.scrollHeight;
}

function titleCaseName(value) {
    return value
        .toLocaleLowerCase("id-ID")
        .split(/\s+/)
        .map((part) => part.charAt(0).toLocaleUpperCase("id-ID") + part.slice(1))
        .join(" ");
}

function parseOptionalName(message) {
    if (SKIP_NAME_PATTERN.test(message)) {
        return null;
    }

    const explicit = message.match(/^(?:nama saya|panggil saya|saya)\s+([\p{L}][\p{L}'’-]*(?:\s+[\p{L}][\p{L}'’-]*){0,2})[.!]?$/iu);
    const candidate = (explicit ? explicit[1] : message).trim().replace(/[.!]+$/, "");
    const words = candidate.toLocaleLowerCase("id-ID").split(/\s+/);

    if (
        candidate.length < 2 || candidate.length > 40 || words.length > 3 ||
        !/^[\p{L}][\p{L}'’ -]*$/u.test(candidate) ||
        words.some((word) => QUESTION_WORDS.has(word)) ||
        /[?]/.test(message)
    ) {
        return null;
    }

    return { name: titleCaseName(candidate), explicit: Boolean(explicit) };
}

function extractOptionalName(message) {
    return parseOptionalName(message)?.name || null;
}

function resolveStoredNameMessage(storedName, message) {
    const parsed = parseOptionalName(message);
    if (!parsed) {
        return { action: "backend" };
    }
    if (parsed.name.toLocaleLowerCase("id-ID") === storedName.toLocaleLowerCase("id-ID")) {
        return { action: "repeat", name: storedName };
    }
    if (parsed.explicit) {
        return { action: "update", name: parsed.name };
    }
    return { action: "clarify", name: parsed.name };
}

function handleOptionalName(message) {
    const storedName = sessionStorage.getItem(NAME_STORAGE_KEY);

    if (storedName && storedName !== NAME_SKIPPED) {
        const decision = resolveStoredNameMessage(storedName, message);
        if (decision.action === "backend") {
            return false;
        }

        appendMessage("user", message);
        input.value = "";

        if (decision.action === "repeat") {
            appendMessage(
                "assistant",
                `Baik, ${storedName}. Nama Anda sudah saya catat. Silakan tuliskan informasi RS Margono yang ingin ditanyakan.`
            );
            input.focus();
            return true;
        }

        if (decision.action === "update") {
            sessionStorage.setItem(NAME_STORAGE_KEY, decision.name);
            appendMessage(
                "assistant",
                `Baik, saya akan memanggil Anda ${decision.name}. Silakan tuliskan informasi yang dibutuhkan.`
            );
            input.focus();
            return true;
        }

        // Nama berbeda tanpa pengantar bersifat ambigu (bisa nama dokter).
        // Jangan otomatis mengganti identitas; minta pengguna memperjelas.
        appendMessage(
            "assistant",
            `Apakah Anda ingin mengganti nama panggilan menjadi ${decision.name}? Jika ya, tuliskan “panggil saya ${decision.name}”. Jika bukan, silakan tuliskan pertanyaannya lebih lengkap.`
        );
        input.focus();
        return true;
    }

    if (storedName === NAME_SKIPPED) {
        return false;
    }

    if (SKIP_NAME_PATTERN.test(message)) {
        sessionStorage.setItem(NAME_STORAGE_KEY, NAME_SKIPPED);
        appendMessage("user", message);
        appendMessage("assistant", "Baik. Silakan tuliskan informasi RS Margono yang ingin ditanyakan.");
        input.value = "";
        input.focus();
        return true;
    }

    const name = extractOptionalName(message);
    if (!name) {
        return false;
    }

    sessionStorage.setItem(NAME_STORAGE_KEY, name);
    appendMessage("user", message);
    appendMessage(
        "assistant",
        `Halo, ${name}. Senang berkenalan dengan Anda. Silakan tuliskan informasi yang dibutuhkan, nanti saya bantu mencarikannya.`
    );
    input.value = "";
    input.focus();
    return true;
}

function escapeHtml(value) {
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

function linkifyAnswer(content) {
    const escaped = escapeHtml(content);
    return escaped.replace(/https:\/\/[^\s<]+/g, (url) => (
        `<a class="answer-link" href="${url}" target="_blank" rel="noopener noreferrer"><strong>${url}</strong></a>`
    ));
}

function appendMessage(role, content, sources = []) {
    const article = document.createElement("article");
    article.className = `message ${role}-message`;

    const label = document.createElement("div");
    label.className = "message-label";
    if (role === "user") {
        label.textContent = "Anda";
    } else {
        label.textContent = "DARA";
        const detail = document.createElement("span");
        detail.textContent = "Asisten Informasi RSMS";
        label.append(detail);
    }

    const body = document.createElement("div");
    body.className = "message-content";
    if (role === "assistant") {
        body.innerHTML = linkifyAnswer(content);
    } else {
        body.textContent = content;
    }

    article.append(label, body);

    if (role === "assistant" && sources.length > 0) {
        const sourceBox = document.createElement("div");
        sourceBox.className = "sources";

        const title = document.createElement("strong");
        title.textContent = "Sumber informasi";
        sourceBox.append(title);

        const list = document.createElement("div");
        list.className = "source-list";
        const uniqueSources = [...new Set(
            sources.map((source) => source.document_title || "Dokumen RSMS")
        )];

        uniqueSources.forEach((sourceTitle) => {
            const item = document.createElement("span");
            item.className = "source-item";
            item.textContent = sourceTitle;
            list.append(item);
        });

        sourceBox.append(list);
        article.append(sourceBox);
    }

    messages.append(article);
    scrollToBottom();

    return article;
}

function appendTypingMessage() {
    const article = appendMessage("assistant", "");
    article.classList.add("typing-message");
    article.setAttribute("role", "status");
    article.setAttribute("aria-label", "DARA sedang mencari informasi");

    const body = article.querySelector(".message-content");
    body.innerHTML = '<span class="typing-indicator" aria-hidden="true"><i></i><i></i><i></i></span><span class="sr-only">DARA sedang mencari informasi...</span>';
    return article;
}

function resetConversation() {
    sessionStorage.removeItem(NAME_STORAGE_KEY);
    messages.innerHTML = "";
    appendMessage("assistant", GREETING);
    input.value = "";
    input.focus();
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();

    const message = input.value.trim();

    if (!message) {
        return;
    }

    if (handleOptionalName(message)) {
        return;
    }

    // Pesan pertama bukan nama berarti pengguna memilih langsung bertanya.
    // Tandai lokal agar pesan singkat selanjutnya tidak salah dianggap nama.
    if (!sessionStorage.getItem(NAME_STORAGE_KEY)) {
        sessionStorage.setItem(NAME_STORAGE_KEY, NAME_SKIPPED);
    }

    appendMessage("user", message);
    input.value = "";
    input.disabled = true;
    sendButton.disabled = true;

    const loadingMessage = appendTypingMessage();

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({ message }),
        });

        const data = await response.json();

        loadingMessage.remove();

        if (!response.ok) {
            throw new Error(
                typeof data.detail === "string"
                    ? data.detail
                    : "Layanan chatbot sedang tidak tersedia."
            );
        }

        appendMessage("assistant", data.answer, data.sources || []);
    } catch (error) {
        loadingMessage.remove();
        appendMessage(
            "assistant",
            "Maaf, DARA sedang mengalami kendala untuk memproses pertanyaan Anda. Silakan coba kembali beberapa saat lagi. Informasi umum seperti jam pelayanan, pendaftaran, lokasi, dan jadwal dokter tetap dapat Anda tanyakan."
        );
        console.error(error);
    } finally {
        input.disabled = false;
        sendButton.disabled = false;
        input.focus();
    }
});

newChatButton.addEventListener("click", resetConversation);

input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        form.requestSubmit();
    }
});

scrollToBottom();
