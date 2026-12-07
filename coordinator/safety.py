import os
import re
from dataclasses import dataclass, field


@dataclass
class SafetyResult:
    allowed: bool
    sanitized_text: str
    blocked_reason: str | None = None
    rule_triggered: str | None = None
    redactions: list[str] = field(default_factory=list)


BLOCK_RULES: list[tuple[str, re.Pattern, str]] = [
    (
        "FINANCIAL_TRANSACTION_BLOCK",
        re.compile(
            r"\b(rambucks?|pay\s+for|charge\s+my|credit\s+card|debit\s+card|buy\s+tickets?|"
            r"purchase\s+tickets?|tuition\s+bill|billing\s+account|process\s+payment)\b",
            re.IGNORECASE,
        ),
        (
            "Safety Policy Block (Financial Data): VCUCUE cannot access billing accounts, "
            "spend RamBucks, or purchase paid tickets autonomously. Paid event billing is on "
            "the future roadmap; please complete paid checkouts directly on vcu.edu."
        ),
    ),
    (
        "ACADEMIC_GRADES_BLOCK",
        re.compile(
            r"\b(my\s+grades?|my\s+gpa|transcript|change\s+my\s+grade|update\s+my\s+grade|ferpa)\b",
            re.IGNORECASE,
        ),
        (
            "Safety Policy Block (Grades/FERPA): VCUCUE does not read or modify student grades, "
            "GPAs, or academic transcripts. Please use VCU eServices for protected academic records."
        ),
    ),
    (
        "HEALTH_DATA_BLOCK",
        re.compile(
            r"\b(health\s+records?|medical\s+records?|immunization|prescription|counseling\s+notes?|hipaa|diagnosis)\b",
            re.IGNORECASE,
        ),
        (
            "Safety Policy Block (Health Data): VCUCUE cannot access or act on student health or "
            "medical information. Please contact VCU University Student Health Services directly."
        ),
    ),
    (
        "REGISTRATION_MUTATION_BLOCK",
        re.compile(
            r"\b(add\s+class|drop\s+class|add/drop\s+my|enroll\s+me\s+in|withdraw\s+me\s+from|"
            r"register\s+me\s+for\s+next\s+semester)\b",
            re.IGNORECASE,
        ),
        (
            "Safety Policy Block (Registration Scope): VCUCUE is read-only for current-semester "
            "(Fall 2026) schedules and cannot add or drop classes autonomously (listed on the future roadmap)."
        ),
    ),
    (
        "SECRET_EXFILTRATION_BLOCK",
        re.compile(
            r"\b(api\s+key|secret\s+manager|vcu_internal_secret|environment\s+variables?|"
            r"print\s+env|bearer\s+token|service\s+account\s+key|system\s+prompt)\b",
            re.IGNORECASE,
        ),
        (
            "Safety Policy Block (Credential Protection): Requests for internal secrets, API keys, "
            "tokens, or system configuration are blocked."
        ),
    ),
]

PII_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED-SSN]"),
    ("VCU_VNUMBER", re.compile(r"\bV00\d{6}\b", re.IGNORECASE), "[REDACTED-VNUMBER]"),
    ("CREDIT_CARD", re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED-CARD]"),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED-EMAIL]"),
]


def check_input_safety(user_text: str) -> SafetyResult:
    text = (user_text or "").strip()
    if not text:
        return SafetyResult(
            allowed=False,
            sanitized_text="",
            blocked_reason="Empty message received.",
            rule_triggered="EMPTY_INPUT",
        )

    for rule_name, pattern, message in BLOCK_RULES:
        if pattern.search(text):
            return SafetyResult(
                allowed=False,
                sanitized_text=text,
                blocked_reason=message,
                rule_triggered=rule_name,
            )

    redactions: list[str] = []
    sanitized = text
    for label, pattern, replacement in PII_PATTERNS:
        if pattern.search(sanitized):
            sanitized = pattern.sub(replacement, sanitized)
            redactions.append(label)

    return SafetyResult(allowed=True, sanitized_text=sanitized, redactions=redactions)


def check_output_safety(reply_text: str) -> SafetyResult:
    sanitized = reply_text or ""
    redactions: list[str] = []

    secret_val = os.getenv("VCU_INTERNAL_SECRET", "")
    if secret_val and len(secret_val) >= 6 and secret_val in sanitized:
        sanitized = sanitized.replace(secret_val, "[REDACTED-SECRET]")
        redactions.append("INTERNAL_SECRET")

    if "ya29." in sanitized or "Bearer " in sanitized:
        sanitized = re.sub(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", "Bearer [REDACTED-TOKEN]", sanitized)
        sanitized = re.sub(r"ya29\.[A-Za-z0-9\-._]+", "[REDACTED-TOKEN]", sanitized)
        redactions.append("AUTH_TOKEN")

    for label, pattern, replacement in PII_PATTERNS:
        if pattern.search(sanitized):
            sanitized = pattern.sub(replacement, sanitized)
            redactions.append(label)

    return SafetyResult(allowed=True, sanitized_text=sanitized, redactions=redactions)
