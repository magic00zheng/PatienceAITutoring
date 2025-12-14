import json
import os
import re
from typing import Any, Dict, List, Optional

from openai import OpenAI
from colorama import Fore, Style

import config


def _load_provider_cfg() -> Dict[str, Any]:
    provider = config.LLM_PROVIDER
    if provider not in config.LLM_PRESETS:
        raise ValueError(f"Unsupported LLM_PROVIDER={provider}. Choose one of {list(config.LLM_PRESETS.keys())}")

    p = config.LLM_PRESETS[provider]
    env_key = p.get("api_key_env", "")
    api_key = (os.getenv(env_key, "") or p.get("api_key", "")).strip()
    base_url = p.get("base_url")
    model = p.get("model")

    if not api_key:
        raise RuntimeError(
            f"API key not configured. Set env var {env_key} or fill config.LLM_PRESETS['{provider}']['api_key']."
        )

    return {"provider": provider, "api_key": api_key, "base_url": base_url, "model": model}


def build_client() -> OpenAI:
    cfg = _load_provider_cfg()
    return OpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])


def get_model_name() -> str:
    return _load_provider_cfg()["model"]


def call_llm(messages: List[Dict[str, str]],
             temperature: Optional[float] = None,
             max_tokens: Optional[int] = None) -> str:
    client = build_client()
    model = get_model_name()
    temp = config.TEMPERATURE if temperature is None else temperature
    mt = config.MAX_TOKENS if max_tokens is None else max_tokens

    resp = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=temp,
        max_tokens=mt,
        timeout=config.TIMEOUT_SEC
    )
    return (resp.choices[0].message.content or "").strip()


_JSON_RE = re.compile(r"\{[\s\S]*\}", re.MULTILINE)


def extract_json_block(text: str) -> Optional[str]:
    m = _JSON_RE.search(text)
    return m.group(0).strip() if m else None


def safe_json_loads(text: str, default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if default is None:
        default = {}
    try:
        return json.loads(text)
    except Exception:
        return default


def print_system(msg: str, color: str = "white") -> None:
    colors = {
        "white": Fore.WHITE,
        "yellow": Fore.YELLOW,
        "red": Fore.RED,
        "green": Fore.GREEN,
        "cyan": Fore.CYAN
    }
    c = colors.get(color.lower(), Fore.WHITE)
    print(f"{c}[System] {msg}{Style.RESET_ALL}")


def summarize_history(interactions: List[Dict[str, str]], limit: int = 6) -> str:
    recent = interactions[-limit:]
    if not recent:
        return "No history."
    out = []
    for item in recent:
        role = "Student" if item["role"] == "user" else "Teacher"
        out.append(f"[{role}] {item['content']}")
    return "\n".join(out)
