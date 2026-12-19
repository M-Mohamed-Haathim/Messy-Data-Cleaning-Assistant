"""All LLM access (Groq only). The LLM sees a pandas summary + a few sample values, never the file.
It only proposes rules; rules are validated here and executed by pandas."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

import cleaner

load_dotenv()
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
PROMPTS = Path(__file__).parent / "prompts"
RULE_KEYS = ["column", "issue", "fix", "action", "example_before", "example_after"]


class AIError(Exception):
    """A problem in the AI step; the message is safe to show in the UI."""


def get_api_key() -> str | None:
    try:
        import streamlit as st

        key = st.secrets.get("GROQ_API_KEY")
    except Exception:  # no secrets file / not running under streamlit
        key = None
    return key or os.getenv("GROQ_API_KEY")


def load_prompt(name: str) -> str:
    try:
        return (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")
    except FileNotFoundError:
        raise AIError(f"Prompt file not found: prompts/{name}.txt")


def _fill(template: str, **values: str) -> str:
    for k, v in values.items():
        template = template.replace("{{" + k + "}}", v)
    return template


def call_groq(prompt: str, json_mode: bool = True, max_tokens: int = 4000) -> str:
    key = get_api_key()
    if not key:
        raise AIError("GROQ_API_KEY not found. Add it to .env or Streamlit secrets.")
    try:
        from groq import Groq
    except ImportError:
        raise AIError("The 'groq' package is missing. Run: pip install -r requirements.txt")
    try:
        kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
        resp = Groq(api_key=key).chat.completions.create(
            model=MODEL, messages=[{"role": "user", "content": prompt}], temperature=0, max_tokens=max_tokens, **kwargs)
        text = resp.choices[0].message.content
    except Exception as exc:
        msgs = {"AuthenticationError": "Groq rejected the API key. Check GROQ_API_KEY.",
                "RateLimitError": "Groq rate limit reached. Wait a minute and retry.",
                "APIConnectionError": "Could not reach Groq. Check your internet connection.",
                "APITimeoutError": "Groq timed out. Please retry.",
                "NotFoundError": f"Model '{MODEL}' not found. Set a valid GROQ_MODEL in .env."}
        raise AIError(msgs.get(type(exc).__name__, f"Groq error: {exc}"))
    if not text or not text.strip():
        raise AIError("The AI returned an empty response. Please retry.")
    return text


def parse_json(text: str):
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    for candidate in (t, (re.search(r"\{.*\}", t, re.S) or [""])[0]):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass
    raise AIError("The AI did not return valid JSON. Please retry.")


def validate_rules(data, columns: list[str]):
    """Keep only rules with a whitelisted action on a real column. Returns (valid, problems)."""
    items = data.get("rules") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise AIError("The AI output had no 'rules' list.")
    valid, problems, seen = [], [], set()
    for i, r in enumerate(items, 1):
        if not isinstance(r, dict) or any(k not in r for k in RULE_KEYS):
            problems.append(f"Rule {i}: not an object with the required keys")
            continue
        action, col = str(r["action"]).strip(), str(r["column"]).strip()
        meta = cleaner.ACTIONS.get(action)
        if not meta or not meta["ai"]:
            problems.append(f"Rule {i}: action '{action}' is not allowed")
            continue
        if meta["row_level"]:
            col = "ALL"
        elif col not in columns or (meta["columns"] and col not in meta["columns"]):
            problems.append(f"Rule {i}: '{action}' cannot be used on column '{col}'")
            continue
        if (col, action) in seen:
            continue
        seen.add((col, action))
        valid.append({"rule_id": f"R{len(valid) + 1}", "column": col, "action": action, "source": "AI (Groq)",
                      **{k: str(r[k])[:200] for k in ("issue", "fix", "example_before", "example_after")}})
    return valid, problems


def validate_city_map(data, sent: list[str]) -> dict:
    """Keep only mappings whose key is a city value we actually sent."""
    mapping = data.get("mapping") if isinstance(data, dict) else None
    if not isinstance(mapping, dict):
        raise AIError("The AI output had no 'mapping' object.")
    known = {cleaner.collapse(v).lower(): cleaner.collapse(v) for v in sent}
    out = {}
    for variant, std in mapping.items():
        key = cleaner.collapse(str(variant)).lower()
        if key in known and isinstance(std, str) and 0 < len(std.strip()) <= 60 and known[key] != cleaner.collapse(std):
            out[known[key]] = cleaner.collapse(std)
    return out


# ------------------------------------------------------------------ the three AI features
def suggest_rules(df, prof: dict, version: str | None = None):
    """Rules come ONLY from the prompt. May legitimately return an empty list."""
    prompt = _fill(load_prompt(f"suggest_rules_{version or os.getenv('PROMPT_VERSION', 'v2')}"),
                   PROFILE=json.dumps(cleaner.profile_summary(prof)), SAMPLES=json.dumps(cleaner.column_samples(df)))
    return validate_rules(parse_json(call_groq(prompt)), list(df.columns))


def map_cities(df) -> dict:
    counts = df["city"].dropna().map(cleaner.collapse).value_counts().head(200)
    if counts.empty:
        raise AIError("There are no city values to standardise.")
    prompt = _fill(load_prompt("city_mapping"), CITIES=json.dumps({k: int(v) for k, v in counts.items()}))
    return validate_city_map(parse_json(call_groq(prompt)), list(counts.index))


def explain_report(prof: dict) -> str:
    prompt = _fill(load_prompt("explain_report"), PROFILE=json.dumps(cleaner.profile_summary(prof)))
    return call_groq(prompt, json_mode=False, max_tokens=2000).strip()
