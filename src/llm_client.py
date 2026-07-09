import json
import re
import time
from typing import Optional

import requests
from openai import OpenAI, APIError, APITimeoutError, RateLimitError

from config.settings import (
    LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_PROVIDER,
    LLM_TIMEOUT, LLM_TEMPERATURE, LLM_MAX_TOKENS,
)

PROVIDER_HELP = {
    "huggingface": "Set LLM_PROVIDER=huggingface in .env. Optionally set LLM_API_KEY=hf_xxx for higher rate limits.",
    "openai": "Set LLM_PROVIDER=openai and LLM_API_KEY=sk-... in .env.",
    "groq": "Set LLM_PROVIDER=groq and LLM_API_KEY=gsk_... in .env.",
    "local": "No API key needed. Uses built-in rule engine.",
}


class LLMClient:
    MAX_RETRIES = 3

    def __init__(self):
        self.provider = LLM_PROVIDER
        self.model = LLM_MODEL

        if self.provider == "local":
            return

        if self.provider == "huggingface":
            self.headers = {"Authorization": f"Bearer {LLM_API_KEY}"} if LLM_API_KEY else {}
            self.api_url = f"{LLM_BASE_URL}/{self.model}"
            return

        if not LLM_API_KEY:
            raise ValueError(
                f"LLM_API_KEY is not set for provider '{self.provider}'.\n"
                f"{PROVIDER_HELP.get(self.provider, '')}"
            )
        self.client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)

    def call(self, system_prompt: str, user_prompt: str) -> str:
        if self.provider == "local":
            return json.dumps({"error": "local provider has no LLM call"})
        if self.provider == "huggingface":
            return self._call_hf(system_prompt, user_prompt)
        return self._call_openai(system_prompt, user_prompt)

    def _call_hf(self, system_prompt: str, user_prompt: str) -> str:
        last_err = None
        payload = {
            "inputs": f"{system_prompt}\n\n{user_prompt}",
            "parameters": {
                "max_new_tokens": LLM_MAX_TOKENS,
                "temperature": LLM_TEMPERATURE,
                "return_full_text": False,
            },
        }
        for attempt in range(self.MAX_RETRIES):
            try:
                resp = requests.post(
                    self.api_url,
                    headers=self.headers,
                    json=payload,
                    timeout=LLM_TIMEOUT,
                )
                if resp.status_code == 503:
                    wait = min(2 ** attempt * 5, 30)
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                data = resp.json()
                if isinstance(data, list) and len(data) > 0:
                    return data[0].get("generated_text", "").strip()
                if isinstance(data, dict):
                    return data.get("generated_text", json.dumps(data)).strip()
                return str(data).strip()
            except requests.RequestException as e:
                last_err = e
                time.sleep(2)
        raise RuntimeError(
            f"HuggingFace call failed after {self.MAX_RETRIES} retries. "
            f"Last error: {last_err}"
        )

    def _call_openai(self, system_prompt: str, user_prompt: str) -> str:
        last_err = None
        for attempt in range(self.MAX_RETRIES):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=LLM_TEMPERATURE,
                    max_tokens=LLM_MAX_TOKENS,
                    timeout=LLM_TIMEOUT,
                )
                return resp.choices[0].message.content.strip()
            except RateLimitError as e:
                last_err = e
                wait = min(2 ** attempt * 5, 30)
                time.sleep(wait)
            except (APIError, APITimeoutError) as e:
                last_err = e
                time.sleep(2)
        raise RuntimeError(
            f"LLM call failed after {self.MAX_RETRIES} retries. "
            f"Provider: {self.provider}, Model: {self.model}. "
            f"Last error: {last_err}"
        )

    @staticmethod
    def _extract_json_block(text: str) -> str:
        lines = text.splitlines()
        clean = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("```"):
                continue
            clean.append(line)
        text = "\n".join(clean).strip()

        obj_start = text.find("{")
        arr_start = text.find("[")
        if obj_start == -1 and arr_start == -1:
            return ""
        start = min(o for o in (obj_start, arr_start) if o >= 0)
        if text[start] == "{":
            end = text.rfind("}")
        else:
            end = text.rfind("]")
        if end == -1 or end < start:
            return ""
        return text[start:end + 1]

    @staticmethod
    def _repair_newlines(raw: str) -> str:
        result = []
        in_string = False
        escape = False
        for ch in raw:
            if escape:
                escape = False
                result.append(ch)
                continue
            if ch == "\\":
                escape = True
                result.append(ch)
                continue
            if ch == '"' and not escape:
                in_string = not in_string
                result.append(ch)
                continue
            if ch == "\n" and in_string:
                result.append("\\n")
                continue
            if ch == "\r" and in_string:
                continue
            result.append(ch)
        return "".join(result)

    @staticmethod
    def extract_json(text: str) -> Optional[dict | list]:
        if not text:
            return None

        candidate = LLMClient._extract_json_block(text)
        if not candidate:
            return None

        for attempt in range(3):
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                pass
            if attempt == 0:
                candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
            elif attempt == 1:
                candidate = LLMClient._repair_newlines(candidate)

        return None
