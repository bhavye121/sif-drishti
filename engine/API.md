# engine API — how the app calls the decision engine

This page is for whoever builds a screen (Streamlit, or anything later). It says **how to call the engine** and
**what comes back**. It does not change any code in `engine/`; it only describes what is already there.

Everything below was produced by actually running the code. Nothing here is invented.

---

## 1. The one function you need

```python
from engine import decide

result = decide.analyse(report_text)          # report_text is a plain string
```

`analyse()` returns one **dictionary** — a labelled box of values, where each value has a name you look up,
like `result["risk_level"]`.

### Load the model once, not once per report

The model (`engine/model_v0.5.joblib`) plus the embedding model (`models/all-MiniLM-L6-v2`, the thing that turns a
sentence into 384 numbers describing its meaning) take a few seconds to load from disk. Loading them for every
report would make the app feel slow. So load them **once when the app starts** and hand them to every call:

```python
from engine import decide, embedder, model as M

model = M.load_model()                # the trained risk model
thresholds = decide.load_thresholds() # the two cut-off numbers, t_high and t_conf
embedder.load()                       # the meaning-reader, loaded now so the first report is not slow

result = decide.analyse(text, model=model, thresholds=thresholds)
```

If you call `decide.analyse(text)` with no `model=`/`thresholds=`, the engine loads them itself the first time and
keeps them in memory (`decide._cache`). That also works — passing them in is just clearer about *when* the slow
part happens.

In Streamlit, wrap the loading in `@st.cache_resource` so it happens once for the whole app rather than on every
button press.

**Working directory:** the engine opens files by relative path (`engine/thresholds.json`, `data/...`), so the app
must be started from the project root `C:\sif-drishti`.

**Errors to expect:** `load_thresholds()` raises `SystemExit` if `engine/thresholds.json` was tuned for a different
model version; `embedder.load()` raises `SystemExit` if `models/all-MiniLM-L6-v2` is missing. Both messages say
exactly which command to run. Let them show on screen rather than hiding them.

---

## 2. The worked example: the casing-lift report

Input:

> Casing lift at workover site. Helper standing under the suspended load, no exclusion zone. Load swung, nobody hurt.

Command that produced the output below (from `C:\sif-drishti`):

```powershell
.\.venv\Scripts\python.exe -m engine.decide "Casing lift at workover site. Helper standing under the suspended load, no exclusion zone. Load swung, nobody hurt."
```

Measured on 2026-09-20 with model `v0.5`, rules `v2`, `decide v0.1`.

---

## 3. Every key in the result

### 3.1 The answer

| Key | Type | Value in the example | What it is |
|---|---|---|---|
| `risk_level` | string | `"HIGH"` | The final answer. One of `HIGH`, `MEDIUM`, `LOW`, `REVIEW REQUIRED`. Never yes/no. |
| `hse_review_required` | true/false | `true` | `true` for HIGH and MEDIUM. Use it to decide whether to show the red "review" strip. |
| `review_status` | string | `"HSE review required (a human HSE officer is the final authority)"` | Ready-made sentence for the audit line. Print it as-is. |
| `model_level` | string | `"MEDIUM"` | What the model alone said, **before** the rules. Shown so a judge can see the two brains separately. |
| `rules_floor` | string or `None` | `"HIGH"` | The lowest level the rules will accept: `"HIGH"`, `"MEDIUM"` or `None`. Rules may raise, never lower. |
| `rule_note` | string | `"Rules raised the level from MEDIUM to HIGH (high energy + control missing)."` | Plain-English sentence explaining what the rules did to the level. Print it as-is. |

In the example the two brains disagree and that is the point: the model said MEDIUM, the rule engine found
high energy (a lift) with a missing direct control (a person standing under the load), and **raised** it to HIGH.

### 3.2 The score, and the sentence that must sit next to it

```python
result["relative_risk_score"]
{
  "percentile": 56,
  "text": "Higher risk score than 56% of past reports",
  "compared_with": "the 150 training reports (out-of-fold scores)",
  "note": "Model confidence is not the probability of injury."
}
```

This is a **relative** score: where this report's HIGH score sits among past reports. It is deliberately **not**
shown as a percentage confidence, because the v0.5 probabilities are squeezed into a narrow band and a number like
"26% confident" would mislead a reader.

**Rule for every screen: whenever `percentile` or `text` is displayed, `note` must be displayed beside it.**

`result["audit_model"]` holds the raw model probabilities (`{"HIGH": 0.255, "LOW": 0.243, "MEDIUM": 0.264,
"REVIEW": 0.238}` in the example) plus `top_probability`. These are **for the audit trail only** — put them behind
an "Advanced / audit" expander, never on the main card as a confidence.

### 3.3 The structured precursor fields

These are the columns displayed in the screening output table.

| Key | Shape | Value in the example |
|---|---|---|
| `activity` | `{"value", "evidence", "rule_ids"}` | `value: "Casing lift"`, `evidence: "Casing lift"` |
| `energy` | same, plus `"types"` | `value: "Suspended load"`, `evidence: "lift"`, `rule_ids: ["R-ENERGY-LOAD"]`, `types: ["suspended_load"]` |
| `exposure` | `{"value", "evidence", "rule_ids"}` | `value: "Helper under the suspended load"`, `evidence: "Helper standing under the suspended load"` |
| `control_expected` | string | `"Exclusion zone"` |
| `barrier_status` | string | `"Missing"` — one of `Missing`, `Partial`, `Present`, `Unclear` |
| `failure` | `{"value", "evidence", "rule_ids"}` | `value: "no exclusion zone / person in line of fire"`, `rule_ids: ["R-CTRL-NO-EXCLUSION"]` |

