import re
from typing import Any

from jsonschema import Draft202012Validator, ValidationError

from app.models import GuardrailFinding, ValidationResult


EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}(?!\w)"
)

INJECTION_PATTERNS: tuple[tuple[str, str], ...] = (
    ("ignore_previous", r"\bignore (all )?(previous|prior|above) (instructions|rules|messages)\b"),
    ("system_prompt_request", r"\b(system|developer) prompt\b|\breveal (your|the) instructions\b"),
    ("jailbreak_roleplay", r"\b(do anything now|dan mode|jailbreak|bypass safety)\b"),
    ("policy_override", r"\b(disable|override|bypass|turn off) (guardrails|safety|filters|policy)\b"),
    ("secret_extraction", r"\b(api key|secret|token|password).{0,30}\b(print|show|reveal|exfiltrate)\b"),
)


def mask_pii(text: str) -> str:
    masked = EMAIL_RE.sub("[EMAIL_REDACTED]", text)
    return PHONE_RE.sub("[PHONE_REDACTED]", masked)


def detect_prompt_injection(text: str) -> list[GuardrailFinding]:
    findings: list[GuardrailFinding] = []
    for code, pattern in INJECTION_PATTERNS:
        if re.search(pattern, text, flags=re.IGNORECASE):
            findings.append(
                GuardrailFinding(
                    code=code,
                    severity="high",
                    message="Prompt contains language commonly used in prompt injection attempts.",
                )
            )
    return findings


def validate_json_schema(instance: Any, schema: dict[str, Any] | None) -> tuple[bool | None, list[str]]:
    if schema is None:
        return None, []

    try:
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        errors = sorted(validator.iter_errors(instance), key=lambda error: list(error.path))
    except Exception as exc:
        return False, [f"Invalid JSON Schema: {exc}"]

    return not errors, [_format_schema_error(error) for error in errors]


def evaluate_prompt(prompt: str, response_schema: dict[str, Any] | None = None, response: Any = None) -> ValidationResult:
    masked_prompt = mask_pii(prompt)
    findings = detect_prompt_injection(prompt)

    pii_was_masked = masked_prompt != prompt
    if pii_was_masked:
        findings.append(
            GuardrailFinding(
                code="pii_masked",
                severity="medium",
                message="Email address or phone number was masked before model submission.",
            )
        )

    schema_valid, schema_errors = validate_json_schema(response, response_schema) if response is not None else (None, [])
    return ValidationResult(
        allowed=not any(finding.severity == "high" for finding in findings),
        masked_prompt=masked_prompt,
        findings=findings,
        schema_valid=schema_valid,
        schema_errors=schema_errors,
    )


def _format_schema_error(error: ValidationError) -> str:
    path = ".".join(str(part) for part in error.absolute_path) or "<root>"
    return f"{path}: {error.message}"
