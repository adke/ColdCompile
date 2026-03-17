import logging
import smtplib
import socket

import dns.resolver

from cache import read_cache, write_cache

logger = logging.getLogger(__name__)

SMTP_TTL_HOURS = 720  # 30 days


def verify_email_smtp(email: str) -> str:
    """Returns 'valid', 'catch_all', or 'invalid'.

    Results are cached for 30 days.
    """
    hit = read_cache("smtp", email, ttl_hours=SMTP_TTL_HOURS)
    if hit is not None:
        logger.info("[smtp] Using cached result for %s -> %s", email, hit["result"])
        return hit["result"]

    logger.debug("[smtp] Performing live SMTP check for %s", email)
    result = _do_smtp_check(email)
    logger.info("[smtp] %s -> %s", email, result)
    write_cache("smtp", email, {"result": result})
    return result


def _do_smtp_check(email: str) -> str:
    domain = email.split("@")[1]

    # Step 1: DNS MX lookup
    try:
        mx_records = dns.resolver.resolve(domain, "MX")
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.exception.DNSException):
        return "invalid"

    mx_host = str(sorted(mx_records, key=lambda r: r.preference)[0].exchange).rstrip(".")

    # Step 2: SMTP RCPT TO check
    try:
        server = smtplib.SMTP(timeout=10)
        server.connect(mx_host, 25)
        server.ehlo("coldcompile.local")
        server.mail("verify@coldcompile.local")
        code, _ = server.rcpt(email)
        server.quit()
    except (smtplib.SMTPException, socket.timeout, OSError):
        return "catch_all"  # inconclusive

    if code == 250:
        return "valid"
    elif code == 550:
        return "invalid"
    else:
        return "catch_all"
