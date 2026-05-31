import logging
import os
import re
import base64
from email.message import EmailMessage

from tavily import TavilyClient
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from pydantic import BaseModel, Field, SecretStr

from .state import OutreachState
from .contact_providers import discover_contact
from .domain_utils import normalize_email_domain, parse_host
from .email_verifier import verify_email
from .cache import read_cache, write_cache, run_stats
from .paths import CREDENTIALS_PATH, TOKEN_PATH

logger = logging.getLogger(__name__)

# Installed Ollama models (run `ollama list`). Prefer a small model on low-RAM machines.
LOCAL_OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "gemma3:latest")

RESEARCH_TTL = 168  # 7 days

ALLOWED_INTERNSHIP_COMPANIES = ("Boosted.ai", "CharacterQuilt")
ALLOWED_INTERNSHIP_COMPANY_KEYS = {"boosted", "boostedai", "characterquilt"}

# Domains to skip when extracting company domain from search results
SKIP_DOMAINS = {
    "linkedin.com", "wikipedia.org", "glassdoor.com", "indeed.com",
    "crunchbase.com", "bloomberg.com", "forbes.com", "techcrunch.com",
    "github.com", "twitter.com", "x.com", "facebook.com", "youtube.com",
    "reddit.com", "medium.com", "bbc.com", "cnn.com", "nytimes.com",
    "google.com", "yelp.com", "amazon.com", "apple.com",
    "teamblind.com", "blind.com", "levels.fyi", "levelsfyi.com",
    "substack.com", "pragmaticengineer.com", "thenewstack.io",
    "refactoring.fm", "bytebytego.com", "himalayas.app",
    "ziprecruiter.com", "jobsbyculture.com", "builtin.com",
    "wellfound.com", "angel.co", "lever.co", "greenhouse.io",
    "careers.google.com", "news.ycombinator.com", "ycombinator.com",
    "techradar.com", "wired.com", "theverge.com", "arstechnica.com",
}


def _stringify_ai_content(content: str | list[str | dict]) -> str:
    """Normalize AIMessage.content to str (Chat models may return str or block lists)."""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict):
            t = block.get("text")
            parts.append(t if isinstance(t, str) else "")
        else:
            parts.append("")
    return "".join(parts)


def _company_key(company_name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", company_name.lower())


def _is_allowed_internship_company(company_name: str) -> bool:
    return _company_key(company_name) in ALLOWED_INTERNSHIP_COMPANY_KEYS


def _target_company_employment_claim_found(text: str, target_company: str) -> bool:
    company = target_company.strip()
    if not text or len(_company_key(company)) < 4:
        return False
    company_ref = rf"(?<![A-Za-z0-9]){re.escape(company)}(?![A-Za-z0-9])"
    patterns = [
        rf"\b(?:during|in)\s+my\s+(?:time|internship|role|work|experience)\s+at\s+{company_ref}",
        rf"\b(?:my|the)\s+(?:internship|role|work|experience|time)\s+at\s+{company_ref}",
        rf"\bat\s+{company_ref}\s*,?\s+as\s+(?:a|an)\b",
        rf"\b(?:worked|interned)\s+(?:at|for)\s+{company_ref}\b",
        rf"\bfor\s+{company_ref}\s+as\s+(?:a|an)\b",
    ]
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in patterns)


def _mentions_target_as_past_company(text: str, target_company: str) -> bool:
    return (
        not _is_allowed_internship_company(target_company)
        and _target_company_employment_claim_found(text, target_company)
    )


def _split_sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part.strip()]


def _without_target_employment_claim_sentences(text: str, target_company: str) -> str:
    sentences = [
        sentence
        for sentence in _split_sentences(text)
        if not _target_company_employment_claim_found(sentence, target_company)
    ]
    return " ".join(sentences).strip()


def _get_llm(temperature: float = 0.0) -> ChatOpenAI:
    """Return an LLM instance backed by local Ollama (classify, light tasks)."""
    return ChatOpenAI(
        model=LOCAL_OLLAMA_MODEL,
        base_url="http://localhost:11434/v1",
        api_key=SecretStr("ollama"),
        temperature=temperature,
    )


def _get_writing_llm(temperature: float = 0.0) -> ChatOpenAI:
    """Return an LLM for resume / experience selection (local Ollama)."""
    return ChatOpenAI(
        model=LOCAL_OLLAMA_MODEL,
        base_url="http://localhost:11434/v1",
        api_key=SecretStr("ollama"),
        temperature=temperature,
    )


def _get_email_llm(temperature: float = 0.0) -> ChatOpenAI:
    """Draft cold email via OpenRouter (OPENROUTER_EMAIL_MODEL or google/gemma-4-31b-it). Requires OPENROUTER_API_KEY."""
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError(
            "OPENROUTER_API_KEY must be set for email generation (load_dotenv in main)."
        )
    model = os.environ.get("OPENROUTER_EMAIL_MODEL", "google/gemma-4-31b-it")
    return ChatOpenAI(
        model=model,
        base_url="https://openrouter.ai/api/v1",
        api_key=SecretStr(api_key),
        temperature=temperature,
    )


# ---------------------------------------------------------------------------
# Gmail OAuth helper
# ---------------------------------------------------------------------------
_GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]

# Appended to every Gmail draft signature (plain text; clients linkify URLs).
_CANDIDATE_WEBSITE = "https://www.adishs.com/"
_CANDIDATE_LINKEDIN = "https://www.linkedin.com/in/adish-shah/"


