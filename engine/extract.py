"""SIF-Drishti structured extraction.

Turns one free-text report into five fields, each with the exact words it came from:
  activity -> energy -> exposure -> control -> failure
If nothing is found a field is "unclear" (never a guess).
The energy and control patterns live in engine/rules.py so there is one source of truth.
Only general patterns are used here: nothing is written for one particular sentence.
"""
import re

from engine import rules

I = re.IGNORECASE

ACTIVITY_PATTERNS = [
    ("Lifting", r"\bcrane|\blift(?:ing|ed)?\b|\bsling\b|hoist|catline|chain block|hydra|tubing handling"),
    ("Hot work", r"weld|hot work|gas cutting|cutting job|grinding"),
    ("Confined space entry", r"tank entry|confined|pit entry|cellar pit|entry permit|tank cleaning|inside (?:the )?(?:vessel|pit|tank)|going inside"),
    ("Electrical work", r"electrician|\bpanel|breaker|\bMCC\b|feeder|arc flash|\bELCB"),
    ("Drilling / workover", r"\bBOP\b|POOH|tripping|derrick|monkey ?board|rig floor|floorman|\btong|kelly|drill pipe|workover|well ?head"),
    ("Driving", r"\bdriver|\bdriving\b|convoy|rig move|overtook"),
    ("Excavation", r"trench|excavat|\bpit\b"),
    ("Pipeline / process", r"pipeline|\bpig\b|flange|heater treater|compressor|separator|\bESD\b"),
    ("Work at height", r"scaffold|\bladder|at height|tank top|top of (?:the )?tank"),
    ("Mechanical / workshop", r"\blathe|chuck|fitter|mechanic|forklift"),
]
# "<thing> lift" names the job more exactly (for example "Skid lift"), unless the word before is filler
LIFT_PHRASE = r"\b([A-Za-z][A-Za-z-]+) lift(?:ing)?\b"
LIFT_FILLER = {"the", "a", "an", "of", "during", "before", "after", "while", "for", "in", "on", "at", "to", "and", "or",
               "this", "that", "each", "every", "any", "no", "not", "was", "is", "were", "by", "with", "from", "when", "as", "which"}

ENERGY_LABELS = {
    "suspended_load": "Suspended load", "gravity_height": "Work at height", "mobile_equipment": "Mobile equipment near people",
    "vehicle": "Vehicle movement", "rotating_equipment": "Rotating equipment", "pressure": "Pressurised line / well control",
    "electrical": "Electricity", "fire_flammable": "Fire / flammable", "hot_surface": "Hot surface / steam",
    "toxic_atmosphere": "Toxic gas / low oxygen space", "excavation": "Excavation / trench", "chemical": "Hazardous chemical",
}

# the direct control that should have been in place, by the missing-control rule that fired
EXPECTED_BY_RULE = {
    "R-CTRL-NO-EXCLUSION": "Exclusion zone",
    "R-CTRL-NO-GUARD": "Machine guard",
    "R-CTRL-NO-ISOLATION": "Isolation / LOTO with zero-energy check",
    "R-CTRL-NO-PERMIT": "Valid work permit",
    "R-CTRL-NO-FALL-PROTECTION": "Fall protection",
    "R-CTRL-NO-GAS-TEST": "Gas test, fire watch or standby person",
    "R-CTRL-BYPASSED": "Working safety device (no bypass)",
    "R-CTRL-NO-LIFT-CONTROL": "Sound rigging, tagline, signaller, firm ground",
    "R-CTRL-NO-WELL-CONTROL": "Function-tested BOP",
    "R-CTRL-UNSAFE-DRIVING": "Safe driving controls (seat belt, no phone, fatigue limits)",
    "R-CTRL-NO-SHORING": "Shoring or sloping of the trench",
    "R-CTRL-RAISED-FORKLIFT": "Separation of people from moving equipment",
    rules.NEGATED_RULE_ID: "The control the report says is absent",
}
# when no failure is named, the usual direct control for that kind of energy
EXPECTED_BY_ENERGY = {
    "suspended_load": "Exclusion zone", "gravity_height": "Fall protection", "mobile_equipment": "Physical separation of people",
    "vehicle": "Safe driving controls", "rotating_equipment": "Machine guard and isolation", "pressure": "Isolation and depressurisation",
    "electrical": "Isolation / LOTO", "fire_flammable": "Gas test and fire watch", "hot_surface": "Barrier or insulation",
    "toxic_atmosphere": "Gas test, monitoring and standby", "excavation": "Shoring or sloping", "chemical": "Correct PPE and spill control",
}

