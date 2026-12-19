"""Messy Data Cleaning Assistant - Streamlit UI.
Flow: upload -> pandas profile -> AI suggests rules (prompt only) -> USER APPROVES -> pandas applies -> log + downloads."""
from pathlib import Path

import pandas as pd
import streamlit as st

import ai
import cleaner

st.set_page_config(page_title="Messy Data Cleaning Assistant", page_icon="🧹", layout="wide")
SAMPLE_PATH = Path(__file__).parent / "data" / "messy_contacts.csv"
DEFAULTS = {"df": None, "source": None, "load_error": None, "last_upload_sig": None, "explanation": None,
            "rules": [], "problems": [], "city_map": None, "gen": 0, "result": None}
for _k, _v in DEFAULTS.items():
    st.session_state.setdefault(_k, _v)


def reset_analysis():
    st.session_state.update(explanation=None, rules=[], problems=[], city_map=None, result=None)
    st.session_state.gen += 1


def load_into_state(loader, source):
    try:
        df = loader()
    except ValueError as exc:
        st.session_state.df, st.session_state.load_error = None, str(exc)
    else:
        st.session_state.df, st.session_state.source, st.session_state.load_error = df, source, None
    reset_analysis()


def step(n, title):
    st.markdown(f'<div class="step"><span class="badge">{n}</span>{title}</div>', unsafe_allow_html=True)


st.markdown("""<style>
.hero{padding:1.3rem 1.6rem;border-radius:16px;background:linear-gradient(135deg,#4f46e5,#9333ea);color:#fff;margin-bottom:.8rem}
.hero h1{margin:0;padding:0;font-size:2rem;color:#fff}.hero p{margin:.3rem 0 0;opacity:.92}
.chip{display:inline-block;padding:2px 12px;margin:10px 8px 0 0;border-radius:99px;background:rgba(255,255,255,.2);font-size:.8rem}
.step{display:flex;align-items:center;gap:.7rem;margin:1.8rem 0 .5rem;font-size:1.3rem;font-weight:700}
.badge{background:#4f46e5;color:#fff;border-radius:50%;width:2rem;height:2rem;display:inline-flex;align-items:center;justify-content:center;font-size:1rem}
[data-testid="stMetric"]{background:rgba(127,127,127,.12);border:1px solid rgba(127,127,127,.25);border-radius:12px;padding:.8rem 1rem}
.stButton>button,.stDownloadButton>button{border-radius:10px}
</style>""", unsafe_allow_html=True)

# ----------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("🧹 Data Cleaner")
    st.markdown("**How it works**\n1. Upload a CSV\n2. Read the quality report\n3. Get AI suggestions\n4. **You approve** each fix\n5. pandas applies them\n6. Download CSV + log")
    st.divider()
    st.caption(f"Model: `{ai.MODEL}` (Groq)")
    st.caption("API key: " + ("✅ found" if ai.get_api_key() else "❌ missing (the AI needs GROQ_API_KEY)"))
    if st.button("Use sample data"):
        load_into_state(lambda: cleaner.load_csv(SAMPLE_PATH), "data/messy_contacts.csv (synthetic)")

# ----------------------------------------------------------------------------- 1. upload
st.markdown('<div class="hero"><h1>🧹 Messy Data Cleaning Assistant</h1><p>AI suggests the fixes. You approve them. pandas runs them.</p>'
            '<span class="chip">👤 Human approval</span><span class="chip">🐼 pandas-executed fixes</span><span class="chip">📋 Full cleaning log</span></div>', unsafe_allow_html=True)
uploaded = st.file_uploader("Upload a messy CSV (columns: " + ", ".join(cleaner.REQUIRED_COLUMNS) + ")", type=["csv"])
if uploaded is not None and (uploaded.name, uploaded.size) != st.session_state.last_upload_sig:
    st.session_state.last_upload_sig = (uploaded.name, uploaded.size)
    load_into_state(lambda: cleaner.load_csv(uploaded), uploaded.name)

if st.session_state.load_error:
    st.error(st.session_state.load_error)
df = st.session_state.df
if df is None:
    st.info("Upload a CSV, or click **Use sample data** in the sidebar, to begin.")
    st.stop()

step(1, "Preview your data")
st.caption(f"Source: {st.session_state.source} · {len(df)} rows × {df.shape[1]} columns")
st.dataframe(df, height=260)

# ----------------------------------------------------------------------------- 2. profile
prof = cleaner.profile(df)
step(2, "Data quality report")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Rows", prof["rows"])
m2.metric("Quality score", f"{prof['quality_score']} / 100")
m3.metric("Exact duplicate rows", prof["exact_duplicate_rows"])
m4.metric("Case-only duplicates", prof["case_only_duplicate_rows"])
st.progress(max(0, min(100, int(prof["quality_score"]))), text=f"Data quality {prof['quality_score']}%")
st.dataframe(pd.DataFrame([
    {"column": c, "missing": v["missing"], "missing %": v["missing_pct"],
     "invalid / non-standard": v["invalid_format"], "examples": ", ".join(v["invalid_examples"])}
    for c, v in prof["columns"].items()]), hide_index=True)
if prof["duplicate_record_ids"]:
    st.warning(f"{prof['duplicate_record_ids']} repeated record_id value(s) found.")

if st.button("🗣️ Explain this report in plain language"):
    with st.spinner("Asking Groq…"):
        try:
            st.session_state.explanation = ai.explain_report(prof)
        except ai.AIError as exc:
            st.error(f"Could not explain the report: {exc}")
if st.session_state.explanation:
    st.info(st.session_state.explanation)

# ----------------------------------------------------------------------------- 3. AI suggestions
step(3, "Suggested cleaning rules")
with st.expander("What the AI is allowed to see (column samples only, never the full file)"):
    st.json({"profile_summary": cleaner.profile_summary(prof), "column_samples": cleaner.column_samples(df)})

