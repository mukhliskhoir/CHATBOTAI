const form = document.getElementById("chatForm");
const input = document.getElementById("messageInput");
const messages = document.getElementById("messages");
const sendButton = document.getElementById("sendButton");
const newChatButton = document.getElementById("newChatButton");

function scrollToBottom() {
    messages.scrollTop = messages.scrollHeight;
}

function appendMessage(role, content, sources = []) {
    const article = document.createElement("article");
    article.className = `message ${role}-message`;

    const label = document.createElement("div");
    label.className = "message-label";
    label.textContent = role === "user" ? "Anda" : "Asisten RSMS";

    const body = document.createElement("div");
    body.className = "message-content";
    body.textContent = content;

    article.append(label, body);

    if (role === "assistant" && sources.length > 0) {
        const sourceBox = document.createElement("div");
        sourceBox.className = "sources";

        const title = document.createElement("strong");
        title.textContent = "Sumber Knowledge Base:";
        sourceBox.append(title);

        const list = document.createElement("ul");

        sources.forEach((source) => {
            const item = document.createElement("li");
            item.textContent = source.document_title || "Dokumen Knowledge Base";
            list.append(item);
        });

        sourceBox.append(list);
        article.append(sourceBox);
    }

    messages.append(article);
    scrollToBottom();

    return article;
}

function resetConversation() {
    messages.innerHTML = "";
    appendMessage(
        "assistant",
        "Halo, saya Asisten Informasi RSMS. Silakan tanyakan informasi seperti jam layanan, pendaftaran, lokasi, parkir, atau ketentuan kunjungan."
    );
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

    const loadingMessage = appendMessage("assistant", "Sedang menyiapkan jawaban...");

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
            "Maaf, layanan chatbot sedang mengalami kendala. Silakan coba kembali beberapa saat lagi."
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
