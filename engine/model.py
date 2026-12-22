"""SIF-Drishti ML model (brain 2 of 2): TF-IDF + logistic regression.

TF-IDF turns each report into numbers (which words appear, weighted so rare
useful words count more). Logistic regression then learns which words point
to which risk level. It can catch meaning the rules miss (no numbers needed).

  python -m engine.model            -> train on reports.csv, save, test on test_set.csv
Trains on data/reports.csv ONLY. data/test_set.csv is never used for training.
The model never retrains automatically. Model confidence is not the probability of injury.

Versions: the MODEL version and the DATASET version are independent. The model card
records both. Bump MODEL_VERSION whenever the training data or SETTINGS change;
train_and_save() refuses to run if they changed while MODEL_VERSION stayed the same.
"""
import glob
import hashlib
import json
import re
import time
from datetime import date

import joblib
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, make_pipeline

from engine import rules
from engine.evaluate_rules import label, metrics

MODEL_VERSION = "v0.5"
MODEL_PATH = f"engine/model_{MODEL_VERSION}.joblib"
CARD_PATH = f"engine/model_card_{MODEL_VERSION}.json"   # one card per model version
LATEST_CARD_PATH = "engine/model_card.json"             # copy of the newest card
EMBEDDING_MODEL = "all-MiniLM-L6-v2"
SETTINGS = {
    "algorithm": "LogisticRegression",
    "features": "embeddings",       # "tfidf", "embeddings" or "embeddings+rules" (rule features are NOT used as model inputs from v0.5)
    "embedding_model": EMBEDDING_MODEL,  # None for word-based models
    "word_ngram_range": [1, 2],
    "sublinear_tf": True,
    "stop_words": "none",          # "none" or "english_except_negations"
    "char_ngrams": None,           # None or [min, max] (character n-grams inside words)
    "C": 0.1,
    "class_weight": "balanced",
}
NEGATIONS = {"no", "not", "never", "without"}   # kept even when stop words are removed
DISCLAIMER = "Model confidence is not the probability of injury."


def _prep(text):
    """Lowercase and turn 'w/o' into 'without' so the negation is not lost."""
    return text.lower().replace("w/o", " without ")


class EmbeddingTransformer(BaseEstimator, TransformerMixin):
    """Report text -> 384 numbers describing its meaning (see engine/embedder.py)."""
    _cache = {}   # text -> embedding, so cross-validation does not re-encode the same report

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        texts = list(X)
        missing = [t for t in dict.fromkeys(texts) if t not in self._cache]
        if missing:
            from engine import embedder
            for t, v in zip(missing, embedder.embed(missing)):
                self._cache[t] = v
        return np.array([self._cache[t] for t in texts])


ENERGY_TYPES = sorted({etype for _, _, etype, _ in rules.ENERGY_RULES})


class RuleFeatureTransformer(BaseEstimator, TransformerMixin):
    """The rule engine's facts as numbers: high energy found, missing-control phrase found, energy type."""

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        rows = []
        for text in X:
            energy = rules.find_energy(text)
            missing = rules.find_controls(text)[0]
            types = {e[1] for e in energy}
            rows.append([1.0 if energy else 0.0, 1.0 if missing else 0.0] + [1.0 if t in types else 0.0 for t in ENERGY_TYPES])
        return np.array(rows)

    def feature_names(self):
        return ["high_energy_detected", "missing_control_detected"] + [f"energy_type={t}" for t in ENERGY_TYPES]


def build(settings=None):
    s = settings or SETTINGS
    kind = s.get("features", "tfidf")
    if kind != "tfidf":
        clf = LogisticRegression(class_weight=s["class_weight"], max_iter=2000, C=s["C"], random_state=0)
        if kind == "embeddings":
            return make_pipeline(EmbeddingTransformer(), clf)
        return make_pipeline(FeatureUnion([("emb", EmbeddingTransformer()), ("rules", RuleFeatureTransformer())]), clf)
    stop = sorted(ENGLISH_STOP_WORDS - NEGATIONS) if s["stop_words"] == "english_except_negations" else None
    word = TfidfVectorizer(
        preprocessor=_prep if stop else None, lowercase=True, stop_words=stop,
        ngram_range=tuple(s["word_ngram_range"]), sublinear_tf=s["sublinear_tf"], min_df=1)
    if s["char_ngrams"]:
        char = TfidfVectorizer(analyzer="char_wb", ngram_range=tuple(s["char_ngrams"]), sublinear_tf=True)
        features = FeatureUnion([("word", word), ("char", char)])
    else:
        features = word
    clf = LogisticRegression(class_weight=s["class_weight"], max_iter=2000, C=s["C"], random_state=0)
    return make_pipeline(features, clf)


