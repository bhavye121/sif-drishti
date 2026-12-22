"""Two small honesty guards for whatever somebody types into the box.

Neither of these changes a risk level, and neither is in engine/. They only decide what the SCREEN
says, because a screening tool that answers confidently about text it did not understand is worse
than one that admits it.

1. problem_with(text) — text that cannot be a report at all (nothing typed, no letters in it,
   the same character held down). We do not analyse those: the engine would return a level, and a
   level printed next to "12345" is nonsense a judge will remember.

   We deliberately do NOT reject short reports. "LEAK SEEN" is a real two-word report in our own
   dataset, and a vague report is exactly what the REVIEW REQUIRED class is for.

2. nothing_recognised(result) — the engine ran, but found no activity, no energy, no exposure and
   no rule fired. Then a LOW result means "nothing recognisable in this text", NOT "this is safe",
   and the screen has to say so. This is what happens with a report written in Hindi or Hinglish,
   which our English-trained model cannot read.
"""
import re

MIN_DISTINCT_CHARACTERS = 3


def problem_with(text):
    """Return a message explaining why this cannot be screened, or None if it can be.

    The message is shown to the person instead of a risk level.
    """
    stripped = (text or "").strip()
    if not stripped:
        return "Please type a report first, or pick one of the samples."
    if not re.search(r"[^\W\d_]", stripped):
        return ("That does not look like a report: there are no words in it. Please describe what "
                "was happening, what could release energy, and who was near it.")
    if len(set(stripped.lower().replace(" ", ""))) < MIN_DISTINCT_CHARACTERS:
        return ("That does not look like a report: it is the same character repeated. Please "
                "describe what was happening, what could release energy, and who was near it.")
    return None


def nothing_recognised(result):
    """True when the engine found nothing at all to go on in the text.

    All four have to be empty: it is normal for a real report to be missing one or two of them.
    """
    return (result["activity"]["value"] == "unclear"
            and not result["energy"]["types"]
            and result["exposure"]["value"] == "unclear"
            and not result["rule_ids"])


NOTHING_RECOGNISED_MESSAGE = (
    "**The system did not recognise anything in this text** — no activity, no energy source, "
    "nobody exposed, and not one rule matched. Treat the level above as *“nothing recognisable "
    "here”*, not as *“this is safe”*. This is what happens with text that is not a safety report, "
    "and with reports written in Hindi or Hinglish, which our English-trained model cannot read. "
    "Please rewrite it in English saying what was happening, what energy was involved and who was "
    "near it — or send it straight to a human."
)
