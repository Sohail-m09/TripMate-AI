# TripMate AI

TripMate AI is a multi-agent travel planning application built using **LangGraph, Google Gemini, MCP/FastMCP, FastAPI, PostgreSQL, Streamlit, LangSmith, and Docker**.

It converts a natural-language travel request into structured trip information, selects the required specialist agents, searches live travel data, creates a grounded itinerary, stores trip history, and returns the final result through a Streamlit interface.

---

## Key Features

- Natural-language trip planning
- Structured trip extraction using Gemini + Pydantic
- LangGraph-based conditional routing
- Parallel specialist-agent execution
- Flight search using SerpApi / Google Flights
- Hotel search using SerpApi / Google Hotels
- Weather information using Open-Meteo
- Tourist attractions using Google Maps through SerpApi
- MCP/FastMCP tool integration
- Grounded itinerary generation
- PostgreSQL trip history and memory
- FastAPI backend
- Streamlit frontend
- LangSmith tracing and evaluation
- Unit, integration, API, and E2E testing
- Docker and Docker Compose support
- Secure login with Argon2 password hashing, JWT tokens and per-user trip ownership checks

---

## Tech Stack

| Category | Technology |
|---|---|
| Language | Python 3.12 |
| LLM | Google Gemini |
| Agent Framework | LangGraph |
| LLM Framework | LangChain |
| Tool Protocol | MCP / FastMCP |
| Structured Output | Pydantic |
| Backend | FastAPI |
| Frontend | Streamlit |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Flight / Hotel / Places | SerpApi |
| Weather | Open-Meteo |
| Observability | LangSmith |
| Testing | Pytest |
| Containerization | Docker / Docker Compose |

---

## Architecture Overview

```mermaid
flowchart TD
    UI["Streamlit UI (src/tripmate/ui)"] -->|"Bearer JWT"| API["FastAPI API (src/tripmate/api)"]

    subgraph Security["Auth, Rate Limit & Guardrails"]
        API --> Auth["Argon2 + HS256 JWT + Ownership Check"]
        Auth --> Lim["Sliding-Window Rate Limit & Concurrency Slot"]
        Lim --> Guard["Input Guard & XML Tag Stripping"]
    end

    subgraph Graph["LangGraph Multi-Agent Workflow"]
        Guard --> Ext["Trip Request Extractor (Gemini + Pydantic)"]
        Ext --> Orch["Orchestrator Agent"]
        Orch --> Val["Request & Date Validator"]
        Val -->|"Parallel Fan-Out"| Flight["Flight Agent"]
        Val -->|"Parallel Fan-Out"| Hotel["Hotel Agent"]
        Val -->|"Parallel Fan-Out"| Weather["Weather Agent"]
        Val -->|"Parallel Fan-Out"| Places["Places Agent"]
        Flight --> Agg["Result Aggregator (Generic Safe Errors)"]
        Hotel --> Agg
        Weather --> Agg
        Places --> Agg
        Agg --> Itin["Itinerary Agent (XML-Fenced Data + Memory)"]
    end

    subgraph MCP["MCP / FastMCP Tools (No JWT Secret)"]
        Flight --> S1["SerpApi Google Flights"]
        Hotel --> S2["SerpApi Google Hotels"]
        Weather --> S3["Open-Meteo Weather"]
        Places --> S4["SerpApi Google Maps"]
    end

    Itin --> PG[("PostgreSQL (Users & Saved Trips)")]
    PG --> UI
```

## How the Project Works

TripMate follows this process:

1. The user submits a travel request from the **Streamlit UI**.
2. Streamlit sends the request to the **FastAPI backend**.
3. Gemini extracts structured information such as:
   - Origin
   - Destination
   - Airport codes
   - Travel dates
   - Budget
   - Adults
   - Children
4. The **LangGraph Orchestrator** decides which specialist agents are required.
5. The request is validated before running the agents.
6. Selected specialist agents execute, with independent agents running in parallel where possible:
   - Flight Agent
   - Hotel Agent
   - Weather Agent
   - Places Agent
7. Specialist agents access external services through **MCP/FastMCP tools**.
8. The **Itinerary Agent** combines the available specialist results into a grounded day-by-day plan.
9. Previous trip information can be used as supporting memory.
10. Trip information is saved in **PostgreSQL**.
11. FastAPI returns the result to Streamlit.
12. The user sees the final trip plan, specialist outputs, and saved history.

---

## Agent Responsibilities

### Flight Agent

Searches flight information using the `find_flights` MCP tool and SerpApi Google Flights.

