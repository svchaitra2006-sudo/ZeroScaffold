// 1. Scan clickable elements on the page (ignores all PII inputs like Aadhaar/PIN)
function scanNavigationElements() {
  const clickables = document.querySelectorAll("a, button, [role='button']");
  const extractedList = [];

  clickables.forEach((el, index) => {
    const text = el.innerText ? el.innerText.trim() : "";
    if (text.length > 0 && el.offsetParent !== null) {
      el.setAttribute("data-scaffold-id", index);
      extractedList.push({
        id: index,
        tag: el.tagName.toLowerCase(),
        text: text.slice(0, 80),
        href: el.getAttribute("href") || null
      });
    }
  });

  return extractedList;
}

// 2. Highlight the target button on the government website
function highlightElement(targetId) {
  // Remove previous highlights
  document.querySelectorAll("[data-scaffold-highlighted='true']").forEach((el) => {
    el.style.outline = "";
    el.style.boxShadow = "";
    el.removeAttribute("data-scaffold-highlighted");
  });

  const target = document.querySelector(`[data-scaffold-id='${targetId}']`);
  if (target) {
    target.setAttribute("data-scaffold-highlighted", "true");
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.style.outline = "4px solid #ef4444";
    target.style.boxShadow = "0 0 18px rgba(239, 68, 68, 0.85)";
    target.style.transition = "all 0.3s ease";
  }
}

// 3. Inject the Floating Circle Assistant using Shadow DOM (isolated from page CSS)
function injectFloatingAssistant() {
  if (document.getElementById("zeroscaffold-host")) return;

  const host = document.createElement("div");
  host.id = "zeroscaffold-host";
  document.body.appendChild(host);

  const shadow = host.attachShadow({ mode: "open" });

  shadow.innerHTML = `
    <style>
      :host {
        all: initial;
        font-family: Arial, sans-serif;
        position: fixed;
        bottom: 24px;
        right: 24px;
        z-index: 2147483647;
      }
      #zs-circle {
        width: 58px;
        height: 58px;
        border-radius: 50%;
        background: linear-gradient(135deg, #2563eb, #0ea5e9);
        color: white;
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
      #zs-circle:hover {
        transform: scale(1.08);
      }
      #zs-panel {
        display: none;
        position: absolute;
        bottom: 70px;
        right: 0;
        width: 300px;
        background: #ffffff;
        border-radius: 12px;
        box-shadow: 0 10px 30px rgba(15, 23, 42, 0.22);
        border: 1px solid #e2e8f0;
        padding: 14px;
        box-sizing: border-box;
      }
      #zs-panel.open {
        display: block;
      }
      .zs-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 10px;
      }
      .zs-title {
        font-size: 14px;
        font-weight: bold;
        color: #0f172a;
      }
      .zs-close {
        background: none;
        border: none;
        font-size: 16px;
        cursor: pointer;
        color: #64748b;
      }
      #zs-input {
        width: 100%;
        padding: 8px 10px;
        margin-bottom: 10px;
        border: 1px solid #cbd5e1;
        border-radius: 6px;
        font-size: 13px;
        box-sizing: border-box;
      }
      #zs-btn {
        width: 100%;
        padding: 9px;
        background: #2563eb;
        color: white;
        border: none;
        border-radius: 6px;
        cursor: pointer;
        font-weight: bold;
        font-size: 13px;
      }
      #zs-btn:hover {
        background: #1d4ed8;
      }
      #zs-status {
        margin-top: 10px;
        font-size: 12px;
        color: #475569;
        line-height: 1.4;
      }
    </style>

    <div id="zs-panel">
      <div class="zs-header">
        <span class="zs-title">ZeroScaffold Assistant</span>
        <button class="zs-close" id="zs-close">&times;</button>
      </div>
      <input type="text" id="zs-input" placeholder="e.g. How do I apply for scholarship?" />
      <button id="zs-btn">Guide Me</button>
      <div id="zs-status">Ask what you want to do on this portal.</div>
    </div>

    <button id="zs-circle" title="Open ZeroScaffold Assistant">Z</button>
  `;

  const circle = shadow.getElementById("zs-circle");
  const panel = shadow.getElementById("zs-panel");
  const closeBtn = shadow.getElementById("zs-close");
  const input = shadow.getElementById("zs-input");
  const guideBtn = shadow.getElementById("zs-btn");
  const status = shadow.getElementById("zs-status");

  circle.addEventListener("click", () => panel.classList.toggle("open"));
  closeBtn.addEventListener("click", () => panel.classList.remove("open"));

  guideBtn.addEventListener("click", async () => {
    const query = input.value.trim();
    if (!query) {
      status.innerText = "Type what you are looking for first.";
      return;
    }

    const elements = scanNavigationElements();
    status.innerText = `Scanned ${elements.length} buttons. Asking AI...`;

    try {
      const res = await fetch("http://127.0.0.1:8000/locate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, elements })
      });
      const data = await res.json();

      if (data.target_id !== -1 && data.target_id !== undefined) {
        status.innerHTML = `<strong>Step:</strong> ${data.explanation}`;
        highlightElement(data.target_id);
      } else {
        status.innerText = "No matching button found on this page.";
      }
    } catch (err) {
      status.innerText = "Backend offline (start Dileep's FastAPI server on port 8000).";
    }
  });
}

// Keep toolbar popup compatibility too
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "SCAN_PAGE") {
    sendResponse({ elements: scanNavigationElements() });
  } else if (request.action === "HIGHLIGHT_ELEMENT") {
    highlightElement(request.targetId);
    sendResponse({ status: "success" });
  }
});

// Auto-launch the floating circle on every page
injectFloatingAssistant();