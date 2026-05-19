"""Unified LLM client for the extractor and verdict steps.

Reads CONFIG.LLM_PROVIDER to decide which backend to use.
Both providers expose an OpenAI-compatible response shape
(response.choices[0].message.content).

Supported providers
-------------------
"qgenie"     (default) — QGenieClient
"openrouter"           — OpenAI-compatible via OpenRouter

API keys from environment variables (never in config):
    QGENIE_API_KEY
    OPENROUTER_API_KEY
"""

import os
import sys
import time

from dotenv import load_dotenv

_here = os.path.dirname(os.path.abspath(__file__))
_root = os.path.join(_here, "..")
load_dotenv(os.path.join(_root, ".env"))

if _root not in sys.path:
    sys.path.insert(0, _root)

import CONFIG


def _call_with_retry(fn, max_retries=3, initial_wait=2.0):
    for attempt in range(max_retries):
        try:
            return fn()
        except Exception as exc:
            if attempt < max_retries - 1:
                wait = initial_wait * (2 ** attempt)
                print(f"LLM error: {exc}. Retry {attempt + 1}/{max_retries} in {wait}s...")
                time.sleep(wait)
            else:
                raise


def chat(messages, max_tokens=1024) -> str:
    """Send messages to the configured LLM provider and return the text reply."""
    provider = CONFIG.LLM_PROVIDER.lower()

    if provider == "qgenie":
        from qgenie import QGenieClient
        client = QGenieClient(api_key=os.environ["QGENIE_API_KEY"])

        def _fn():
            response = client.chat(
                model=CONFIG.QGENIE_MODEL,
                messages=messages,
                max_tokens=max_tokens,
            )
            return response.choices[0].message.content

        return _call_with_retry(_fn)

    if provider == "openrouter":
        from openai import OpenAI
        client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=os.environ["OPENROUTER_API_KEY"],
        )

        def _fn():
            response = client.chat.completions.create(
                model=CONFIG.OPENROUTER_MODEL,
                messages=messages,
                temperature=0,
                max_tokens=max_tokens,
            )
            return response.choices[0].message.content

        return _call_with_retry(_fn)

    raise ValueError(
        f"Unknown LLM_PROVIDER {CONFIG.LLM_PROVIDER!r} in CONFIG.py. "
        "Use 'qgenie' or 'openrouter'."
    )
