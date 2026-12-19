"""Pandas-only profiling and cleaning. No LLM code here: every approved fix runs as pandas/Python."""
from __future__ import annotations

import difflib
import re
from datetime import datetime

import numpy as np
import pandas as pd
from dateutil import parser as dparser

REQUIRED_COLUMNS = ["record_id", "full_name", "phone", "email", "city", "signup_date"]
CONTENT_COLUMNS = REQUIRED_COLUMNS[1:]
MISSING = {"", "na", "n/a", "null", "none", "nan", "-", "--"}
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+91-[6-9]\d{4}-\d{5}$")

# Whitelist: the AI may only pick from these; pandas runs them. ai=False -> handled by the city-mapping step.
ACTIONS = {
    "strip_collapse_spaces": dict(order=10, columns=None, row_level=False, ai=True),
    "title_case": dict(order=11, columns={"full_name", "city"}, row_level=False, ai=True),
    "lowercase_trim": dict(order=12, columns={"email"}, row_level=False, ai=True),
    "normalize_phone": dict(order=20, columns={"phone"}, row_level=False, ai=True),
    "standardize_date": dict(order=21, columns={"signup_date"}, row_level=False, ai=True),
    "map_values": dict(order=25, columns={"city"}, row_level=False, ai=False),
    "blank_invalid_email": dict(order=30, columns={"email"}, row_level=False, ai=True),
    "drop_empty_column": dict(order=40, columns=None, row_level=False, ai=True),
    "drop_exact_duplicates": dict(order=90, columns=None, row_level=True, ai=True),
    "drop_case_duplicates": dict(order=91, columns=None, row_level=True, ai=True),
}


# ------------------------------------------------------------------ loading
def load_csv(file) -> pd.DataFrame:
    """Read a CSV (path or file-like). Raises ValueError with a clear message."""
    try:
        df = pd.read_csv(file, dtype=str, keep_default_na=False)
    except pd.errors.EmptyDataError:
        raise ValueError("The file is empty. Upload a CSV with a header row and data rows.")
    except Exception as exc:
        raise ValueError(f"Could not read this file as a CSV ({exc}).")
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError("Wrong file: required column(s) missing: " + ", ".join(missing)
                         + ". Expected: " + ", ".join(REQUIRED_COLUMNS) + ".")
    if df.empty:
        raise ValueError("The file has the right columns but no data rows.")
    df = df.astype(object)
    return df.where(~df.apply(lambda s: s.str.strip().str.lower().isin(MISSING)), np.nan)


# ------------------------------------------------------------------ value helpers
def collapse(v):
    return v if pd.isna(v) else " ".join(str(v).split())


def clean_name(v):
    return v if pd.isna(v) else collapse(v).title()


def clean_email(v):
    return v if pd.isna(v) else str(v).strip().lower()


def valid_email(v) -> bool:
    s = str(v).strip()
    return bool(EMAIL_RE.match(s)) and ".." not in s


def normalize_phone(v):
    """+91-XXXXX-XXXXX for valid Indian mobiles, otherwise the value is returned unchanged."""
    if pd.isna(v):
        return v
    d = re.sub(r"\D", "", str(v))
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    return f"+91-{d[:5]}-{d[5:]}" if len(d) == 10 and d[0] in "6789" else v


def parse_date(v):
    """Messy date -> 'YYYY-MM-DD' or None. Slash/dash dates are read DAY-first."""
    s = str(v).strip()
    if len(re.findall(r"\d+", s)) < 2:
        return None
    try:
        d = dparser.parse(s, yearfirst=True) if re.match(r"^\d{4}\D", s) else dparser.parse(s, dayfirst=True)
    except (ValueError, OverflowError):
        return None
    return d.date().isoformat()


def standardize_date(v):
    return v if pd.isna(v) else (parse_date(v) or v)


def _iso(v) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v))) and bool(datetime.strptime(str(v), "%Y-%m-%d"))
    except ValueError:
        return False


def _flag(s: pd.Series, f) -> pd.Series:
    """True where the value is present AND f(value) is true."""
    return s.map(lambda v: pd.notna(v) and bool(f(v))).astype(bool)


