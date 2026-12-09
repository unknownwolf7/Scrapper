const state = {
  briefs: [],
  activeBrief: null,
  showRaw: false,
  allowServerKeys: false,
  customResult: null,
};

const el = (id) => document.getElementById(id);

function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderInlineMarkdown(escapedLine) {
  let out = escapedLine;
  out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, label, url) => {
    return `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`;
  });
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
  return out;
}

function renderMarkdown(md) {
  if (!md) return "";
  const lines = escapeHtml(md).split(/\r?\n/);
  const html = [];
  let inList = false;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      if (inList) {
        html.push("</ul>");
        inList = false;
      }
      continue;
    }
    if (line === "---") {
      if (inList) {
        html.push("</ul>");
        inList = false;
      }
      html.push("<hr />");
      continue;
    }
    if (line.startsWith("### ")) {
      if (inList) {
        html.push("</ul>");
        inList = false;
      }
      html.push(`<h3>${renderInlineMarkdown(line.slice(4))}</h3>`);
      continue;
    }
    if (line.startsWith("## ")) {
      if (inList) {
        html.push("</ul>");
        inList = false;
      }
      html.push(`<h2>${renderInlineMarkdown(line.slice(3))}</h2>`);
      continue;
    }
    if (line.startsWith("# ")) {
      if (inList) {
        html.push("</ul>");
        inList = false;
      }
      html.push(`<h1>${renderInlineMarkdown(line.slice(2))}</h1>`);
      continue;
    }
    if (line.startsWith("- ") || line.startsWith("* ")) {
      if (!inList) {
        html.push("<ul>");
        inList = true;
      }
      html.push(`<li>${renderInlineMarkdown(line.slice(2))}</li>`);
      continue;
    }

    if (inList) {
      html.push("</ul>");
      inList = false;
    }
    html.push(`<p>${renderInlineMarkdown(line)}</p>`);
  }

  if (inList) html.push("</ul>");
  return html.join("\n");
}

function switchTab(tabName) {
  const isBriefs = tabName === "briefs";
  el("tab-briefs").classList.toggle("active", isBriefs);
  el("tab-custom").classList.toggle("active", !isBriefs);
  el("view-briefs").classList.toggle("active", isBriefs);
  el("view-custom").classList.toggle("active", !isBriefs);
}

function renderBriefList() {
  const query = el("brief-search").value.trim().toLowerCase();
  const filtered = state.briefs.filter((b) => {
    if (!query) return true;
    return (
      b.topic.toLowerCase().includes(query) ||
      b.date.toLowerCase().includes(query) ||
      b.filename.toLowerCase().includes(query)
    );
  });

  const list = el("brief-list");
  list.innerHTML = "";

  if (!filtered.length) {
    const li = document.createElement("li");
    li.className = "muted";
    li.textContent = "No matching briefs.";
    list.appendChild(li);
    return;
  }

  for (const brief of filtered) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "brief-item" + (state.activeBrief?.id === brief.id ? " active" : "");

    const topicSpan = document.createElement("span");
    topicSpan.className = "brief-item-topic";
    topicSpan.textContent = brief.topic;

    const dateSpan = document.createElement("span");
    dateSpan.className = "brief-item-date";
    dateSpan.textContent = brief.date || brief.filename;

    btn.append(topicSpan, dateSpan);
    btn.addEventListener("click", () => selectBrief(brief));
    li.appendChild(btn);
    list.appendChild(li);
  }
}

function selectBrief(brief) {
  state.activeBrief = brief;
  renderBriefList();

  el("brief-empty").classList.add("hidden");
  el("brief-detail").classList.remove("hidden");

  el("detail-date").textContent = brief.date || "Brief";
  el("detail-filename").textContent = brief.filename;
  el("brief-rendered").innerHTML = renderMarkdown(brief.markdown);
  el("brief-raw").textContent = brief.markdown;
  updateRawToggle();
}

function updateRawToggle() {
  el("brief-rendered").classList.toggle("hidden", state.showRaw);
  el("brief-raw").classList.toggle("hidden", !state.showRaw);
  el("toggle-raw").textContent = state.showRaw ? "Formatted" : "Raw Markdown";
}

