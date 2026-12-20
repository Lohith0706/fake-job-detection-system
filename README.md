# JobGuard Core

An automated employment fraud detection matrix. JobGuard aggregates 7 specialized network sensors (including ML patterns, DNS MX, and government registries) to perform forensic analysis on job postings and detect scams.

## Architecture
- **Frontend**: React 19 + TypeScript + Vite
- **Backend**: FastAPI + Python 3.12 (AsyncIO)
- **Primary AI**: Groq Llama 3.3
- **Network Sensors**: VirusTotal, DNS MX Validation, MCA Registry (simulated), Indian Pincode API

## Deployment

The base application does not require environment variables. Set these optional
variables in the hosting platform to configure integrations and deployment:

| Variable | Required? | Purpose |
| --- | --- | --- |
| `GROQ_API_KEY` | Optional | Enables Groq-backed chat, analysis, and intelligence search. |
| `GROQ_MODEL` | Optional | Overrides the configured Groq model. |
| `JOBGUARD_LLM_ENABLED` | Optional | Enables the optional Groq signal in `/api/assess`. |
| `HF_TOKEN` | Not used | Job analysis uses the bundled local text model and does not call Hugging Face. |
| `HF_API_KEY` | Not used | Kept only for compatibility with older deployments. |
| `HF_MODEL` | Not used | Job analysis uses the bundled local text model. |
| `VT_API_KEY` | Optional | Enables the VirusTotal legacy check. |
| `ALLOWED_ORIGINS` | Optional | Sets allowed backend CORS origins; defaults to `*`. |
| `VITE_API_URL` | Optional | Overrides the frontend API base URL; production defaults to `/api`. |

## Setup Instructions

### Backend Setup
1. `cd backend`
2. `python -m venv venv`
3. `venv\Scripts\activate` (Windows)
4. `pip install -r requirements.txt`
5. Set any optional integration variables listed in the Deployment section.
6. Run the server: `python -m uvicorn main:app --reload --port 8000`

### Frontend Setup
1. Ensure you are in the root directory.
2. `npm install`
3. Configure `.env` with your `VITE_API_URL` (backend URL).
4. Run the UI: `npm run dev`

Navigate to `http://localhost:3000` to access the JobGuard Intelligence Dashboard.

## Add real labeled job examples

The bundled Indian evaluation CSV contains synthetic example rows only. They are
ignored by the evaluator. Replace or append rows in
`backend/data/eval/indian_eval_template.csv` with postings you have independently
reviewed. Keep the header and use `scam` or `legit` in the `label` column. Include
the original `source_url` when available and explain the evidence behind the
label in `notes`. Do not label a posting from model output alone. For a scam,
record verifiable evidence such as an upfront-fee request or impersonation; for a
legitimate posting, verify it through the employer's official careers page or
another reliable source. Remove the `EXAMPLE ONLY` rows before sharing results.

Run the evaluation from the project root after installing the backend
requirements and scikit-learn for training:

```powershell
python scripts/train_model.py --indian-eval backend/data/eval/indian_eval_template.csv
```

Install the training dependency with `python -m pip install scikit-learn`.
Production uses `backend/requirements.txt`; it excludes scikit-learn because
serving uses the bundled plain-Python model.

The report prints metrics for those labeled rows separately from the Kaggle
holdout. This evaluation does not use the Indian rows to train the model and
does not deploy a new model. To change the model, add reviewed examples to a
separate training dataset, keep an untouched evaluation set, retrain and compare
the holdout metrics, then deliberately export and deploy the resulting model.
Do not evaluate on the same rows used for training.
