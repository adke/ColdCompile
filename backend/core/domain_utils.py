from urllib.parse import urlparse


CAREER_SUBDOMAIN_PREFIXES = {
    "apply",
    "boards",
    "career",
    "careers",
    "jobs",
    "job",
    "join",
    "recruiting",
    "recruitment",
    "talent",
    "work",
    "www",
}

HOSTED_JOB_DOMAINS = {
    "ashbyhq.com",
    "bamboohr.com",
    "greenhouse.io",
    "icims.com",
    "jobs.lever.co",
    "lever.co",
    "myworkdayjobs.com",
    "smartrecruiters.com",
    "workable.com",
    "workdayjobs.com",
}


def parse_host(value: str) -> str:
    """Return a clean hostname from a URL or host-like string."""
    if not value or not isinstance(value, str):
        return ""

    raw = value.strip()
    try:
        parsed = urlparse(raw if "://" in raw else f"https://{raw}")
        host = parsed.hostname or ""
    except Exception:
        return ""

    host = host.lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host if "." in host else ""


def normalize_email_domain(value: str) -> str:
    """Convert a website/job host into the domain people are likely emailed at."""
    host = parse_host(value)
    if not host:
        return ""

    if any(
        host == domain or host.endswith(f".{domain}")
        for domain in HOSTED_JOB_DOMAINS
    ):
        return ""

    labels = host.split(".")
    while len(labels) > 2 and labels[0] in CAREER_SUBDOMAIN_PREFIXES:
        labels = labels[1:]

    return ".".join(labels)
