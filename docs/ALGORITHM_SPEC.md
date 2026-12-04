# JobGuard Algorithm Specification

## Scope

This document describes the implementation in `backend/jobguard/` and the
salary-text parser in `backend/extraction/salary_parser.py`. The scoring core
uses standard-library scoring code; the optional Groq signal makes a bounded
network request through its adapter.

The package provides rule-based, company, salary, and ML-text signals plus an
optional LLM signal and generic combiner. The LLM signal is off by default;
`combine()` only combines results passed to it. The legacy analysis route in
`backend/main.py` remains a separate analysis path.

## Input and output

`JobPosting` is an immutable input record. `title` and `description` are
required strings; company name, website, contact email/links, location, salary
range/currency/period, and source URL are optional. Missing optional values
must be safe for signals to process. Salary periods are `hour`, `day`, `month`,
or `year`; an omitted currency is treated as INR by salary scoring.

Each signal returns a `SignalResult` with a risk score from 0 to 100 and
human-readable `Reason` records, or `score=None` when it cannot assess the
posting. An unavailable signal is not interpreted as safe. The final immutable
`Assessment` contains an integer risk score, verdict, confidence, ranked
reasons, raw signal components, and the normalized weights used.

## Assessment entry point and API

`backend/jobguard/assess.py` runs the rules, ML-text, company, and salary
signals, and adds the LLM signal only when explicitly enabled. It passes
results to `combine()`. Signal instances are reused within a process so the
loaded model and adapter caches persist between requests. `backend/main.py`
exposes this through `POST /assess`; the existing
Vercel wrapper mounts that app under `/api`, making the public route
`POST /api/assess`. The existing `/health` endpoint remains available as
`/api/health` through the same wrapper. Existing analysis routes are unchanged.

The root `vercel.json` explicitly includes
`backend/data/salary_reference.csv` and `backend/data/ml_text_model.json` in
the `api/index.py` function bundle.

## Text normalization and domains

Shared text normalization unescapes HTML entities, applies Unicode NFKC
normalization, straightens curly quotes/dashes, case-folds, and collapses
horizontal whitespace while preserving newlines. Rules also retain a cleaned,
original-case view for capitalization and punctuation checks.

Domain helpers normalize URL/bare-host inputs and email domains, then derive
registrable domains using a deliberately limited configured public-suffix
list. This is not a full Public Suffix List implementation.

## ML text signal

`MLTextSignal` uses the JSON model at
`backend/data/ml_text_model.json` for plain-Python inference; runtime scoring
does not import scikit-learn or SciPy. Training and inference share
`backend/jobguard/text_features.py`: they unescape HTML entities, replace
masked URL/email/phone identifiers with generic tokens, and use only title,
location, and description. `company_profile` and labels are excluded.

Run `python scripts/train_model.py` from the repository root to evaluate and
export the model. The training-only dependency is listed in
`requirements-train.txt`. The trainer evaluates a stratified 20% Kaggle
holdout, then fits the exported model on the full Kaggle CSV. It uses
balanced logistic regression over TF-IDF word 1–2 grams and character 3–5
grams, with a 50,000-feature cap for each channel.

The model's risk reason is emitted only when its own score is at least 35,
the lower bound of the `SUSPICIOUS` band. Lower probabilities still contribute
their score to the assessment but do not appear as a risk reason.

Current holdout results (seed 42, 3,576 rows): accuracy 0.9771, precision
0.7358, recall 0.8208, F1 0.7760, and PR-AUC 0.8755. Confusion matrix, with
legitimate then fraudulent rows/columns, is `[[3352, 51], [31, 142]]`.
The Indian evaluation template currently contains only three example rows,
so no Indian evaluation metrics are available; replace them with hand-labeled
non-example rows before drawing conclusions about Indian job postings.

## Optional LLM signal

