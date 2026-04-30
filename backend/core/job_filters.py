"""Filtering helpers for deciding which scraped jobs are worth storing."""

from __future__ import annotations

import re

from .scraper_config import NEGATIVE_KEYWORDS


_INTERNSHIP_PATTERNS: tuple[str, ...] = (
    r"\bintern(?:ship)?s?\b",
    r"\bco[-\s]?op\b",
    r"\bcoop\b",
    r"\bextern(?:ship)?s?\b",
    r"\bapprentice(?:ship)?s?\b",
    r"\bstudent\s+(?:program|role|position|recruiting)\b",
)

_DESCRIPTION_INTERNSHIP_PATTERNS: tuple[str, ...] = (
    r"\bemployment\s+type\s*:\s*(?:internship|intern)\b",
    r"\bjob\s+type\s*:\s*(?:internship|intern)\b",
    r"\bthis\s+internship\b",
    r"\binternship\s+(?:program|position|role|opportunity)\b",
)

_NON_FULL_TIME_PATTERNS: tuple[str, ...] = (
    r"\bpart[-\s]?time\b",
    r"\bcontract(?:or)?\b",
    r"\btemporary\b",
    r"\btemp\b",
    r"\bseasonal\b",
)

_NON_SOFTWARE_TITLE_PATTERNS: tuple[str, ...] = (
    r"\b(?:customer|client|technical|product)\s+support\b",
    r"\bsupport\s+(?:engineer|specialist|analyst|technician)\b",
    r"\bfield\s+services?\b",
    r"\bfield\s+(?:service\s+)?engineer\b",
    r"\bcontrols?\s+engineer\b",
    r"\belectrical\s+(?:engineer|engineering|coordinator|designer|technician)\b",
    r"\bcivil\s+(?:engineer|engineering|coordinator|designer|technician)\b",
    r"\bmechanical\s+(?:engineer|engineering|coordinator|designer|technician)\b",
    r"\bindustrial\s+(?:engineer|engineering|coordinator|designer|technician)\b",
    r"\bmanufacturing\s+(?:engineer|engineering|coordinator|designer|technician)\b",
    r"\bfirmware\b",
    r"\bembedded\b",
    r"\bsubstation\b",
    r"\btelecommunications?\s+designer\b",
    r"\b(?:electrical|facilit(?:y|ies)|aquatics?)\s+coordinator\b",
    r"\bcleanroom\s+technician\b",
    r"\btechnician\b",
    r"\bsecurity\s+specialist\b",
    r"\bdata\s+center\s+security\b",
    r"\bproject\s+scientist\b",
    r"\bapplied\s+scientist\b",
    r"\bdata\s+scientist\b",
    r"\bscientist\b",
    r"\bresearcher\b",
    r"\bdesigner\b",
    r"\bgraduate\s+engineer\b",
)

_SOFTWARE_TITLE_PATTERNS: tuple[str, ...] = (
    r"\bsoftware\b.*\b(?:engineer|engineering|developer|dev)\b",
    r"\b(?:engineer|engineering|developer|dev)\b.*\bsoftware\b",
    r"\b(?:swe|sde)\b",
    r"\bsw\b.*\b(?:engineer|developer|dev)\b",
    r"\b(?:front[-\s]?end|frontend|back[-\s]?end|backend|full[-\s]?stack|fullstack|web|mobile|ios|android)\b.*\b(?:engineer|developer|dev)\b",
    r"\b(?:engineer|developer|dev)\b.*\b(?:front[-\s]?end|frontend|back[-\s]?end|backend|full[-\s]?stack|fullstack|web|mobile|ios|android)\b",
    r"\b(?:machine\s+learning|ml|artificial\s+intelligence|ai|ai/ml|agentic|agent|llm|generative\s+ai|computer\s+vision|nlp|deep\s+learning|natural\s+language\s+processing)\b.*\b(?:engineer|developer|dev)\b",
    r"\b(?:engineer|developer|dev)\b.*\b(?:machine\s+learning|ml|artificial\s+intelligence|ai|ai/ml|agentic|agent|llm|generative\s+ai|computer\s+vision|nlp|deep\s+learning|natural\s+language\s+processing)\b",
    r"\b(?:devops|dev\s+ops|site\s+reliability|sre|platform|cloud|infrastructure|data)\b.*\b(?:engineer|developer|dev)\b",
    r"\b(?:engineer|developer|dev)\b.*\b(?:devops|dev\s+ops|site\s+reliability|sre|platform|cloud|infrastructure|data)\b",
    r"\bdeveloper\b",
)

_NON_SOFTWARE_DEVELOPER_PATTERNS: tuple[str, ...] = (
    r"\bbusiness\s+developer\b",
    r"\bsales\s+developer\b",
    r"\bmarket(?:ing)?\s+developer\b",
)


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.lower()).strip()


def _has_pattern(value: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, value, re.IGNORECASE) for pattern in patterns)


def _has_config_negative(title: str) -> bool:
    for keyword in NEGATIVE_KEYWORDS:
        term = _normalize(str(keyword))
        if not term:
            continue
        pattern = re.escape(term).replace(r"\ ", r"\s+")
        if re.search(rf"(?<!\w){pattern}(?!\w)", title, re.IGNORECASE):
            return True
    return False


def job_filter_reason(
    title: str,
    description: str = "",
    employment_type: str = "",
) -> str | None:
    """Return None when the job is relevant, otherwise a short rejection reason."""
    normalized_title = _normalize(title)
    normalized_description = _normalize(description)
    normalized_employment_type = _normalize(employment_type)

    if not normalized_title:
        return "missing title"

    if _has_pattern(normalized_employment_type, _INTERNSHIP_PATTERNS):
        return "internship employment type"
    if _has_pattern(normalized_title, _INTERNSHIP_PATTERNS):
        return "internship title"
    if _has_pattern(normalized_description, _DESCRIPTION_INTERNSHIP_PATTERNS):
        return "internship description"

    if _has_pattern(normalized_employment_type, _NON_FULL_TIME_PATTERNS):
        return "non-full-time employment type"
    if _has_pattern(normalized_title, _NON_FULL_TIME_PATTERNS):
        return "non-full-time title"

    if _has_config_negative(normalized_title):
        return "excluded keyword"

    if _has_pattern(normalized_title, _NON_SOFTWARE_TITLE_PATTERNS):
        return "non-software title"
    if _has_pattern(normalized_title, _NON_SOFTWARE_DEVELOPER_PATTERNS):
        return "non-software developer title"

    if not _has_pattern(normalized_title, _SOFTWARE_TITLE_PATTERNS):
        return "missing software role signal"

    return None


def is_relevant_software_job(
    title: str,
    description: str = "",
    employment_type: str = "",
) -> bool:
    """Return True for full-time software-engineering-related job postings."""
    return job_filter_reason(title, description, employment_type) is None
