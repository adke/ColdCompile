import os
import re
import base64
from email.message import EmailMessage
from urllib.parse import urlparse

from tavily import TavilyClient
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from pydantic import BaseModel, Field

from state import OutreachState
from contact_providers import discover_contact
from email_verifier import verify_email_smtp
from cache import read_cache, write_cache

RESEARCH_TTL = 168  # 7 days

# Domains to skip when extracting company domain from search results
SKIP_DOMAINS = {
    "linkedin.com", "wikipedia.org", "glassdoor.com", "indeed.com",
    "crunchbase.com", "bloomberg.com", "forbes.com", "techcrunch.com",
    "github.com", "twitter.com", "x.com", "facebook.com", "youtube.com",
    "reddit.com", "medium.com", "bbc.com", "cnn.com", "nytimes.com",
    "google.com", "yelp.com", "amazon.com", "apple.com",
}


def _get_llm(temperature: float = 0.0) -> ChatOpenAI:
    """Return an LLM instance backed by local Ollama."""
    return ChatOpenAI(
        model="mistral:latest",
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        temperature=temperature,
    )


# ---------------------------------------------------------------------------
# Gmail OAuth helper
# ---------------------------------------------------------------------------
_GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]


def _get_gmail_service():
    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", _GMAIL_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                "credentials.json", _GMAIL_SCOPES
            )
            creds = flow.run_local_server(port=0)
        with open("token.json", "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def _extract_domain(urls: list[str], company_name: str = "") -> str:
    """Extract the most likely company domain from search result URLs."""
    company_lower = company_name.lower().replace(" ", "")
    for url in urls:
        try:
            parsed = urlparse(url)
            host = parsed.hostname or ""
            if host.startswith("www."):
                host = host[4:]
            # Skip known non-company domains, unless the company name is in the domain
            if any(host.endswith(skip) for skip in SKIP_DOMAINS):
                if not company_lower or company_lower not in host.replace(".", ""):
                    continue
            if "." in host:
                return host
        except Exception:
            continue
    return ""


# ---------------------------------------------------------------------------
# Node 1: Research — Tavily web search for company tech context
# ---------------------------------------------------------------------------
def research_node(state: OutreachState) -> dict:
    try:
        # Check cache first
        cache_key = f"{state['company_name']} research"
        cached = read_cache("tavily", cache_key, ttl_hours=RESEARCH_TTL)
        if cached:
            return {
                "company_context": cached.get("context", ""),
                "company_domain": cached.get("domain", ""),
            }

        client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
        response = client.search(
            query=f"{state['company_name']} engineering tech stack culture",
            search_depth="basic",
            max_results=5,
        )
        results = response.get("results", [])
        snippets = [r["content"] for r in results]
        context = "\n\n".join(snippets)[:3000]

        urls = [r.get("url", "") for r in results]
        domain = _extract_domain(urls, state["company_name"])

        write_cache("tavily", cache_key, {"context": context, "domain": domain})

        return {"company_context": context, "company_domain": domain}
    except Exception as e:
        print(f"  [research] Error: {e}")
        return {"company_context": "", "company_domain": ""}


# ---------------------------------------------------------------------------
# Node 2: Classify — Industry and technology classification
# ---------------------------------------------------------------------------
def classify_node(state: OutreachState) -> dict:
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
        lines = response.content.strip().split("\n", 1)
        industry = lines[0].strip()
        tech_focus = lines[1].strip() if len(lines) > 1 else ""
        return {"company_industry": f"{industry}, {tech_focus}" if tech_focus else industry}
    except Exception as e:
        print(f"  [classify] Error: {e}")
        return {"company_industry": "Unknown"}


# ---------------------------------------------------------------------------
# Node 3: Discover Contact — Fallback chain (replaces hunter_node)
# ---------------------------------------------------------------------------
def discover_contact_node(state: OutreachState) -> dict:
    contacted = list(state.get("contacted_emails") or [])

    contact, status = discover_contact(
        company=state["company_name"],
        target_role=state["target_role"],
        contacted_emails=contacted,
    )

    if contact:
        return {"lead": contact, "status": status}
    return {"status": "no_lead_found"}


# ---------------------------------------------------------------------------
# Node 4: Verify — SMTP-based verification
# ---------------------------------------------------------------------------
def verify_node(state: OutreachState) -> dict:
    lead = state.get("lead")
    if not lead or not lead.get("email"):
        return {"status": "bounced"}

    # Skip verification for Hunter contacts (already verified)
    if lead.get("source") == "hunter":
        return {"status": "pending"}

    try:
        result = verify_email_smtp(lead["email"])
        if result == "valid":
            return {"status": "pending"}
        elif result == "catch_all":
            # Accept catch-all if we used a Hunter-confirmed pattern
            if lead.get("source") == "tavily":
                return {"status": "pending"}
            return {"status": "bounced"}
        else:
            return {"status": "bounced"}
    except Exception as e:
        # On verification failure, continue optimistically
        print(f"  [verify] Error (continuing anyway): {e}")
        return {"status": "pending"}


# ---------------------------------------------------------------------------
# Node 5: Resume Router — Match most relevant internship to company
# ---------------------------------------------------------------------------
def resume_node(state: OutreachState) -> dict:
    try:
        llm = _get_llm()
        messages = [
            SystemMessage(
                content=(
                    "You are a career advisor helping a new-grad software engineer select "
                    "the most relevant experience for a cold email.\n\n"
                    "CANDIDATE PROFILE:\n"
                    "- Adish Shah, Computer Engineering student at University of Waterloo "
                    "(graduating August 2026, 3.7 GPA)\n"
                    "- Seeking full-time Software Engineer roles starting September 2026\n\n"
                    "IMPORTANT CONSTRAINT:\n"
                    "You may ONLY reference these two most recent internships:\n"
                    "1. Boosted.ai — the candidate's experience at Boosted.ai\n"
                    "2. CharacterQuilt — the candidate's experience at CharacterQuilt\n"
                    "Do NOT reference any other internships or work experiences from the "
                    "resume. All older experiences are outdated and must be ignored.\n\n"
                    "YOUR TASK:\n"
                    "Given the candidate's resume and information about the target company, "
                    "select the ONE experience from the two above that best aligns with "
                    "the company's engineering work. Consider:\n"
                    "1. Technology overlap (languages, frameworks, cloud platforms)\n"
                    "2. Domain relevance (e.g., AI/ML work for an ML company, infrastructure "
                    "work for a cloud company)\n"
                    "3. Impact and scale of the work done\n\n"
                    "Synthesize the key achievements from that single experience into 2-3 "
                    "sentences. Include:\n"
                    "- The company/project name and role\n"
                    "- Specific technologies used that overlap with the target company\n"
                    "- A quantifiable achievement or concrete outcome if available\n\n"
                    "Do NOT invent skills or achievements not present in the resume. "
                    "Do NOT mention multiple internships -- pick only the strongest match "
                    "from Boosted.ai or CharacterQuilt.\n"
                    "Output ONLY the 2-3 sentence summary."
                )
            ),
            HumanMessage(
                content=(
                    f"RESUME:\n{state['resume_text']}\n\n"
                    f"TARGET COMPANY: {state['company_name']}\n"
                    f"INDUSTRY & TECH: {state['company_industry']}\n"
                    f"CONTEXT: {state['company_context']}"
                )
            ),
        ]
        response = llm.invoke(messages)
        return {"selected_internship": response.content}
    except Exception as e:
        print(f"  [resume] Error: {e}")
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
    body: str = Field(
        description=(
            "The email body as flowing prose, 5-7 sentences. Do NOT include any "
            "greeting (no Hi/Hello/Dear) or sign-off (no Best/Regards/Sincerely/"
            "Adish Shah). Those are added by the system automatically."
        )
    )


def write_node(state: OutreachState) -> dict:
    try:
        lead = state.get("lead") or {}
        lead_name = lead.get("name", "")
        lead_position = lead.get("position", "")

        llm = _get_llm(temperature=0.7)
        structured_llm = llm.with_structured_output(ColdEmail)

        recipient_desc = f"{lead_name}"
        if lead_position:
            recipient_desc += f", {lead_position}"
        recipient_desc += f" at {state['company_name']}"

        messages = [
            SystemMessage(
                content=(
                    "You are writing a cold outreach email from Adish Shah, a new-grad "
                    "software engineer, to a hiring decision-maker. The goal is to express "
                    "interest in a full-time Software Engineer position starting September "
                    "2026 and request a brief conversation.\n\n"
                    "RULES FOR THE BODY:\n"
                    "1. Write 5-7 sentences covering:\n"
                    "   * A specific, genuine reason for reaching out to THIS company "
                    "(reference something concrete from the company context, such as a "
                    "product, technology choice, recent initiative, or engineering blog "
                    "post)\n"
                    "   * The candidate's most relevant experience (weave the provided "
                    "experience summary in naturally, do not copy paste it)\n"
                    "   * That the candidate is graduating from University of Waterloo in "
                    "August 2026 with a Computer Engineering degree and is seeking a "
                    "full-time SWE role starting September 2026\n"
                    "   * A clear, low friction ask: a 15 minute call or whether the team "
                    "is open to new grad applications\n"
                    "2. TONE AND STYLE (critical):\n"
                    "   * Write like a real person typing a quick, thoughtful email, not "
                    "like a template or a language model. Vary your sentence length and "
                    "structure. Use casual connectors ('I noticed', 'Figured I would reach "
                    "out', 'Would love to') instead of stiff formal phrasing.\n"
                    "   * Be professional, direct, and confident. Write as a peer, not a "
                    "supplicant. Do NOT be desperate or overly humble.\n"
                    "   * Avoid formulaic AI patterns: no em dashes, no semicolons, no "
                    "overly parallel sentence structures, no 'leveraging', 'utilizing', "
                    "'passionate about', 'thrive', 'delve', 'I am excited to', or similar "
                    "overused phrases.\n"
                    "   * NEVER use the dash character anywhere in the email. Replace "
                    "dashes with commas, periods, or rephrase the sentence.\n"
                    "3. Do NOT use generic flattery ('I have always admired...', "
                    "'I am a huge fan...'). Be specific or say nothing.\n"
                    "4. CRITICAL: Do NOT include ANY greeting or sign-off in the body. "
                    "No 'Hi', 'Hello', 'Dear' at the start. No 'Best', 'Regards', "
                    "'Sincerely', or name at the end. These are added by the system.\n"
                    "5. Do NOT use bullet points, lists, or dashes. Write in flowing prose."
                )
            ),
            HumanMessage(
                content=(
                    f"Recipient: {recipient_desc}\n"
                    f"Company Industry & Tech: {state['company_industry']}\n"
                    f"Company Context: {state['company_context'][:1500]}\n"
                    f"Candidate's Most Relevant Experience:\n{state['selected_internship']}"
                )
            ),
        ]
        result = structured_llm.invoke(messages)

        body = result.body.strip()
        # Safety strip greeting/sign-off in case LLM ignores schema description
        body = re.sub(
            r"^(Hi|Hello|Dear|Hey)\s+[^,\n]*[,]?\s*\n*",
            "", body, count=1, flags=re.IGNORECASE
        ).strip()
        body = re.sub(
            r"\n\s*(Best( Regards)?|Regards|Sincerely|Cheers|Warm(ly| regards)|Thank you)"
            r"[,]?\s*\n.*$",
            "", body, flags=re.IGNORECASE | re.DOTALL
        ).strip()
        # Strip any dashes the LLM slipped in
        body = body.replace("\u2014", ", ").replace("\u2013", ", ").replace(" - ", ", ")

        subject = result.subject.strip()
        subject = subject.replace("\u2014", " ").replace("\u2013", " ").replace(" - ", " ")
        subject = subject.replace(" | ", " ").replace(" / ", " ")
        subject = re.sub(r"\s{2,}", " ", subject).strip()
        print(f"  [write] Subject ({len(subject)} chars): {subject}")
        return {"email_subject": subject, "email_draft": body}
    except Exception as e:
        print(f"  [write] Error: {e}")
        return {"email_subject": "", "email_draft": ""}


# ---------------------------------------------------------------------------
# Node 7: Gmail — Create draft in Gmail
# ---------------------------------------------------------------------------
def gmail_node(state: OutreachState) -> dict:
    try:
        lead = state.get("lead") or {}
        lead_email = lead.get("email", "")
        lead_name = lead.get("name", "")

        service = _get_gmail_service()

        msg = EmailMessage()
        msg["To"] = lead_email
        msg["Subject"] = (
            state.get("email_subject")
            or f"UWaterloo CE Grad -- SWE Interest at {state['company_name']}"
        )

        first_name = lead_name.split()[0] if lead_name else "there"
        body = f"Hi {first_name},\n\n{state['email_draft']}\n\nBest Regards,\nAdish Shah"
        msg.set_content(body)

        encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        service.users().drafts().create(
            userId="me", body={"message": {"raw": encoded}}
        ).execute()

        print(f"  [gmail] Draft created for {lead_email}")
        return {"status": "drafted"}

    except Exception as e:
        print(f"  [gmail] Error: {e}")
        return {"status": "drafted"}
