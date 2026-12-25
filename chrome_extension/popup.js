const extractBtn = document.getElementById("extractBtn");
const sendBtn = document.getElementById("sendBtn");
const copyMdBtn = document.getElementById("copyMdBtn");
const statusEl = document.getElementById("status");
const formEl = document.getElementById("form");
const titleInput = document.getElementById("title");
const authorInput = document.getElementById("author");
const urlInput = document.getElementById("url");
const synopsisInput = document.getElementById("synopsis");
const bodyContentInput = document.getElementById("bodyContent");
const previewEl = document.getElementById("preview");
const apiUrlInput = document.getElementById("apiUrl");
const glossaryRowsEl = document.getElementById("glossaryRows");
const glossarySummaryEl = document.getElementById("glossarySummary");
const glossaryDetailsEl = document.getElementById("glossary");
const clearGlossaryBtn = document.getElementById("clearGlossaryBtn");
const skipTranslationInput = document.getElementById("skipTranslation");

// 「翻訳しない」は毎回オフから始める（うっかり翻訳されないまま送らないよう、状態は保存しない）
skipTranslationInput.checked = false;
skipTranslationInput.addEventListener("change", () => {
  sendBtn.textContent = skipTranslationInput.checked ? "送信（翻訳しない）" : "翻訳に送信";
});

const targetTabId = Number(new URLSearchParams(location.search).get("tabId"));

// コンテンツの高さに合わせてウインドウの高さを調整する（画面の高さが上限）
let resizing = false;
async function fitWindowHeight() {
  if (resizing) return;
  resizing = true;
  try {
    const chromeHeight = window.outerHeight - window.innerHeight;
    // body の高さ（余白込み）。documentElement.scrollHeight は縮まないため使わない
    const style = getComputedStyle(document.body);
    const bodyHeight =
      document.body.offsetHeight +
      parseFloat(style.marginTop) +
      parseFloat(style.marginBottom);
    const wanted = bodyHeight + chromeHeight;
    const maxHeight = screen.availHeight;
    const win = await chrome.windows.getCurrent();
    await chrome.windows.update(win.id, {
      height: Math.min(Math.ceil(wanted), maxHeight),
    });
  } catch (e) {
    // 調整に失敗しても動作には影響しない
  } finally {
    resizing = false;
  }
}
new ResizeObserver(() => fitWindowHeight()).observe(document.body);
glossaryDetailsEl.addEventListener("toggle", fitWindowHeight);

// 用語集の入力欄の数
const GLOSSARY_SIZE = 10;
const glossaryInputs = [];

// 用語集の入力欄（原語・訳語）を生成する
for (let i = 0; i < GLOSSARY_SIZE; i++) {
  const row = document.createElement("div");
  row.className = "glossary-row";
  const source = document.createElement("input");
  source.type = "text";
  source.placeholder = `原語 ${i + 1}`;
  source.setAttribute("aria-label", `原語 ${i + 1}`);
  const arrow = document.createElement("span");
  arrow.className = "arrow";
  arrow.textContent = "→";
  const target = document.createElement("input");
  target.type = "text";
  target.placeholder = `訳語 ${i + 1}`;
  target.setAttribute("aria-label", `訳語 ${i + 1}`);
  row.append(source, arrow, target);
  glossaryRowsEl.appendChild(row);
  glossaryInputs.push({ source, target });
}

// 入力された用語の対を返す（両方空の行は除外）
function getGlossary() {
  return glossaryInputs
    .map(({ source, target }) => ({
      source: source.value.trim(),
      target: target.value.trim(),
    }))
    .filter((e) => e.source || e.target);
}

function updateGlossarySummary() {
  const count = getGlossary().length;
  glossarySummaryEl.textContent =
    count > 0 ? `用語集 (${count}件)` : "用語集 (任意)";
}

function saveGlossary() {
  chrome.storage.local.set({ glossary: getGlossary() });
  updateGlossarySummary();
}

for (const { source, target } of glossaryInputs) {
  source.addEventListener("input", saveGlossary);
  target.addEventListener("input", saveGlossary);
}

clearGlossaryBtn.addEventListener("click", () => {
  for (const { source, target } of glossaryInputs) {
    source.value = "";
    target.value = "";
  }
  saveGlossary();
});

// 保存済みの用語集を読み込む（同じ作品の続きを送るときに使い回せるように）
chrome.storage.local.get("glossary", (data) => {
  const saved = Array.isArray(data.glossary) ? data.glossary : [];
  saved.slice(0, GLOSSARY_SIZE).forEach((e, i) => {
    glossaryInputs[i].source.value = e.source || "";
    glossaryInputs[i].target.value = e.target || "";
  });
  updateGlossarySummary();
  if (saved.length > 0) {
    glossaryDetailsEl.open = true;
  }
});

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
    // 抽出対象のタブ（ウインドウ生成時にクエリで渡される）
    const tab = await chrome.tabs.get(targetTabId);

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

  const glossary = getGlossary();
  // 片方だけ入力された行を探す（行番号は入力欄の位置で示す）
  const incomplete = glossaryInputs.findIndex(({ source, target }) =>
    !source.value.trim() !== !target.value.trim());
  if (incomplete >= 0) {
    showStatus(`用語集の${incomplete + 1}件目は原語と訳語の両方を入力してください`, "error");
    glossaryDetailsEl.open = true;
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
    glossary: glossary.length > 0 ? glossary : undefined,
    skip_translation: skipTranslationInput.checked,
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

// タイトル・著者・URL・本文をMarkdownにする
function buildMarkdown() {
  const title = titleInput.value.trim();
  const author = authorInput.value.trim();
  const url = urlInput.value.trim();
  const bodyContent = bodyContentInput.value.trim();

  const lines = [`# ${title}`, ""];
  if (author) lines.push(`- 著者: ${author}`);
  if (url) lines.push(`- URL: ${url}`);
  if (author || url) lines.push("");
  lines.push(bodyContent, "");
  return lines.join("\n");
}

// クリップボードにコピーする（Clipboard APIが使えない場合は execCommand で代替する）
async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return;
  } catch (e) {
    // フォールバックへ
  }
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  const ok = document.execCommand("copy");
  textarea.remove();
  if (!ok) throw new Error("クリップボードにコピーできませんでした");
}

// Markdownをクリップボードにコピー
copyMdBtn.addEventListener("click", async () => {
  if (!titleInput.value.trim()) {
    showStatus("タイトルは必須です", "error");
    return;
  }
  if (!bodyContentInput.value.trim()) {
    showStatus("先に本文を抽出してください", "error");
    return;
  }
  try {
    await copyToClipboard(buildMarkdown());
    showStatus("Markdownをクリップボードにコピーしました", "success");
  } catch (err) {
    showStatus(`コピーエラー: ${err.message}`, "error");
  }
});
