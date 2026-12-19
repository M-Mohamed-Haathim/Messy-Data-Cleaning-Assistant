"""Offline tests (no API key needed). Run: pytest -v"""
import io
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai  # noqa: E402
import cleaner  # noqa: E402

SAMPLE = ROOT / "data" / "messy_contacts.csv"
HEADER = "record_id,full_name,phone,email,city,signup_date\n"


def load(text):
    return cleaner.load_csv(io.StringIO(text))


def rule(action, col, rid="R1"):
    return {"rule_id": rid, "column": col, "action": action, "issue": "", "fix": "", "source": "test"}


# T01-T03: upload validation
def test_01_empty_file_gives_clear_error():
    with pytest.raises(ValueError, match="empty"):
        load("")


def test_02_wrong_columns_gives_clear_error():
    with pytest.raises(ValueError, match="required column"):
        load("a,b\n1,2\n")


def test_03_header_only_file_rejected():
    with pytest.raises(ValueError, match="no data rows"):
        load(HEADER)


# T04: profile counts match an independent pandas computation
def test_04_profile_matches_independent_counts():
    df = cleaner.load_csv(SAMPLE)
    raw = pd.read_csv(SAMPLE, dtype=str, keep_default_na=False)
    prof = cleaner.profile(df)
    assert len(df) >= 100 and prof["rows"] == len(raw)
    assert prof["columns"]["email"]["missing"] == int((raw["email"].str.strip() == "").sum())
    assert prof["columns"]["phone"]["missing"] == int((raw["phone"].str.strip() == "").sum())
    assert prof["exact_duplicate_rows"] > 0 and prof["case_only_duplicate_rows"] > 0
    assert 0 <= prof["quality_score"] <= 100


# T05: phone formats
@pytest.mark.parametrize("raw,expected", [
    ("98765 43210", "+91-98765-43210"), ("+91 98765 43210", "+91-98765-43210"), ("09876543210", "+91-98765-43210"),
    ("+91-9876543210", "+91-98765-43210"), ("(987) 654-3210", "+91-98765-43210"),
    ("12345", "12345"), ("1234567890", "1234567890"),  # invalid stays unchanged
])
def test_05_phone_normalisation(raw, expected):
    assert cleaner.normalize_phone(raw) == expected


# T06: dates (day-first for slashes, ISO untouched, junk untouched)
@pytest.mark.parametrize("raw,expected", [
    ("2023-04-05", "2023-04-05"), ("05/04/2023", "2023-04-05"), ("5 Jan 2023", "2023-01-05"),
    ("Aug 01, 2024", "2024-08-01"), ("11.09.2024", "2024-09-11"), ("20/11/22", "2022-11-20"),
    ("2022/03/01", "2022-03-01"), ("not a date", "not a date"),
])
def test_06_date_standardisation(raw, expected):
    assert cleaner.standardize_date(raw) == expected


# T07: EDGE CASE - a column that is entirely empty
def test_07_entirely_empty_column():
    df = load(HEADER + "1,Ann Lee,,a@x.com,Pune,2023-01-01\n2,Bob Ray,,b@x.com,Delhi,2023-01-02\n")
    prof = cleaner.profile(df)  # must not crash
    assert prof["columns"]["phone"]["missing_pct"] == 100.0
    cleaned, log, _ = cleaner.apply_rules(df, [rule("drop_empty_column", "phone")])
    assert "phone" not in cleaned.columns and len(cleaned) == 2 and log[0]["status"] == "applied"


def test_08_drop_empty_column_refuses_non_empty_column():
    df = load(HEADER + "1,Ann Lee,98765 43210,a@x.com,Pune,2023-01-01\n")
    cleaned, log, _ = cleaner.apply_rules(df, [rule("drop_empty_column", "phone")])
    assert "phone" in cleaned.columns and log[0]["status"] == "skipped"


# T09: EDGE CASE - two records that differ only in letter case
CASE_DUPES = HEADER + ("1,Ravi Kumar,98765 43210,ravi@x.com,Chennai,2023-01-01\n"
                       "2,RAVI KUMAR,98765 43210,RAVI@X.COM,CHENNAI,2023-01-01\n"
                       "3,Meena Iyer,91234 56780,meena@x.com,Pune,2023-02-02\n")


def test_09_case_only_duplicates_detected_and_removed():
    df = load(CASE_DUPES)
    prof = cleaner.profile(df)
    assert prof["exact_duplicate_rows"] == 0 and prof["case_only_duplicate_rows"] == 1
    same, _, _ = cleaner.apply_rules(df, [rule("drop_exact_duplicates", "ALL")])
    assert len(same) == 3  # exact-duplicate rule must NOT remove the case-only twin
    cleaned, log, _ = cleaner.apply_rules(df, [rule("drop_case_duplicates", "ALL")])
    assert len(cleaned) == 2 and cleaned["record_id"].tolist() == ["1", "3"]
    assert (log[0]["rows_before"], log[0]["rows_after"], log[0]["rows_removed"]) == (3, 2, 1)


