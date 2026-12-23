"""OpenAI second-opinion reviewer for already-qualified technical setups.

The model may veto a candidate, but it cannot create a trade or invent prices.
"""
import json
import asyncio
import re

import httpx


class AIReviewError(RuntimeError):
    pass


def _json_safe_default(value):
    """Convert pandas/numpy scalars in market evidence to JSON-safe values."""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    if hasattr(value, "tolist"):
        return value.tolist()
    return str(value)


class OpenAITradeReviewer:
    URL = "https://api.openai.com/v1/responses"

    def __init__(self, api_key: str, model: str = "gpt-6.3-astra", reasoning_effort: str = "high"):
        self.api_key = api_key
        self.model = model
        self.reasoning_effort = reasoning_effort

    async def review(self, evidence: dict) -> dict:
        schema = {
            "type": "object",
            "properties": {
                "approved": {"type": "boolean"},
                "quality": {"type": "string", "enum": ["strong", "moderate", "weak"]},
                "rationale": {"type": "string"},
                "conflicts": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["approved", "quality", "rationale", "conflicts"],
            "additionalProperties": False,
        }
        instructions = (
            "You are the independent risk reviewer for a private 1-2 person FX research desk. "
            "Review ONLY the supplied closed-candle evidence. Do not use web data, guess prices, "
            "predict with certainty, or create a trade. The deterministic engine has already proposed "
            "BUY or SELL. The deterministic engine requires at least two independent strategy-family "
            "votes calculated on closed 1-minute candles; correlated indicators inside one family count once. "
            "Review those 1m family votes and reasons as the primary setup evidence. Use 1h and 4h as context "
            "and veto only when both strongly oppose the proposed direction; a neutral higher timeframe is not "
            "by itself a rejection. The 15m timeframe must not directly oppose the setup. Confirm the supplied "
            "closed 1m entry candle, momentum, liquidity behaviour, live quote/spread and risk. "
            "If evidence is missing, stale, materially conflicting, overextended or unclear, set approved=false. "
            "Do not relax the criteria to produce more signals. Explain the decisive evidence briefly. "
            "Return only the required JSON."
        )
        body = {
            "model": self.model,
            "reasoning": {"effort": self.reasoning_effort},
            "input": [
                {"role": "developer", "content": instructions},
                {"role": "user", "content": json.dumps(evidence, ensure_ascii=False, separators=(",", ":"), default=_json_safe_default)},
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "trade_setup_review",
                    "strict": True,
                    "schema": schema,
                }
            },
            "max_output_tokens": 1400,
            "store": False,
        }
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                response = await client.post(
                    self.URL,
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json=body,
                )
                if response.status_code == 429:
                    # OpenAI uses 429 for both transient rate limits and exhausted
                    # project/account quota. Retry only transient limits, never quota errors.
                    try:
                        error_payload = response.json()
                        error_obj = error_payload.get("error", {})
                        error_code = str(error_obj.get("code") or error_obj.get("type") or "")
                        error_message = str(error_obj.get("message") or response.text)
                    except ValueError:
                        error_code, error_message = "", response.text
                    detail = f"{error_code} {error_message}".lower()
                    if "insufficient_quota" in detail or "billing" in detail or "quota" in detail:
                        raise AIReviewError(
                            "OpenAI API 429: loyiha/akkaunt krediti yoki billing limiti tugagan. "
                            "OpenAI Platform → Settings → Billing va Usage limitni tekshiring; "
                            "kod ichidan bu limitni aylanib o‘tib bo‘lmaydi."
                        )
                    retry_after = response.headers.get("retry-after", "")
                    try:
                        delay = min(max(float(retry_after), 1.0), 20.0)
                    except (TypeError, ValueError):
                        match = re.search(r"try again in ([0-9.]+)s", error_message, re.I)
                        delay = min(max(float(match.group(1)), 1.0), 20.0) if match else 3.0
                    await asyncio.sleep(delay)
                    response = await client.post(
                        self.URL,
                        headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                        json=body,
                    )
                response.raise_for_status()
                payload = response.json()
        except AIReviewError:
            raise
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            detail = exc.response.text[:700]
            raise AIReviewError(f"OpenAI review HTTP {status}: {detail}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise AIReviewError(f"OpenAI review API xatosi: {exc}") from exc

        if payload.get("status") != "completed":
            raise AIReviewError(f"OpenAI review tugamadi: {payload.get('status', 'unknown')}")
        output_text = None
        for item in payload.get("output", []):
            if item.get("type") == "message":
                for part in item.get("content", []):
                    if part.get("type") == "output_text":
                        output_text = part.get("text")
                        break
        if not output_text:
            raise AIReviewError("OpenAI review javobida JSON topilmadi.")
        try:
            result = json.loads(output_text)
        except json.JSONDecodeError as exc:
            raise AIReviewError("OpenAI review JSON formatida javob bermadi.") from exc
        if not isinstance(result.get("approved"), bool):
            raise AIReviewError("OpenAI review tasdiq maydoni noto‘g‘ri.")
        return result

