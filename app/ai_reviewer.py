"""OpenAI second-opinion reviewer for already-qualified technical setups.

The model may veto a candidate, but it cannot create a trade or invent prices.
"""
import json

import httpx


class AIReviewError(RuntimeError):
    pass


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
            "BUY or SELL. Approve only if the 24h market structure, 4h/1h context, entry timeframe, "
            "momentum, liquidity behaviour and risk are coherent and there is no material contradiction. "
            "Require at least one clear directional 24h strategy-family reason and one supporting 1h/4h "
            "timeframe confirmation; do not count correlated indicators such as MACD and RSI as separate "
            "families. Confirm the closed entry-timeframe candle supplied in the evidence and "
            "the 1h/4h/15m context. If any key evidence is missing, stale, conflicting, overextended "
            "or unclear, set approved=false. "
            "Do not relax the criteria to produce more signals. Explain the decisive evidence briefly. "
            "Return only the required JSON."
        )
        body = {
            "model": self.model,
            "reasoning": {"effort": self.reasoning_effort},
            "input": [
                {"role": "developer", "content": instructions},
                {"role": "user", "content": json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))},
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
                response.raise_for_status()
                payload = response.json()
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


class NvidiaTradeReviewer:
    """NVIDIA NIM fallback reviewer using its OpenAI-compatible chat API."""
    URL = "https://integrate.api.nvidia.com/v1/chat/completions"

    def __init__(self, api_key: str, model: str = "meta/llama-3.3-70b-instruct"):
        self.api_key = api_key
        self.model = model

    async def review(self, evidence: dict) -> dict:
        instructions = (
            "You are an independent risk reviewer for an FX research desk. Review ONLY the supplied "
            "closed-candle evidence. Do not invent prices or create trades. The deterministic engine "
            "has proposed BUY or SELL. Approve only when 24h strategy evidence, 1h/4h context, 15m "
            "context, entry timeframe, momentum and risk are coherent with no material contradiction. "
            "Require at least one independent directional 24h strategy family and supporting higher "
            "timeframe evidence. If evidence is missing, stale, conflicting, overextended or unclear, "
            "set approved=false. Do not relax criteria to create more signals. Return only a JSON object "
            "with approved (boolean), quality (strong/moderate/weak), rationale (string), conflicts (array of strings)."
        )
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))},
            ],
            "temperature": 0.1,
            "max_tokens": 1200,
            "response_format": {"type": "json_object"},
        }
        try:
            async with httpx.AsyncClient(timeout=90) as client:
                response = await client.post(
                    self.URL,
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json=body,
                )
                response.raise_for_status()
                payload = response.json()
            output_text = payload["choices"][0]["message"]["content"]
            result = json.loads(output_text)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIReviewError(f"NVIDIA review API xatosi: {type(exc).__name__}") from exc
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("approved"), bool)
            or result.get("quality") not in ("strong", "moderate", "weak")
            or not isinstance(result.get("rationale"), str)
            or not isinstance(result.get("conflicts"), list)
        ):
            raise AIReviewError("NVIDIA reviewer noto‘g‘ri JSON format qaytardi.")
        return result
