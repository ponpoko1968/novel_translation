const extractBtn = document.getElementById("extractBtn");
const sendBtn = document.getElementById("sendBtn");
const statusEl = document.getElementById("status");
const formEl = document.getElementById("form");
const titleInput = document.getElementById("title");
const authorInput = document.getElementById("author");
const urlInput = document.getElementById("url");
const synopsisInput = document.getElementById("synopsis");
const bodyContentInput = document.getElementById("bodyContent");
const previewEl = document.getElementById("preview");
const apiUrlInput = document.getElementById("apiUrl");

// 保存済みのAPI URLを読み込む
chrome.storage.local.get("apiUrl", (data) => {
  if (data.apiUrl) {
    apiUrlInput.value = data.apiUrl;
  }
});

// API URL変更時に保存
apiUrlInput.addEventListener("change", () => {
  chrome.storage.local.set({ apiUrl: apiUrlInput.value });
});

function showStatus(message, type) {
  statusEl.textContent = message;
  statusEl.className = type;
}

// 本文抽出
extractBtn.addEventListener("click", async () => {
  showStatus("抽出中...", "info");

  try {
    const [tab] = await chrome.tabs.query({
      active: true,
      currentWindow: true,
    });

    // ReadabilityをページのコンテキストでIIFEとして注入・実行
    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["libs/Readability.js"],
    });

    const extractResults = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        const docClone = document.cloneNode(true);
        const reader = new Readability(docClone);
        const article = reader.parse();
        if (!article) {
          return { error: "本文を抽出できませんでした" };
        }
        const parser = new DOMParser();
        const doc = parser.parseFromString(article.content || "", "text/html");
        const paragraphs = Array.from(doc.querySelectorAll("p"));
        const textContent = paragraphs
          .map((p) => p.textContent.trim())
          .filter((t) => t)
          .join("\n\n");
        return {
          title: article.title || "",
          byline: article.byline || "",
          textContent: textContent || article.textContent || "",
          excerpt: article.excerpt || "",
        };
      },
    });

    const result = extractResults[0].result;

    if (result.error) {
      showStatus(result.error, "error");
      return;
    }

    titleInput.value = result.title;
    authorInput.value = result.byline;
    urlInput.value = tab.url;
    synopsisInput.value = result.excerpt;
    bodyContentInput.value = result.textContent;

    const charCount = result.textContent.length;
    previewEl.textContent = `抽出文字数: ${charCount.toLocaleString()}文字`;

    formEl.style.display = "block";
    showStatus("本文を抽出しました", "success");
  } catch (err) {
    showStatus(`エラー: ${err.message}`, "error");
  }
});

// 翻訳サーバに送信
sendBtn.addEventListener("click", async () => {
  const title = titleInput.value.trim();
  const author = authorInput.value.trim() || "anonymous author";
  const bodyContent = bodyContentInput.value.trim();

  if (!title) {
    showStatus("タイトルは必須です", "error");
    return;
  }
  if (!bodyContent) {
    showStatus("先に本文を抽出してください", "error");
    return;
  }

  sendBtn.disabled = true;
  showStatus("送信中...", "info");

  const apiUrl = apiUrlInput.value.replace(/\/+$/, "");
  const payload = {
    content: bodyContent,
    title: title,
    author: author,
    url: urlInput.value || undefined,
    synopsis: synopsisInput.value.trim() || undefined,
  };

  try {
    const response = await fetch(`${apiUrl}/enqueue-raw`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      const text = await response.text();
      throw new Error(`HTTP ${response.status}: ${text}`);
    }

    const data = await response.json();
    showStatus(
      `送信完了! タスクID: ${data.task_id}\nニックネーム: ${data.nickname}`,
      "success"
    );
  } catch (err) {
    showStatus(`送信エラー: ${err.message}`, "error");
  } finally {
    sendBtn.disabled = false;
  }
});
