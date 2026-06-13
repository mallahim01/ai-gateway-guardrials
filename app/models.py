from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class GatewayRequest(BaseModel):
    tenant_id: str = Field(..., min_length=2, max_length=64)
    prompt: str = Field(..., min_length=1, max_length=8000)
    model: str | None = Field(default=None, max_length=100)
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=500, ge=1, le=4000)
    response_schema: dict[str, Any] | None = Field(
        default=None,
        description="Optional JSON Schema used to validate JSON model output.",
    )

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "tenant_id": "tenant_acme",
            "prompt": "Return JSON with a concise project risk summary.",
            "temperature": 0.2,
            "max_tokens": 300,
            "response_schema": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "risk_level": {"type": "string", "enum": ["low", "medium", "high"]},
                },
                "required": ["summary", "risk_level"],
                "additionalProperties": False,
            },
        }
    })

    @field_validator("tenant_id")
    @classmethod
    def tenant_id_is_simple(cls, value: str) -> str:
        allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
        if any(character not in allowed for character in value):
            raise ValueError("tenant_id may contain only letters, numbers, underscores, and hyphens")
        return value


class ValidationRequest(BaseModel):
    tenant_id: str = Field(..., min_length=2, max_length=64)
    prompt: str = Field(..., min_length=1, max_length=8000)
    response: Any | None = None
    response_schema: dict[str, Any] | None = None


class GuardrailFinding(BaseModel):
    code: str
    severity: Literal["low", "medium", "high"]
    message: str


class ValidationResult(BaseModel):
    allowed: bool
    masked_prompt: str
    findings: list[GuardrailFinding] = []
    schema_valid: bool | None = None
    schema_errors: list[str] = []


class GenerateResponse(BaseModel):
    tenant_id: str
    model: str
    masked_prompt: str
    output: str | dict[str, Any] | list[Any]
    guardrails: ValidationResult
    request_id: str


class AuditLogEntry(BaseModel):
    timestamp: str
    request_id: str
    endpoint: str
    tenant_id: str
    allowed: bool
    status: str
    model: str | None = None
    findings: list[GuardrailFinding] = []
    error: str | None = None
