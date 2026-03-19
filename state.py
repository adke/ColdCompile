from typing_extensions import NotRequired, TypedDict


class Contact(TypedDict):
    name: str
    email: str
    position: str       # e.g. "Engineering Manager"
    source: str         # "hunter" | "tavily" | "pattern_guess"


class OutreachState(TypedDict):
    company_name: str
    target_role: str
    hunter_department: NotRequired[str]
    hunter_job_titles: NotRequired[str]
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
