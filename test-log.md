# Test log

Environment: Python 3.12, pandas 3.0, Streamlit 1.68. Run with `pip install -r requirements-dev.txt && pytest -v`.
Result of the last run: **31 passed, 0 failed** (18 test functions; some are parametrised).

## A. Offline tests (pandas logic + UI flow) - actually executed

| # | Input / scenario | Expected | Result |
|---|---|---|---|
| T01 | Completely empty file | Clear "file is empty" error | PASS |
| T02 | CSV with wrong columns (`a,b`) | Error naming the missing required columns | PASS |
| T03 | Header row only, no data | "no data rows" error | PASS |
| T04 | `data/messy_contacts.csv` (128 rows) | Profile counts equal an independent pandas count | PASS |
| T05 | 7 phone formats (spaces, +91, leading 0, brackets, too short, wrong start digit) | Valid -> `+91-XXXXX-XXXXX`; invalid left unchanged | PASS (7/7) |
| T06 | 8 date formats incl. ISO, dd/mm/yy, `5 Jan 2023`, junk text | ISO output (day-first); junk left unchanged | PASS (8/8) |
| T07 | **Edge case: column entirely empty** | No crash, 100% missing shown, drop rule applied | PASS |
| T08 | `drop_empty_column` on a non-empty column | Refused ("skipped"), data untouched | PASS |
| T09 | **Edge case: two records differing only in letter case** | Seen as case-only duplicate; exact-dup rule keeps both; case-dup rule drops one; row counts logged 3 -> 2 | PASS |
| T10 | Nothing approved | Data identical, empty log (approval gate) | PASS |
| T11 | Emails with spaces / upper case / invalid | Trimmed + lowercased; invalid blanked; counts logged | PASS |
| T12 | City mapping dict | Applied by pandas; preview lists changed rows | PASS |
| T13 | AI JSON with a fake action, fake column, wrong column, missing keys | All unsafe rules discarded, valid ones kept | PASS |
| T14 | AI returns non-JSON text / bad structure | Clear `AIError`, fenced JSON still parsed | PASS |
| T15 | AI city mapping with invented city and empty value | Invented keys dropped | PASS |
| T16 | Full cleaning on sample CSV | Quality score up, 0 duplicates left, all dates ISO, row counts consistent | PASS |
| T17 | Rejected rule | Logged as "rejected (not applied)" | PASS |
| T18 | Streamlit UI (AppTest, fake Groq reply): AI rules -> invalid rule discarded -> apply with nothing ticked -> tick all -> apply | Warning first, no result; then rows drop, 3 log rows | PASS |

## B. Tests that need a real Groq key - NOT RUN YET (fill these in yourself)

I could not call the Groq API while building this, so no AI result is claimed here. Run the app with your key and record the outcome.

| # | Scenario | Expected | Result |
|---|---|---|---|
| A1 | Sample CSV -> "Get AI suggestions" | At least 4 valid rules, no discarded rules | _fill in_ |
| A2 | Same run -> city mapping | Bangalore/Banglore -> Bengaluru, Chenai -> Chennai, etc. | _fill in_ |
| A3 | "Explain this report" | Uses only numbers shown in the report | _fill in_ |
| A4 | Wrong API key in `.env` | Red "Groq rejected the API key" message, app does not crash | _fill in_ |
| A5 | Disconnect internet and click suggest | "Could not reach the Groq API" message | _fill in_ |

## C. Prompt improvement (ONE change) - fill in after running

- **Change:** `prompts/suggest_rules_v2.txt` = v1 plus one line: `example_before` must be copied exactly from the samples (empty if no sample shows the problem). Nothing else differs (`diff prompts/suggest_rules_v1.txt prompts/suggest_rules_v2.txt`).
- **Hypothesis:** v2 gives fewer invented examples.
- **How to re-test:** `python scripts/eval_prompts.py` (5 runs per version, metrics computed in Python).
- **Result table:** _paste the output here_
- **Honest conclusion:** _helped / no difference / made it worse - say which, even if it did not help_

## D. Suggested-but-rejected fixes

Every fix you leave unticked is written to the cleaning log as `rejected (not applied)`. Copy the ones from your final run here: _fill in_