Airport codes are kept separate from city names.

Examples:

```text
Mumbai -> BOM
Delhi -> DEL
Dubai -> DXB
Bangkok -> BKK
Singapore -> SIN
Jeddah -> JED
Paris -> CDG
```

### Hotel Agent

Searches hotels using the actual geographic destination through SerpApi Google Hotels.

### Weather Agent

Retrieves current destination weather using Open-Meteo.

### Places Agent

Finds attractions, landmarks, activities, and other places using SerpApi Google Maps.

### Itinerary Agent

Combines available specialist results into a grounded day-by-day itinerary.

### Orchestrator Agent

Determines which agents are required based on the user's request.

---

## Project Structure

```text
TripMate/
├── src/
│   └── tripmate/
│       ├── agents/
│       ├── api/
│       │   ├── routes/
│       │   │   ├── auth.py
│       │   │   ├── trips.py
│       │   │   └── users.py
│       │   ├── main.py
│       │   ├── schemas.py
│       │   └── security.py
│       ├── database/
│       ├── graph/
│       ├── llm/
│       ├── mcp/
│       │   └── servers/
│       ├── providers/
│       ├── services/
│       ├── tools/
│       ├── ui/
│       ├── config.py
│       ├── schemas.py
│       └── state.py
│
├── tests/
│   ├── conftest.py
│   ├── unit/
│   ├── integration/
│   └── e2e/
│
├── evals/
├── migrations/
├── Dockerfile
├── Dockerfile.streamlit
├── docker-compose.yml
├── alembic.ini
├── pyproject.toml
└── README.md
```

---

# How to Run the Project

## Prerequisites

Install:

- Python 3.12+
- Git
- PostgreSQL
- Docker Desktop
- Docker Compose

You also need:

- Google Gemini API key
- SerpApi API key
- LangSmith API key if tracing is enabled

---

## Step 1 — Clone the Repository

```bash
git clone https://github.com/Sohail-m09/TripMate-AI.git
cd TripMate-AI
```

---

## Step 2 — Create Virtual Environment

### Windows PowerShell

```powershell
python -m venv .venv
```

Activate it:

```powershell
.\.venv\Scripts\Activate.ps1
```

---

## Step 3 — Install Dependencies

```powershell
pip install --upgrade pip
pip install -e .
```

For development and testing:

```powershell
pip install -e ".[dev]"
```

---

## Step 4 — Configure Environment Variables

Copy `.env.example` to `.env` in the project root and fill in your real values:

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=your_gemini_model

SERPAPI_API_KEY=your_serpapi_api_key

DATABASE_URL=postgresql+asyncpg://postgres:your_password@localhost:5433/tripmate_db

JWT_SECRET_KEY=your_long_random_secret
ACCESS_TOKEN_EXPIRE_MINUTES=60
GUARD_MODE=enforce

LANGSMITH_TRACING=false
LANGSMITH_API_KEY=your_langsmith_api_key
LANGSMITH_PROJECT=TripMate-AI
```

Never commit API keys.

Generate a strong secret for `JWT_SECRET_KEY` with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`JWT_SECRET_KEY` must be at least 32 characters. The API refuses to start without it.

Keep these files in `.gitignore`:

```text
.env
.env.docker
.venv/
__pycache__/
```

---

## Step 5 — Create PostgreSQL Database

Create:

```sql
CREATE DATABASE tripmate_db;
```

If your PostgreSQL configuration is different, update:

```text
DATABASE_URL
```

accordingly.

---

## Step 6 — Run Database Migrations

```powershell
alembic upgrade head
```

This also adds the `password_hash` column used by login. Run it again after pulling these changes.

---

# Option 1 — Run Without Docker

## Step 7 — Start FastAPI

```powershell
uvicorn tripmate.api.main:app --reload
```

Backend:

```text
http://127.0.0.1:8000
```

Swagger API documentation:

```text
http://127.0.0.1:8000/docs
```

Health check:

```text
http://127.0.0.1:8000/health
```

---

## Step 8 — Start Streamlit

Open another terminal.

Activate the environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

Run:

```powershell
streamlit run src/tripmate/ui/app.py
```

Frontend:

```text
http://localhost:8501
```

---

# Option 2 — Run With Docker

This is the recommended way to run TripMate.

## Step 7 — Create `.env.docker`

Create:

```text
.env.docker
```

Add:

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=your_gemini_model

SERPAPI_API_KEY=your_serpapi_api_key

DATABASE_URL=postgresql+asyncpg://postgres:your_password@host.docker.internal:5433/tripmate_db

JWT_SECRET_KEY=your_long_random_secret
ACCESS_TOKEN_EXPIRE_MINUTES=60

LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your_langsmith_api_key
LANGSMITH_PROJECT=TripMate-AI
```

