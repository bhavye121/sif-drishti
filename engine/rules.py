"""SIF-Drishti rule engine (brain 1 of 2).

A "rule" here is one pattern with a short ID, for example R-ENERGY-HEIGHT.
The rules look only at explicit facts written in the report (words and numbers).
They cannot understand meaning, so a dangerous report with no obvious keyword
can slip through. That gap is what the ML model (engine/model.py) is for.

Risk logic:
  high energy + missing direct control  -> HIGH
  high energy + weak/partial/unclear    -> MEDIUM
  no high energy, or high energy with a proper direct control -> LOW
  too vague to judge                    -> REVIEW
A human HSE officer always makes the final call.

Written from the training reports only (data/reports.csv), not from the test set.

RULES v2 (after the first test run) has three general fixes. The first was found by inspecting a
test-set miss (a real HIGH report that said "no face shield" and was read as if a face shield
was present); the other two came from reading training reports and the demo report:
  1. Negation: "no / without / not / w/o" before a control word means the control is MISSING,
     not present (rule R-CTRL-NEGATED).
  2. "suspended load" is an energy cue on its own.
  3. "belt" no longer means rotating equipment when it is a safety belt, seat belt or harness.
The first official test result was produced by rules v1 and stays our official result.
"""
import re

RULES_VERSION = "v2"

I = re.IGNORECASE


