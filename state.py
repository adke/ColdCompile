from typing_extensions import TypedDict, NotRequired


class Contact(TypedDict):
    name: str
    email: str
    position: str       # e.g. "Engineering Manager"
    source: str         # "hunter" | "tavily"


class OutreachState(TypedDict):
    company_name: str
    target_role: str
    company_context: str
    company_industry: str
    company_domain: str
    lead: Contact
    status: str  # pending | no_lead_found | bounced | drafted
    resume_text: str
    contacted_emails: list[str]
    selected_internship: str
    email_subject: str
    email_draft: str
    # Optional fields populated by the auto-outreach job scraper.
    # Absent / empty when running the CSV-based flow via main.py.
    job_title: NotRequired[str]
    job_url: NotRequired[str]
    job_description: NotRequired[str]