For local execution PostgreSQL uses:

```text
localhost:5433
```

For Docker it uses:

```text
host.docker.internal:5433
```

because `localhost` inside a Docker container refers to the container itself.

`.env.docker` is a separate file from `.env`. The API container reads only `.env.docker`, so put a real `JWT_SECRET_KEY` there too (the same value as in `.env`, or a new one). Do not leave a placeholder: the container stops if the key is missing or shorter than 32 characters.

`JWT_SECRET_KEY` is read only by the API container. The UI container never receives it.

---

## Step 8 — Build and Start Containers

```powershell
docker compose up --build -d
```

---

## Step 9 — Check Containers

```powershell
docker compose ps
```

You should see:

```text
tripmate-api
tripmate-ui
```

running.

---

## Step 10 — Test Backend Connection

```powershell
docker exec tripmate-ui python -c "import os,httpx; u=os.getenv('API_BASE_URL'); print(httpx.get(u + '/health').json())"
```

Expected output:

```text
{'status': 'healthy', 'service': 'tripmate-api'}
```

---

## Step 11 — Verify MCP

```powershell
docker exec tripmate-api python -m tripmate.mcp.client
```

Example successful output:

```text
['find_places']
```

---

## Step 12 — Open the Application

Streamlit:

```text
http://localhost:8501
```

FastAPI:

```text
http://localhost:8000
```

Swagger:

```text
http://localhost:8000/docs
```

---

## Step 13 — Stop the Project

```powershell
docker compose down
```

---

## Rebuild After Code Changes

Whenever Python source code changes:

```powershell
docker compose down
docker compose up --build -d
```

Then verify:

```powershell
docker compose ps
```

---

## Docker Troubleshooting

**Port 8501 is already in use.** A local Streamlit app is still running. Find and stop it:

```powershell
netstat -ano | findstr :8501
taskkill /PID <PID> /F
docker compose up -d
```

**The API container stops right after starting.** Show all containers, including stopped ones:

```powershell
docker compose ps -a
docker compose logs api --tail 20
```

If the log says `JWT_SECRET_KEY must be set and at least 32 characters long`, fix the value in `.env.docker`, then recreate only the API container:

```powershell
docker compose up -d --force-recreate api
```

A container reads its env file only when it is created, so a restart alone is not enough.

---

# Using the Application

1. Open `http://localhost:8501`.
2. In the sidebar choose **Create Account** and enter your name, email and a password of at least 8 characters.
3. Next time choose **Log In** with the same email and password.
4. Describe your trip and click **Plan My Trip**.
5. Your previous trips appear in the sidebar. Only you can see them.

Refreshing the browser page logs you out, and a login lasts 60 minutes. Both are intentional: the token is kept only in the server-side session.

---

# Example Trip Request

Use:

```text
Plan a trip from Delhi to Bangkok, Thailand from 5 December 2026
to 10 December 2026 for 2 adults with a budget of ₹1,20,000.

Find flights, hotels, current weather, tourist attractions,
and create a complete day-by-day itinerary.
```

The extractor should identify information similar to:

```text
Origin: Delhi
Origin Airport: DEL
Destination: Bangkok
Destination Airport: BKK
Destination Country: Thailand
Start Date: 2026-12-05
End Date: 2026-12-10
Adults: 2
Budget: ₹1,20,000
```

The orchestrator can then select:

```text
flight
hotel
weather
places
itinerary
```

---

# Testing

Run all tests:

```powershell
python -m pytest
```

Verbose mode:

```powershell
python -m pytest -v
```

Run unit tests:

```powershell
python -m pytest tests/unit -v
```

Run a specific test:

```powershell
python -m pytest tests/unit/test_agent_inputs.py -v
```

Run only the security tests:

```powershell
python -m pytest tests/integration/test_auth_security.py -v
```

The completed project test suite reached:

```text
166 tests passed
```

---

# LangSmith Evaluation

TripMate uses LangSmith to trace and evaluate Agentic AI behaviour.

Evaluation covers:

- Agent routing
- Trip extraction
- Tool usage
- Agent completion
- Itinerary grounding
- Information coverage
- End-to-end traces
- Experiment comparison

Run routing evaluation:

```powershell
python evals/test_routing_eval.py
```

Run extraction evaluation:

```powershell
python evals/test_extraction_eval.py
```

Run LangSmith experiment:

