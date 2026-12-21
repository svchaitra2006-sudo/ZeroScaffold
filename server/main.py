import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from google import genai
from pydantic import BaseModel, Field

load_dotenv()
gemini_client = genai.Client() if os.getenv("GEMINI_API_KEY") else None
_executor = ThreadPoolExecutor(max_workers=4)

app = FastAPI(title="ZeroScaffold Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STOP_WORDS = {
    "the", "for", "and", "how", "can", "get", "find", "where", "what",
    "want", "need", "page", "this", "from", "with", "that", "you", "are",
    "does", "mean", "tell", "about", "into", "put", "fill", "enter", "which",
}
SHORT_TERMS = {"rd", "dl", "id", "kb", "mb", "1a"}


class PageElement(BaseModel):
    id: int
    tag: str
    text: str
    href: Optional[str] = None


class FormField(BaseModel):
    id: int
    label: str
    input_type: str = "text"
    accept: Optional[str] = None
    placeholder: Optional[str] = None


class LocateRequest(BaseModel):
    query: str
    elements: list[PageElement] = Field(default_factory=list)


class LocateResponse(BaseModel):
    target_id: int
    explanation: str


class AssistRequest(BaseModel):
    query: str
    page_title: str = ""
    page_type: str = "general"
    elements: list[PageElement] = Field(default_factory=list)
    form_fields: list[FormField] = Field(default_factory=list)
    guideline_text: str = ""
    history: list[dict[str, str]] = Field(default_factory=list)


class AssistResponse(BaseModel):
    answer: str = Field(description="Clear, concise answer grounded in the page info.")
    target_type: str = Field(default="none", description="Must be 'element', 'field', or 'none'.")
    target_id: int = Field(default=-1, description="Exact integer id from elements or form_fields, or -1 if none.")


SYSTEM_PROMPT = """
You are ZeroScaffold, a Zero-PII visual guide for a local e-governance demo portal.
Demo portal summary (use if asked across services from the home page):
1. Post-Matric Scholarship (Social Welfare): Deadline 31 Jan 2027; Eligibility: enrolled post-matric student, family income <= ₹2.5 Lakh, DBT/NPCI-seeded bank account; Docs: Income/Caste cert PDF <=200KB + 15-char RD Number, 10th marks card PDF <=200KB, Photo JPG <=50KB, AISHE code.
2. RTC / Pahani Extract (Revenue): Open year-round; View Only free, Certified Copy ₹15 mock fee; Needs District, Taluk, Hobli, Village, Survey No., Surnoc/Hissa (* or 0 if unsplit); ID Proof PDF <=200KB for certified copy.
3. Driving License Renewal Form 9 (Transport): Apply within 1 year before/after expiry; ₹200 mock fee; Form 1 (under 40) or Form 1A medical PDF <=200KB (age 40+ or Transport class); DL copy PDF <=200KB, Photo JPG <=50KB.

Rules:
- Answer clearly and concisely using only the page info, portal summary, and chat history.
- Understand typos and follow-ups like "1", "that one", or "it" using chat history.
- To highlight a form box, set target_type='field' and target_id to its EXACT integer id.
- To highlight a button/link, set target_type='element' and target_id to its EXACT integer id.
- Otherwise set target_type='none' and target_id=-1.
"""


