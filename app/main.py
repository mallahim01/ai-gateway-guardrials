from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse

from app.audit import AuditLogger
from app.config import Settings, get_settings
from app.guardrails import evaluate_prompt
from app.models import GenerateResponse, GatewayRequest, ValidationRequest, ValidationResult
from app.openai_client import LLMGatewayError, OpenAIService, coerce_model_output
from app.rate_limit import InMemoryRateLimiter


app = FastAPI(
    title="AI Gateway Guardrails",
    version="0.1.0",
    description="A lightweight safety and governance layer in front of OpenAI API calls.",
)


@lru_cache
def get_rate_limiter() -> InMemoryRateLimiter:
    settings = get_settings()
    return InMemoryRateLimiter(settings.rate_limit_per_minute)


def get_audit_logger(settings: Annotated[Settings, Depends(get_settings)]) -> AuditLogger:
    return AuditLogger(settings.audit_log_path)


@app.exception_handler(Exception)
async def safe_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal gateway error", "path": request.url.path},
    )


@app.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> dict:
    return {
        "status": "ok",
        "service": settings.app_name,
        "openai_configured": bool(settings.openai_api_key),
    }


@app.post("/validate", response_model=ValidationResult)
def validate(
    payload: ValidationRequest,
    audit: Annotated[AuditLogger, Depends(get_audit_logger)],
) -> ValidationResult:
    request_id = audit.new_request_id()
    result = evaluate_prompt(payload.prompt, payload.response_schema, payload.response)
    audit.write(
        request_id=request_id,
        endpoint="/validate",
        tenant_id=payload.tenant_id,
        allowed=result.allowed,
        status="validated",
        findings=result.findings,
    )
    return result


@app.post("/generate", response_model=GenerateResponse)
def generate(
    payload: GatewayRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    limiter: Annotated[InMemoryRateLimiter, Depends(get_rate_limiter)],
    audit: Annotated[AuditLogger, Depends(get_audit_logger)],
) -> GenerateResponse:
    request_id = audit.new_request_id()
    model = payload.model or settings.default_model

    rate_allowed, _remaining = limiter.allow(payload.tenant_id)
    if not rate_allowed:
        audit.write(
            request_id=request_id,
            endpoint="/generate",
            tenant_id=payload.tenant_id,
            allowed=False,
            status="rate_limited",
            model=model,
        )
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Tenant rate limit exceeded")

    guardrail_result = evaluate_prompt(payload.prompt)
    if settings.block_prompt_injection and not guardrail_result.allowed:
        audit.write(
            request_id=request_id,
            endpoint="/generate",
            tenant_id=payload.tenant_id,
            allowed=False,
            status="blocked",
            model=model,
            findings=guardrail_result.findings,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Request blocked by guardrails", "findings": [f.model_dump() for f in guardrail_result.findings]},
        )

    try:
        service = OpenAIService(settings)
        raw_output = service.generate(
            prompt=guardrail_result.masked_prompt,
            model=model,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
            response_schema=payload.response_schema,
        )
        output = coerce_model_output(raw_output, payload.response_schema)
    except LLMGatewayError as exc:
        audit.write(
            request_id=request_id,
            endpoint="/generate",
            tenant_id=payload.tenant_id,
            allowed=True,
            status="upstream_error",
            model=model,
            findings=guardrail_result.findings,
            error=str(exc),
        )
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    response_validation = evaluate_prompt(payload.prompt, payload.response_schema, output)
    guardrail_result.schema_valid = response_validation.schema_valid
    guardrail_result.schema_errors = response_validation.schema_errors

    if payload.response_schema and not guardrail_result.schema_valid:
        audit.write(
            request_id=request_id,
            endpoint="/generate",
            tenant_id=payload.tenant_id,
            allowed=False,
            status="schema_invalid",
            model=model,
            findings=guardrail_result.findings,
            error="Response failed schema validation",
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"message": "Model response failed schema validation", "errors": guardrail_result.schema_errors},
        )

    audit.write(
        request_id=request_id,
        endpoint="/generate",
        tenant_id=payload.tenant_id,
        allowed=True,
        status="completed",
        model=model,
        findings=guardrail_result.findings,
    )
    return GenerateResponse(
        tenant_id=payload.tenant_id,
        model=model,
        masked_prompt=guardrail_result.masked_prompt,
        output=output,
        guardrails=guardrail_result,
        request_id=request_id,
    )


@app.get("/logs")
def logs(
    audit: Annotated[AuditLogger, Depends(get_audit_logger)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    return {"entries": audit.read_recent(limit)}
