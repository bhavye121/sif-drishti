"""SIF-Drishti decision engine: combines the ML model and the rules into one structured result.

How the level is decided (fixed design):
  1. MODEL. The model gives a probability for each level.
       P(HIGH) >= t_high            -> HIGH
       otherwise the most likely level; if that probability < t_conf -> REVIEW REQUIRED
  2. RULES can only RAISE the level, never lower it.
       high energy + missing control -> at least HIGH (beats REVIEW REQUIRED)
       high energy + partial control -> at least MEDIUM (does NOT override REVIEW REQUIRED,
                                        because a human sees that report anyway)
  3. HIGH and MEDIUM always carry "HSE review required".
A human HSE officer is always the final authority.
The result card shows a RELATIVE risk score (how the model's HIGH score compares with past reports), never the
raw probability as a "confidence": the v0.5 probabilities are compressed (see model_card_v0.5.json roadmap).
Model confidence is not the probability of injury.
"""
import json
import re
from datetime import datetime

from engine import extract as ex
from engine import model as M
from engine import rules

THRESHOLDS_PATH = "engine/thresholds.json"
DISCLAIMER = M.DISCLAIMER
DECISION_VERSION = "decide v0.1"
RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
I = re.IGNORECASE

# ---- recommended actions: a simple lookup table ----
ACTIONS_BY_LSR = {
    "Work at Height": "Check fall protection, anchor points and the work-at-height permit",
    "Safe Mechanical Lifting": "Check the lift plan, lifting permit, rigging certificates and load chart",
    "Line of Fire": "Verify exclusion zone or hard barrier; keep people out of the swing and fall path",
    "Driving": "Review the journey plan, driver fatigue and seat belt use",
    "Energy Isolation": "Verify isolation (LOTO) and a zero-energy check before work restarts",
    "Hot Work": "Check hot work permit, gas test, fire watch and fire blanket",
    "Confined Space": "Check entry permit, gas monitoring, standby person and rescue plan",
    "Work Authorisation": "Check the permit to work is valid and matches the job",
    "Bypassing Safety Controls": "Restore the bypassed safety device and check the management of change record",
}
ACTIONS_BY_CONTROL = {
    "R-CTRL-NO-EXCLUSION": "Verify exclusion zone",
    "R-CTRL-NO-GUARD": "Refit and check the machine guard",
    "R-CTRL-NO-ISOLATION": "Verify isolation and lock-out",
    "R-CTRL-NO-PERMIT": "Check work permit",
    "R-CTRL-NO-FALL-PROTECTION": "Verify fall protection",
    "R-CTRL-NO-GAS-TEST": "Verify gas test, fire watch or standby person",
    "R-CTRL-BYPASSED": "Restore the bypassed device",
    "R-CTRL-NO-LIFT-CONTROL": "Inspect rigging and lifting controls",
    "R-CTRL-NO-WELL-CONTROL": "Verify BOP function test records",
    "R-CTRL-UNSAFE-DRIVING": "Review driver behaviour and fatigue controls",
    "R-CTRL-NO-SHORING": "Verify trench shoring or sloping",
    "R-CTRL-RAISED-FORKLIFT": "Separate people from moving equipment",
    rules.NEGATED_RULE_ID: "Provide and verify the control the report says is absent",
}
CONTROL_NAMES = {r[0]: r[2] for r in rules.MISSING_CONTROL_RULES}
CONTROL_NAMES.update({r[0]: r[2] for r in rules.PARTIAL_CONTROL_RULES + rules.PRESENT_CONTROL_RULES})

# ---- EEI answers: only what the text supports, otherwise "unclear" ----
SERIOUS = r"fractur|hospital|surgery|operated|amputat|fatal|\bdied\b|death|unconscious|admitted|severe burn|lost (?:a |his |her )?(?:finger|limb|eye)|collar bone"
NOT_SERIOUS = r"no injur|nobody (?:was )?hurt|no one (?:was )?(?:hurt|injured)|not injured|minor burn|first aid|minor bruis|minor injur|small cut|nobody injured"
RELEASE = r"\bswung\b|\bswinging\b|\bdropped\b|\bfell\b|\bfalling\b|\bwhipped\b|blew out|\bflash|\bstruck\b|\bhit\b|\brolled\b|started suddenly|\bslipped\b|came crashing|\bparted\b|\bbroke\b|shifted|flowing|\bkick|shock|fire caught|caught fire|hose came off|came out with force"


