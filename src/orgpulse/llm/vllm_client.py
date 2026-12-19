"""Strict structured-output schemas and vLLM client for OrgPulse audits.

The schema enforces the governing separate verbatim quote rule: every
finding carries ``exact_quote`` (a verbatim substring of the cited
component source) separately from ``explanation``. No endpoint is called
at import time; configuration is read from the environment at call time.
"""

import json
import os
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .context_packer import SYSTEM_INSTRUCTION, PackedContext

DEFAULT_BASE_URL = "http://127.0.0.1:8000/v1"
DEFAULT_API_KEY = "orgpulse-local"
DEFAULT_MODEL = "orgpulse-coder"

FindingCategory = Literal[
    "ORDER_OF_EXECUTION",
    "GOVERNOR_LIMIT",
    "ROLLUP_CASCADE",
    "EOL_AUTOMATION",
    "VALIDATION_CONFLICT",
    "RECURSION",
    "OTHER",
]
FindingSeverity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


class AuditFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str
    category: FindingCategory
    severity: FindingSeverity
    affected_components: list[str] = Field(default_factory=list)
    dependency_path: list[str] = Field(default_factory=list)
    potential_impact: str
    cited_component_id: str
    exact_quote: str
    explanation: str
    suggested_remediation: str
    known_limitations: str


class OrgPulseAuditResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_sobject: str
    findings: list[AuditFinding] = Field(default_factory=list)


class InferenceMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    ttft_s: float | None = None
    total_latency_s: float
    decode_tok_per_s: float | None = None
    raw_content: str


def vllm_config() -> dict[str, str]:
    """Endpoint config from env, with the locked local defaults."""
    return {
        "base_url": os.environ.get("ORGPULSE_VLLM_BASE_URL") or DEFAULT_BASE_URL,
        "api_key": os.environ.get("ORGPULSE_VLLM_API_KEY") or DEFAULT_API_KEY,
        "model": os.environ.get("ORGPULSE_MODEL") or DEFAULT_MODEL,
    }


def _make_client(base_url: str, api_key: str):
    import openai

    return openai.OpenAI(base_url=base_url, api_key=api_key)


def warmup_vllm(client: Any, model: str):
    """One tiny request so recorded latency excludes cold-start effects."""
    return client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": "ping"}],
        max_tokens=1,
        timeout=60.0,
    )


AUDIT_SYSTEM_INSTRUCTION = (
    SYSTEM_INSTRUCTION
    + " Audit the metadata for Salesforce architectural risks. Return only "
    "JSON matching the OrgPulseAuditResponse schema. For every finding, "
    "exact_quote must be a verbatim substring copied exactly from the "
    "cited_component_id source inside the delimiters, kept separate from "
    "your explanation. Never invent component ids, dependency paths, or "
    "quotes that are not present verbatim in the supplied sources."
)


def _run_structured_audit_streaming(
    packed: PackedContext,
    timeout: float,
    client: Any,
    model: str,
) -> tuple[OrgPulseAuditResponse, InferenceMetrics]:
    """Streaming audit: measure exact TTFT and decode rate (closes G2).

    ``ttft_s`` is elapsed time from request start to the first non-empty
    content delta. ``decode_tok_per_s`` divides completion tokens by the
    post-TTFT window, ``max(total_latency_s - ttft_s, 1e-6)``, so prefill
    and queueing time do not dilute the decode rate.
    """
    started = time.perf_counter()
    stream = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": AUDIT_SYSTEM_INSTRUCTION},
            {"role": "user", "content": packed.prompt_text},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "OrgPulseAuditResponse",
                "schema": OrgPulseAuditResponse.model_json_schema(),
            },
        },
        stream=True,
        stream_options={"include_usage": True},
        timeout=timeout,
    )
    ttft_s: float | None = None
    parts: list[str] = []
    usage = None
    for chunk in stream:
        chunk_usage = getattr(chunk, "usage", None)
        if chunk_usage is not None:
            usage = chunk_usage
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue
        delta = getattr(choices[0], "delta", None)
        content = getattr(delta, "content", None) or ""
        if content:
            if ttft_s is None:
                ttft_s = time.perf_counter() - started
            parts.append(content)
    latency = time.perf_counter() - started
    raw_content = "".join(parts)
    parsed = OrgPulseAuditResponse.model_validate_json(raw_content)
    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", 0) or 0) or (
        prompt_tokens + completion_tokens
    )
    decode_window = (
        max(latency - ttft_s, 1e-6) if ttft_s is not None else latency
    )
    decode_rate = (
        completion_tokens / decode_window
        if decode_window > 0 and completion_tokens > 0
        else None
    )
    metrics = InferenceMetrics(
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        ttft_s=ttft_s,
        total_latency_s=latency,
        decode_tok_per_s=decode_rate,
        raw_content=raw_content,
    )
    return parsed, metrics


def run_structured_audit_streaming(
    packed: PackedContext,
    timeout: float = 180.0,
    *,
    client: Any | None = None,
    model: str | None = None,
) -> tuple[OrgPulseAuditResponse, InferenceMetrics]:
    """Streaming variant of ``run_structured_audit`` with exact TTFT."""
    config = vllm_config()
    effective_model = model or config["model"]
    effective_client = client or _make_client(config["base_url"], config["api_key"])
    return _run_structured_audit_streaming(
        packed, timeout, effective_client, effective_model
    )


def run_structured_audit(
    packed: PackedContext,
    timeout: float = 180.0,
    *,
    client: Any | None = None,
    model: str | None = None,
    stream: bool = False,
) -> tuple[OrgPulseAuditResponse, InferenceMetrics]:
    """Run one structured audit call and capture latency plus token usage.

    Non-streaming (default): ``ttft_s`` stays None because time to first
    token is not observable without streaming. Pass ``stream=True`` for
    exact TTFT and post-TTFT decode rate. ``client`` and ``model`` are
    injectable for offline tests with a fake transport.
    """
    if stream:
        return run_structured_audit_streaming(
            packed, timeout=timeout, client=client, model=model
        )
    config = vllm_config()
    effective_model = model or config["model"]
    effective_client = client or _make_client(config["base_url"], config["api_key"])
    started = time.perf_counter()
    completion = effective_client.chat.completions.create(
        model=effective_model,
        messages=[
            {"role": "system", "content": AUDIT_SYSTEM_INSTRUCTION},
            {"role": "user", "content": packed.prompt_text},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "OrgPulseAuditResponse",
                "schema": OrgPulseAuditResponse.model_json_schema(),
            },
        },
        timeout=timeout,
    )
    latency = time.perf_counter() - started
    raw_content = completion.choices[0].message.content or ""
    parsed = OrgPulseAuditResponse.model_validate(json.loads(raw_content))
    usage = completion.usage
    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", 0) or 0) or (
        prompt_tokens + completion_tokens
    )
    decode_rate = (
        completion_tokens / latency
        if latency > 0 and completion_tokens > 0
        else None
    )
    metrics = InferenceMetrics(
        model=effective_model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        ttft_s=None,
        total_latency_s=latency,
        decode_tok_per_s=decode_rate,
        raw_content=raw_content,
    )
    return parsed, metrics


__all__ = [
    "AUDIT_SYSTEM_INSTRUCTION",
    "AuditFinding",
    "InferenceMetrics",
    "OrgPulseAuditResponse",
    "run_structured_audit",
    "run_structured_audit_streaming",
    "vllm_config",
    "warmup_vllm",
]