def city_clusters(s: pd.Series, cutoff: float = 0.75) -> dict:
    """Heuristic spelling clusters: lowercase value -> most frequent spelling in its cluster."""
    canon, mapping = [], {}
    for val in s.dropna().map(lambda v: collapse(v).lower()).value_counts().index:
        match = difflib.get_close_matches(val, canon, n=1, cutoff=cutoff)
        mapping[val] = match[0] if match else val
        if not match:
            canon.append(val)
    return mapping


def duplicate_mask(df: pd.DataFrame, ignore_case: bool) -> pd.Series:
    """True for rows repeating an earlier row (record_id ignored)."""
    key = df[[c for c in CONTENT_COLUMNS if c in df.columns]].astype(object)
    if ignore_case:
        key = key.apply(lambda s: s.map(lambda v: v if pd.isna(v) else collapse(v).lower()))
    return key.duplicated(keep="first")


# ------------------------------------------------------------------ profiling (all counts are pandas)
def issue_masks(df: pd.DataFrame) -> dict:
    cmap = city_clusters(df["city"])
    tests = {
        "full_name": lambda v: str(v) != collapse(v) or collapse(v) != collapse(v).title(),
        "phone": lambda v: not PHONE_RE.match(str(v)),
        "email": lambda v: not valid_email(v) or str(v) != str(v).strip().lower(),
        "city": lambda v: collapse(v) != cmap[collapse(v).lower()].title(),
        "signup_date": lambda v: not _iso(v),
    }
    return {c: {"missing": df[c].isna(), "invalid": _flag(df[c], t)} for c, t in tests.items()}


def profile(df: pd.DataFrame) -> dict:
    n, cols, bad = len(df), {}, pd.DataFrame(index=df.index)
    for c, m in issue_masks(df).items():
        miss, inv = int(m["missing"].sum()), int(m["invalid"].sum())
        cols[c] = {"missing": miss, "missing_pct": round(100 * miss / n, 1), "invalid_format": inv,
                   "invalid_examples": [str(x) for x in df.loc[m["invalid"], c].unique()[:5]]}
        bad[c] = m["missing"] | m["invalid"]
    exact, ci = int(duplicate_mask(df, False).sum()), int(duplicate_mask(df, True).sum())
    bad.loc[duplicate_mask(df, True), :] = True  # duplicate rows count as fully bad
    return {"rows": n, "columns": cols, "exact_duplicate_rows": exact, "case_only_duplicate_rows": ci - exact,
            "duplicate_record_ids": int(df["record_id"].dropna().duplicated().sum()),
            "distinct_city_spellings": int(df["city"].nunique()),
            "quality_score": round(100 * (1 - bad.values.sum() / bad.size), 1)}


def profile_summary(p: dict) -> dict:
    """Example-free profile that is safe to send to the LLM."""
    keys = ("rows", "exact_duplicate_rows", "case_only_duplicate_rows", "duplicate_record_ids",
            "distinct_city_spellings", "quality_score")
    return {**{k: p[k] for k in keys},
            "columns": {c: {"missing": v["missing"], "invalid_format": v["invalid_format"]} for c, v in p["columns"].items()}}


def column_samples(df: pd.DataFrame, n: int = 10) -> dict:
    """A few unique values per column - the only data the LLM ever sees."""
    out = {}
    for c, m in issue_masks(df).items():
        text = df[c].astype(str).str.slice(0, 60)
        flagged = text[m["invalid"]].unique().tolist()[:6]
        ok = text[~m["invalid"] & ~m["missing"]].unique().tolist()
        out[c] = {"flagged_examples": flagged, "other_examples": ok[: max(n - len(flagged), 2)]}
    return out


# ------------------------------------------------------------------ applying approved rules
FNS = {"strip_collapse_spaces": collapse, "title_case": clean_name, "lowercase_trim": clean_email,
       "normalize_phone": normalize_phone, "standardize_date": standardize_date}