`LLMSignal` implements the same `analyze(posting)` interface and is excluded
unless `JOBGUARD_LLM_ENABLED` is set to `true`, `1`, or `yes`. The Groq
credential is read only from the `GROQ_API_KEY` environment variable through
`config.py`; requests go through `backend/jobguard/adapters/groq_client.py`
with a 3-second timeout. The response must contain a numeric fraud probability
from 0 to 100 and a short reason. Missing credentials, timeouts, SDK errors,
and invalid responses are logged without credential values and return an
unavailable result. The configured LLM weight is 0.05, lower than the other
signals. The legacy VirusTotal, DNS MX, pincode, MCA, and Hugging Face checks
remain display-only and are not added to the combined assessment.

## Rule signal

`RulesSignal` evaluates these independent indicators. Points are added for
each matched rule and the signal total is capped at 100.

| Code | Points | Indicator |
|---|---:|---|
| `UPFRONT_FEE` | 40 | Requests a candidate-paid fee, deposit, or payment. |
| `OFF_PLATFORM_CHAT` | 20 | Directs hiring contact to Telegram/WhatsApp or related links. |
| `FREE_EMAIL_DOMAIN` | 15 | Uses a listed personal email provider while presenting as a company. |
| `EMAIL_DOMAIN_MISMATCH` | 15 | No contact email matches the company website's registrable domain. |
| `URGENCY_LANGUAGE` | 10 | Uses configured pressure phrases such as limited seats or immediate application. |
| `NO_EXPERIENCE_HIGH_PAY` | 15 | No-experience language occurs with pay of at least INR 40,000/month. |
| `VAGUE_DUTIES` | 10 | Description has fewer than 40 words or no configured duty cues. |
| `SENSITIVE_DATA_REQUEST` | 35 | Requests sensitive identifiers or financial credentials in a suspicious context. |
| `GUARANTEED_JOB` | 15 | Promises guaranteed placement, selection, or employment. |
| `SHORTENED_LINKS` | 10 | A configured URL-shortener domain is present. |
| `MISSING_COMPANY` | 10 | Company name is empty or matches configured generic names/patterns. |
| `EXCESSIVE_CAPS_PUNCT` | 5 | Excessive punctuation, at least five emoji, or configured all-caps ratio. |

Fee, urgency, guarantee, and sensitive-data checks include context/negation
guards. A negated phrase alone is not treated as positive evidence of safety.
The rules signal always returns a score, including zero when no rule fires.

## Company signal and network adapters

`CompanySignal` uses the network adapters for website and domain checks. The
HTTP adapter allows only HTTP(S), rejects URL credentials, resolves and blocks
non-public IP destinations, pins the connection to a checked address, and
revalidates every redirect. It applies the configured 3-second timeout, limits
response bodies to 512 KiB, and caches successful responses for 24 hours.
`DefaultWhoisClient` uses RDAP over that HTTP adapter, parses the registration
event, caches successful domain ages for 24 hours, and reports timeout status.

| Code | Points | Indicator |
|---|---:|---|
| `NO_WEBSITE_OR_UNREACHABLE` | 30 | Website is missing/invalid or returns an HTTP error status. |
| `DOMAIN_UNDER_90_DAYS` | 35 | RDAP registration age is below 90 days. |
| `DOMAIN_90_TO_365_DAYS` | 15 | Registration age is 90 through 365 days. |
| `NO_HTTPS` | 10 | Final successful website URL uses HTTP. |
| `EMAIL_DOMAIN_MISMATCH` | 15 | At least one contact email exists and none match the website domain. |
| `COMPANY_NAME_NOT_ON_SITE` | 10 | A non-generic company name is absent from visible page text. |

When both the website and contact-email domain are absent, the company signal
returns `SignalResult.unavailable()` without making network calls, so the
combiner excludes its weight and renormalizes the remaining signals. If a
contact email is provided but no website is supplied, the signal reports the
missing-website reason. A provided but invalid/unreachable website or a newly
registered domain can add risk as described above; a DNS/transport failure or
timeout, an RDAP error, or a WHOIS/RDAP timeout returns
`SignalResult.unavailable()`. Available company reasons are summed and capped
at 100.

