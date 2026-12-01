# JobGuard handoff: files delivered so far (through step 3)

All paths are relative to the **repo root** (the folder that contains `backend/`, `src/`, `package.json`,
`vercel.json`). Nothing here is wired into `backend/main.py` yet, so the running app is unchanged.

"NEW" means the file does not exist in your old repo. If a row says **overwrite**, you already copied an
earlier version of that file in a previous step, so replace it with this one.

## The three `__init__.py` files (same name, different folders)

| Exact location | Contents |
|---|---|
| `backend/jobguard/__init__.py` | Docstring only |
| `backend/jobguard/signals/__init__.py` | Docstring only |
| `backend/extraction/__init__.py` | Docstring only |

Do **not** create an `__init__.py` inside `backend/tests/`.

## Files

| # | File name | Target path in repo | NEW / REPLACES | What it does |
|---|---|---|---|---|
| 1 | `__init__.py` | `backend/jobguard/__init__.py` | NEW | Marks `jobguard` as a package. |
| 2 | `models.py` | `backend/jobguard/models.py` | NEW | Frozen dataclasses `JobPosting`, `Reason`, `SignalResult`, `Assessment`, the `Signal` protocol, `Verdict`/`Confidence` enums. |
| 3 | `config.py` | `backend/jobguard/config.py` | NEW (**overwrite** step 1/2 copy) | All tunables: weights, thresholds, floor, rule/company points, salary bands, experience-year cutoffs, lookup lists. |
| 4 | `combiner.py` | `backend/jobguard/combiner.py` | NEW | `combine(results, config) -> Assessment`: renormalization, floor, agreement bonus, verdict, confidence, top-6 reasons. |
| 5 | `domains.py` | `backend/jobguard/domains.py` | NEW | `host_of`, `email_domain`, `registrable_domain`. |
| 6 | `patterns.py` | `backend/jobguard/patterns.py` | NEW | Shared text helpers (`clean`, `norm`) and the "no experience" regex used by rules and salary. |
| 7 | `__init__.py` | `backend/jobguard/signals/__init__.py` | NEW | Marks `signals` as a package. |
| 8 | `rules.py` | `backend/jobguard/signals/rules.py` | NEW (**overwrite** step 2 copy) | The 12-rule signal with negation guards. Now imports shared helpers from `patterns.py`. |
| 9 | `salary.py` | `backend/jobguard/signals/salary.py` | NEW | Salary anomaly signal: monthly INR normalization, role match by title keyword, experience level, ratio bands. Null when it cannot score. |
| 10 | `__init__.py` | `backend/extraction/__init__.py` | NEW | Marks `extraction` as a package. |
| 11 | `salary_parser.py` | `backend/extraction/salary_parser.py` | NEW | Turns text like "₹3.6 LPA - ₹4.5 LPA" into `salary_min/max/currency/period`. Conservative: returns None rather than guessing. |
| 12 | `salary_reference.csv` | `backend/data/salary_reference.csv` | NEW | **PLACEHOLDER, test-only** median pay (INR/month) by role and level. Not real market data. Replace before trusting the salary score. |
| 13 | `indian_eval_template.csv` | `backend/data/eval/indian_eval_template.csv` | NEW | Format template for your hand-labeled Indian eval set (3 synthetic EXAMPLE rows). Never used for training. |
| 14 | `pytest.ini` | `backend/pytest.ini` | NEW | Puts `backend/` on the import path; sets `tests/` as the test folder. |
| 15 | `test_models.py` | `backend/tests/test_models.py` | NEW | Tests for the data types. |
| 16 | `test_combiner.py` | `backend/tests/test_combiner.py` | NEW | Tests for the combiner. |
| 17 | `test_domains.py` | `backend/tests/test_domains.py` | NEW | Tests for the domain helpers. |
| 18 | `test_rules.py` | `backend/tests/test_rules.py` | NEW (**overwrite** step 2 copy) | Tests for every rule, negation guards, the three examples, spec cases 1/4/5/7 (rules part). |
| 19 | `test_salary.py` | `backend/tests/test_salary.py` | NEW | Tests for ratio bands, null cases, period conversion, experience level, role matching, CSV loading. |
| 20 | `test_salary_parser.py` | `backend/tests/test_salary_parser.py` | NEW | Tests for the salary text parser. |
| 21 | `example_job_postings.md` | `example_job_postings.md` (repo root) | REPLACES (identical copy of the existing file) | The three sample postings. `test_rules.py` reads it from the repo root; those tests skip if it is missing. |
| 22 | `HANDOFF.md` | `HANDOFF.md` (repo root) | NEW (optional) | This file. |

## Run the tests (Windows, from the repo root)

```bat
cd backend
venv\Scripts\activate
python --version
pip install pytest
python -m pytest -q
```

`python --version` should print 3.11.x (production is 3.11.9). Last verified here: **289 passed** on Python 3.11.15
and 3.12.3.

## Dependencies

- Runtime: **none** (`jobguard/` and `extraction/` are stdlib only). `backend/requirements.txt` is unchanged.
- Dev only: `pytest`. Do not add it to `requirements.txt`, so the Vercel bundle stays small.
- Later steps add `scikit-learn`/`pandas` to a separate `requirements-train.txt` (training only, never deployed).

## Package rules (keep these true)

- Signals import only `models`, `config`, `domains`, `patterns` (and later `adapters`, `text_features`), never each other.
- `combiner.py` imports only `models` and `config`.
- `jobguard/` never imports from `extraction/`, `api_adapter` or `main`.
- Data files (`backend/data/*.csv`) must ship inside the Vercel function. `vercel.json` has no `includeFiles` yet;
  this is checked in the `/health` step.