def ask_gemini(payload: AssistRequest) -> Optional[AssistResponse]:
    if not gemini_client:
        return None

    history_lines = [
        f"{t.get('role', 'user').upper()}: {t.get('text', '')}"
        for t in payload.history[-6:]
    ]
    history_block = "\n".join(history_lines) if history_lines else "None"

    fields_json = json.dumps(
        [f.model_dump(exclude_none=True) for f in payload.form_fields],
        separators=(",", ":"),
    )
    elements_json = json.dumps(
        [el.model_dump(exclude_none=True) for el in payload.elements],
        separators=(",", ":"),
    )

    prompt = (
        f"PAGE: {payload.page_title} ({payload.page_type})\n"
        f"GUIDELINES:\n{payload.guideline_text[:2500]}\n"
        f"FIELDS: {fields_json}\n"
        f"ELEMENTS: {elements_json}\n"
        f"HISTORY:\n{history_block}\n"
        f"QUESTION: {payload.query}"
    )

    start = time.time()
    try:
        future = _executor.submit(
            gemini_client.interactions.create,
            model="gemini-helium",
            system_instruction=SYSTEM_PROMPT,
            input=prompt,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": AssistResponse.model_json_schema(),
            },
        )
        interaction = future.result(timeout=8)
        reply = AssistResponse.model_validate_json(interaction.output_text)

        # Guardrail: prevent Gemini from returning an ID that doesn't exist on the page
        valid_el_ids = {el.id for el in payload.elements}
        valid_field_ids = {f.id for f in payload.form_fields}
        if reply.target_type == "element" and reply.target_id not in valid_el_ids:
            reply.target_type, reply.target_id = "none", -1
        elif reply.target_type == "field" and reply.target_id not in valid_field_ids:
            reply.target_type, reply.target_id = "none", -1
        elif reply.target_type not in ("element", "field"):
            reply.target_type, reply.target_id = "none", -1

        print(f"-> Answered by Gemini in {time.time() - start:.1f}s:", reply.target_type, reply.target_id)
        return reply
    except FuturesTimeout:
        print("-> Gemini timed out (>8s), using offline rules fallback.")
        return None
    except Exception as e:
        print("-> Gemini failed, using offline rules fallback:", repr(e))
        return None


def tokenize(text: str) -> list[str]:
    return [
        w for w in re.findall(r"[a-z0-9]+", text.lower())
        if (len(w) > 2 or w in SHORT_TERMS) and w not in STOP_WORDS
    ]


def best_element_match(query: str, elements: list[PageElement]) -> Optional[PageElement]:
    words = tokenize(query)
    best_el, best_score = None, 0
    for el in elements:
        text_lower = el.text.lower()
        href_lower = (el.href or "").lower()
        score = sum((2 if w in text_lower else 0) + (1 if w in href_lower else 0) for w in words)
        if score > best_score:
            best_score = score
            best_el = el
    return best_el


def best_field_match(keywords: list[str], fields: list[FormField]) -> Optional[FormField]:
    best_f, best_score = None, 0
    for f in fields:
        hay = f"{f.label} {f.placeholder or ''}".lower()
        score = sum(1 for kw in keywords if kw in hay)
        if score > best_score:
            best_score = score
            best_f = f
    return best_f


def handle_home(q: str, elements: list[PageElement]) -> Optional[AssistResponse]:
    wants_guide = any(k in q for k in ["guideline", "rule", "notification", "circular", "instruction", "info"])

    if any(k in q for k in ["rtc", "pahani", "revenue", "land", "survey", "khata"]):
        hint = "rtc guidelines view" if wants_guide else "download rtc pahani extract rtc-form"
        el = best_element_match(hint, elements)
        if el:
            return AssistResponse(
                answer=f"Step: Click '{el.text}' (highlighted in red) for Revenue Dept RTC / Pahani details.",
                target_type="element",
                target_id=el.id,
            )

    if any(k in q for k in ["dl", "driving", "license", "licence", "transport", "form 9", "form9", "renew"]):
        hint = "dl renewal guidelines view" if wants_guide else "renew driving license form 9 dl-form"
        el = best_element_match(hint, elements)
        if el:
            return AssistResponse(
                answer=f"Step: Click '{el.text}' (highlighted in red) for Driving License Renewal (Form 9).",
                target_type="element",
                target_id=el.id,
            )

    if any(k in q for k in ["scholarship", "social welfare", "student"]):
        hint = "scholarship guidelines view" if wants_guide else "apply scholarship scholarship-form"
        el = best_element_match(hint, elements)
        if el:
            return AssistResponse(
                answer=f"Step: Click '{el.text}' (highlighted in red) for the Post-Matric Scholarship.",
                target_type="element",
                target_id=el.id,
            )

    if any(k in q for k in ["last date", "deadline", "when", "due"]):
        return AssistResponse(
            answer=(
                "Demo Deadlines Across Portal:\n"
                "• Scholarship (2026-27): 31 January 2027\n"
                "• RTC / Pahani Extract: Open year-round\n"
                "• DL Renewal (Form 9): Within 1 year before/after expiry (demo rule)"
            ),
            target_type="none",
            target_id=-1,
        )
    return None


