"""UI flow with a fake Groq reply (no key/network): AI rules -> nothing approved -> approve -> pandas applies."""
import json
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai  # noqa: E402

RULES = {"rules": [
    {"column": "full_name", "issue": "mixed case", "fix": "Title Case", "action": "title_case", "example_before": "ARUN KUMAR", "example_after": "Arun Kumar"},
    {"column": "ALL", "issue": "dupes", "fix": "drop dupes", "action": "drop_exact_duplicates", "example_before": "", "example_after": ""},
    {"column": "x", "issue": "bad", "fix": "bad", "action": "run_python", "example_before": "", "example_after": ""}]}
CITIES = {"mapping": {"Bangalore": "Bengaluru", "Chenai": "Chennai"}}


def fake_groq(prompt, json_mode=True, max_tokens=0):
    return json.dumps(CITIES if "standardise city names" in prompt else RULES)


def click(at, label):
    next(b for b in list(at.sidebar.button) + list(at.button) if b.label == label).click()
    return at.run(timeout=60)


def test_18_ui_flow_prompt_rules_and_approval_gate(monkeypatch):
    monkeypatch.setattr(ai, "call_groq", fake_groq)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    at = click(at, "Use sample data")
    at = click(at, "✨ Get AI suggestions (rules + city mapping)")
    assert not at.exception and len(at.checkbox) == 3          # 2 valid rules + CITY; invalid one discarded
    at = click(at, "✅ Apply approved fixes")                   # nothing ticked -> no change
    assert any("Nothing was approved" in w.value for w in at.warning) and at.session_state["result"] is None
    for cb in at.checkbox:
        cb.check()
    at = click(at.run(), "✅ Apply approved fixes")
    res = at.session_state["result"]
    assert not at.exception and res["rows_after"] < res["rows_before"] and len(res["log"]) == 3