```powershell
python evals/run_langsmith_experiment.py
```

Evaluation dataset:

```text
TripMate Evaluation Dataset v1
```

---

# Main API Endpoints

```text
GET  /health

POST /auth/register       create account, returns a token
POST /auth/login          log in, returns a token

GET  /users/me            current user          (token required)
POST /trips/plan          plan a trip           (token required)
GET  /trips/history       your saved trips      (token required)
GET  /trips/{trip_id}     one of your trips     (token required)
```

Send the token as `Authorization: Bearer <token>`.
In Swagger (`/docs`) click **Authorize** and paste only the token, without the word `Bearer`.

API documentation:

```text
http://localhost:8000/docs
```

---

# Security

TripMate requires a login for every trip feature and applies layered protections:

- Passwords are stored only as Argon2 hashes (computed off the event loop), never as plain text.
- Login returns a signed `HS256` JWT expiring after 60 minutes (`ACCESS_TOKEN_EXPIRE_MINUTES`) with required `sub` and `exp` claims.
- Trip routes take the user ID from the token, never from the request body or query parameters.
- A user can only read their own trips. Another user's trip returns `404`, the same as a trip that does not exist.
- Wrong password and unknown email share the same `401` response and always run one Argon2 verification for timing safety.
- Normalized lowercase emails prevent case-variation lockout bypasses; sliding-window in-memory rate limits protect `/auth/register`, `/auth/login`, and `/trips/plan` (plus per-user concurrency cap and 150s workflow timeout).
- Input guardrails (`GUARD_MODE=enforce|log|off`, default `enforce`) strip invisible characters and forged XML tags, block obvious prompt-injection/jailbreak/exfiltration attempts on user text, and wrap user, specialist, and memory inputs in XML data tags.
- Login, register, trip routes, and failed specialist agents return generic error messages; full stack traces stay in server logs.
- Security response headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`) are enabled on all API responses.
- `JWT_SECRET_KEY` is used only by the API container, never by the UI or the MCP servers.
- GitHub Actions CI runs `ruff check` and offline `pytest` automatically on pushes and pull requests.

**Known limits (honest caveats):**
- Rate limits live in memory and reset on server restart (use Redis for multi-container scaling).
- Regex input guards stop known patterns, not every possible paraphrase.
- `POST /auth/register` returns `409` on duplicate emails (standard UX trade-off).
- `evals/test_itinerary_grounding_eval.py` uses 3 controlled cases and the same Gemini model as both generator and judge.
- `Dockerfile` currently runs as root without a container `HEALTHCHECK`.

---

# Reliability

TripMate follows several rules to keep responses grounded:

- Flight information comes only from flight-tool results.
- Hotel information comes only from hotel-tool results.
- Weather information comes from Open-Meteo.
- Places information comes from live search results.
- Specialist agents only use tools related to their domain.
- Invalid requests are stopped during validation.
- Failed specialist agents do not automatically stop other agents.
- Partial results can still be returned when one external provider fails.
- The itinerary agent does not invent unavailable travel information.
- Current trip details always take priority over previous trip memory.

---

# What This Project Demonstrates

TripMate demonstrates:

- Agentic AI
- Multi-agent systems
- LangGraph StateGraph
- Conditional routing
- Parallel execution
- Structured LLM outputs
- Tool calling
- MCP / FastMCP
- External API integration
- State management
- Validation
- Error handling
- Agent memory
- PostgreSQL persistence
- FastAPI development
- Streamlit development
- Docker containerization
- LangSmith observability
- LLM evaluation
- Agent evaluation
- Automated testing

---

# Project Status

TripMate AI is completed as a portfolio project.

Implemented:

- LangGraph multi-agent workflow
- Intelligent orchestration
- Parallel specialist agents
- Live travel tools
- MCP/FastMCP integration
- Grounded itinerary generation
- Memory
- PostgreSQL persistence
- FastAPI backend
- Streamlit frontend
- LangSmith tracing
- Agent and LLM evaluation
- Automated testing
- Login with Argon2 password hashing and JWT tokens
- Per-user trip ownership checks
- Security test suite
- Docker
- Docker Compose
- End-to-end containerized execution

---

## Author

**Momin Sohail Amir**

Computer Engineering Graduate
AI / Generative AI / Agentic AI Developer

GitHub: [Sohail-m09](https://github.com/Sohail-m09)

---

## Disclaimer

TripMate AI is an educational and portfolio project.

Flight availability, hotel availability, prices, weather information, and attraction details depend on third-party APIs and may change over time. Users should verify important travel information with official providers before making bookings.