def handle_rtc(q: str, page_type: str, elements: list[PageElement], fields: list[FormField]) -> Optional[AssistResponse]:
    if "rd number" in q or "aishe" in q or "form 1a" in q:
        return AssistResponse(
            answer="That field belongs to a different service. For the demo RTC / Pahani request, you mainly need District, Taluk, Hobli, Village, Survey Number, and Surnoc/Hissa.",
            target_type="none",
            target_id=-1,
        )

    if any(k in q for k in ["surnoc", "hissa", "subdivision", "split"]):
        f = best_field_match(["surnoc", "hissa"], fields)
        return AssistResponse(
            answer="Surnoc / Hissa Number: Subdivision codes when one main Survey Number is split across plots or owners. In the demo rules, enter '*' or '0' if the plot is unsplit.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["survey", "plot number"]):
        f = best_field_match(["survey number"], fields)
        return AssistResponse(
            answer="Survey Number: Main plot identifier printed on an old RTC copy, sale deed, or mutation register extract.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if "hobli" in q:
        f = best_field_match(["hobli"], fields)
        return AssistResponse(
            answer="Hobli: A revenue circle / subdivision inside a Taluk that groups nearby villages. Pick the Hobli listed on your previous RTC or deed.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["khata", "pid", "owner"]):
        f = best_field_match(["khata"], fields)
        return AssistResponse(
            answer="Khata Number / Owner Ref (Optional): Identifies a specific owner's account when multiple owners share one Survey Number.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["fee", "cost", "charge", "payment", "price", "free", "certified", "copy type"]):
        f = best_field_match(["copy type", "demo fee"], fields)
        return AssistResponse(
            answer="RTC Demo Fees:\n• View Only RTC: Free in this local demo\n• Certified Copy PDF: ₹15 mock fee placeholder (no real payment is collected).",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["size", "kb", "pdf", "format", "upload", "proof", "deed"]):
        f = best_field_match(["id proof", "upload"], fields)
        return AssistResponse(
            answer="RTC Upload Specs (demo guidelines):\n• ID Proof (Certified Copy only): PDF only, max 200 KB\n• Previous RTC / Deed Copy (Optional): PDF only, max 500 KB",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["eligib", "who can"]):
        return AssistResponse(
            answer="RTC Eligibility (demo): Any landowner, legal heir, tenant, or citizen checking land ownership, extent, crop entries, or mutation details.",
            target_type="none",
            target_id=-1,
        )

    if any(k in q for k in ["document", "docs", "needed", "required", "list"]):
        return AssistResponse(
            answer=(
                "Required Details & Docs (demo RTC guidelines):\n"
                "1. District, Taluk, Hobli & Village\n"
                "2. Survey Number & Surnoc/Hissa (or * / 0 if unsplit)\n"
                "3. Optional Khata Number\n"
                "4. ID Proof PDF ≤ 200 KB (Certified Copy only)\n"
                "5. Optional Previous RTC / Deed PDF ≤ 500 KB"
            ),
            target_type="none",
            target_id=-1,
        )

    if any(k in q for k in ["last date", "deadline", "timeline", "how long", "when"]):
        return AssistResponse(
            answer="RTC Demo Timeline: Open year-round. View-only preview is instant; demo certified copy is listed as 1–2 working days.",
            target_type="none",
            target_id=-1,
        )

    if any(k in q for k in ["apply", "proceed", "open form", "request form", "where"]):
        if page_type == "rtc-form":
            return AssistResponse(
                answer="You're already on the RTC / Pahani Request Form. Fill the land details above and click 'Generate / Request RTC (Local Demo)'.",
                target_type="none",
                target_id=-1,
            )
        el = best_element_match("proceed rtc request form rtc-form", elements)
        if el:
            return AssistResponse(
                answer=f"Step: Click '{el.text}' (highlighted in red) to open the RTC request form.",
                target_type="element",
                target_id=el.id,
            )

    if any(k in q for k in ["what is rtc", "pahani", "rtc mean"]):
        return AssistResponse(
            answer="RTC / Pahani stands for Record of Rights, Tenancy and Crops. It tracks land ownership, plot extent, soil type, crops grown, and mutation references.",
            target_type="none",
            target_id=-1,
        )

    return None


def handle_dl(q: str, page_type: str, elements: list[PageElement], fields: list[FormField]) -> Optional[AssistResponse]:
    if "rd number" in q or "aishe" in q or "surnoc" in q or "hobli" in q:
        return AssistResponse(
            answer="That field belongs to a different service. For Driving License Renewal (Form 9), focus on DL Number, Vehicle Class, RTO Code, and Form 1 / Form 1A.",
            target_type="none",
            target_id=-1,
        )

    # Check Form 1A / medical BEFORE Form 1 so "1a" doesn't collide with "form 1"
    if any(k in q for k in ["form 1a", "form1a", "1a", "medical", "doctor", "40", "forty"]):
        f = best_field_match(["form 1a", "medical"], fields)
        return AssistResponse(
            answer="Form 1A (Medical Certificate): Doctor-signed fitness certificate required in these demo guidelines if the applicant is age 40+ or renewing a Commercial/Transport class license. Upload as PDF ≤ 200 KB.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["form 1", "form1", "self-declaration", "self declaration", "fitness"]):
        f = best_field_match(["medical / fitness", "form 1"], fields)
        return AssistResponse(
            answer="Form 1 (Self-Declaration): Physical fitness declaration for non-transport DL applicants under age 40 (demo rule). Applicants 40+ or Transport class use Form 1A instead.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["lmv", "mcwg", "trans", "vehicle class", "class"]):
        f = best_field_match(["vehicle class"], fields)
        return AssistResponse(
            answer="Vehicle Class Codes:\n• LMV: Light Motor Vehicle (car)\n• MCWG: Motorcycle with Gear\n• TRANS: Commercial / Transport Vehicle (triggers Form 1A in demo rules)",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["rto", "office code", "issuing office"]):
        f = best_field_match(["rto", "issuing office"], fields)
        return AssistResponse(
            answer="RTO / Issuing Office Code: Code of the Regional Transport Office printed near the top of your license (demo format: KA-04 / KA-50).",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["dl number", "license number", "licence number", "format"]):
        f = best_field_match(["existing driving license number"], fields)
        return AssistResponse(
            answer="Existing DL Number: Printed on the front of your license card (demo format: KA01 20180012345).",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["photo", "passport", "jpg", "jpeg", "image"]):
        f = best_field_match(["photo", "photograph"], fields)
        return AssistResponse(
            answer="Passport Photo Spec (DL demo guidelines):\n• Format: JPG / JPEG only\n• Max size: 50 KB\n• Clear front-facing photo against a light background.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["size", "kb", "pdf", "upload", "address proof"]):
        f = best_field_match(["existing driving license copy", "upload"], fields)
        return AssistResponse(
            answer=(
                "DL Renewal Upload Specs (demo guidelines):\n"
                "• Existing DL Copy (front & back): PDF only, max 200 KB\n"
                "• Form 1A Medical Certificate (if 40+ / Transport): PDF only, max 200 KB\n"
                "• Address Proof (optional): PDF only, max 200 KB\n"
                "• Passport Photo: JPG/JPEG only, max 50 KB"
            ),
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["fee", "cost", "charge", "payment", "price"]):
        return AssistResponse(
            answer="DL Renewal Demo Fee: ₹200 base placeholder (no real payment is collected in this local sandbox).",
            target_type="none",
            target_id=-1,
        )

    if any(k in q for k in ["eligib", "who can", "last date", "deadline", "expiry", "window", "when"]):
        f = best_field_match(["expiry"], fields)
        return AssistResponse(
            answer="Renewal Window (demo rule): Submit Form 9 within 1 year before or after your Driving License expiry date to avoid a re-test. Applicants 40+ or Transport class must attach Form 1A.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["document", "docs", "needed", "required", "list"]):
        return AssistResponse(
            answer=(
                "Required Documents (DL Form 9 demo guidelines):\n"
                "1. Existing DL Number & DL Copy (PDF ≤ 200 KB)\n"
                "2. Form 1 (under 40) or Form 1A Medical Certificate (PDF ≤ 200 KB, age 40+ / Transport)\n"
                "3. Passport Photo (JPG/JPEG ≤ 50 KB)\n"
                "4. Optional Address Proof PDF ≤ 200 KB (only if changing address)"
            ),
            target_type="none",
            target_id=-1,
        )

    if any(k in q for k in ["apply", "proceed", "open form", "where"]):
        if page_type == "dl-form":
            return AssistResponse(
                answer="You're already on Form 9. Fill your DL details above and click 'Submit Form 9 Renewal (Local Demo)'.",
                target_type="none",
                target_id=-1,
            )
        el = best_element_match("proceed form 9 application dl-form", elements)
        if el:
            return AssistResponse(
                answer=f"Step: Click '{el.text}' (highlighted in red) to open the Form 9 renewal form.",
                target_type="element",
                target_id=el.id,
            )

    if "form 9" in q or "form9" in q:
        return AssistResponse(
            answer="Form 9 is the standard application form for Driving License renewal.",
            target_type="none",
            target_id=-1,
        )

    return None


def handle_scholarship(q: str, page_type: str, elements: list[PageElement], fields: list[FormField]) -> Optional[AssistResponse]:
    if any(k in q for k in ["rd number", "rd no", " rd ", "rd?", "income certificate number"]) or q.strip() == "rd":
        f = best_field_match(["rd number", "income certificate rd"], fields)
        return AssistResponse(
            answer=(
                "RD Number: A 15-character reference code printed on the top right of your Income or Caste Certificate "
                "(usually starts with 'RD', issued by the Taluk / Tahsildar office).\n\n"
                + ("I highlighted the exact box on the form where you enter it." if f else "You'll enter this on the online application form.")
            ),
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["aishe", "college code", "institution code"]):
        f = best_field_match(["aishe", "college code"], fields)
        return AssistResponse(
            answer="Institution AISHE Code: A unique code identifying your college (usually starts with 'C-' for colleges or 'U-' for universities). Check your bonafide certificate or ask your college office.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["ifsc", "dbt", "npci", "bank", "seeded"]):
        f = best_field_match(["ifsc", "dbt"], fields)
        return AssistResponse(
            answer="Bank IFSC & DBT Seeding: Enter the 11-character IFSC code printed on the student's own bank passbook. Per the demo guidelines, the account needs to be DBT/NPCI seeded.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["name", "spelling", "initial", "ssc", "10th", "marks card"]):
        f = best_field_match(["full name", "ssc"], fields)
        return AssistResponse(
            answer="Name Rule: Enter your full name matching your 10th / SSC Marks Card (same initials and spacing) to avoid verification mismatch.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["photo", "passport", "jpg", "jpeg", "image"]):
        f = best_field_match(["photo", "photograph"], fields)
        return AssistResponse(
            answer="Passport Photo Spec (Scholarship demo guidelines):\n• Format: JPG or JPEG only\n• Max size: 50 KB\n• Clear front-facing photo against a light background.",
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["size", "kb", "pdf", "format", "upload"]):
        f = best_field_match(["upload", "pdf"], fields)
        return AssistResponse(
            answer=(
                "Scholarship Upload Specs (demo guidelines):\n"
                "• Income Certificate: PDF only, max 200 KB\n"
                "• Caste Certificate (if applicable): PDF only, max 200 KB\n"
                "• 10th / SSC Marks Card: PDF only, max 200 KB\n"
                "• Passport Photo: JPG/JPEG only, max 50 KB"
            ),
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["eligib", "who can apply", "income limit", "limit", "criteria"]):
        f = best_field_match(["annual family income"], fields)
        return AssistResponse(
            answer=(
                "Eligibility (Scholarship demo guidelines):\n"
                "• Resident enrolled in a recognized post-matric college/degree program (2026-27)\n"
                "• Annual family income: ₹2,50,000 (₹2.5 Lakh) or below\n"
                "• Active DBT/NPCI-seeded bank account in the student's own name"
            ),
            target_type="field" if f else "none",
            target_id=f.id if f else -1,
        )

    if any(k in q for k in ["document", "docs", "needed", "required", "list"]):
        return AssistResponse(
            answer=(
                "Required Documents (Scholarship demo guidelines):\n"
                "1. Income Certificate (PDF ≤ 200 KB + 15-char RD Number)\n"
                "2. Caste / Category Certificate, if applicable (PDF ≤ 200 KB)\n"
                "3. 10th / SSC Marks Card (PDF ≤ 200 KB)\n"
                "4. Passport Photograph (JPG/JPEG ≤ 50 KB)\n"
                "5. College AISHE Code & DBT-seeded bank IFSC"
            ),
            target_type="none",
            target_id=-1,
        )

    if any(k in q for k in ["last date", "deadline", "when", "due"]):
        return AssistResponse(
            answer="Scholarship Demo Deadline: 31 January 2027 (Notification SWD/DEMO/2026-27/01).",
            target_type="none",
            target_id=-1,
        )

    if any(k in q for k in ["apply", "proceed", "open form", "where"]):
        if page_type == "form":
            return AssistResponse(
                answer="You're already on the Scholarship Application Form. Fill the fields above and click 'Submit Application (Local Demo)'.",
                target_type="none",
                target_id=-1,
            )
        el = best_element_match("proceed online application form scholarship-form", elements)
        if el:
            return AssistResponse(
                answer=f"Step: Click '{el.text}' (highlighted in red) to open the scholarship application form.",
                target_type="element",
                target_id=el.id,
            )

    return None


@app.get("/")
def health_check():
    return {"status": "ok", "gemini_ready": gemini_client is not None}


@app.post("/locate", response_model=LocateResponse)
def locate_element(payload: LocateRequest):
    match = best_element_match(payload.query, payload.elements)
    if match:
        return LocateResponse(
            target_id=match.id,
            explanation=f"Click '{match.text}'.",
        )
    return LocateResponse(
        target_id=-1,
        explanation="No matching button found on this page.",
    )


@app.post("/assist", response_model=AssistResponse)
def assist_user(payload: AssistRequest):
    q = payload.query.lower()
    pt = payload.page_type

    # Global privacy reassurance across all pages
    if any(k in q for k in ["aadhaar", "aadhar", "pin", "password", "privacy", "safe", "pii"]):
        return AssistResponse(
            answer=(
                "ZeroScaffold does not read or transmit anything you type in Aadhaar, PIN, or other personal fields. "
                "On this local sandbox, only use fake test values."
            ),
            target_type="none",
            target_id=-1,
        )

    # Try Gemini AI first; falls back to offline rules below if API/internet fails
    ai_resp = ask_gemini(payload)
    if ai_resp:
        return ai_resp

    # Department-aware offline fallback routing
    resp = None
    if pt == "home":
        resp = handle_home(q, payload.elements)
    elif pt in ("rtc-guidelines", "rtc-form"):
        resp = handle_rtc(q, pt, payload.elements, payload.form_fields)
    elif pt in ("dl-guidelines", "dl-form"):
        resp = handle_dl(q, pt, payload.elements, payload.form_fields)
    elif pt in ("guidelines", "form"):
        resp = handle_scholarship(q, pt, payload.elements, payload.form_fields)

    if resp:
        return resp

    # Generic fallback against current page's form labels, then buttons/links
    field = best_field_match(tokenize(q), payload.form_fields)
    if field:
        return AssistResponse(
            answer=f"I found the matching form field: '{field.label}'. Fill this according to the official guidelines sidebar.",
            target_type="field",
            target_id=field.id,
        )

    el = best_element_match(q, payload.elements)
    if el:
        return AssistResponse(
            answer=f"Step: Click '{el.text}' (highlighted in red) on this page.",
            target_type="element",
            target_id=el.id,
        )

    return AssistResponse(
        answer="I couldn't find an exact match for that question on this page. Try one of the quick-question chips above, or ask about documents, fees, deadlines, or specific field names.",
        target_type="none",
        target_id=-1,
    )