"""Compare prompt v1 vs v2 for the 'ONE prompt change' experiment (needs GROQ_API_KEY).

Run:  python scripts/eval_prompts.py
Metrics (all computed with pandas/Python, not by the LLM):
  usable_rate   = rules that passed validation / rules returned
  grounded_rate = rules whose example_before is copied from the samples we sent (or empty)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai  # noqa: E402
import cleaner  # noqa: E402

RUNS = 5
df = cleaner.load_csv(Path(__file__).resolve().parents[1] / "data" / "messy_contacts.csv")
prof = cleaner.profile(df)
sent = {str(v) for col in cleaner.column_samples(df).values() for k in col.values() for v in k}

print("| version | runs ok | rules returned | usable_rate | grounded_rate |")
print("|---|---|---|---|---|")
for version in ["v1", "v2"]:
    ok = total = usable = grounded = 0
    for _ in range(RUNS):
        try:
            prompt = ai._fill(ai.load_prompt(f"suggest_rules_{version}"), PROFILE=json.dumps(cleaner.profile_summary(prof)),
                              SAMPLES=json.dumps(cleaner.column_samples(df)))
            data = ai.parse_json(ai.call_groq(prompt))
            valid, problems = ai.validate_rules(data, list(df.columns))
        except ai.AIError as exc:
            print(f"# {version}: run failed: {exc}")
            continue
        ok += 1
        total += len(valid) + len(problems)
        usable += len(valid)
        grounded += sum(1 for r in valid if r["example_before"] == "" or r["example_before"] in sent)
    print(f"| {version} | {ok}/{RUNS} | {total} | {usable / total:.0%} | {grounded / max(usable, 1):.0%} |" if total else f"| {version} | 0/{RUNS} | 0 | n/a | n/a |")