function downloadMarkdown(filename, content) {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

async function copyText(text, buttonEl) {
  if (!text) return;
  await navigator.clipboard.writeText(text);
  const prev = buttonEl.textContent;
  buttonEl.textContent = "Copied!";
  setTimeout(() => {
    buttonEl.textContent = prev;
  }, 1400);
}

async function loadBriefs() {
  const res = await fetch("/api/briefs");
  const data = await res.json();
  state.briefs = data.briefs || [];

  if (!state.briefs.length) {
    el("brief-empty").classList.remove("hidden");
    el("brief-detail").classList.add("hidden");
  } else {
    const keep = state.briefs.find((b) => b.id === state.activeBrief?.id);
    selectBrief(keep || state.briefs[0]);
  }
  renderBriefList();
}

async function loadConfig() {
  const res = await fetch("/api/config");
  const data = await res.json();
  state.allowServerKeys = Boolean(data.allow_server_keys);

  const badge = el("key-mode-badge");
  if (state.allowServerKeys) {
    badge.textContent = "BYOK / Local Keys";
    badge.classList.add("badge-accent");
  }

  const container = el("configured-topics");
  container.innerHTML = "";
  for (const topic of data.topics || []) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip";
    btn.textContent = topic;
    btn.title = "Run custom scrape for this topic";
    btn.addEventListener("click", () => {
      el("custom-topic").value = topic;
      switchTab("custom");
    });
    container.appendChild(btn);
  }
}

function restoreSessionKeys() {
  el("tavily-key").value = sessionStorage.getItem("byok_tavily") || "";
  el("gemini-key").value = sessionStorage.getItem("byok_gemini") || "";
}

function saveSessionKeys() {
  sessionStorage.setItem("byok_tavily", el("tavily-key").value);
  sessionStorage.setItem("byok_gemini", el("gemini-key").value);
}

async function handleScrapeSubmit(event) {
  event.preventDefault();
  const topic = el("custom-topic").value.trim();
  const tavilyKey = el("tavily-key").value.trim();
  const geminiKey = el("gemini-key").value.trim();
  const timeRange = el("custom-range").value;
  const maxResults = Number(el("custom-max").value);

  const statusEl = el("scrape-status");
  statusEl.classList.remove("error");

  if (!state.allowServerKeys && (!tavilyKey || !geminiKey)) {
    statusEl.classList.add("error");
    statusEl.textContent = "Enter both your Tavily and Gemini API keys.";
    return;
  }

  saveSessionKeys();
  const btn = el("run-scrape-btn");
  btn.disabled = true;
  statusEl.textContent = "Searching Tavily, extracting articles, and synthesizing brief...";

  try {
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        topic,
        tavily_api_key: tavilyKey || null,
        gemini_api_key: geminiKey || null,
        time_range: timeRange,
        max_results: maxResults,
      }),
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Request failed.");
    }

    state.customResult = data;
    el("custom-placeholder").classList.add("hidden");
    el("custom-result").classList.remove("hidden");
    el("custom-date").textContent = data.date;
    el("custom-count").textContent = `${data.articles_count} articles analyzed`;

    const sourcesStrip = el("custom-sources");
    sourcesStrip.innerHTML = "";
    for (const src of data.sources || []) {
      const pill = document.createElement("span");
      pill.className = "source-pill";
      pill.textContent = `${src.method}: ${src.title}`;
      sourcesStrip.appendChild(pill);
    }

    if (!data.markdown) {
      el("custom-rendered").innerHTML =
        "<p>No new articles were found for this topic and time range. Try widening the time range to Past week.</p>";
    } else {
      el("custom-rendered").innerHTML = renderMarkdown(data.markdown);
    }

    statusEl.textContent = "Brief generated.";
  } catch (err) {
    statusEl.classList.add("error");
    statusEl.textContent = err.message || "Failed to generate brief.";
  } finally {
    btn.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  el("tab-briefs").addEventListener("click", () => switchTab("briefs"));
  el("tab-custom").addEventListener("click", () => switchTab("custom"));
  el("refresh-briefs").addEventListener("click", loadBriefs);
  el("brief-search").addEventListener("input", renderBriefList);

  el("toggle-raw").addEventListener("click", () => {
    state.showRaw = !state.showRaw;
    updateRawToggle();
  });

  el("copy-brief").addEventListener("click", () => {
    if (state.activeBrief) copyText(state.activeBrief.markdown, el("copy-brief"));
  });

  el("download-brief").addEventListener("click", () => {
    if (state.activeBrief) downloadMarkdown(state.activeBrief.filename, state.activeBrief.markdown);
  });

  el("copy-custom").addEventListener("click", () => {
    if (state.customResult?.markdown) copyText(state.customResult.markdown, el("copy-custom"));
  });

  el("download-custom").addEventListener("click", () => {
    if (state.customResult?.markdown) {
      const slug = state.customResult.topic.toLowerCase().replace(/[^a-z0-9]+/g, "_");
      downloadMarkdown(`${state.customResult.date}_${slug}.md`, state.customResult.markdown);
    }
  });

  el("clear-keys").addEventListener("click", () => {
    sessionStorage.removeItem("byok_tavily");
    sessionStorage.removeItem("byok_gemini");
    el("tavily-key").value = "";
    el("gemini-key").value = "";
    el("scrape-status").textContent = "Cleared saved session keys.";
  });

  el("scrape-form").addEventListener("submit", handleScrapeSubmit);

  restoreSessionKeys();
  await Promise.all([loadConfig(), loadBriefs()]);
});