# ---- version guard: fingerprints of the training data and the settings ----
def data_fingerprint():
    """Short hash of what the model learns from (id, text, label). Ignores line endings."""
    df = pd.read_csv("data/reports.csv", keep_default_na=False)
    text = "\n".join(f"{r.report_id}|{r.report_text}|{r.risk_level}" for r in df.itertuples())
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def settings_fingerprint(settings=None):
    return hashlib.sha256(json.dumps(settings or SETTINGS, sort_keys=True).encode()).hexdigest()[:16]


def check_version_guard():
    """Stop if the data or settings changed but MODEL_VERSION did not."""
    try:
        with open(CARD_PATH) as fh:
            card = json.load(fh)
    except FileNotFoundError:
        return  # a new version: nothing to compare with
    changed = []
    if card.get("data_fingerprint") != data_fingerprint():
        changed.append("the training data (data/reports.csv)")
    if card.get("settings_fingerprint") != settings_fingerprint():
        changed.append("the SETTINGS")
    if changed:
        raise SystemExit(
            f"STOP: {' and '.join(changed)} changed, but MODEL_VERSION is still {MODEL_VERSION}.\n"
            f"Open engine/model.py, bump MODEL_VERSION to the next number (for example v0.{int(MODEL_VERSION.split('.')[1]) + 1}), "
            f"then run this again. This keeps {MODEL_PATH} and {CARD_PATH} matching what they were trained on.")


def dataset_version():
    """Read the dataset version (for example v0.2) from the first line of data/DATA_README.md."""
    with open("data/DATA_README.md", encoding="utf-8") as fh:
        m = re.search(r"v\d+\.\d+", fh.readline())
    return m.group(0) if m else "unknown"


def kind_name(settings):
    return {"embeddings": "Embeddings + LR", "embeddings+rules": "Embeddings + rule features + LR"}.get(
        settings.get("features"), "TF-IDF + LR")


def load_model(path=MODEL_PATH):
    return joblib.load(path)


def train_and_save():
    check_version_guard()
    df = pd.read_csv("data/reports.csv", keep_default_na=False)
    df["risk_level"] = df["risk_level"].map(label)
    model = build().fit(df["report_text"], df["risk_level"])
    joblib.dump(model, MODEL_PATH)
    return model


def predict(model, text):
    """Return (risk level, model confidence 0-1). Confidence is not the probability of injury."""
    probs = model.predict_proba([text])[0]
    i = probs.argmax()
    return model.classes_[i], float(probs[i])


def top_words(model, n=8):
    """Words with the strongest push towards each class (character n-grams are left out).
    Embedding models have no words, so they return an empty dict."""
    first = model[0]
    if not (isinstance(first, TfidfVectorizer) or (isinstance(first, FeatureUnion) and first.transformer_list[0][0] == "word")):
        return {}
    names = model[:-1].get_feature_names_out()
    clf = model[-1]
    keep = [j for j, nm in enumerate(names) if not nm.startswith("char__")]
    out = {}
    for i, c in enumerate(clf.classes_):
        ranked = sorted(keep, key=lambda j: -clf.coef_[i][j])[:n]
        out[c] = [names[j].replace("word__", "") for j in ranked]
    return out


