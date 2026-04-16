SCRAPER_CONFIG = {
    "search_queries": [
        "software engineer new grad",
        "new grad software developer 2026",
        "junior software engineer",
    ],
    "location": "USA",
    "sites": ["linkedin", "indeed", "glassdoor", "zip_recruiter", "google"],
    "interval_minutes": 30,
    "results_per_query": 25,
    "hours_old": 72,
    "target_role": "University Recruiter",
}

POSITIVE_KEYWORDS = [
    "new grad", "new graduate", "entry level", "entry-level",
    "junior", "early career", "university", "recent graduate",
    "associate software", "associate engineer",
    "0-2 years", "0-1 years", "1-2 years",
    "2025", "2026",
    "campus", "intern to full", "rotational",
]

NEGATIVE_KEYWORDS = [
    "senior", "staff", "principal", "lead", "architect",
    "director", "manager", "head of", "vp ",
    "7+", "8+", "10+", "5+ years", "7+ years", "10+ years",
    "distinguished",
]