## Salary signal

`SalarySignal` compares the offered pay to a role/experience median loaded from
`backend/data/salary_reference.csv`. Role keywords are matched against the
title, with longer keywords considered first. Unrecognized roles, unsupported
currencies, missing/non-positive salary, or missing periods make the signal
unavailable.

The salary maximum is preferred when present; otherwise the minimum is used.
Pay is normalized to monthly INR using 160 hours/month, 26 days/month,
1 month/month, or 1/12 year/month. Experience is entry for explicit
no-experience wording or entry-level title cues; senior title cues select
senior; otherwise detected years map to entry (at most 2), mid (3–6), or senior
(7+). If no experience level is detected, the highest available role median
is selected to reduce false accusations.

The score uses offered-monthly-pay / reference-monthly-median:

| Ratio | Score |
|---:|---:|
| <= 1.5 | 0 |
| > 1.5 and <= 2.5 | 40 |
| > 2.5 and <= 4.0 | 70 |
| > 4.0 | 100 |

Positive scores produce `SALARY_ABOVE_MARKET`; a zero score has no reason.
**The checked-in salary reference is explicitly placeholder/test data, not
real market data. Do not rely on this signal for real decisions until that
file is replaced with validated data.**

## Salary text extraction

`parse_salary()` in `backend/extraction/salary_parser.py` conservatively
extracts a plausible first salary from text. It recognizes common currency
symbols/codes, numeric ranges, `k`, lakh/LPA, and crore units, plus hour/day/
week/month/year periods. A bare amount is rejected unless it has an Indian
lakh/LPA unit or a nearby salary cue, helping avoid interpreting fees as pay.
Weekly amounts are converted to monthly values; LPA implies a yearly period.
For a single amount, prefixes such as “up to” and “from” determine whether the
lower or upper bound is unknown. If multiple candidates occur, one with an
explicit period is preferred. The parser returns `None` when it cannot parse
without guessing.

## Combining signals

The default base weights are rules 0.35, ML 0.30, company 0.25, salary 0.10,
and optional LLM 0.05. Only supplied results with numeric scores participate;
their weights are renormalized to sum to one. Passing an unconfigured signal
name is a configuration error.

The combiner applies the following steps:

1. Compute the weighted mean of available scores.
2. If any available reason has code `UPFRONT_FEE` or
   `SENSITIVE_DATA_REQUEST`, raise the score to at least 70.
3. If at least two available signals score 70 or higher, add 10 points,
   capped at 100.
4. Round half up to an integer and clamp to 0–100.
5. Map 0–34 to `SAFE`, 35–64 to `SUSPICIOUS`, and 65–100 to `LIKELY_SCAM`.

When no signal is available, the configured fallback score is 50, which maps
to `SUSPICIOUS`; the assessment includes a `NO_SIGNALS` reason. Confidence is
`LOW` for zero or one available score, `MEDIUM` for two, and for three or more
is `HIGH` only if all scores fall on the same side of 50 (50 is on the higher
side); otherwise it is `MEDIUM`.

Reasons are sorted by points multiplied by the signal's configured base
weight, with deterministic signal/code tie-breaking, and limited to six by
default. Assessment components include raw scores (including `None`) and
`weights_used` contains only normalized weights for available signals.

## Tunable data and validation

Weights, thresholds, rule/company point tables, salary bands, domain/provider
lists, and salary experience cutoffs live in `backend/jobguard/config.py`.
The default configuration validates positive weights, ordered verdict
thresholds, and basic bounds. Rule and combiner behavior is covered by tests
under `backend/tests/`; salary scoring and extraction are covered by
`test_salary.py` and `test_salary_parser.py`.
