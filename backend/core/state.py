from typing_extensions import TypedDict, NotRequired


class Contact(TypedDict):
    name: str
    email: str
    position: str       # e.g. "Engineering Manager"
    source: str         # "hunter" | "serper" | "tavily" | "unknown"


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
    # Absent / empty when running the CSV-based flow.
    job_title: NotRequired[str]
    job_url: NotRequired[str]
    job_description: NotRequired[str]
    # Populated by verify_node and gmail_node; surfaced to the UI as
    # `email_verification` and `gmail_draft_id` on the stored job.
    email_verification: NotRequired[str]  # "valid" | "catch_all" | "invalid" | "unknown" | "hunter_verified"
    gmail_draft_id: NotRequired[str]
