"""Language model access. Any OpenAI-compatible provider works (OpenRouter by default, Groq, OpenAI)."""

import json
import os
import re
from functools import lru_cache

from langchain_core.messages import HumanMessage, SystemMessage


@lru_cache(maxsize=1)
def get_llm():
    from langchain_openai import ChatOpenAI

    key = os.getenv("LLM_API_KEY")
    if not key:
        raise RuntimeError("LLM_API_KEY is missing. Copy .env.example to .env and add your key.")
    return ChatOpenAI(
        model=os.getenv("LLM_MODEL", "openai/gpt-4o-mini"),
        base_url=os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1"),
        api_key=key,
        temperature=0.3,
        timeout=60,
        max_retries=2,
    )


def extract_json(text: str) -> dict:
    """Parse JSON from a model reply, even if it is wrapped in a ```json block or extra text."""
    for candidate in (text, *re.findall(r"```(?:json)?\s*([\s\S]*?)```", text)):
        try:
            return json.loads(candidate.strip())
        except json.JSONDecodeError:
            pass
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass
    raise ValueError("The model did not return valid JSON.")


def ask_json(system: str, prompt: str) -> dict:
    reply = get_llm().invoke([SystemMessage(content=system), HumanMessage(content=prompt)])
    result = extract_json(reply.content)
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    return result
