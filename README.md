#  JobGuard Core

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
| `HF_TOKEN` | Optional | Enables Hugging Face Inference Providers (token needs “Make calls to Inference Providers” permission). |
| `HF_API_KEY` | Optional | Backward-compatible Hugging Face token variable; `HF_TOKEN` takes precedence. |
| `HF_MODEL` | Optional | Text classification model served through the Hugging Face router; defaults to `facebook/bart-large-mnli`. |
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