ROLES = (r"floor ?(?:man|hand)|derrick ?(?:man|hand)|roustabout|fitter|electrician|technician|operator|mechanic|welder|"
         r"painter|labou?rer|contract worker|worker|crew|driver|helper|person|people|staff|gang|rigger|handler|"
         r"pedestrian|tong operator|supervisor|boy")
RELATIONS = (r"directly (?:below|under)|under|below|beneath|near|inside|between|within|next to|in front of|"
             r"on top of|at the bottom of|over the heads of|in the swing (?:path|zone)|in the line of fire|"
             r"going into|going in|into")
TRAILING = {"from", "to", "of", "at", "with", "for", "and", "or", "the", "a", "on", "in"}


def _expected(rule_id, words):
    """The control that should have been there. For a negated control ("no face shield") it is the control named."""
    if rule_id == rules.NEGATED_RULE_ID:
        return rules.negated_control_name(words).capitalize()
    return EXPECTED_BY_RULE[rule_id]


def _pick(text, pattern):
    m = re.search(pattern, text, I)
    return (m.group(0), m.span()) if m else None


def _field(value, evidence, rule_ids=()):
    return {"value": value, "evidence": evidence, "rule_ids": list(rule_ids)}


def _activity(text):
    result = _field("unclear", "")
    for name, pattern in ACTIVITY_PATTERNS:
        hit = _pick(text, pattern)
        if hit:
            result = _field(name, hit[0])
            break
    for m in re.finditer(LIFT_PHRASE, text, I):
        if m.group(1).lower() not in LIFT_FILLER:
            return _field(f"{m.group(1).capitalize()} lift", m.group(0))
    return result


def _exposure(text):
    """Who is near the energy. Looks for a person word and, if the words after it say where, adds that."""
    m = re.search(rf"\b({ROLES})s?\b", text, I)
    if not m:
        return _field("unclear", "")
    role = m.group(1).lower().replace("floor ", "floor").replace("derrick ", "derrick")
    clause = re.split(r"[.,;:]", text[m.end():], maxsplit=1)[0]
    rel = re.search(rf"\b({RELATIONS})\b((?:\s+\w+){{0,3}})", clause, I)
    if rel:
        tail = (rel.group(1) + rel.group(2)).split()
        while len(tail) > 1 and tail[-1].lower() in TRAILING:
            tail.pop()
        place = " ".join(tail)
        evidence = (m.group(0) + clause[:rel.start()] + place).strip()
        return _field(f"{role.capitalize()} {place.lower()}", evidence)
    return _field(role.capitalize(), m.group(0))


def extract(text):
    """Return the five structured fields plus the words each came from."""
    activity = _activity(text)

    energy_hits = rules.find_energy(text)
    if energy_hits:
        types = list(dict.fromkeys(h[1] for h in energy_hits))
        energy = _field("; ".join(ENERGY_LABELS.get(t, t) for t in types),
                        "; ".join(dict.fromkeys(h[2] for h in energy_hits)), [h[0] for h in energy_hits])
        energy["types"] = types
    else:
        energy = _field("none found", "")
        energy["types"] = []

    exposure = _exposure(text)

    missing, partial, present = rules.find_controls(text)
    # a negative phrase ("no barricade") also contains the positive word, so look at missing first
    if missing:
        status, found = "Missing", missing
    elif partial:
        status, found = "Partial", partial
    elif present:
        status, found = "Present", present
    else:
        status, found = "Unclear", []
    if missing:
        expected = "; ".join(dict.fromkeys(_expected(m_[0], m_[2]) for m_ in missing if m_[0] in EXPECTED_BY_RULE)) or "unclear"
    elif energy["types"]:
        expected = EXPECTED_BY_ENERGY.get(energy["types"][0], "unclear")
    else:
        expected = "unclear"
    control = _field(status, "; ".join(f[2] for f in found), [f[0] for f in found])
    control["expected"] = expected
    control["status"] = status

    failed = missing + partial
    if failed:
        failure = _field("; ".join(dict.fromkeys(f[1] for f in failed)), "; ".join(f[2] for f in failed), [f[0] for f in failed])
    else:
        failure = _field("none found", "")

    return {"activity": activity, "energy": energy, "exposure": exposure, "control": control, "failure": failure}


if __name__ == "__main__":
    import json
    import sys
    demo = " ".join(sys.argv[1:]) or "Fitter working near the running pump coupling, guard removed."
    print(json.dumps(extract(demo), indent=2))
