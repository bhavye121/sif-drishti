"""One plain-English sentence saying WHY a report came out at the level it did.

Nothing here decides anything. It reads what the engine already saved — the model's own level,
the rules' floor and the rules that matched — and writes it out as a sentence a person can read.
There is no Streamlit in this file, so it can be tested on its own.

Why the app needs it: a report can show a low risk score and a HIGH badge at the same time. That
looks self-contradictory until you can see that the model read it as MEDIUM and the RULES raised
it, because they found high energy with the control missing.

A raise is never the work of one rule. engine/decide.py raises a level only when a high-energy
rule AND a missing-control rule both match, so the sentence names both.
"""
import json

ENERGY = "high energy"
MISSING = "control missing"
PARTIAL = "control partial"


def _rules_of(result, kind):
    """[(rule id, what it means), ...] for every rule of one kind that matched this report."""
    out = []
    for e in result.get("rule_evidence") or []:
        if e.get("kind") == kind and (e.get("rule_id"), e.get("meaning")) not in out:
            out.append((e.get("rule_id"), e.get("meaning")))
    return out


def _named(rules):
    """"R-ENERGY-LOAD (suspended load)" — the rule ID with its meaning, so the ID is never alone.

    The engine writes some meanings with underscores ("suspended_load"), which is how they are
    keyed in the code. Underscores are swapped for spaces HERE, for reading only: nothing in
    engine/ changes, and the rule ID beside it is printed exactly as the engine gave it.
    """
    return ", ".join(f"{rule_id} ({str(meaning).replace('_', ' ')})"
                     for rule_id, meaning in rules if rule_id)


def why_this_level(result):
    """The sentence for one analysed report.

    `result` is what engine/decide.analyse() returned, or the same thing read back out of
    data/analysed.db. Only these saved fields are used:
        risk_level      the level the app shows;
        model_level     what the model alone said;
        rules_floor     the lowest level the rules insist on (empty when they found nothing);
        rule_evidence   every rule that matched, with its kind and meaning.
    """
    level = result.get("risk_level")
    model_level = result.get("model_level")
    floor = result.get("rules_floor") or ""
    energy = _named(_rules_of(result, ENERGY))
    missing = _named(_rules_of(result, MISSING))
    partial = _named(_rules_of(result, PARTIAL))
    control_word = "missing" if floor == "HIGH" else "partial"
    control_rules = missing if floor == "HIGH" else partial

    if not floor:
        if not (result.get("rule_evidence") or []):
            # The honest wording for the case that WILL happen in front of judges: the model alone
            # called it, and not one rule found anything to point at.
            return (f"Level: {level} — from the model's reading of the whole text alone. "
                    f"No rule matched anything in this report, so there is no keyword evidence "
                    f"behind this level.")
        return (f"Level: {level} — from the model's reading of the whole text. Rules matched "
                f"words here [{_named(_rules_of(result, ENERGY)) or 'no high-energy words'}] but "
                f"found no missing or partial control, so no rule raised the level.")
    if level != model_level:
        return (f"Level: {level} — raised from {model_level} by the rules: high energy "
                f"[{energy}] with the control {control_word} [{control_rules}].")
    if floor == level:
        return (f"Level: {level} — the model read it as {level}, and the rules agree: high energy "
                f"[{energy}] with the control {control_word} [{control_rules}].")
    # The rules found something, but not enough to change this level. The clearest case is a
    # partial control under a REVIEW REQUIRED report: too vague to judge, so a person must read it.
    return (f"Level: {level} — the model's reading stands. The rules found high energy [{energy}] "
            f"with the control {control_word} [{control_rules}], which is not enough to raise it "
            f"to {floor} on its own.")


def from_row(row):
    """The same sentence for a row read out of data/analysed.db.

    The rules that matched are kept in the saved full_result_json, so that is read first. If it
    cannot be read, the sentence is still produced from the plain columns, with the rule names
    left out rather than guessed.
    """
    try:
        result = json.loads(row["full_result_json"])
    except (KeyError, TypeError, json.JSONDecodeError):
        result = {}
    floor = row["rules_floor"]
    return why_this_level({
        "risk_level": row["risk_level"],
        "model_level": row["model_level"],
        "rules_floor": "" if floor is None or str(floor) in ("nan", "") else floor,
        "rule_evidence": result.get("rule_evidence", []),
    })


def rule_note(result):
    """The engine's own one-line explanation, printed as-is (see engine/API.md)."""
    return result.get("rule_note", "")