def main():
    model = train_and_save()
    df = pd.read_csv("data/test_set.csv", keep_default_na=False)
    df["risk_level"] = df["risk_level"].map(label)
    if SETTINGS["features"] != "tfidf":
        from engine import embedder
        embedder.load()   # loading the embedding model happens once at app start, so keep it out of the timing
    start = time.perf_counter()
    df["pred"] = [model.predict([t])[0] for t in df["report_text"]]   # one report at a time, like the app
    ms = (time.perf_counter() - start) / len(df) * 1000
    m = metrics(df)

    notes = pd.read_csv("data/case_notes.csv")
    hard = df.merge(notes, on="report_id")
    hard = hard[hard["case_type"] == "hard_no_keyword"]
    hm = metrics(hard)

    with open("engine/baseline_rules.json") as fh:
        base = json.load(fh)
    b, bh = base["test_set"], base["hard_no_keyword_test_only"]

    f = lambda v: "n/a" if v is None else f"{v:.2f}"
    row = lambda name, x, t, hk: (f"| {name} | {f(x['recall_HIGH'])} | {f(x['precision_HIGH'])} | {f(x['f1_HIGH'])} | "
                                  f"{x['HIGH_missed']} of {x['HIGH_in_set']} | {x['false_HIGH_alarms']} | {hk} | {t:.3f} ms |")
    print(f"Test set: {len(df)} reports (never used for training). Model saved to {MODEL_PATH}\n")
    print("| Model | Recall (HIGH) | Precision | F1 | HIGH reports missed | False HIGH alarms | hard_no_keyword caught | Time per report |")
    print("|---|---|---|---|---|---|---|---|")
    print(row("Rules only", b, base["time_per_report_ms"], f"{bh['HIGH_caught']} of {bh['HIGH_in_set']}"))
    for path in sorted(glob.glob("engine/model_card_v*.json")):
        with open(path) as fh:
            old = json.load(fh)
        if old["model_version"] != MODEL_VERSION:
            t = old["test_metrics"]
            print(row(f"{kind_name(old['settings'])} {old['model_version']} (data {old['dataset_version']})", t, t["time_per_report_ms"],
                      t["hard_no_keyword_HIGH_caught"]))
    print(row(f"{kind_name(SETTINGS)} {MODEL_VERSION} (data {dataset_version()})", m, ms, f"{hm['HIGH_caught']} of {hm['HIGH_in_set']}"))

    print("\nConfusion table for this model (rows = true label, columns = model said):")
    print(pd.crosstab(df["risk_level"], df["pred"]))

    words = top_words(model)
    if words:
        print("\nWords the model relies on most, per class:")
        for cls, ws in words.items():
            print(f"  {cls}: {', '.join(ws)}")
    else:
        print("\nThis model reads meaning (embeddings), not words, so there is no word list.")
        if SETTINGS["features"] == "embeddings+rules":
            names = model[0].transformer_list[1][1].feature_names()
            coef = model[-1].coef_[list(model[-1].classes_).index("HIGH")][-len(names):]
            print("Weight of each rule feature towards HIGH (positive = pushes towards HIGH):")
            for n, c in sorted(zip(names, coef), key=lambda x: -x[1])[:6]:
                print(f"  {n}: {c:+.2f}")
    print(f"\n{DISCLAIMER}")

    with open("engine/baseline_model.json", "w") as fh:
        json.dump({"model": kind_name(SETTINGS), "version": MODEL_VERSION, "test_set": m,
                   "hard_no_keyword_test_only": hm, "time_per_report_ms": round(ms, 3), "note": DISCLAIMER}, fh, indent=2)

    card = {"model_version": MODEL_VERSION, "model_file": MODEL_PATH, "dataset_version": dataset_version(),
            "training_date": date.today().isoformat(),
            "trained_on": "data/reports.csv only (never test_set.csv)",
            "data_fingerprint": data_fingerprint(), "settings_fingerprint": settings_fingerprint(),
            "settings": SETTINGS,
            "test_metrics": {"data": "data/test_set.csv", "reports": len(df), **m,
                             "hard_no_keyword_HIGH_caught": f"{hm['HIGH_caught']} of {hm['HIGH_in_set']}",
                             "time_per_report_ms": round(ms, 3)},
            "note": DISCLAIMER + " Synthetic data, not real OIL incidents."}
    try:
        with open("engine/cv_results.json") as fh:
            cv = json.load(fh)
        if cv["winner_settings"] == SETTINGS:
            card["selected_by"] = {"method": cv["method"], "cv_HIGH_F2": cv["winner"]["F2_HIGH"],
                                   "cv_recall_HIGH": cv["winner"]["recall_HIGH"], "cv_data_fingerprint": cv["data_fingerprint"]}
    except FileNotFoundError:
        pass
    try:   # keep the decision that was written into the card BEFORE the test set was used
        with open(CARD_PATH) as fh:
            before = json.load(fh)
        for key in ("decision", "reason", "cv_evidence", "decision_recorded_before_test"):
            if key in before:
                card[key] = before[key]
    except FileNotFoundError:
        pass
    for path in (CARD_PATH, LATEST_CARD_PATH):
        with open(path, "w") as fh:
            json.dump(card, fh, indent=2)
    print(f"Model card saved to {CARD_PATH} (and copied to {LATEST_CARD_PATH})")


if __name__ == "__main__":
    # re-import under the real module name, so saved models point at engine.model and not at __main__
    from engine.model import main as _main
    _main()