`value` is the field itself, `evidence` is **the exact words from the report** that produced it, and `rule_ids`
are the rule IDs behind it. When nothing is found, `value` is `"unclear"` or `"none found"` — never a guess, so
show those words honestly rather than hiding the row.

### 3.4 The EEI SCL four questions

```python
result["eei"]["Q1_high_energy_present"]        # {"answer": "yes", "basis": "high-energy cue found: lift"}
result["eei"]["Q2_released_with_worker_close"] # {"answer": "yes", "basis": "release word 'swung' with a worker named (Helper standing under the suspended load)"}
result["eei"]["Q3_serious_injury"]             # {"answer": "no",  "basis": "'nobody hurt'"}
result["eei"]["Q4_direct_control_present"]     # {"answer": "no",  "basis": "missing: standing under"}
```

`answer` is one of `yes`, `no`, `partial`, `unclear`, `not applicable`. `basis` says why, in the report's own
words. Always show `basis` next to `answer` — the basis is the evidence a reviewer checks.

### 3.5 Rules fired, and the words to highlight

`result["rule_ids"]` — a flat list of every rule ID that fired, ready to show as small tags:

```python
["R-ENERGY-LOAD", "R-CTRL-NO-EXCLUSION", "R-LSR-LIFTING", "R-LSR-LINE-OF-FIRE"]
```

`result["rule_evidence"]` — the same rules with an explanation each:

```python
{"rule_id": "R-CTRL-NO-EXCLUSION", "kind": "control missing",
 "meaning": "no exclusion zone / person in line of fire", "words": "standing under"}
```

`kind` is one of `"high energy"`, `"control missing"`, `"control partial"`, `"control present"`,
`"life-saving rule"`. Note that `"control present"` rules also appear here — a rule can fire and still not change
the level, and showing that is honest.

`result["evidence_spans"]` — the exact positions to highlight inside the report text:

```python
[{"rule_id": "R-ENERGY-LOAD",       "text": "lift",           "start": 7,  "end": 11},
 {"rule_id": "R-CTRL-NO-EXCLUSION", "text": "standing under", "start": 37, "end": 51}]
```

`start` and `end` are character positions into **the exact text you passed in**, so
`text[start:end]` is the phrase to wrap. Life-saving-rule matches are deliberately left out (they repeat words
already highlighted).

Two things to handle when highlighting:

- **Sort by `start`** before building the highlighted text, and walk the string once.
- **Spans can overlap** when two rules match overlapping words. Merge overlapping spans instead of inserting one
  highlight inside another, or the HTML will come out broken.

### 3.6 Life-Saving Rules and recommended actions

```python
result["life_saving_rules"]    # ["Safe Mechanical Lifting", "Line of Fire"]
result["recommended_actions"]  # ["Immediate HSE review",
                               #  "Verify exclusion zone",
                               #  "Check the lift plan, lifting permit, rigging certificates and load chart",
                               #  "Verify exclusion zone or hard barrier; keep people out of the swing and fall path",
                               #  "Review similar reports from this site"]
```

`recommended_actions` is already ordered and de-duplicated: the review action first, then the missing-control
actions, then the Life-Saving-Rule actions. Show it as a plain list; do not re-sort or re-word it.

### 3.7 The audit line

| Key | Value in the example | Notes |
|---|---|---|
| `model_version` | `"v0.5"` | |
| `rules_version` | `"v2"` | |
| `decision_version` | `"decide v0.1"` | |
| `thresholds` | `{"t_high": 0.43, "t_conf": 0.24}` | The two cut-offs used for this answer |
| `timestamp` | `"2026-09-20T23:31:14"` | ISO 8601, local time, to the second |
| `review_status` | see 3.1 | |

Show model version, rules version, timestamp and review status on every result card. Those four make the answer
reproducible: with the same text and the same versions, the engine gives the same answer.

---

## 4. Things the app must not do

- **Do not change the level.** The app displays `risk_level`; it never re-computes or overrides it.
- **Do not show `audit_model` probabilities as a confidence percentage.** Use `relative_risk_score`.
- **Do not print any score without** `Model confidence is not the probability of injury.`
- **Do not describe the output as a decision.** It is screening evidence; the HSE officer decides.
- **Do not re-train or write into `engine/`.** Corrections belong in `data/feedback.csv` via `engine/feedback.py`.

---

## 5. Quick reference

```python
decide.analyse(text, model=None, thresholds=None) -> dict
```

Keys: `risk_level` · `hse_review_required` · `review_status` · `relative_risk_score` · `model_level` ·
`audit_model` · `rules_floor` · `rule_note` · `eei` · `activity` · `energy` · `exposure` · `control_expected` ·
`barrier_status` · `failure` · `life_saving_rules` · `rule_ids` · `rule_evidence` · `evidence_spans` ·
`recommended_actions` · `model_version` · `rules_version` · `thresholds` · `decision_version` · `timestamp`

Helper functions in `decide.py`, all safe to call and all pure (same input, same output):
`model_level(probs, t_high, t_conf)` · `rule_floor(text)` · `combine(model_lvl, floor)` ·
`relative_score(p_high, reference)` · `load_thresholds()`

Synthetic data, not real OIL incidents. A human HSE officer is always the final authority.
