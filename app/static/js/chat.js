const form = document.getElementById("chatForm");
const input = document.getElementById("messageInput");
const messages = document.getElementById("messages");
const sendButton = document.getElementById("sendButton");
const newChatButton = document.getElementById("newChatButton");

const GREETING = `Halo, saya DARA. Saya siap membantu Anda menemukan informasi layanan RS Margono.

Anda dapat bertanya tentang jam pelayanan, pendaftaran online maupun rawat jalan, jadwal dokter dan poliklinik, layanan BPJS, lokasi rumah sakit, parkir, jam kunjung pasien, IGD, tarif pelayanan, serta kanal pengaduan.

Silakan tuliskan pertanyaan Anda dengan singkat dan jelas.`;

function scrollToBottom() {
    messages.scrollTop = messages.scrollHeight;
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
    body.textContent = content;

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
