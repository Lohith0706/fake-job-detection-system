# JobGuard: instructions for the coding agent

I am a student. Explain what you do in plain words, keep changes small, and show a short plan before editing.

## Project
- Repo root: the jobguard folder. Old app, do NOT modify unless I ask: backend/main.py, backend/analyzer.py, backend/search_engine.py, backend/checks/, frontend in src/, api/, vercel.json.
- New code, written in a separate Claude chat and delivered as files: backend/jobguard/ (models, config, combiner, domains, patterns, signals/rules.py, signals/salary.py), backend/extraction/ (salary_parser), backend/data/, backend/tests/, backend/pytest.ini.
- Design docs: docs/ALGORITHM_SPEC.md (hybrid ensemble, rules 0.35, ML text 0.30, company 0.25, salary 0.10, weights renormalised over available signals; verdicts 0-34 SAFE, 35-64 SUSPICIOUS, 65-100 LIKELY_SCAM) and docs/DECISIONS.md.
- Delivered files arrive in _incoming/ with a HANDOFF.md listing each file's target path and whether it is NEW or OVERWRITE. HANDOFF.md is the source of truth for placement.

## Environment
- Windows. Production Python is 3.11.9. Keep code 3.11-compatible.
- Run tests from the backend folder: python -m pytest
- backend/venv is not usable. Ignore it and never commit it.

## Rules
1. Never put secrets in files or commits. API keys (HF_API_KEY, Groq, VirusTotal) come from environment variables only. If you find a hard-coded key, stop and tell me.
2. Never run git push, git push --force, git reset --hard, or delete files without asking me first. Local commits are fine after tests pass.
3. Do not edit anything in backend/jobguard/, backend/extraction/ or backend/tests/ except to place delivered files. If a delivered file fails its tests, report the exact error. Do not rewrite the code; I will take it back to the chat that wrote it.
4. Architecture: each signal is its own module. No signal imports another signal. Shared helpers live in domains.py and patterns.py. Config lives in config.py. Network calls go through adapters.
5. After finishing, give a short summary: what changed and the test result.