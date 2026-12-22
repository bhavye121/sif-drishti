# SIF-Drishti

**Team Data Sentinel · SIH 2026 · PS SIH26165 · Oil India Limited**

> **Synthetic data, not real OIL incidents.** All reports and site names in this project are invented for the hackathon.

SIF-Drishti is an AI-assisted safety screening system that converts unstructured UA/UC and near-miss reports into structured SIF-precursor evidence (activity, energy, exposure, failed barrier, IOGP Life-Saving Rules) and prioritises cases for human HSE review. A human HSE officer always has the final say.

## Setup (Windows PowerShell, once per laptop)

```powershell
git clone https://github.com/bhavye121/sif-drishti.git
cd sif-drishti
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell refuses to activate the environment, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.

## Setup for teammates

Follow these steps once per laptop (including the demo laptop). Everyone uses the same versions so results match.

1. **Python:** use **Python 3.14** (we developed on 3.14.6). Check with `python --version`. Other versions are not tested; PyTorch may not install on them.
2. **Install the libraries** (needs internet, a few minutes, a few hundred MB):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
   `requirements.txt` pins exact versions of `sentence-transformers==6.1.0` and `torch==2.14.0`. Do not change them without telling the team.
3. **Download the language model once** (needs internet, about 91 MB):
   ```powershell
   python -m engine.download_embedder
   ```
   It saves the model to `models/all-MiniLM-L6-v2/`. That folder is **not in Git**, so every laptop runs this command once, or copies the `models` folder from a teammate by USB. After that everything runs **with no internet**.
4. **Check it works:** `python -m engine.model` should print a comparison table. If it says "Embedding model not found", repeat step 3.

Before the demo, do steps 1–4 on the demo laptop while you still have internet, then test once with Wi-Fi off.

## Daily routine for teammates

Clone only once. After that, every day:

1. **Pull** — get your teammates' latest work: `git pull`
2. **Work** — edit only the files you own (see the table below).
3. **Commit** — save a snapshot: `git add <your files>` then `git commit -m "short clear message"`
4. **Push** — send it to GitHub: `git push`

Never edit a file you do not own. That is how we avoid clashing changes.

| Person | Owns |
|---|---|
| 1 | `data/` |
| 2 | `engine/extract.py`, `engine/rules.py` |
| 3 | `engine/model.py`, `tests/` |
| 2 + 3 | `engine/decide.py` |
| 4 | `app/streamlit_app.py`, `app/pages/` |
| 5 | `README.md` |
| 3 | `app/feedback_store.py` (the feedback writer) |

**Human corrections do not retrain the model.** Confirm and Correct in the review queue append a row to `data/feedback.csv` and nothing else: *feedback is recorded for the next model review; the engine does not retrain itself.* The writer lives in `app/feedback_store.py` and not in `engine/`, and nothing in `engine/` imports from `app/`, so the engine has no code path to the feedback file at all — the promise is enforced by the folder layout, not only by a rule we agreed. `data/feedback.csv` is not committed: each of us clicks on our own laptop.

## Important note on how to read the scores

**The rules in `engine/rules.py` were written by reading the training reports (`data/reports.csv`).** Their scores on the training reports are therefore optimistic: on the training reports they catch 31 of 40 HIGH reports with no false alarms, but on the 50 unseen test reports they catch 4 of 13. Only the test-set numbers are honest. For the same reason we never use rule outputs as inputs to the machine-learning model: its cross-validation score would be inflated too. The rules stay a separate, fixed layer that can only **raise** a risk level, never lower it.

**Rules v2 (post-test).** After the first test run we made three general bug fixes to the rules (negation, "suspended load" as an energy cue, and "belt"). The negation bug was found by inspecting a test-set miss, so the re-run on the test set is **not an untouched estimate**. Our official result is the first run (rules v1, `engine/baseline_system.json`); the re-run is a separate row labelled "after rules v2 bug fixes (post-test)" (`engine/baseline_system_rules_v2.json`).

## Limitations

- **Synthetic data.** Every report is invented. Nothing here is a real OIL incident.
- **Workload figures do not reflect real-world rates.** 58% of our dataset (115 of 200 reports) is non-LOW by design, so the share of reports our system flags for a human is much higher than it would be in real life. Real workload can only be measured on OIL's own data.
- **Small test set.** 50 reports, only 13 of them HIGH. One report moves recall by about 8 percentage points, so differences between versions are within noise.
- **The model's probabilities are compressed** (almost every report scores near 0.26), so result cards show a relative risk score against past reports, never a raw confidence. Better-calibrated probabilities are roadmap item v0.6.
- **Human review is always required for HIGH and MEDIUM.** The system prioritises reports; it never decides that something is or is not dangerous.
- **English only.** A report written in Hindi or Hinglish is not understood: we tested `"Aaj rig par ek aadmi bina helmet ke kaam kar raha tha, 5 meter upar chadh gaya"` — a genuine work-at-height hazard — and the system returned LOW, because neither the English rules nor the English-trained model matched anything. The app now detects this case and prints **"the system did not recognise anything in this text"** next to the level, so LOW can never be misread as "safe". Multilingual support is roadmap, not built.

## Documents

| File | What it is |
|---|---|
| [`engine/API.md`](engine/API.md) | How to call `decide.analyse()` and what the result contains |

## What is built vs roadmap

Everything in the left column runs today, on a laptop, with no internet. **Nothing in the right column is built.** It is our production plan, not a claim about this prototype — if a judge asks whether we have a REST API or a mobile app, the answer is no, and here is what we would build and why.

| Built now — runs on this laptop | Production roadmap — **not built** |
|---|---|
| **Streamlit** web app, three screens (analyse, dashboard, review queue) | **React** web front end and **Flutter** mobile app for reporting from the field |
| **SQLite** single-file database (`data/analysed.db`) | **PostgreSQL** shared database, so a whole HSE department works from one copy |
| **scikit-learn** logistic regression over **sentence-transformers** embeddings (`all-MiniLM-L6-v2`, running offline) | **ONNX** export for faster inference, and **edge deployment** at a remote site with no connectivity |
| Python rule engine, 30+ rule IDs, IOGP Life-Saving Rule tagging | **FastAPI** service so OIL's existing incident system can call us instead of people retyping reports |
| CSV data files, human label review, feedback file | **Redis** queue and caching for many reports arriving at once |
| `unittest` suite, run by hand | **Docker** image plus CI, so a deployment is one command and always reproducible |
| Anyone with the laptop can use every screen | **OAuth2 / role-based access control**, so a reporter, a reviewer and an administrator see different things |
| English reports only | **Multilingual support** for Hindi, Assamese and Hinglish reports (see the Q&A sheet for exactly what this needs) |

Why we built the left column first: a judge can watch one report go from free text to a prioritised, evidence-backed screening result in about ten seconds, on one laptop, offline. None of the right column would make that demo better — it would make it *deployable*, which is a different problem and a later one.

### Measured results (50 held-out test reports, never trained on)

| What was tested | Recall (HIGH) | Precision (HIGH) | F1 | HIGH missed | False HIGH alarms |
|---|---|---|---|---|---|
| Rules only | 0.31 | 0.80 | 0.44 | 9 of 13 | 1 |
| Model only (v0.5) | 0.38 | 0.29 | 0.33 | 8 of 13 | 12 |
| **Both together (what the app runs)** | **0.69** | 0.43 | 0.53 | **4 of 13** | 12 |

On the three hardest test reports — real hazards with **no** obvious keyword and no numbers — the rules caught **0 of 3** and the model caught **3 of 3**. That is the argument for using both.

**Roadmap items logged (not built; model, thresholds and rules are closed):**

- **Rules v3 idea: partial negation.** Treat a negated control as *partial*, not *missing*, when other controls are present in the same report (for example "goggles only, no face shield", or "standby and gas test but no rescue tripod"). On the training reports, rules v2 turned four MEDIUM reports (SR-0023, SR-0028, SR-0039, SR-0130) into false HIGH because one absent control was read as no control at all.
- **Model v0.6: better-calibrated probabilities.** v0.5 probabilities are compressed (near 0.26 for almost every report), so the confidence threshold `t_conf` never fires. See `engine/model_card_v0.5.json`.