def _get_gmail_service():
    creds = None
    token_path = str(TOKEN_PATH)
    credentials_path = str(CREDENTIALS_PATH)
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, _GMAIL_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(credentials_path):
                raise RuntimeError(
                    f"Gmail credentials.json not found at {credentials_path}. "
                    "Upload it via Settings or place it in the backend/ directory."
                )
            flow = InstalledAppFlow.from_client_secrets_file(
                credentials_path, _GMAIL_SCOPES
            )
            creds = flow.run_local_server(port=0)
        with open(token_path, "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def _parse_host(url: str) -> str:
    """Extract clean hostname from a URL, or empty string on failure."""
    return parse_host(url)


def _extract_domain(urls: list[str], company_name: str = "") -> str:
    """Extract the most likely company domain from search result URLs.

    Prefers domains whose name contains the company name (e.g. notion.so for
    Notion), then falls back to the first non-skipped domain.
    """
    company_lower = company_name.lower().replace(" ", "").replace("-", "")

    # First pass: prefer domains that contain the company name
    for url in urls:
        host = _parse_host(url)
        if not host:
            continue
        host_core = host.lower().replace(".", "").replace("-", "")
        if company_lower and company_lower in host_core:
            normalized = normalize_email_domain(host)
            if normalized:
                return normalized

    # Second pass: first non-skip domain (still allow if company name is in it)
    for url in urls:
        host = _parse_host(url)
        if not host:
            continue
        host_core = host.lower().replace(".", "").replace("-", "")
        is_skip = any(host.endswith(skip) for skip in SKIP_DOMAINS)
        if is_skip and not (company_lower and company_lower in host_core):
            continue
        normalized = normalize_email_domain(host)
        if normalized:
            return normalized
    return ""


# ---------------------------------------------------------------------------
# Node 1: Research — Tavily web search for company tech context
# ---------------------------------------------------------------------------
def research_company(company: str, explicit_domain: str = "") -> dict:
    """Fetch company research context + domain (cache-first, Tavily fallback).

    Shared by `research_node` (the pipeline) and the outreach compose flow. When
    the company is not in the cache, performs the same Tavily search the pipeline
    uses and writes the result back to the cache.
    """
    explicit = normalize_email_domain(explicit_domain or "")
    try:
        cache_key = f"{company} research"
        cached = read_cache("tavily", cache_key, ttl_hours=RESEARCH_TTL)
        if cached:
            logger.info("[research] Using cached research for %s", company)
            cached_domain = normalize_email_domain(cached.get("domain", ""))
            return {
                "company_context": cached.get("context", ""),
                "company_domain": explicit or cached_domain,
            }

        logger.info("[tavily] API call -> research search for '%s'", company)
        run_stats["tavily_api_calls"] += 1
        client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
        response = client.search(
            query=f"{company} engineering tech stack culture", # this needs to improve
            search_depth="basic",
            max_results=5,
        )
        results = response.get("results", [])
        snippets = [r["content"] for r in results]
        context = "\n\n".join(snippets)[:3000]

        urls = [r.get("url", "") for r in results]
        extracted_domain = _extract_domain(urls, company)
        # Preserve explicit domain (targets.csv / manual contact) if already set
        domain = explicit or extracted_domain
        logger.info("[research] Got %d results for %s (domain: %s)", len(results), company, domain or "none")

        write_cache("tavily", cache_key, {"context": context, "domain": domain})

        return {"company_context": context, "company_domain": domain}
    except Exception as e:
        logger.error("[research] Error for %s: %s", company, e)
        return {"company_context": "", "company_domain": explicit}


def research_node(state: OutreachState) -> dict:
    company = state["company_name"]
    logger.info("[research] Starting for %s", company)
    return research_company(company, state.get("company_domain") or "")


# ---------------------------------------------------------------------------
# Node 2: Classify — Industry and technology classification
# ---------------------------------------------------------------------------
def classify_node(state: OutreachState) -> dict:
    logger.info("[classify] Classifying %s", state["company_name"])
    try:
        llm = _get_llm()
        messages = [
            SystemMessage(
                content=(
                    "You are an industry and technology classifier for a job search system.\n\n"
                    "Given context about a company, respond with EXACTLY two lines:\n"
                    "Line 1: The company's industry (e.g., 'FinTech', 'HealthTech', "
                    "'E-commerce', 'DevTools', 'Cybersecurity', 'Cloud Infrastructure', "
                    "'AdTech', 'AI/ML Platform')\n"
                    "Line 2: Their primary engineering focus areas and key technologies, "
                    "in a comma-separated list (e.g., 'distributed systems, Kubernetes, "
                    "Go, real-time data pipelines')\n\n"
                    "Output ONLY these two lines, nothing else."
                )
            ),
            HumanMessage(content=state["company_context"] or "No context available."),
        ]
        response = llm.invoke(messages)
        text = _stringify_ai_content(response.content).strip()
        lines = text.split("\n", 1)
        industry = lines[0].strip()
        tech_focus = lines[1].strip() if len(lines) > 1 else ""
        logger.info("[classify] %s -> %s", state["company_name"], industry)
        return {"company_industry": f"{industry}, {tech_focus}" if tech_focus else industry}
    except Exception as e:
        logger.error("[classify] Error for %s: %s", state["company_name"], e)
        return {"company_industry": "Unknown"}


# ---------------------------------------------------------------------------
# Node 3: Discover Contact — Fallback chain (replaces hunter_node)
# ---------------------------------------------------------------------------
def discover_contact_node(state: OutreachState) -> dict:
    logger.info("[discover_contact] Finding contact for %s", state["company_name"])
    contacted = list(state.get("contacted_emails") or [])

    domain = (state.get("company_domain") or "").strip()
    if not domain:
        logger.warning("[discover_contact] No domain for %s, skipping", state["company_name"])
        return {"status": "no_lead_found", "company_domain": ""}

    contact, status = discover_contact(
        company=state["company_name"],
        target_role=state["target_role"],
        contacted_emails=contacted,
        company_domain=domain,
    )

    if contact:
        logger.info("[discover_contact] Found: %s <%s> [%s]", contact["name"], contact["email"], contact["source"])
        return {"lead": contact, "status": status, "company_domain": domain}
    logger.info("[discover_contact] No lead found for %s", state["company_name"])
    return {"status": "no_lead_found", "company_domain": domain}


# ---------------------------------------------------------------------------
# Node 4: Verify — MyEmailVerifier (skipped for Hunter-sourced leads)
# ---------------------------------------------------------------------------
def verify_node(state: OutreachState) -> dict:
    lead = state.get("lead")
    if not lead or not lead.get("email"):
        logger.info("[verify] No email to verify, marking bounced")
        return {"status": "bounced", "email_verification": "invalid"}

    source = lead.get("source", "")
    if source == "hunter":
        logger.info("[verify] Skipping MyEmailVerifier for Hunter-verified %s", lead["email"])
        return {"status": "pending", "email_verification": "hunter_verified"}

    result = verify_email(lead["email"])
    logger.info("[verify] %s -> %s (source=%s)", lead["email"], result, source or "?")
    if result in ("valid", "catch_all"):
        return {"status": "pending", "email_verification": result}
    return {"status": "bounced", "email_verification": result}


# ---------------------------------------------------------------------------
# Node 5: Resume Router — Match strongest resume evidence to company
# ---------------------------------------------------------------------------
def _build_resume_system_prompt(extra_instruction: str = "") -> str:
    prompt = (
        "You are a career advisor extracting source-accurate, impact-driven "
        "candidate evidence for cold outreach emails.\n\n"
        "SOURCE BOUNDARIES (CRITICAL):\n"
        "- RECIPIENT COMPANY / TARGET COMPANY is the company Adish is emailing. "
        "It is not Adish's past employer, internship, project owner, or client.\n"
        "- RESUME is the only source for Adish's employers, roles, projects, "
        "technologies, and metrics.\n"
        "- Company research and job descriptions are selection context only. "
        "Use them to decide which resume facts are relevant, but NEVER write "
        "them as Adish's background.\n"
        "- You may mention the recipient company when explaining why the "
        "resume evidence is relevant. Do not imply Adish already worked "
        "there.\n\n"
        "CANDIDATE: Adish Shah, Computer Engineering at University of Waterloo "
        "(3.7 GPA). Seeking full-time Software Engineering roles.\n\n"
        "ALLOWED SOURCE MATERIAL:\n"
        "1. Pick exactly ONE internship/work experience from the resume: "
        f"{ALLOWED_INTERNSHIP_COMPANIES[0]} or {ALLOWED_INTERNSHIP_COMPANIES[1]}.\n"
        "2. You may add exactly ONE candidate project from the resume as "
        "supplemental evidence, especially AI-agent projects, if it strengthens "
        "the match.\n"
        "3. All other employers/work experiences are outdated. Ignore them "
        "completely. Projects are allowed only when they appear in the resume "
        "as candidate projects.\n\n"
        "SELECTION CRITERIA (in priority order):\n"
        "1. Technology overlap with the recipient company or role\n"
        "2. Domain relevance, especially AI agents, backend systems, infra, "
        "data, and product workflows\n"
        "3. Scale and measurable impact of the work\n\n"
        "OUTPUT REQUIREMENTS:\n"
        "Write exactly 2-3 concise sentences in first person.\n"
        "Sentence 1: Start with 'At Boosted.ai...' or 'At CharacterQuilt...' "
        "and describe what Adish built using specific technologies from the "
        "resume.\n"
        "Sentence 2: State a concrete impact metric from that same resume "
        "experience, such as a percentage, time saved, speedup, user scale, "
        "or data scale.\n"
        "Sentence 3 (optional): If a relevant AI-agent or software project "
        "exists in the resume, begin with 'In a related project...' or "
        "'I also built...' and mention its technologies or impact. Otherwise, "
        "use one more concrete detail from the chosen internship.\n\n"
        "HARD RULES:\n"
        "- Never describe candidate experience as happening at the recipient "
        "company. Avoid phrases like 'At [recipient company]' or 'During my "
        "time at [recipient company]' when discussing Adish's background.\n"
        "- Never use the recipient company's products, customers, role title, "
        "responsibilities, or tech stack as if they were Adish's past work.\n"
        "- Do NOT mention both internships. Pick the single strongest "
        "internship match.\n"
        "- You MUST include at least one number or metric from the resume "
        "(do NOT invent metrics).\n"
        "- You MUST name specific technologies from the resume, not generic "
        "categories.\n"
        "- Do NOT use buzzwords like 'leveraged', 'utilized', 'spearheaded'.\n"
        "- Output ONLY the 2-3 sentence resume evidence summary, nothing else."
    )
    if extra_instruction:
        prompt += f"\n\nCORRECTION REQUIRED:\n{extra_instruction}"
    return prompt


def resume_node(state: OutreachState) -> dict:
    logger.info("[resume] Selecting best experience for %s", state["company_name"])
    try:
        llm = _get_writing_llm()
        target_company = state["company_name"]
        messages = [
            SystemMessage(content=_build_resume_system_prompt()),
            HumanMessage(
                content=(
                    f"RESUME (only source for candidate history):\n{state['resume_text']}\n\n"
                    f"RECIPIENT COMPANY (selection context only): {target_company}\n"
                    f"INDUSTRY & TECH: {state['company_industry']}\n"
                    f"CONTEXT: {state['company_context']}"
                )
            ),
        ]
        response = llm.invoke(messages)
        summary = _stringify_ai_content(response.content)
        if _mentions_target_as_past_company(summary, target_company):
            logger.warning(
                "[resume] Summary for %s implied candidate worked there; retrying",
                target_company,
            )
            retry_messages = [
                SystemMessage(
                    content=_build_resume_system_prompt(
                        f"The previous output incorrectly implied Adish worked at {target_company}. "
                        f"{target_company} is only the recipient company. Rewrite "
                        "using one allowed internship source company and, optionally, "
                        "one resume project. You may mention the recipient company "
                        "only as a fit connection, not as Adish's experience."
                    )
                ),
                messages[1],
            ]
            response = llm.invoke(retry_messages)
            summary = _stringify_ai_content(response.content)
            if _mentions_target_as_past_company(summary, target_company):
                cleaned = _without_target_employment_claim_sentences(summary, target_company)
                logger.warning(
                    "[resume] Removed target-company employment claim from summary for %s",
                    target_company,
                )
                summary = cleaned
        logger.info("[resume] Selected experience for %s (%d chars)", state["company_name"], len(summary))
        return {"selected_internship": summary}
    except Exception as e:
        logger.error("[resume] Error for %s: %s", state["company_name"], e)
        return {"selected_internship": ""}


# ---------------------------------------------------------------------------
# Node 6: Writer — Draft personalized cold email
# ---------------------------------------------------------------------------
class ColdEmail(BaseModel):
    subject: str = Field(
        description=(
            "Email subject line. MUST be 6 to 9 words. NEVER exceed 9 words. "
            "If you write more than 9 words the email will BREAK and the "
            "recipient will see a mangled subject. This is critical. "
            "You will be fired if the subject exceeds 9 words. "
            "Count your words before responding. "
            "Make it specific to the company: mention the company name plus a "
            "product, technical domain, or initiative. "
            "Do NOT use dashes, pipes, slashes, or separators. "
            "Do NOT use generic words like 'Inquiry', 'Opportunity', or "
            "'Introduction'. "
            "Examples: 'New Grad SWE Interested in Stripe Payments', "
            "'UWaterloo Grad Excited About Datadog Observability'"
        )
    )
    opening: str = Field(
        description=(
            "Paragraph 1 (2 concise sentences): Self-introduction and company/job hook. "
            "Introduce Adish Shah and University of Waterloo Computer Engineering, "
            "then reference something specific about the company or the job posting. "
            "Do NOT include any greeting (no Hi/Hello/Dear). Write flowing prose only."
        )
    )
    experience: str = Field(
        description=(
            "Paragraph 2 (2-3 sentences): Relevant internship experience, "
            "optional resume project evidence, quantifiable impact, and why it "
            "makes the candidate a strong fit for THIS company's work or THIS "
            "specific role. Must include at least one concrete metric or number "
            "from the provided candidate evidence. NEVER say Adish worked at "
            "the recipient company unless the candidate evidence explicitly "
            "names that company as an allowed past employer. "
            "Write flowing prose only."
        )
    )
    ask: str = Field(
        description=(
            "Paragraph 3 (1 concise sentence, 2 max): State interest in full-time Software "
            "Engineering roles and make a clear, low-friction ask (15-min chat, "
            "connect with the hiring manager, or ask about new grad openings). "
            "Do NOT include any sign-off (no Best/Regards/Sincerely/name). "
            "Write flowing prose only."
        )
    )


def _build_generic_system_prompt() -> str:
    """System prompt for the CSV-based cold outreach flow (no specific job posting)."""
    return (
        "You are writing a cold outreach email from Adish Shah to a hiring "
        "decision-maker. Your goal: get a reply by showing genuine knowledge "
        "of the company, demonstrating relevant experience with real impact, "
        "and making a low-friction ask.\n\n"
        "You will produce THREE separate paragraphs as structured output "
        "fields: 'opening', 'experience', and 'ask'. Each field becomes its "
        "own paragraph in the final email. Do NOT merge content across fields.\n\n"
        "Keep the final email concise: aim for 120-170 words before the "
        "greeting and signature. Prefer 5 total sentences: 2 opening, "
        "2 experience, and 1 ask.\n\n"
        "SOURCE BOUNDARY: Company context describes the recipient company. "
        "Candidate experience describes Adish only. Use the provided "
        "candidate evidence as the only source for Adish's past employers, "
        "roles, projects, technologies, and metrics. NEVER say Adish worked "
        "at the recipient company unless the candidate evidence explicitly "
        "names that company as an allowed past employer.\n\n"
        "===== PARAGRAPH 1 — OPENING (field: opening) =====\n\n"
        "Write exactly 2 concise sentences.\n"
        "Sentence 1: Introduce yourself. You are Adish Shah, a Computer "
        "Engineering student at the University of Waterloo.\n"
        "Sentence 2: Reference something SPECIFIC about this company from the "
        "provided context. This must be a concrete detail: a named product, a "
        "specific technology choice, an engineering blog post title, a recent "
        "initiative, or a technical challenge the company is known for. "
        "Generic statements like 'your innovative work' or 'your engineering "
        "culture' are FORBIDDEN. If you cannot find a specific detail, name "
        "the company's core product and what it does.\n\n"
        "===== PARAGRAPH 2 — EXPERIENCE + FIT (field: experience) =====\n\n"
        "Write 2-3 sentences.\n"
        "Sentence 3: Describe your most relevant internship experience and, "
        "when useful, one resume project from the provided candidate evidence. "
        "Weave it in naturally, do NOT copy-paste it verbatim.\n"
        "Sentence 4: State at least one concrete, quantifiable impact from "
        "that evidence (a number, percentage, scale metric, or measurable "
        "outcome). This MUST come from the provided candidate evidence.\n"
        "Sentence 5: Connect your experience to what this company does. "
        "Explain specifically why the skills and results from your resume evidence "
        "would translate to their engineering challenges.\n\n"
        "===== PARAGRAPH 3 — ASK (field: ask) =====\n\n"
        "Write exactly 1 concise sentence.\n"
        "Sentence 6: State that you are looking for full-time Software "
        "Engineering roles.\n"
        "Make a clear, low-friction ask in the same sentence. Either request "
        "a brief 15-minute call, or ask whether the team is open to new grad "
        "applications. Keep it casual and confident.\n\n"
    )


def _build_job_system_prompt(job_title: str) -> str:
    """System prompt for the auto-outreach flow where a specific job posting exists."""
    return (
        "You are writing a cold outreach email from Adish Shah to a hiring "
        "decision-maker. A SPECIFIC job posting has been found at this company. "
        "Your goal: get a reply by LEADING with the job opportunity, showing "
        "why you are a strong fit for that specific role, and making a "
        "low-friction ask.\n\n"
        "IMPORTANT TONAL DIFFERENCE: This email is different from a generic "
        "cold email. You are reaching out BECAUSE a specific opportunity exists "
        "at this company. Lead with the job posting. The recipient should "
        "immediately know which role you are talking about and why you are a "
        "strong match for it.\n\n"
        "You will produce THREE separate paragraphs as structured output "
        "fields: 'opening', 'experience', and 'ask'. Each field becomes its "
        "own paragraph in the final email. Do NOT merge content across fields.\n\n"
        "Keep the final email concise: aim for 120-170 words before the "
        "greeting and signature. Prefer 5 total sentences: 2 opening, "
        "2 experience, and 1 ask.\n\n"
        "SOURCE BOUNDARY: Job/company context describes the recipient company "
        "and the open role. Candidate experience describes Adish only. Use the "
        "provided candidate evidence as the only source for Adish's past "
        "employers, roles, projects, technologies, and metrics. NEVER say "
        "Adish worked at the recipient company unless the candidate evidence "
        "explicitly names that company as an allowed past employer.\n\n"
        "===== PARAGRAPH 1 — OPENING (field: opening) =====\n\n"
        "Write exactly 2 concise sentences.\n"
        "Sentence 1: Introduce yourself. You are Adish Shah, a Computer "
        "Engineering student at the University of Waterloo.\n"
        f"Sentence 2: Immediately reference the specific job posting "
        f"('{job_title}'). State that you came across this role and explain "
        "what specifically drew you to it. Tie this to a concrete detail about "
        "the company from the research context or the job description: a named "
        "product, a technology, a team initiative, or an engineering challenge. "
        "Do NOT use generic phrases like 'your innovative work' or 'your "
        "engineering culture'. If a Job Posting URL is provided, include it "
        "naturally in this sentence (e.g., 'I came across the Software Engineer "
        "posting (URL) and was drawn to it because of...'). The URL lets the "
        "recipient know exactly which posting you are referencing.\n\n"
        "===== PARAGRAPH 2 — EXPERIENCE + FIT (field: experience) =====\n\n"
        "Write 2-3 sentences.\n"
        "Sentence 3: Describe your most relevant internship experience and, "
        "when useful, one resume project from the provided candidate evidence. "
        "Weave it in naturally, do NOT copy-paste it verbatim.\n"
        "Sentence 4: State at least one concrete, quantifiable impact from "
        "that evidence (a number, percentage, scale metric, or measurable "
        "outcome). This MUST come from the provided candidate evidence.\n"
        "Sentence 5: Connect your experience directly to the requirements or "
        "responsibilities listed in the job posting. Explain WHY the skills "
        "and results from your resume evidence make you a strong fit for THIS "
        "specific role and team.\n\n"
        "===== PARAGRAPH 3 — ASK (field: ask) =====\n\n"
        "Write exactly 1 concise sentence.\n"
        f"Sentence 6: State that you are actively looking for full-time "
        "Software Engineering roles. Mention that you plan to apply (or have "
        "already applied) through the posting. Make a clear, low-friction ask "
        "in the same sentence, either asking whether they could connect you "
        "with the hiring manager or requesting a brief 15-minute chat. "
        "Keep it casual and confident.\n\n"
    )


_WRITE_STYLE_RULES = (
    "===== TONE AND STYLE RULES =====\n\n"
    "- Write like a real person sending a thoughtful email, not a template "
    "or a language model. Vary sentence length. Mix short punchy sentences "
    "with longer ones.\n"
    "- Keep the email tight. Do not add extra setup, disclaimers, or repeated "
    "fit sentences once the point is clear.\n"
    "- Be professional, direct, and confident. Write as a peer reaching "
    "out, not someone begging for a job.\n"
    "- Use natural connectors: 'I noticed', 'Figured I would reach out', "
    "'Would love to chat', 'I have been following'.\n"
    "- NEVER use these words or phrases anywhere in the email: 'passionate "
    "about', 'thrive', 'delve', 'leveraging', 'utilizing', 'I am excited "
    "to', 'I have always admired', 'I am a huge fan', 'resonates with me', "
    "'struck a chord', 'collaborative solutions', 'social capital'.\n"
    "- NEVER use em dashes, en dashes, or the ' - ' pattern. Use commas, "
    "periods, or rephrase instead.\n"
    "- NEVER use semicolons.\n"
    "- NEVER use bullet points, numbered lists, or any list formatting.\n"
    "- Write in flowing prose only.\n\n"
    "===== SOURCE ACCURACY RULES =====\n\n"
    "- Treat the recipient company as the outreach target, not as Adish's "
    "past employer.\n"
    "- Candidate work, projects, technologies, and metrics must come only "
    "from the Candidate's Most Relevant Experience block.\n"
    "- Company context and job descriptions may be used only for the company "
    "hook and the fit connection.\n"
    "- Never write 'During my time at [recipient company]', 'At [recipient "
    "company], as...', or any wording that implies Adish already worked "
    "there unless the candidate evidence explicitly says so.\n\n"
    "===== CRITICAL FORMATTING =====\n\n"
    "- Each output field (opening, experience, ask) becomes a SEPARATE "
    "paragraph in the final email. Write each field as a self-contained "
    "block of flowing prose.\n"
    "- Do NOT include ANY greeting (no Hi/Hello/Dear) in the opening field.\n"
    "- Do NOT include ANY sign-off (no Best/Regards/Sincerely/name) in "
    "the ask field.\n"
    "- The system adds 'Hi [FirstName],' before and 'Best Regards,\\n"
    "Adish Shah' after your content automatically.\n\n"
    "===== EXAMPLE OF GOOD OUTPUT =====\n\n"
    "opening: \"I'm Adish Shah, a Computer Engineering student at the "
    "University of Waterloo. I came across Stripe's recent work on the "
    "Sorbet type checker for Ruby and the performance improvements your "
    "team shipped to the payments API latency.\"\n\n"
    "experience: \"During my internship at Boosted.ai, I built a real-time "
    "data pipeline using Python and AWS that processed financial signals "
    "for ML models, reducing end-to-end latency by 35%. That kind of "
    "performance-critical backend work feels like a direct match for the "
    "infrastructure challenges at Stripe.\"\n\n"
    "ask: \"I'm actively looking for full-time Software Engineering roles "
    "and would love to chat. Would you be open to a quick 15-minute call "
    "about new grad opportunities on your team?\"\n\n"
    "===== EXAMPLE OF BAD OUTPUT (do NOT write like this) =====\n\n"
    "opening: \"I came across your Engineering Spotlight article and it "
    "really struck a chord with me. The focus on collaborative solutions "
    "and continuous learning resonates deeply with my own passion.\"\n"
    "WHY IT IS BAD: No self-introduction, no specific company detail, "
    "uses banned phrases ('struck a chord', 'resonates', 'passion'), "
    "vague article reference.\n\n"
    "experience: \"I have experience in software engineering and have "
    "worked on various projects.\"\n"
    "WHY IT IS BAD: No specific company or role named, no technologies, "
    "no metrics, completely generic.\n"
)


def write_node(state: OutreachState) -> dict:
    try:
        lead = state.get("lead") or {}
        lead_name = lead.get("name", "")
        lead_position = lead.get("position", "")
        target_company = state["company_name"]

        llm = _get_email_llm(temperature=0.7)
        structured_llm = llm.with_structured_output(ColdEmail)

        recipient_desc = f"{lead_name}"
        if lead_position:
            recipient_desc += f", {lead_position}"
        recipient_desc += f" at {target_company}"

        job_title = (state.get("job_title") or "").strip()
        has_job_context = bool(job_title)

        if has_job_context:
            system_content = _build_job_system_prompt(job_title) + _WRITE_STYLE_RULES
        else:
            system_content = _build_generic_system_prompt() + _WRITE_STYLE_RULES

        human_parts = [
            f"Recipient: {recipient_desc}",
            f"Recipient Company Boundary: {target_company} is the outreach "
            "target, not Adish's past employer or project owner.",
            f"Company Industry & Tech: {state['company_industry']}",
            f"Company Context: {state['company_context'][:1500]}",
            "Candidate's Most Relevant Experience (only source for Adish's "
            f"past work/projects/metrics):\n{state['selected_internship']}",
        ]
        if has_job_context:
            job_desc = (state.get("job_description") or "")[:1500]
            job_url = (state.get("job_url") or "").strip()
            human_parts.append(f"\nJob Posting Title: {job_title}")
            if job_url:
                human_parts.append(f"Job Posting URL: {job_url}")
            if job_desc:
                human_parts.append(f"Job Description Excerpt:\n{job_desc}")

        messages = [
            SystemMessage(content=system_content),
            HumanMessage(content="\n".join(human_parts)),
        ]
        raw = structured_llm.invoke(messages)
        email = raw if isinstance(raw, ColdEmail) else ColdEmail.model_validate(raw)
        if _mentions_target_as_past_company(email.experience, target_company):
            logger.warning(
                "[write] Draft for %s implied candidate worked there; retrying",
                target_company,
            )
            repair_messages = [
                SystemMessage(
                    content=(
                        system_content
                        + "\n\nFINAL SOURCE ACCURACY CORRECTION:\n"
                        + f"The previous draft incorrectly implied Adish worked "
                        f"at {target_company}. {target_company} is only the "
                        "recipient company. Rewrite the experience paragraph "
                        "so it names the real resume source company/project "
                        "from the candidate evidence and keeps the company/job "
                        "context only as a fit connection."
                    )
                ),
                HumanMessage(content="\n".join(human_parts)),
            ]
            raw = structured_llm.invoke(repair_messages)
            email = raw if isinstance(raw, ColdEmail) else ColdEmail.model_validate(raw)
            if _mentions_target_as_past_company(email.experience, target_company):
                logger.warning(
                    "[write] Retry for %s still contained target-company employment phrasing",
                    target_company,
                )
                cleaned_experience = _without_target_employment_claim_sentences(
                    email.experience,
                    target_company,
                )
                if cleaned_experience:
                    email.experience = cleaned_experience

        # Assemble body from three structured paragraphs
        paragraphs = [
            email.opening.strip(),
            email.experience.strip(),
            email.ask.strip(),
        ]
        # Strip any greeting the model may have prepended to the opening
        paragraphs[0] = re.sub(
            r"^(Hi|Hello|Dear|Hey)\s+[^,\n]*[,]?\s*\n*",
            "", paragraphs[0], count=1, flags=re.IGNORECASE
        ).strip()
        # Strip any sign-off the model may have appended to the ask
        paragraphs[-1] = re.sub(
            r"\n\s*(Best( Regards)?|Regards|Sincerely|Cheers|Warm(ly| regards)|Thank you)"
            r"[,]?\s*\n.*$",
            "", paragraphs[-1], flags=re.IGNORECASE | re.DOTALL
        ).strip()

        body = "\n\n".join(p for p in paragraphs if p)
        body = body.replace("\u2014", ", ").replace("\u2013", ", ").replace(" - ", ", ")

        subject = email.subject.strip()
        subject = subject.replace("\u2014", " ").replace("\u2013", " ").replace(" - ", " ")
        subject = subject.replace(" | ", " ").replace(" / ", " ")
        subject = re.sub(r"\s{2,}", " ", subject).strip()
        logger.info("[write] Subject for %s: %s", state["company_name"], subject)
        return {"email_subject": subject, "email_draft": body}
    except Exception as e:
        logger.error("[write] Error for %s: %s", state["company_name"], e)
        return {"email_subject": "", "email_draft": ""}


# ---------------------------------------------------------------------------
# Email assembly + Gmail draft helpers (shared by gmail_node and outreach API)
# ---------------------------------------------------------------------------
def assemble_email_body(lead_name: str, core_body: str) -> str:
    """Wrap the LLM-written paragraphs with the greeting + standard signature.

    Produces the full email text exactly as it appears in the Gmail draft, so
    copy-to-clipboard and the created draft are identical.
    """
    first_name = lead_name.split()[0] if lead_name else "there"
    signature = (
        "Best Regards,\n"
        "Adish Shah\n"
        f"Website: {_CANDIDATE_WEBSITE}\n"
        f"LinkedIn: {_CANDIDATE_LINKEDIN}"
    )
    return f"Hi {first_name},\n\n{core_body}\n\n{signature}"


def create_gmail_draft(to: str, subject: str, body: str) -> str:
    """Create a Gmail draft and return its id. `body` is used verbatim."""
    service = _get_gmail_service()
    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    response = service.users().drafts().create(
        userId="me", body={"message": {"raw": encoded}}
    ).execute()
    return str(response.get("id") or "")


# ---------------------------------------------------------------------------
# Node 7: Gmail — Create draft in Gmail
# ---------------------------------------------------------------------------
def gmail_node(state: OutreachState) -> dict:
    logger.info("[gmail] Creating draft for %s", state["company_name"])
    try:
        lead = state.get("lead") or {}
        lead_email = lead.get("email", "")
        lead_name = lead.get("name", "")

        subject = (
            state.get("email_subject")
            or f"UWaterloo CE Grad -- SWE Interest at {state['company_name']}"
        )
        body = assemble_email_body(lead_name, state["email_draft"])
        draft_id = create_gmail_draft(lead_email, subject, body)

        logger.info("[gmail] Draft created for %s <%s> (id=%s)", lead_name, lead_email, draft_id or "?")
        return {"status": "drafted", "gmail_draft_id": draft_id}

    except Exception as e:
        logger.error("[gmail] Error for %s: %s", state["company_name"], e)
        return {"status": "drafted"}


# ---------------------------------------------------------------------------
# Outreach compose — initial / follow-up drafting for a known contact
# ---------------------------------------------------------------------------
def _build_followup_system_prompt() -> str:
    """System prompt for a short follow-up to someone already emailed once."""
    return (
        "You are writing a SHORT, polite FOLLOW-UP email from Adish Shah to a "
        "hiring decision-maker he has ALREADY emailed once before. The previous "
        "email is provided for context. Your goal: gently resurface the earlier "
        "note, add one concrete reason to reply, and make a low-friction ask. "
        "Keep it noticeably shorter than a first-touch email.\n\n"
        "You will produce THREE separate paragraph fields: 'opening', "
        "'experience', and 'ask'. Each becomes its own paragraph in the final "
        "email. Do NOT merge content across fields.\n\n"
        "Keep the WHOLE email under 90 words.\n\n"
        "SOURCE BOUNDARY: Company context describes the recipient company. "
        "Candidate experience describes Adish only, sourced from the provided "
        "candidate evidence. NEVER say Adish worked at the recipient company "
        "unless the candidate evidence explicitly names that company as an "
        "allowed past employer.\n\n"
        "===== PARAGRAPH 1 - OPENING (field: opening) =====\n\n"
        "Write exactly 1-2 sentences. Reference that you reached out previously "
        "(for example 'I wanted to follow up on my note from last week') and "
        "restate in one clause your interest in full-time Software Engineering "
        "roles at the company. Do NOT include any greeting.\n\n"
        "===== PARAGRAPH 2 - VALUE (field: experience) =====\n\n"
        "Write 1-2 sentences. Add ONE concrete, fresh reason to engage: a "
        "specific resume metric or project from the candidate evidence, or a "
        "specific company detail. Honor the additional instructions from Adish "
        "if provided. Do NOT repeat the previous email verbatim.\n\n"
        "===== PARAGRAPH 3 - ASK (field: ask) =====\n\n"
        "Write exactly 1 sentence: a casual, low-friction ask (a quick 15-minute "
        "chat, or whether they are open to new grad applications). Do NOT "
        "include any sign-off.\n\n"
    )


def compose_email(
    *,
    mode: str,
    company: str,
    lead: dict,
    company_context: str,
    company_industry: str,
    resume_evidence: str,
    prior_touches: list[dict] | None = None,
    user_prompt: str = "",
) -> dict:
    """Draft an initial or follow-up email for a known contact.

    Returns ``{"subject", "body"}`` where ``body`` is the FULL email text
    (greeting + paragraphs + signature), ready to copy or save as a draft.
    """
    lead_name = lead.get("name", "")
    lead_position = lead.get("position", "")

    recipient_desc = f"{lead_name}" if lead_name else "the recipient"
    if lead_position:
        recipient_desc += f", {lead_position}"
    recipient_desc += f" at {company}"

    llm = _get_email_llm(temperature=0.7)
    structured_llm = llm.with_structured_output(ColdEmail)

    if mode == "follow_up":
        system_content = _build_followup_system_prompt() + _WRITE_STYLE_RULES
    else:
        system_content = _build_generic_system_prompt() + _WRITE_STYLE_RULES

    human_parts = [
        f"Recipient: {recipient_desc}",
        f"Recipient Company Boundary: {company} is the outreach target, not "
        "Adish's past employer or project owner.",
        f"Company Industry & Tech: {company_industry or 'Unknown'}",
        f"Company Context: {(company_context or '')[:1500]}",
        "Candidate's Most Relevant Experience (only source for Adish's past "
        f"work/projects/metrics):\n{resume_evidence}",
    ]
    if (user_prompt or "").strip():
        human_parts.append(
            "\nAdditional instructions from Adish (high priority, follow "
            f"these):\n{user_prompt.strip()}"
        )
    if mode == "follow_up" and prior_touches:
        prev = next(
            (t for t in reversed(prior_touches) if (t.get("body") or "").strip()),
            None,
        )
        if prev:
            human_parts.append(
                f"\nPrevious email already sent to this person on "
                f"{prev.get('date', '')}:\n"
                f"Subject: {prev.get('subject', '')}\n{prev.get('body', '')}"
            )

    messages = [
        SystemMessage(content=system_content),
        HumanMessage(content="\n".join(human_parts)),
    ]
    raw = structured_llm.invoke(messages)
    email = raw if isinstance(raw, ColdEmail) else ColdEmail.model_validate(raw)

    if _mentions_target_as_past_company(email.experience, company):
        cleaned = _without_target_employment_claim_sentences(email.experience, company)
        if cleaned:
            email.experience = cleaned

    paragraphs = [email.opening.strip(), email.experience.strip(), email.ask.strip()]
    paragraphs[0] = re.sub(
        r"^(Hi|Hello|Dear|Hey)\s+[^,\n]*[,]?\s*\n*",
        "", paragraphs[0], count=1, flags=re.IGNORECASE,
    ).strip()
    paragraphs[-1] = re.sub(
        r"\n\s*(Best( Regards)?|Regards|Sincerely|Cheers|Warm(ly| regards)|Thank you)"
        r"[,]?\s*\n.*$",
        "", paragraphs[-1], flags=re.IGNORECASE | re.DOTALL,
    ).strip()

    core_body = "\n\n".join(p for p in paragraphs if p)
    core_body = core_body.replace("\u2014", ", ").replace("\u2013", ", ").replace(" - ", ", ")

    subject = email.subject.strip()
    subject = subject.replace("\u2014", " ").replace("\u2013", " ").replace(" - ", " ")
    subject = subject.replace(" | ", " ").replace(" / ", " ")
    subject = re.sub(r"\s{2,}", " ", subject).strip()

    body = assemble_email_body(lead_name, core_body)
    return {"subject": subject, "body": body}
