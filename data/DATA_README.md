# SIF-Drishti dataset v0.2

**SYNTHETIC DATA. These are invented reports written in the style of oilfield safety observations. They are not real Oil India Limited incidents, and the site names are made up.**

200 short UA/UC, near-miss and incident reports, each labelled with the EEI four questions, the energy involved, the failed control, the relevant IOGP Life-Saving Rules and a risk level.

## What changed in v0.2

v0.1 had a hidden shortcut: dangerous reports were written as longer stories and safe ones as short notes, so a model could guess HIGH from **report length and filler words** ("the", "was", "while") instead of hazards. v0.2 rewrites the wording of 196 reports to remove that shortcut.

- **Unchanged:** every report ID, every label column, the train/test split and `case_notes.csv`.
- **Changed:** only `report_text`.
- **New writing styles, spread across all risk levels:** ALL CAPS one-liners, lowercase shorthand (w/o, jt, FA, JMP), formal "It is observed that..." sentences, time-stamped notes, and field terms such as "safety belt", "godown" and "kutcha road".

| | Avg words (HIGH / MEDIUM / LOW / REVIEW) | Reports containing "the" (HIGH / LOW) | Predicting HIGH from length + filler words alone (ROC-AUC, 5-fold CV on training data) |
|---|---|---|---|
| v0.1 | 19.9 / 15.5 / 12.7 / 6.1 | 60% / 13% | **0.89** (strong shortcut) |
| v0.2 | 14.8 / 13.2 / 13.2 / 9.9 | 34% / 32% | **0.63** (0.5 = pure chance) |

REVIEW reports are still a little shorter on average, which is realistic: vague reports usually are. Some long vague reports are included so length alone can't identify them.

**After switching to v0.2, re-run both the rules baseline (Task 2) and the ML model (Task 3).** The old numbers were measured on the old wording and no longer apply.

## Files

| File | Rows | Use |
|---|---|---|
| `reports.csv` | 150 | Training data |
| `test_set.csv` | 50 | Held-out exam paper. **Never train on it.** Only use it to measure the model. |
| `case_notes.csv` | 200 | Which kind of case each report is (see below). For analysing results only; never use it as a model input. |

## Columns

| Column | Allowed values | Meaning |
|---|---|---|
| `report_id` | SR-0001 ... SR-0200 | Unique ID |
| `date` | YYYY-MM-DD | Invented date in 2026 |
| `site` | 13 invented sites | e.g. Rig-12, OCS-3, Pipeline Sec-4 |
| `activity` | 14 activities | e.g. Lifting, Hot work, Driving |
| `report_type` | `UA/UC`, `Near miss`, `Incident` | |
| `report_text` | free text | Written like a field worker types: typos, Indian-English phrasing, PTW / LOTO / BOP / H2S |
| `high_energy` | `yes`, `no`, `unclear` | EEI Q1: was high energy present? |
| `energy_released` | `yes`, `no`, `unclear` | EEI Q2: was it released with a worker in contact or close by? Always `no` for UA/UC observations. |
| `direct_control` | `yes`, `no`, `partial`, `not_needed`, `unclear` | EEI Q4. `not_needed` = no high energy, so no control required |
| `serious_injury` | `yes`, `no` | EEI Q3 |
| `energy_type` | `suspended_load`, `gravity_height`, `mobile_equipment`, `vehicle`, `electrical`, `pressure`, `fire_flammable`, `toxic_atmosphere`, `rotating_equipment`, `excavation`, `chemical`, `none`, `unclear` | |
| `exposure` | short phrase | Who or what was exposed |
| `failed_control` | short phrase, `none` or `unclear` | Which barrier was missing or weak |
| `life_saving_rules` | rule names separated by `; `, or `none` | Rules **relevant** to the hazard, whether or not they were followed |
| `risk_level` | `HIGH`, `MEDIUM`, `LOW`, `REVIEW` | The target the model learns |

No cell is empty. "Nothing" is always written as `none`, so pandas never produces NaN.

## Labelling rules

| risk_level | high_energy | direct_control | Plain meaning |
|---|---|---|---|
| `HIGH` | yes | no | Dangerous energy and nothing stopping it. SIF precursor. |
| `MEDIUM` | yes | partial | Dangerous energy with a weak, incomplete or unverified control |
| `LOW` | no | not_needed | No dangerous energy |
| `LOW` | yes | yes | Dangerous energy, but a proper direct control was in place |
| `REVIEW` | unclear | unclear | Too vague to judge; a human must ask for details |

**Direct control** follows the EEI definition: it targets the energy source and still protects people if someone makes an honest mistake (LOTO, guarding, hard barriers, exclusion zones, anchored fall protection). Training, signs, procedures and ordinary PPE are not direct controls.

Every rule above was checked by script, and all 200 rows pass.

## What's inside

| risk_level | Total | Train | Test |
|---|---|---|---|
| HIGH | 53 (26.5%) | 40 | 13 |
| MEDIUM | 44 | 33 | 11 |
| LOW | 85 | 64 | 21 |
| REVIEW | 18 | 13 | 5 |

Report types: 149 UA/UC, 41 near misses, 10 incidents (3 with serious injury).

### Deliberately hard cases (`case_type` in `case_notes.csv`)

| case_type | Count | Why it's there |
|---|---|---|
| `hard_no_keyword` | 13 | Dangerous (HIGH) but written with no obvious keyword or number, e.g. *"big casing started moving above him"*. **Proves the ML model understands meaning, not just keywords.** |
| `keyword_trap` | 12 | Contains scary words (fire extinguisher, lifting, vehicle, welding) but is actually LOW. Catches models that only match words. |
| `controlled_high_energy` | 29 | Crane, height, voltage or pressure present **with** a proper control, so LOW |
| `capacity` | 7 | Energy was released but the control worked (e.g. harness arrested a fall), so LOW |
| `partial_control` | 44 | All MEDIUM cases |
| `vague` | 18 | All REVIEW cases |
| `standard` | 77 | Ordinary cases |

Every case type appears in both the training and the test set.

**Useful for judges:** report recall separately on `hard_no_keyword` test cases for the rule engine and the ML model. That number is your best answer to *"why do you need AI if you have rules?"*

## Your team must review this

These labels were written by an AI. Checking and correcting them is your team's job, and your contribution.

1. Two teammates each read `test_set.csv` separately and write down any label they disagree with.
2. Compare notes and fix disagreements together, using the labelling table above.
3. Then skim `reports.csv` the same way.
4. If you open the files in Excel, save with **File → Save As → CSV UTF-8**, or edit them in VS Code instead.

## Known limitations (say these honestly to judges)

- Synthetic and English-only. A real deployment would fine-tune on OIL's own HSSE reports.
- 200 reports is enough to demonstrate the pipeline, not to claim production accuracy.
- Serious injuries from low energy (EEI's "LSIF", e.g. a broken ankle on stairs) are not included in v0.1.
- Public data (e.g. OSHA Severe Injury Reports filtered to oil and gas) could be added later as a separate set.
- The demo sentence in the project brief is deliberately **not** in either file, so the demo tests the model on text it has never seen.