def _eei(text, energy, control, exposure, level):
    has_energy = bool(energy["types"])
    q1 = ({"answer": "yes", "basis": f"high-energy cue found: {energy['evidence']}"} if has_energy else
          {"answer": "no", "basis": "no high-energy cue matched"} if level == "LOW" else
          {"answer": "unclear", "basis": "no high-energy cue matched, but the report is not clearly low risk"})
    if not has_energy:
        q2 = {"answer": "not applicable", "basis": "no high energy identified"} if q1["answer"] == "no" else {"answer": "unclear", "basis": "energy not identified"}
    else:
        m = re.search(RELEASE, text, I)
        if m and exposure["value"] != "unclear":
            q2 = {"answer": "yes", "basis": f"release word '{m.group(0)}' with a worker named ({exposure['evidence']})"}
        else:
            q2 = {"answer": "unclear", "basis": "the text does not say the energy was released with a worker in contact or close"}
    serious = re.search(SERIOUS, text, I)
    minor = re.search(NOT_SERIOUS, text, I)
    if serious:
        q3 = {"answer": "yes", "basis": f"'{serious.group(0)}'"}
    elif minor:
        q3 = {"answer": "no", "basis": f"'{minor.group(0)}'"}
    else:
        q3 = {"answer": "unclear", "basis": "the text does not describe an injury outcome"}
    if not has_energy:
        q4 = {"answer": "not applicable" if q1["answer"] == "no" else "unclear", "basis": "no high energy identified"}
    else:
        q4 = {"Missing": {"answer": "no", "basis": f"missing: {control['evidence']}"},
              "Partial": {"answer": "partial", "basis": f"weak or partial: {control['evidence']}"},
              "Present": {"answer": "yes", "basis": f"present: {control['evidence']}"},
              "Unclear": {"answer": "unclear", "basis": "no control mentioned"}}[control["status"]]
    return {"Q1_high_energy_present": q1, "Q2_released_with_worker_close": q2,
            "Q3_serious_injury": q3, "Q4_direct_control_present": q4}


# ---- the decision logic (pure functions, easy to test) ----
def model_level(probs, t_high, t_conf):
    """probs: {"HIGH": p, "LOW": p, "MEDIUM": p, "REVIEW": p}. Returns (level, confidence)."""
    if probs["HIGH"] >= t_high:
        return "HIGH", probs["HIGH"]
    top = max(probs, key=probs.get)
    if probs[top] < t_conf or top == "REVIEW":
        return "REVIEW REQUIRED", probs[top]
    return top, probs[top]


def rule_floor(text):
    """The lowest level the rules will accept: HIGH, MEDIUM or None. Rules never lower a level."""
    if not rules.find_energy(text):
        return None
    missing, partial, _ = rules.find_controls(text)
    if missing:
        return "HIGH"
    if partial:
        return "MEDIUM"
    return None


def combine(model_lvl, floor):
    """Apply the rules to the model's level. Returns the final level."""
    if floor == "HIGH":
        return "HIGH"                                   # clear rule evidence beats REVIEW REQUIRED
    if floor == "MEDIUM" and model_lvl == "LOW":
        return "MEDIUM"                                 # raised; REVIEW REQUIRED is left for a human
    return model_lvl


# ---- loading ----
_cache = {}


def load_thresholds():
    with open(THRESHOLDS_PATH) as fh:
        t = json.load(fh)
    if t["model_version"] != M.MODEL_VERSION:
        raise SystemExit(f"{THRESHOLDS_PATH} was chosen for model {t['model_version']} but the current model is {M.MODEL_VERSION}. "
                         "Run: python -m engine.tune_thresholds")
    return t


def relative_score(p_high, reference):
    """Where this report's HIGH score sits among the 150 past (training) reports, as a percentage."""
    pct = sum(1 for v in reference if v < p_high)          # reference has 101 percentile points
    pct = max(0, min(100, pct))
    return {"percentile": pct,
            "text": f"Higher risk score than {pct}% of past reports" if pct else "Lower risk score than nearly all past reports",
            "compared_with": "the 150 training reports (out-of-fold scores)",
            "note": DISCLAIMER}


def _model():
    if "model" not in _cache:
        _cache["model"] = M.load_model()
        _cache["thresholds"] = load_thresholds()
    return _cache["model"], _cache["thresholds"]


def _spans(text, items):
    """Find each piece of evidence in the report so the app can highlight it."""
    out = []
    for rid, words in items:
        m = re.search(re.escape(words), text, I) if words else None
        if m:
            out.append({"rule_id": rid, "text": m.group(0), "start": m.start(), "end": m.end()})
    return out