if st.button("✨ Get AI suggestions (rules + city mapping)", type="primary"):
    st.session_state.update(rules=[], problems=[], city_map=None, result=None)
    st.session_state.gen += 1
    with st.spinner("Asking Groq…"):
        try:
            st.session_state.rules, st.session_state.problems = ai.suggest_rules(df, prof)
        except ai.AIError as exc:
            st.error(f"Rule suggestions failed: {exc}")
        else:
            if not st.session_state.rules:
                st.info("The AI suggested no column/row rules for this data.")
        try:
            st.session_state.city_map = ai.map_cities(df)
        except ai.AIError as exc:
            st.warning(f"City mapping failed: {exc}")

gen = st.session_state.gen
if st.session_state.problems:
    with st.expander(f"⚠️ {len(st.session_state.problems)} AI suggestion(s) were discarded as invalid"):
        for p in st.session_state.problems:
            st.write("• " + p)


def approved_by_user(rule_id):
    return bool(st.session_state.get(f"ok_{gen}_{rule_id}"))


st.markdown("**Tick the fixes you approve.** Unticked fixes are rejected and recorded in the log.")
for r in st.session_state.rules:
    with st.container(border=True):
        st.checkbox(f"**{r['rule_id']}** · `{r['column']}` · {r['fix']}", key=f"ok_{gen}_{r['rule_id']}", value=False)
        st.caption(f"Issue: {r['issue']}  ·  action: `{r['action']}`  ·  source: {r['source']}")
        if r["example_before"] or r["example_after"]:
            st.code(f"{r['example_before']!r}  →  {r['example_after']!r}", language=None)

city_map, city_edit = st.session_state.city_map, None
if city_map is not None:
    if not city_map:
        st.info("The AI found no city spelling variants to standardise.")
    else:
        with st.container(border=True):
            st.markdown("**City spelling variants → standard name** (you can edit the *standard* column)")
            city_edit = st.data_editor(pd.DataFrame({"variant": list(city_map), "standard": list(city_map.values())}),
                                       disabled=["variant"], hide_index=True, key=f"city_editor_{gen}")
            st.checkbox("**CITY** · approve city standardisation", key=f"ok_{gen}_CITY", value=False)

# ----------------------------------------------------------------------------- 4. apply
step(4, "Apply approved fixes")
if st.button("✅ Apply approved fixes", disabled=not (st.session_state.rules or city_edit is not None)):
    approved = [r for r in st.session_state.rules if approved_by_user(r["rule_id"])]
    rejected = [r for r in st.session_state.rules if not approved_by_user(r["rule_id"])]
    final_map = {}
    if city_edit is not None:
        final_map = {str(v).strip(): str(s).strip() for v, s in zip(city_edit["variant"], city_edit["standard"])
                     if str(v).strip() and str(s).strip() and str(s) != "None"}
        ex = next(((k, v) for k, v in final_map.items() if k != v), ("", ""))
        city_rule = {"rule_id": "CITY", "column": "city", "action": "map_values", "source": "AI (Groq), user-edited",
                     "issue": "City spelling variants", "fix": "Map variants to standard city names",
                     "example_before": ex[0], "example_after": ex[1]}
        (approved if approved_by_user("CITY") else rejected).append(city_rule)

    if not approved:
        st.warning("Nothing was approved, so no changes were made.")
    else:
        cleaned, log, previews = cleaner.apply_rules(df, approved, final_map)
        log += cleaner.rejected_entries(rejected, len(df))
        intact = all(c in cleaned.columns for c in cleaner.REQUIRED_COLUMNS)
        st.session_state.result = {
            "cleaned": cleaned, "log": pd.DataFrame(log), "previews": previews, "approved": approved,
            "rows_before": len(df), "rows_after": len(cleaned), "score_before": prof["quality_score"],
            "score_after": cleaner.profile(cleaned)["quality_score"] if intact else None}

# ----------------------------------------------------------------------------- 5. results
res = st.session_state.result
if res:
    step(5, "Results")
    st.success(f"Cleaned {res['rows_before']} → {res['rows_after']} rows. "
               f"{len(res['approved'])} fix(es) applied by pandas, {len(res['log']) - len(res['approved'])} rejected.")
    r1, r2, r3 = st.columns(3)
    r1.metric("Rows before", res["rows_before"])
    r2.metric("Rows after", res["rows_after"], delta=res["rows_after"] - res["rows_before"])
    if res["score_after"] is not None:
        r3.metric("Quality score", f"{res['score_after']} / 100", delta=round(res["score_after"] - res["score_before"], 1))
    else:
        r3.metric("Quality score", "n/a (a required column was dropped)")

    st.markdown("**Before / after preview per approved rule**")
    for r in res["approved"]:
        prev = res["previews"].get(r["rule_id"])
        with st.expander(f"{r['rule_id']} · {r['column']} · {r['fix']}"):
            if prev is not None and not prev.empty:
                st.dataframe(prev, hide_index=True)
            else:
                st.write("No values changed.")

    st.markdown("**Cleaned data**")
    st.dataframe(res["cleaned"], height=260)
    st.markdown("**Cleaning log** (applied and rejected fixes)")
    st.dataframe(res["log"], hide_index=True)
    d1, d2 = st.columns(2)
    d1.download_button("⬇️ Download cleaned CSV", res["cleaned"].to_csv(index=False).encode("utf-8"),
                       file_name="cleaned_contacts.csv", mime="text/csv")
    d2.download_button("⬇️ Download cleaning log", res["log"].to_csv(index=False).encode("utf-8"),
                       file_name="cleaning_log.csv", mime="text/csv")
