if (typeof chrome === 'undefined') { window.chrome = {}; }
if (!chrome.runtime) { chrome.runtime = { onMessage: { addListener: () => {} } }; }
// ZERO-PII GUARANTEE IN CODE:
// We ONLY scan clickable link/button text, form <label>/placeholder metadata,
// and public guideline text marked [data-zs-guideline='true'].
// We NEVER read .value, .files, or .checked from any form input on the page.

function getPageType() {
  return document.body.getAttribute("data-zs-page") || "general";
}

function scanNavigationElements() {
  const clickables = document.querySelectorAll("a, button, [role='button']");
  const extractedList = [];
  let idx = 0;

  clickables.forEach((el) => {
    if (el.closest("#zeroscaffold-host")) return;
    const text = el.innerText ? el.innerText.trim().replace(/\s+/g, " ") : "";
    if (text.length > 0 && el.offsetParent !== null) {
      el.setAttribute("data-scaffold-id", String(idx));
      extractedList.push({
        id: idx,
        tag: el.tagName.toLowerCase(),
        text: text.slice(0, 100),
        href: el.getAttribute("href") || null
      });
      idx += 1;
    }
  });

  return extractedList;
}

function scanFormFieldMetadata() {
  const inputs = document.querySelectorAll("input, select, textarea");
  const fields = [];
  let idx = 0;

  inputs.forEach((el) => {
    if (el.closest("#zeroscaffold-host")) return;
    if (el.type === "hidden" || el.offsetParent === null) return;

    const group = el.closest(".field-group");
    const labelEl = el.id
      ? document.querySelector(`label[for="${el.id}"]`)
      : group
      ? group.querySelector("label")
      : null;

    const labelText = labelEl ? labelEl.innerText.trim().replace(/\s+/g, " ") : "";
    const targetNode = group || labelEl || el;
    targetNode.setAttribute("data-scaffold-field", String(idx));

    fields.push({
      id: idx,
      label: labelText.slice(0, 120),
      input_type: el.type || el.tagName.toLowerCase(),
      accept: el.getAttribute("accept") || null,
      placeholder: (el.getAttribute("placeholder") || "").slice(0, 80)
    });
    idx += 1;
  });

  return fields;
}

function scanPublicGuidelines() {
  const blocks = document.querySelectorAll("[data-zs-guideline='true']");
  const combined = Array.from(blocks)
    .map((b) => (b.innerText || "").trim())
    .join("\n\n");
  return combined.slice(0, 4000);
}

function clearHighlights() {
  document.querySelectorAll("[data-scaffold-highlighted='true']").forEach((el) => {
    el.style.outline = "";
    el.style.boxShadow = "";
    el.style.backgroundColor = "";
    el.removeAttribute("data-scaffold-highlighted");
  });
}

function highlightTarget(targetType, targetId) {
  clearHighlights();
  if (targetId === -1 || targetId === undefined || targetType === "none") return;

  const selector =
    targetType === "field"
      ? `[data-scaffold-field='${targetId}']`
      : `[data-scaffold-id='${targetId}']`;
  const target = document.querySelector(selector);

  if (target) {
    target.setAttribute("data-scaffold-highlighted", "true");
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.style.outline = "3px solid #ef4444";
    target.style.boxShadow = "0 0 18px rgba(239, 68, 68, 0.55)";
    if (targetType === "field") {
      target.style.backgroundColor = "#fef2f2";
    }
    target.style.transition = "all 0.25s ease";
  }
}

function getStarterConfig(pageType) {
  if (pageType === "guidelines") {
    return {
      welcome: "You're viewing the official Scholarship Guidelines. Ask about eligibility, documents, file sizes, or where to apply.",
      chips: ["Eligibility?", "Required documents?", "Where to apply?"]
    };
  }
  if (pageType === "form") {
    return {
      welcome: "Stuck while filling the Scholarship form? Ask about any field (RD Number, AISHE Code, photo/PDF size). I never read what you type inside inputs.",
      chips: ["What is RD Number?", "What is AISHE code?", "Photo & PDF size?"]
    };
  }
  if (pageType === "rtc-guidelines") {
    return {
      welcome: "You're viewing Revenue Dept RTC / Pahani Guidelines. Ask about required land details, fees, or where to open the request form.",
      chips: ["What is RTC / Pahani?", "RTC fees & docs?", "Where to request RTC?"]
    };
  }
  if (pageType === "rtc-form") {
    return {
      welcome: "Filling the RTC / Pahani form? Ask about Survey No., Surnoc/Hissa, Hobli, or PDF limits. Your typed values stay 100% private.",
      chips: ["What is Surnoc / Hissa?", "What is Hobli?", "PDF size limit?"]
    };
  }
  if (pageType === "dl-guidelines") {
    return {
      welcome: "You're viewing Driving License Renewal (Form 9) Guidelines. Ask about renewal window, Form 1A medical rules, fees, or where to apply.",
      chips: ["When is Form 1A needed?", "Renewal window?", "Where is Form 9?"]
    };
  }
  if (pageType === "dl-form") {
    return {
      welcome: "Filling DL Renewal Form 9? Ask about Vehicle Class codes, RTO code, Form 1 vs 1A, or upload specs. I never read your form inputs.",
      chips: ["Form 1 vs Form 1A?", "Vehicle class codes?", "Photo & PDF size?"]
    };
  }
  return {
    welcome:
      "Welcome to the demo portal! Services available:\n1. Post-Matric Scholarship\n2. RTC / Pahani Extract\n3. Driving License Renewal (Form 9)\n\nAsk about any service, deadline, or where to click.",
    chips: ["Apply Scholarship?", "Download RTC / Pahani?", "Renew Driving License?", "All deadlines?"]
  };
}