def analyse(text, model=None, thresholds=None):
    """Analyse one report and return the full structured result."""
    if model is None or thresholds is None:
        model, thresholds = _model()
    probs = dict(zip(model.classes_, model.predict_proba([text])[0]))
    m_level, m_conf = model_level(probs, thresholds["t_high"], thresholds["t_conf"])
    floor = rule_floor(text)
    level = combine(m_level, floor)

    fields = ex.extract(text)
    energy_hits = rules.find_energy(text)
    missing, partial, present = rules.find_controls(text)
    lsr = rules.find_life_saving_rules(text)
    lsr_names = [x[1] for x in lsr]

    # rule evidence, shown on the result card even when it does not change the level
    rule_evidence = (
        [{"rule_id": r, "kind": "high energy", "meaning": t, "words": w} for r, t, w in energy_hits] +
        [{"rule_id": r, "kind": "control missing", "meaning": n, "words": w} for r, n, w in missing] +
        [{"rule_id": r, "kind": "control partial", "meaning": n, "words": w} for r, n, w in partial] +
        [{"rule_id": r, "kind": "control present", "meaning": n, "words": w} for r, n, w in present] +
        [{"rule_id": r, "kind": "life-saving rule", "meaning": n, "words": w} for r, n, w in lsr])
    if floor and RANK.get(level, -1) >= RANK[floor] and level != m_level:
        rule_note = f"Rules raised the level from {m_level} to {level} (high energy + control {'missing' if floor == 'HIGH' else 'partial'})."
    elif floor == "MEDIUM" and m_level == "REVIEW REQUIRED":
        rule_note = "Rules found high energy with a partial control (at least MEDIUM), but the report stays REVIEW REQUIRED for a human to read."
    elif floor:
        rule_note = f"Rules agree: high energy with control {'missing' if floor == 'HIGH' else 'partial'} means at least {floor}."
    else:
        rule_note = "Rules did not find high energy with a missing or partial control, so they did not change the level."

    # recommended actions
    actions = []
    if level == "HIGH":
        actions.append("Immediate HSE review")
    elif level == "MEDIUM":
        actions.append("HSE review required")
    elif level == "REVIEW REQUIRED":
        actions.append("Ask the reporter for more detail: what energy, who was exposed, which control was missing")
    else:
        actions.append("Log for trend analysis; no immediate action from this report alone")
    if level in ("HIGH", "MEDIUM"):
        actions += [f"Provide and verify: {rules.negated_control_name(w)}" if r == rules.NEGATED_RULE_ID else ACTIONS_BY_CONTROL[r]
                    for r, _, w in missing if r in ACTIONS_BY_CONTROL]
        actions += [ACTIONS_BY_LSR[n] for n in lsr_names if n in ACTIONS_BY_LSR]
        actions.append("Review similar reports from this site")
    actions = list(dict.fromkeys(actions))

    hse = level in ("HIGH", "MEDIUM")
    review_status = ("HSE review required" if hse else
                     "Human review required: report too vague or the model is unsure" if level == "REVIEW REQUIRED" else
                     "Not flagged for priority review")
    fired = [r["rule_id"] for r in rule_evidence]
    return {
        "risk_level": level,
        "hse_review_required": hse,
        "review_status": review_status + " (a human HSE officer is the final authority)",
        "relative_risk_score": relative_score(probs["HIGH"], thresholds["reference_p_high_percentiles"]),
        "model_level": m_level,
        "audit_model": {"probabilities": {k: round(float(v), 3) for k, v in probs.items()},
                        "top_probability": round(float(m_conf), 3),
                        "note": "raw model output for audit only; not a confidence and " + DISCLAIMER.lower()},
        "rules_floor": floor,
        "rule_note": rule_note,
        "eei": _eei(text, fields["energy"], fields["control"], fields["exposure"], level),
        "activity": fields["activity"],
        "energy": fields["energy"],
        "exposure": fields["exposure"],
        "control_expected": fields["control"]["expected"],
        "barrier_status": fields["control"]["status"],
        "failure": fields["failure"],
        "life_saving_rules": lsr_names,
        "rule_ids": fired,
        "rule_evidence": rule_evidence,
        "evidence_spans": _spans(text, [(e["rule_id"], e["words"]) for e in rule_evidence if e["kind"] != "life-saving rule"]),
        "recommended_actions": actions,
        "model_version": M.MODEL_VERSION,
        "rules_version": rules.RULES_VERSION,
        "thresholds": {"t_high": thresholds["t_high"], "t_conf": thresholds["t_conf"]},
        "decision_version": DECISION_VERSION,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }


if __name__ == "__main__":
    import sys
    demo = " ".join(sys.argv[1:]) or "Fitter working near the running pump coupling, guard removed."
    print(json.dumps(analyse(demo), indent=2))