LEFTOVER = {"normalize_phone": lambda v: not PHONE_RE.match(str(v)), "standardize_date": lambda v: not _iso(v)}


def _replace(df: pd.DataFrame, col: str, fn) -> int:
    before, after = df[col], df[col].map(fn).astype(object)
    changed = int((before.fillna("\0").astype(str) != after.fillna("\0").astype(str)).sum())
    df[col] = after
    return changed


def apply_rule(df: pd.DataFrame, rule: dict, city_map: dict | None = None):
    """Run ONE approved rule with pandas. Returns (new_df, cells_changed, note, status)."""
    action, col = rule["action"], rule["column"]
    if action not in ACTIONS:
        raise ValueError(f"Unknown action: {action}")
    df, changed, note, status = df.copy(), 0, "", "applied"
    if action in FNS:
        changed = _replace(df, col, FNS[action])
        if action in LEFTOVER:
            note = f"{int(_flag(df[col], LEFTOVER[action]).sum())} value(s) could not be fixed and were left as-is."
    elif action == "map_values":
        m = {collapse(k).lower(): collapse(v) for k, v in (city_map or {}).items() if k and v}
        changed = _replace(df, col, lambda v: v if pd.isna(v) else m.get(collapse(v).lower(), collapse(v)))
    elif action == "blank_invalid_email":
        bad = _flag(df[col], lambda v: not valid_email(v))
        changed = int(bad.sum())
        df[col] = df[col].astype(object).where(~bad, np.nan)
    elif action == "drop_empty_column":
        if col in df.columns and df[col].isna().all():
            df, note = df.drop(columns=[col]), f"Column '{col}' was entirely empty and was dropped."
        else:
            status, note = "skipped", f"Column '{col}' is not entirely empty; nothing dropped."
    else:  # drop_exact_duplicates / drop_case_duplicates
        df = df[~duplicate_mask(df, action == "drop_case_duplicates")]
    return df, changed, note, status


def make_preview(before: pd.DataFrame, after: pd.DataFrame, rule: dict, limit: int = 15) -> pd.DataFrame:
    action, col = rule["action"], rule["column"]
    if ACTIONS[action]["row_level"]:
        return before.loc[~before.index.isin(after.index)].head(limit)
    if action == "drop_empty_column":
        return pd.DataFrame({"note": [f"Columns before: {before.shape[1]}, after: {after.shape[1]}"]})
    b, a = before[col], after[col]
    mask = b.fillna("\0").astype(str) != a.fillna("\0").astype(str)
    out = pd.DataFrame({f"{col} (before)": b[mask], f"{col} (after)": a[mask]})
    out.insert(0, "record_id", before.loc[mask, "record_id"])
    return out.head(limit)


def _log(rule, status, rows_before, rows_after, changed, note=""):
    return {"timestamp": datetime.now().isoformat(timespec="seconds"), "rule_id": rule["rule_id"], "status": status,
            "source": rule.get("source", ""), "column": rule["column"], "action": rule["action"],
            "issue": rule.get("issue", ""), "fix": rule.get("fix", ""), "rows_before": rows_before,
            "rows_after": rows_after, "rows_removed": rows_before - rows_after, "cells_changed": changed, "note": note}


def rejected_entries(rules: list[dict], n_rows: int) -> list[dict]:
    """Suggested-but-rejected fixes are logged too (Responsible AI)."""
    return [_log(r, "rejected (not applied)", n_rows, n_rows, 0, "Suggested but rejected by the user.") for r in rules]


def apply_rules(df: pd.DataFrame, approved: list[dict], city_map: dict | None = None):
    """Apply ONLY the approved rules in a safe order. Returns (cleaned_df, log_entries, previews)."""
    work, log, previews = df.copy(), [], {}
    for rule in sorted(approved, key=lambda r: ACTIONS[r["action"]]["order"]):
        before = work
        work, changed, note, status = apply_rule(before, rule, city_map)
        log.append(_log(rule, status, len(before), len(work), changed, note))
        previews[rule["rule_id"]] = make_preview(before, work, rule)
    return work.reset_index(drop=True), log, previews