def _numbers(text, unit_pattern):
    return [float(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s*" + unit_pattern, text, I)]


# ---- gates: number checks so that small values do not count as high energy ----
def _gate_height(text):
    nums = _numbers(text, r"m\b")  # high-energy cue: work at >= 1.2 m
    return not nums or max(nums) >= 1.2


def _gate_load(text):
    kg = _numbers(text, r"kg\b")
    tonnes = [t * 1000 for t in _numbers(text, r"(?:t|tonnes?|tons?)\b")]
    vals = kg + tonnes
    return not vals or max(vals) >= 227  # high-energy cue: suspended load > ~227 kg


def _gate_voltage(text):
    return any(v >= 50 for v in _numbers(text, r"V\b"))  # electricity >= 50 V


def _gate_speed(text):
    return any(v >= 48 for v in _numbers(text, r"km\s*/?\s*h"))  # vehicles >= 48 km/h


def _gate_temp(text):
    return any(v >= 65 for v in _numbers(text, r"°?\s*C\b"))  # surfaces/fluids >= 65 C


# ---- high-energy cues: (rule id, pattern, energy type, gate) ----
ENERGY_RULES = [
    ("R-ENERGY-HEIGHT", r"scaffold|monkey ?board|derrick ?(?:hand|man)|crown\b|man[- ]?riding|\bladder|working (?:at height|on top|at \d)|at height|top of (?:the )?tank|tank top|fall arrest|lanyard|harness|fell from|guard ?rail|toe ?board|\bpainter", "gravity_height", _gate_height),
    ("R-ENERGY-LOAD", r"\bcrane|\blift(?:ing|ed)?\b|suspended load|\bsling\b|hoist|elevator|catline|chain block|hydra|tubing handling|drill collar|pulling the rods|tag ?line|pipe bundle", "suspended_load", _gate_load),
    ("R-ENERGY-MOBILE", r"forklift|excavator|moving pipe|\bloader\b|reverse alarm|rolled off pipe rack|banksman", "mobile_equipment", None),
    ("R-ENERGY-VEHICLE", r"\bdriver|\bdriving\b|convoy|overtook|overspeed|rolled over|rig move|seat ?belt|highway|night shift", "vehicle", None),
    ("R-ENERGY-SPEED", r"km\s*/?\s*h", "vehicle", _gate_speed),
    ("R-ENERGY-ROTATING", r"\blathe|chuck|\btong|spinner|coupling|compressor|running engine|(?:drive|fan|v|conveyor|timing)[- ]?belt|belt (?:guard|drive|of (?:the )?(?:running )?(?:engine|motor|machine|pump|compressor))|kelly|pump (?:started|start)|rotating|chain broke", "rotating_equipment", None),
    ("R-ENERGY-PRESSURE", r"\bBOP\b|well (?:started )?(?:flowing|kick)|pressuri[sz]ed|under pressure|hose whip|whipped|air hose|flange|valve bonnet|gasket|pig receiver|heater treater|gas pipeline|live gas line|high pressure|\bHP trip|accumulator|\bESD\b|well ?head|line was still|holding", "pressure", None),
    ("R-ENERGY-VOLTAGE", r"\d+\s*V\b", "electrical", _gate_voltage),
    ("R-ENERGY-ELECTRICAL", r"\bpanel|breaker|\bMCC\b|arc flash|feeder|terminal|\bELCB|earthing|electrician|\bshock|energi[sz]ed|generator|cable (?:joint|insulation)", "electrical", None),
    ("R-ENERGY-FIRE", r"welder|welding (?:on|going|job|near|machine)|hot work|gas cutting|cutting job|grinding|\bspark|flammable|tank area|\bsmell|\bLEL\b|gas detector|\bcrude\b|\bvent\b", "fire_flammable", None),
    ("R-ENERGY-HOT", r"\bsteam\b|\d+\s*°?\s*C\b", "hot_surface", _gate_temp),
    ("R-ENERGY-TOXIC", r"vessel|tank entry|confined|pit entry|\bH2S\b|low O2|oxygen|cellar pit|mud tank entry|tank cleaning|gas test|inside the (?:pit|tank)", "toxic_atmosphere", None),
    ("R-ENERGY-EXCAVATION", r"trench|excavat|bottom of the (?:pit|trench)|loose earth", "excavation", None),
    ("R-ENERGY-CHEMICAL", r"\bcaustic|\bacid\b", "chemical", None),
]

# ---- missing direct control (raises to HIGH) ----
MISSING_CONTROL_RULES = [
    ("R-CTRL-NO-EXCLUSION", r"no barricade|no exclusion|standing (?:directly )?(?:below|under)|under the load|inside the swing|swing (?:path|zone)|over the heads|everybody was near|near the well ?head|between the moving|hand (?:was )?(?:close|near)|kept hand near|in the line of fire", "no exclusion zone / person in line of fire"),
    ("R-CTRL-NO-GUARD", r"guard (?:was )?removed|cover was lying aside|chuck guard removed", "machine guard missing"),
    ("R-CTRL-NO-ISOLATION", r"no LOTO|not (?:been )?locked|not isolated|without (?:isolation|LOTO|draining)|breaker ON|tag only|not tested for zero|nobody checked|not depressuri[sz]ed|still (?:holding|under pressure)|back charged", "isolation missing or not verified"),
    ("R-CTRL-NO-PERMIT", r"no PTW|no paper|PTW expired|without (?:a )?permit|no permit", "work permit missing or expired"),
    ("R-CTRL-NO-FALL-PROTECTION", r"without (?:a )?harness|not wearing (?:a )?harness|no harness|not clipped|no guard ?rail|no man[- ]?riding winch", "fall protection missing"),
    ("R-CTRL-NO-GAS-TEST", r"no gas (?:test|monitor)|gas test not|gas test value not|without gas|no fire ?watch|blower was not running|low O2|smell (?:was )?coming|nobody outside", "gas test / fire watch / standby missing"),
    ("R-CTRL-BYPASSED", r"bypass|jumper wire|inhibited|overrid", "safety device bypassed"),
    ("R-CTRL-NO-LIFT-CONTROL", r"no tag ?line|signal ?man not present|no signal ?man|no mats|latch was not checked|broken wires|line parted|no whip check", "lifting / hose control missing or defective"),
    ("R-CTRL-NO-WELL-CONTROL", r"not (?:been )?function tested|well started flowing", "well control barrier not verified"),
    ("R-CTRL-UNSAFE-DRIVING", r"mobile phone while driving|dozed|overtook|overspeeding|not wearing seat ?belt|blind curve|high speed", "unsafe driving behaviour"),
    ("R-CTRL-NO-SHORING", r"sides are straight|loose earth|no shoring|unsupported", "trench wall unsupported"),
    ("R-CTRL-RAISED-FORKLIFT", r"raised high|moving fast", "equipment moved unsafely near people"),
]

# ---- weak or partial control (raises to at least MEDIUM) ----
PARTIAL_CONTROL_RULES = [
    ("R-CTRL-PARTIAL", r"only tag|padlock not available|no try-?out|not signed|not sure|only on one|one side only|tied at top|but no (?:continuous|face shield|rescue)|rescue tripod not|not available|out of calibration|expired|missing|\bloose\b|damaged|too close|not (?:always )?watching|no physical separation|not standing clear|holding the load|tape only|only tape|temporarily|overdue|hours of duty|not (?:fully )?covering|without hand digging|no SWL|without re-?test|not classified|classification not checked|took long|not reported|very low|cannot hear|worn only|wore only|available but|not a rated|but people|but no one|crossing under|red tape only|in 50 zone|not always", "control present but weak or incomplete"),
]

# ---- proper direct control present (allows LOW) ----
PRESENT_CONTROL_RULES = [
    ("R-CTRL-PRESENT", r"barricad|hard barrier|barrier fencing|outside the (?:barricade|red zone)|anchored|fall arrester stopped|guard rails intact|guard closed|interlock working|gas[- ]free|gas test ok|gas test every|continuous monitor|standby|rescue tripod|entry permit|permit (?:valid|available)|PTW valid|after line purging|double block|blind inserted|depressuri[sz]ed to zero|LOTO applied|fire watch (?:posted|with)|fire blanket|BOP closed|well controlled|found working|tested before|outriggers fully extended|load chart checked|chain guard contained|escort vehicle|radio contact|rest break|man-riding winch|hand digging|permit issuer|ventilated|face shield|remote control|standing clear|spotter|marked lane|pedestrian barrier|tied with lanyards|after line drained|line drained|as per journey plan|record updated|verified", "direct control present"),
]

# ---- IOGP Life-Saving Rule tagging ----
LSR_RULES = [
    ("R-LSR-HEIGHT", "Work at Height", r"scaffold|monkey ?board|\bladder|at height|man[- ]?riding|top of (?:the )?tank|tank top|fall arrest|harness|derrick ?board|crown\b"),
    ("R-LSR-LIFTING", "Safe Mechanical Lifting", r"\bcrane|\blift(?:ing|ed)?\b|\bsling\b|hoist|elevator|catline|chain block|tag ?line|hydra"),
    ("R-LSR-LINE-OF-FIRE", "Line of Fire", r"standing (?:directly )?(?:below|under)|swing (?:path|zone)|red zone|whip|barricade|rolled towards|near the well ?head|kept hand near|between the moving|hand (?:was )?(?:close|near)|\btong"),
    ("R-LSR-DRIVING", "Driving", r"\bdriver|\bdriving\b|convoy|seat ?belt|overspeed|km\s*/?\s*h|rig move"),
    ("R-LSR-ISOLATION", "Energy Isolation", r"\bLOTO|isolat|not (?:been )?locked|padlock|zero energy|try-?out|breaker|depressuri[sz]ed|double block|back charged|drained"),
    ("R-LSR-HOT-WORK", "Hot Work", r"weld|hot work|gas cutting|cutting job|grinding|\bspark|fire ?watch"),
    ("R-LSR-CONFINED", "Confined Space", r"vessel|tank entry|confined|pit entry|cellar pit|mud tank entry|tank cleaning|inside the (?:pit|tank)|manhole|bottom of the pit"),
    ("R-LSR-PERMIT", "Work Authorisation", r"\bPTW\b|permit|\bJSA\b|no paper"),
    ("R-LSR-BYPASS", "Bypassing Safety Controls", r"bypass|jumper wire|inhibited|overrid|guard (?:was )?removed"),
]

# ---- vague wording (cannot judge) ----
VAGUE_RULES = [
    ("R-VAGUE", r"unsafe (?:act|condition)|not following procedure|close call|almost got hurt|behaviou?r not good|bad housekeeping|leak seen|somebody went|not proper|without proper arrangement|pressure issue|electrical hazard|pls check|, check\.?$|\bcheck\.?$", "too vague to judge"),
]

VAGUE_MAX_WORDS = 12
ORDER = {"LOW": 0, "REVIEW": 0, "MEDIUM": 1, "HIGH": 2}


def _first_match(pattern, text):
    m = re.search(pattern, text, I)
    return m.group(0) if m else None


def find_energy(text):
    """Return a list of (rule_id, energy_type, matched words) for high-energy cues."""
    hits = []
    for rid, pattern, etype, gate in ENERGY_RULES:
        words = _first_match(pattern, text)
        if words and (gate is None or gate(text)):
            hits.append((rid, etype, words))
    return hits


# ---- negation (rules v2): "no / without / not / w/o" + a control word means the control is MISSING ----
NEGATED_RULE_ID = "R-CTRL-NEGATED"
NEGATED_LABEL = "control named in the report but absent (no / without / not)"
CONTROL_WORDS = (r"barricad\w*|barrier\w*|fencing|exclusion zone|cordon\w*|guard ?rails?|guard|interlock|safety belt|harness|"
                 r"lanyard|lifeline|anchor(?: point|age)s?|fall arrest\w*|toe ?board|face shield|goggles|apron|gloves|standby(?: man| person)?|fire ?watch|"
                 r"gas (?:test|monitor\w*|detector)|permit|PTW|JSA|LOTO|padlock|isolation|tag ?line|signal ?man|banksman|spotter|"
                 r"earthing|ELCB|blind|blower|shoring|rescue \w+|mats?")
# up to two filler words are allowed between the negator and the control word, but never across "but/and/or/with..."
NEGATED_RE = re.compile(r"\b(?:no|without|not|w/o|nil|never)\b\s+(?:(?!(?:but|and|or|while|when|with|however)\b)[A-Za-z]+\s+){0,2}?"
                        r"(?P<ctrl>" + CONTROL_WORDS + r")\b", I)


def negated_control_name(words):
    """'no face shield' -> 'face shield'."""
    m = NEGATED_RE.search(words)
    return m.group("ctrl").lower() if m else words


def find_controls(text):
    """Return three lists of (rule_id, label, matched words): missing, partial, present."""
    def scan(rules):
        out = []
        for rid, pattern, label in rules:
            words = _first_match(pattern, text)
            if words:
                out.append((rid, label, words))
        return out

    missing = scan(MISSING_CONTROL_RULES)
    partial = scan(PARTIAL_CONTROL_RULES)

    # a negated control word is a MISSING control, and never counts as a control that is present
    already = [m.span() for _, p, _ in MISSING_CONTROL_RULES for m in re.finditer(p, text, I)]
    negated = [m for m in NEGATED_RE.finditer(text)]
    overlaps = lambda a, b: a[0] < b[1] and b[0] < a[1]
    for m in negated:
        if not any(overlaps(m.span(), s) for s in already):
            missing.append((NEGATED_RULE_ID, NEGATED_LABEL, m.group(0)))
            already.append(m.span())
    present = []
    for rid, pattern, label in PRESENT_CONTROL_RULES:
        kept = [m.group(0) for m in re.finditer(pattern, text, I) if not any(overlaps(m.span(), n.span()) for n in negated)]
        if kept:
            present.append((rid, label, kept[0]))
    return missing, partial, present


def find_life_saving_rules(text):
    return [(rid, name, _first_match(p, text)) for rid, name, p in LSR_RULES if re.search(p, text, I)]


def assess(text):
    """Run every rule on one report. Returns risk level, rule IDs fired, evidence words."""
    energy = find_energy(text)
    missing, partial, present = find_controls(text)
    lsr = find_life_saving_rules(text)
    vague = [(rid, label, _first_match(p, text)) for rid, p, label in VAGUE_RULES if re.search(p, text, I)]
    short = len(text.split()) <= VAGUE_MAX_WORDS
    no_control_info = not (missing or partial or present)

    if energy and missing:
        level = "HIGH"
    elif missing and not energy:
        # a missing barrier is named but no energy cue was matched: flag for a human
        level = "MEDIUM"
    elif energy and partial:
        level = "MEDIUM"
    elif energy and present:
        level = "LOW"
    elif energy and no_control_info:
        level = "REVIEW" if short else "MEDIUM"   # control unknown: short = too vague, long = unclear
    elif vague and short and no_control_info:
        level = "REVIEW"
    elif partial and not energy:
        level = "LOW"
    else:
        level = "LOW"
    if vague and short and no_control_info and level in ("LOW", "MEDIUM"):
        level = "REVIEW"

    fired = [r[0] for r in energy + missing + partial + present + lsr + vague]
    evidence = {r[0]: r[-1] for r in energy + missing + partial + present + lsr + vague}
    return {
        "risk_level": level,
        "rules_fired": fired,
        "evidence": evidence,
        "life_saving_rules": [r[1] for r in lsr],
    }


if __name__ == "__main__":
    demo = "Welding going on near mud tank vent, no fire watch and no gas monitoring. Oily rags lying near by."
    print(assess(demo))
