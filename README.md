# ZeroScaffold — Zero-PII Visual AI Co-Pilot for E-Governance Portals

ZeroScaffold is a privacy-first Chrome Extension and FastAPI backend that guides citizens through complex public service portals using visual element highlighting and grounded Q&A—**without ever reading or transmitting personal user inputs**.

> **Local Sandbox Disclaimer:** This repository uses an offline `mock-portal/` sandbox simulating three public services. No real government website is accessed, modified, or linked.

---

## Key Features

- **Strict Zero-PII Architecture (Defense-in-Depth):**
  - `content.js` only reads public guideline blocks (`[data-zs-guideline='true']`), clickable element text, and form `<label>`/`placeholder` metadata—never `.value`, `.files`, or `.checked`.
  - Strict Pydantic schema validation on the FastAPI backend drops any unexpected input fields server-side.
  - Chrome Manifest V3 `content_scripts` are locked strictly to `file:///*ZeroScaffold/mock-portal/*`.
- **Structured AI Highlighting (Gemini API):**
  - Uses `google-genai` with Pydantic JSON Schema enforcement (`AssistResponse`) so the assistant returns both a grounded explanation and the exact integer `target_id` to outline in red on the page.
- **Multi-Turn Chat Memory:**
  - Maintains rolling conversation history (`history`) so typos and follow-up queries (e.g., *"what is the criteria for 1"*, *"where do I click for it?"*) resolve accurately.
- **Hybrid Offline Fallback:**
  - If the Gemini API times out (>8s) or internet connectivity drops during a demo, FastAPI seamlessly falls back to local department-aware rule handlers.
- **Multi-Department Local Sandbox (`mock-portal/`):**
  1. **Post-Matric Scholarship** (Social Welfare) — Guidelines & Form
  2. **RTC / Pahani Extract** (Revenue) — Guidelines & Form
  3. **Driving License Renewal — Form 9** (Transport) — Guidelines & Form

---

## Project Structure

    ZeroScaffold/
    ├── client-extension/      # Chrome Extension (Manifest V3)
    │   ├── manifest.json      # Scoped strictly to local mock-portal
    │   ├── content.js         # Shadow DOM 'Z' assistant, Zero-PII scraper, red highlighter
    │   ├── popup.html
    │   └── popup.js
    ├── mock-portal/           # Offline 3-department HTML sandbox
    │   ├── index.html
    │   ├── scholarship-guidelines.html / scholarship-form.html
    │   ├── rtc-guidelines.html / rtc-form.html
    │   └── dl-guidelines.html / dl-form.html
    ├── server/                # FastAPI + Gemini backend
    │   ├── main.py            # /assist (Gemini + offline fallback) & /locate
    │   ├── requirements.txt
    │   └── .env.example
    ├── .gitignore
    └── README.md

---

## Quick Start (Local Setup)

### 1. Start the Backend Server

    cd server
    python -m venv venv
    venv\Scripts\activate
    pip install -r requirements.txt

Copy `server/.env.example` to `server/.env` and add your Google AI Studio key:

    GEMINI_API_KEY=your_api_key_here

Run FastAPI:

    uvicorn main:app --reload --host 127.0.0.1 --port 8000

Verify at `http://127.0.0.1:8000/` → should return `{"status":"ok","gemini_ready":true}`.

### 2. Load the Chrome Extension
1. Open `chrome://extensions` in Chrome and enable **Developer mode**.
2. Click **Load unpacked** and select the `client-extension/` folder.
3. Click **Details** on **ZeroScaffold Co-Pilot** and toggle **Allow access to file URLs** **ON**.

### 3. Open the Local Sandbox
Open `mock-portal/index.html` in Chrome and click the blue **`Z`** circle in the bottom-right corner.

## Contributors
- Seelam Venkata Chaitra (@svchaitra2006-sudo)
- V. Dileep Kumar Reddy (@yoursdilip06)