function injectFloatingAssistant() {
  if (document.getElementById("zeroscaffold-host")) return;

  const host = document.createElement("div");
  host.id = "zeroscaffold-host";
  document.body.appendChild(host);

  const shadow = host.attachShadow({ mode: "open" });
  const pageType = getPageType();
  const starter = getStarterConfig(pageType);

  shadow.innerHTML = `
    <style>
      :host {
        all: initial;
        font-family: Arial, sans-serif;
        position: fixed;
        bottom: 22px;
        right: 22px;
        z-index: 2147483647;
      }
      #zs-circle {
        width: 58px;
        height: 58px;
        border-radius: 50%;
        background: linear-gradient(135deg, #2563eb, #0ea5e9);
        color: #ffffff;
        border: none;
        cursor: pointer;
        box-shadow: 0 6px 18px rgba(37, 99, 235, 0.45);
        font-size: 22px;
        font-weight: bold;
        display: flex;
        align-items: center;
        justify-content: center;
        transition: transform 0.2s ease;
      }
      #zs-circle:hover { transform: scale(1.07); }

      #zs-panel {
        display: none;
        flex-direction: column;
        position: absolute;
        bottom: 70px;
        right: 0;
        width: 340px;
        height: 430px;
        max-height: 75vh;
        background: #ffffff;
        border-radius: 14px;
        box-shadow: 0 12px 32px rgba(15, 23, 42, 0.24);
        border: 1px solid #cbd5e1;
        overflow: hidden;
      }
      #zs-panel.open { display: flex; }

      .zs-header {
        background: #0f172a;
        color: #ffffff;
        padding: 11px 14px;
        display: flex;
        justify-content: space-between;
        align-items: center;
      }
      .zs-title { font-size: 14px; font-weight: bold; }
      .zs-sub { font-size: 10px; color: #93c5fd; display: block; margin-top: 2px; }
      .zs-actions { display: flex; align-items: center; gap: 8px; }
      .zs-clear {
        background: #334155;
        color: #ffffff;
        border: none;
        font-size: 11px;
        padding: 4px 8px;
        border-radius: 4px;
        cursor: pointer;
      }
      .zs-close {
        background: none;
        border: none;
        font-size: 18px;
        cursor: pointer;
        color: #cbd5e1;
        line-height: 1;
      }

      #zs-messages {
        flex: 1;
        padding: 12px;
        overflow-y: auto;
        background: #f8fafc;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .zs-msg {
        max-width: 88%;
        padding: 8px 11px;
        border-radius: 10px;
        font-size: 12.5px;
        line-height: 1.45;
        white-space: pre-wrap;
        word-wrap: break-word;
      }
      .zs-bot {
        align-self: flex-start;
        background: #ffffff;
        color: #0f172a;
        border: 1px solid #e2e8f0;
      }
      .zs-user {
        align-self: flex-end;
        background: #2563eb;
        color: #ffffff;
      }

      #zs-chips {
        padding: 6px 10px;
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        background: #f1f5f9;
        border-top: 1px solid #e2e8f0;
      }
      .zs-chip {
        background: #ffffff;
        border: 1px solid #93c5fd;
        color: #1d4ed8;
        font-size: 11px;
        padding: 4px 8px;
        border-radius: 999px;
        cursor: pointer;
      }
      .zs-chip:hover { background: #eff6ff; }

      .zs-input-bar {
        display: flex;
        gap: 6px;
        padding: 10px;
        border-top: 1px solid #e2e8f0;
        background: #ffffff;
      }
      #zs-input {
        flex: 1;
        padding: 8px 10px;
        border: 1px solid #cbd5e1;
        border-radius: 6px;
        font-size: 12.5px;
        outline: none;
      }
      #zs-input:focus { border-color: #2563eb; }
      #zs-btn {
        padding: 8px 13px;
        background: #2563eb;
        color: #ffffff;
        border: none;
        border-radius: 6px;
        cursor: pointer;
        font-weight: bold;
        font-size: 12.5px;
      }
      #zs-btn:hover { background: #1d4ed8; }
      #zs-btn:disabled { background: #94a3b8; cursor: wait; }
    </style>

    <div id="zs-panel">
      <div class="zs-header">
        <div>
          <span class="zs-title">ZeroScaffold Guide</span>
          <span class="zs-sub">Zero-PII Assistant â€¢ Local Demo</span>
        </div>
        <div class="zs-actions">
          <button class="zs-clear" id="zs-clear" type="button" title="Clear highlight & chat">Clear</button>
          <button class="zs-close" id="zs-close" type="button">&times;</button>
        </div>
      </div>

      <div id="zs-messages"></div>
      <div id="zs-chips"></div>

      <div class="zs-input-bar">
        <input type="text" id="zs-input" placeholder="Ask a doubt about this page..." />
        <button id="zs-btn" type="button">Ask</button>
      </div>
    </div>

    <button id="zs-circle" type="button" title="Open ZeroScaffold Assistant">Z</button>
  `;

  const circle = shadow.getElementById("zs-circle");
  const panel = shadow.getElementById("zs-panel");
  const closeBtn = shadow.getElementById("zs-close");
  const clearBtn = shadow.getElementById("zs-clear");
  const messages = shadow.getElementById("zs-messages");
  const chipsContainer = shadow.getElementById("zs-chips");
  const input = shadow.getElementById("zs-input");
  const askBtn = shadow.getElementById("zs-btn");

  let chatHistory = [];
  let isAsking = false;

  function addMessage(text, role) {
    const bubble = document.createElement("div");
    bubble.className = `zs-msg ${role === "user" ? "zs-user" : "zs-bot"}`;
    bubble.textContent = text;
    messages.appendChild(bubble);
    messages.scrollTop = messages.scrollHeight;
  }

  function resetChat() {
    clearHighlights();
    messages.innerHTML = "";
    chatHistory = [{ role: "assistant", text: starter.welcome }];
    addMessage(starter.welcome, "bot");
  }

  async function askAssistant(rawQuery) {
    const query = rawQuery.trim();
    if (!query || isAsking) return;

    isAsking = true;
    askBtn.disabled = true;
    askBtn.textContent = "...";

    addMessage(query, "user");
    input.value = "";

    const thinking = document.createElement("div");
    thinking.className = "zs-msg zs-bot";
    thinking.textContent = "Checking official guidelines & page layout...";
    messages.appendChild(thinking);
    messages.scrollTop = messages.scrollHeight;

    const payload = {
      query: query,
      page_title: document.title,
      page_type: pageType,
      elements: scanNavigationElements(),
      form_fields: scanFormFieldMetadata(),
      guideline_text: scanPublicGuidelines(),
      history: chatHistory.slice(-6)
    };

    try {
      const res = await fetch("https://zeroscaffold-api.onrender.com/assist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });

      thinking.remove();

      if (!res.ok) {
        addMessage(
          `Backend responded with HTTP ${res.status}. Make sure server/main.py has the updated /assist endpoint saved.`,
          "bot"
        );
        return;
      }

      const data = await res.json();
      const replyText = data.answer || "I checked the page, please try rephrasing your doubt.";
      addMessage(replyText, "bot");
      highlightTarget(data.target_type || "none", data.target_id);

      chatHistory.push({ role: "user", text: query });
      chatHistory.push({ role: "assistant", text: replyText });
      if (chatHistory.length > 12) {
        chatHistory = chatHistory.slice(-12);
      }
    } catch (err) {
      thinking.remove();
      addMessage(
        "Cannot reach the local backend on port 8000. Run:\nuvicorn main:app --reload --host 127.0.0.1 --port 8000",
        "bot"
      );
    } finally {
      isAsking = false;
      askBtn.disabled = false;
      askBtn.textContent = "Ask";
    }
  }

  resetChat();

  starter.chips.forEach((label) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "zs-chip";
    chip.textContent = label;
    chip.addEventListener("click", () => askAssistant(label));
    chipsContainer.appendChild(chip);
  });

  circle.addEventListener("click", () => panel.classList.toggle("open"));
  closeBtn.addEventListener("click", () => panel.classList.remove("open"));
  clearBtn.addEventListener("click", resetChat);
  askBtn.addEventListener("click", () => askAssistant(input.value));
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      askAssistant(input.value);
    }
  });
}

// Keep toolbar popup compatibility
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "SCAN_PAGE") {
    sendResponse({ elements: scanNavigationElements() });
  } else if (request.action === "HIGHLIGHT_ELEMENT") {
    highlightTarget("element", request.targetId);
    sendResponse({ status: "success" });
  }
});

injectFloatingAssistant();