# T10: human approval gate - nothing approved means nothing changes
def test_10_no_approved_rules_changes_nothing():
    df = cleaner.load_csv(SAMPLE)
    cleaned, log, _ = cleaner.apply_rules(df, [])
    pd.testing.assert_frame_equal(cleaned, df.reset_index(drop=True))
    assert log == []


# T11: email rules
def test_11_email_rules():
    df = load(HEADER + "1,A B,,  Bob@X.COM ,Pune,\n2,C D,,bad.email.com,Pune,\n3,E F,,x@@y.com,Pune,\n")
    cleaned, log, _ = cleaner.apply_rules(df, [rule("lowercase_trim", "email", "R1"), rule("blank_invalid_email", "email", "R2")])
    assert cleaned["email"].tolist()[0] == "bob@x.com" and cleaned["email"].isna().tolist() == [False, True, True]
    assert [e["cells_changed"] for e in log] == [1, 2]


# T12: city mapping is applied by pandas
def test_12_city_mapping_applied_by_pandas():
    df = load(HEADER + "1,A B,,,Bangalore,\n2,C D,,,bengaluru ,\n3,E F,,,Pune,\n")
    cleaned, log, prev = cleaner.apply_rules(df, [rule("map_values", "city")], {"Bangalore": "Bengaluru", "bengaluru": "Bengaluru"})
    assert cleaned["city"].tolist() == ["Bengaluru", "Bengaluru", "Pune"] and log[0]["cells_changed"] == 2
    assert len(prev["R1"]) == 2  # before/after preview lists the changed rows


# T13: AI output validation (no network)
def test_13_validate_rules_filters_unsafe_output():
    cols = cleaner.REQUIRED_COLUMNS
    good = {"column": "phone", "issue": "mixed", "fix": "std", "action": "normalize_phone", "example_before": "1", "example_after": "2"}
    data = {"rules": [good,
                      {**good, "action": "run_python"},               # not whitelisted
                      {**good, "column": "salary"},                   # column does not exist
                      {**good, "column": "email"},                    # wrong column for action
                      {"column": "phone"},                            # missing keys
                      {**good, "action": "drop_exact_duplicates", "column": "whatever"}]}  # row-level -> ALL
    valid, problems = ai.validate_rules(data, cols)
    assert [(r["action"], r["column"]) for r in valid] == [("normalize_phone", "phone"), ("drop_exact_duplicates", "ALL")]
    assert len(problems) == 4


def test_14_invalid_ai_json_gives_clear_error():
    with pytest.raises(ai.AIError, match="valid JSON"):
        ai.parse_json("Sure! Here you go: not json")
    with pytest.raises(ai.AIError):
        ai.validate_rules({"rules": "nope"}, cleaner.REQUIRED_COLUMNS)
    assert ai.parse_json('```json\n{"rules": []}\n```') == {"rules": []}


def test_15_city_map_validation_drops_invented_keys():
    out = ai.validate_city_map({"mapping": {"Bangalore": "Bengaluru", "Atlantis": "Mumbai", "Pune": "Pune", "Chenai": ""}},
                               ["Bangalore", "Pune", "Chenai"])
    assert out == {"Bangalore": "Bengaluru"}


# T16: end to end on the sample file (rules written by hand, as the AI would suggest them)
def test_16_full_cleaning_on_sample():
    df = cleaner.load_csv(SAMPLE)
    pairs = [("strip_collapse_spaces", "full_name"), ("title_case", "full_name"), ("normalize_phone", "phone"),
             ("lowercase_trim", "email"), ("blank_invalid_email", "email"), ("standardize_date", "signup_date"),
             ("drop_exact_duplicates", "ALL"), ("drop_case_duplicates", "ALL")]
    rules = [rule(a, c, f"R{i}") for i, (a, c) in enumerate(pairs, 1)]
    before = cleaner.profile(df)["quality_score"]
    cleaned, log, _ = cleaner.apply_rules(df, rules)
    after = cleaner.profile(cleaned)
    assert after["quality_score"] > before and after["exact_duplicate_rows"] == 0 and after["case_only_duplicate_rows"] == 0
    assert len(cleaned) == len(df) - sum(e["rows_removed"] for e in log)
    assert cleaned["signup_date"].dropna().str.match(r"^\d{4}-\d{2}-\d{2}$").all()


def test_17_rejected_rules_are_logged():
    entries = cleaner.rejected_entries([rule("title_case", "full_name")], 128)
    assert entries[0]["status"].startswith("rejected") and entries[0]["rows_before"] == entries[0]["rows_after"] == 128
