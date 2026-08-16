# RAG Application

An event-driven Retrieval-Augmented Generation (RAG) application built in Python.
Documents dropped into an inbox folder are automatically ingested into a vector
database (ChromaDB), and a REST API answers questions about those documents by
retrieving relevant chunks and passing them to an LLM for a final answer.

All services communicate over RabbitMQ using typed, versioned message models
defined in `shared/message_models.py`.

```
┌─────────────────────── INGESTION PIPELINE ───────────────────────┐
│                                                                  │
│  [User drops file]                                               │
│       │                                                          │
│       ▼                                                          │
│  File Monitor ──new_file──▶ Text Extractor ──chunks-to-process──▶ Vectorizer ──▶ ChromaDB (embedded)
│  (watchdog)                 (PyMuPDF / Tesseract OCR)            (sentence-transformers)    │
│                                                           │                                │
└───────────────────────────────────────────────────────────┼────────────────────────────────┘
                                                            │ same collection
┌────────────────────────── QUERY PIPELINE ─────────────────┼────────────────┐
│                                                            │               │
│  [User POST /ask]                                          ▼               │
│       │                                                    │               │
│       ▼                                                    │               │
│  API Gateway ──user_questions──▶ Question Processor ──▶ ChromaDB (top-k)    │
│  (FastAPI)     │                    │  (embed question)        │            │
│       │        │                    ▼                          │            │
│       │        │            to_summarize                      │            │
│       │        │                    │                          │            │
│       │        │                    ▼                          │            │
│       │        └──▶ Summarizer ──▶ LLM (OpenAI-compatible)     │            │
│       │                     │                                   │            │
│       │               cache write + ai_response                 │            │
│       ▼                     │                                   ▼            │
│  [GET /answer/{id}] ◀── Redis ◀────────────────────────────────┘            │
│  (background consumer writes answer:{unique_id})                            │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Setup](#2-setup)
3. [Run the Application](#3-run-the-application)
4. [Usage](#4-usage)
5. [Configuration Reference](#5-configuration-reference)
6. [Testing](#6-testing)
7. [Troubleshooting](#7-troubleshooting)
8. [Architecture Details](#8-architecture-details)

---

## 1. Prerequisites

### Required system tools

| Tool | Version | Purpose | Install |
|---|---|---|---|
| **Python** | 3.11+ (tested with 3.13) | Runtime for all services | macOS: `brew install python@3.13` · Linux: `apt install python3` |
| **Docker + Docker Compose** | Compose v2 | Runs RabbitMQ and Redis | macOS: `brew install --cask docker` · see docker.com |
| **Tesseract OCR** | any recent | OCR text from image files (jpg/png) | macOS: `brew install tesseract` · Linux: `apt install tesseract-ocr` |
| **An LLM server** | OpenAI-compatible | Generates final answers | Any server exposing `POST /chat/completions` (llama.cpp, vLLM, Ollama, OpenAI, Azure, ...) |

Notes:

- **Poppler is NOT required.** PDFs are parsed with PyMuPDF (`fitz`) in-process;
  the app does not shell out to `pdftotext`.
- **Docker containers are the only two infrastructure dependencies**
  (RabbitMQ + Redis). ChromaDB runs embedded in the Vectorizer/Question
  Processor processes, so **no ChromaDB server is needed** (see
  [ChromaDB mode](#chromadb-embedded-vs-server)).
- **Internet access is required on first run** to download the embedding model
  (`all-MiniLM-L6-v2`, ~90 MB) from the Hugging Face Hub. It is cached locally
  afterwards.

### Recommended (optional)

- **RabbitMQ Management UI** — comes with the `rabbitmq:4-management` image.
  Browse queues and dead letters at <http://localhost:15672>.
- **Redis CLI** — useful for inspecting cache keys:
  `docker exec -it rag-redis-1 redis-cli`.

---

## 2. Setup

### 2.1 Get the code

```bash
git clone <repo-url> rag
cd rag
```

### 2.2 Create a Python virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

`requirements.txt` pins every dependency, including `sentence-transformers`
(embeddings), `chromadb` (vector store), `fastapi`/`uvicorn` (API), `pika`
(RabbitMQ), `redis` (cache), `pytesseract` + `PyMuPDF` (extraction), and
`watchdog` (file monitoring).

### 2.3 Start the infrastructure (RabbitMQ + Redis)

```bash
docker compose up -d rabbitmq redis
docker compose ps    # both should show "Up"
```

Do **not** start the `chromadb` service — it is optional and only used if you
switch to ChromaDB server mode (see [ChromaDB mode](#chromadb-embedded-vs-server)).
Running it alongside the embedded client conflicts on the same `./chroma-data`
directory (SQLite lock).

### 2.4 Configure environment variables

```bash
cp .env.example .env
```

Then edit `.env`. The defaults work for a local setup **except** two values you
almost certainly need to change:

1. **`LLM_API_URL`** — set it to your OpenAI-compatible LLM base URL. The
   example points at a local llama.cpp server (`http://ishaanw-pc:8080/v1`);
   replace it with yours (e.g. `http://localhost:8080/v1` for a local
   `llama-server`, `https://api.openai.com/v1`, etc.).
2. **`LLM_API_KEY`** — leave empty for keyless servers (llama.cpp). Set it for
   OpenAI/Azure/etc. When empty, no `Authorization` header is sent.

### 2.5 Verify Tesseract (macOS / Linux)

The image extractor looks for tesseract at `/opt/homebrew/bin/tesseract` (the
Homebrew location on Apple Silicon). If yours lives elsewhere, export it:

```bash
echo 'TESSERACT_CMD=/usr/bin/tesseract' >> .env   # adjust path as needed
tesseract --version    # sanity check
```

### 2.6 Verify your LLM endpoint

```bash
curl -s http://<your-llm-host>:<port>/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"local-model","messages":[{"role":"user","content":"Say hi"}],"temperature":0}'
```

You should get a JSON response with a `choices[0].message.content` field.

### 2.7 (Optional) Verify infrastructure connectivity

```bash
# RabbitMQ management UI: http://localhost:15672  (guest/guest)
# Redis:
docker exec rag-redis-1 redis-cli ping   # -> PONG
```

---

## 3. Run the Application

Start the services **in order**. Each command runs in the foreground; open a
separate terminal per service, or suffix with `nohup ... &` (see the
"Background / production style" section below).

### 3.1 Ingestion services

```bash
# Terminal 1 — watches the inbox folder for new documents
.venv/bin/python -m services.file_monitor.main

# Terminal 2 — extracts text + chunks
.venv/bin/python -m services.text_extractor.main

# Terminal 3 — embeds chunks and stores them in ChromaDB
.venv/bin/python -m services.vectorizer.main
```

### 3.2 Query services

```bash
# Terminal 4 — vectorizes questions, retrieves top-k chunks
.venv/bin/python -m services.question_processor.main

# Terminal 5 — calls the LLM, caches + publishes the answer
.venv/bin/python -m services.summarizer.main
```

### 3.3 API Gateway (HTTP layer)

```bash
# Terminal 6
.venv/bin/uvicorn services.api_gateway.main:app --host 0.0.0.0 --port 8000
```

The gateway's OpenAPI docs are then available at
<http://localhost:8000/docs> and the health check at
<http://localhost:8000/health>.

### 3.4 Background / production style

To keep the processes detached with structured logs per service:

```bash
nohup .venv/bin/python -m services.file_monitor.main      > /tmp/fm.log 2>&1 &
nohup .venv/bin/python -m services.text_extractor.main    > /tmp/te.log 2>&1 &
nohup .venv/bin/python -m services.vectorizer.main        > /tmp/vz.log 2>&1 &
nohup .venv/bin/python -m services.question_processor.main > /tmp/qp.log 2>&1 &
nohup .venv/bin/python -m services.summarizer.main        > /tmp/sum.log 2>&1 &
nohup .venv/bin/uvicorn services.api_gateway.main:app \
    --host 0.0.0.0 --port 8000                            > /tmp/gw.log 2>&1 &
```

To stop them, kill the process IDs (`ps aux | grep services.`). Services are
**resilient**: if RabbitMQ is temporarily down they reconnect with backoff, and
if a service is restarted it resumes consuming where it left off (queues are
durable).

### 3.5 Startup sanity checklist

| Check | Command | Expected |
|---|---|---|
| RabbitMQ | `docker compose ps` | `rag-rabbitmq-1` Up |
| Redis | `docker exec rag-redis-1 redis-cli ping` | `PONG` |
| Gateway | `curl -s localhost:8000/health` | `{"status":"ok"}` |
| Queues | <http://localhost:15672> | `new_file`, `chunks-to-process`, `user_questions`, `to_summarize`, `ai_response` |
| Logs | `tail -f /tmp/fm.log` etc. | JSON lines, e.g. `"Consuming from queue ..."` |

---

## 4. Usage

### 4.1 Ingest documents

1. **Make sure the File Monitor is running** (it creates the `./inbox` folder
   on startup if missing).
2. **Drop a supported file** into `./inbox`:
   - `.pdf` — text extracted page-by-page with PyMuPDF
   - `.jpg` / `.jpeg` / `.png` — text extracted with Tesseract OCR
   - other extensions are ignored (configurable via `ALLOWED_EXTENSIONS`)
3. Watch the pipeline in the logs. The file becomes searchable once the
   Vectorizer reports `Stored chunk ... in ChromaDB`.

What the monitor filters out:

- Hidden/temp files (`~`, leading `.`, `.DS_Store`, `.part`, `.crdownload`, …)
- Files still being written (it waits for the size to stop changing)
- Duplicate events (debounce window of 2 s per path)

> Files are **not removed** from `inbox/` after ingestion; the pipeline reads
> them and leaves them in place. Re-dropping the same file upserts its chunks
> (no duplicates) because ChromaDB upserts by `chunk_id`.

### 4.2 Ask a question

```bash
curl -s -X POST localhost:8000/ask \
  -H 'Content-Type: application/json' \
  -d '{"user_id":"alice","question":"What is the capital of France?"}'
```

Response (`202 Accepted`) — answer is processed asynchronously:

```json
{"unique_id":"a8efbcf3-ee6f-4213-9acf-20d45c58a46e","status":"processing","cached":false,"response":null}
```

### 4.3 Poll for the answer

```bash
curl -s localhost:8000/answer/a8efbcf3-ee6f-4213-9acf-20d45c58a46e
```

While the pipeline is still working:

```json
{"unique_id":"a8efbcf3-ee6f-4213-9acf-20d45c58a46e","status":"processing","response":null}
```

Once done:

```json
{"unique_id":"a8efbcf3-ee6f-4213-9acf-20d45c58a46e","status":"completed","response":"The capital of France is Paris."}
```

### 4.4 Cache behavior

Exact-answer caching is on by default (TTL = `CACHE_TTL_SECONDS`, default
24 h). The cache key is a SHA-256 of the normalized question (lowercased,
whitespace-collapsed) — so the *same* question is answered instantly from
Redis on repeat asks, without another LLM call:

```bash
curl -s -X POST localhost:8000/ask \
  -H 'Content-Type: application/json' \
  -d '{"user_id":"alice","question":"What is the capital of France?"}'
```

```json
{"unique_id":"","status":"completed","cached":true,"response":"The capital of France is Paris."}
```

Notes:

- The cache is **text-exact**; paraphrased questions ("Capital of France?") are
  a cache miss and go through the full pipeline. (An embedding-based cache is a
  documented future enhancement.)
- Clear the whole cache:
  `docker exec rag-redis-1 sh -c 'redis-cli --scan --pattern "cache:*" | xargs -r redis-cli del'`
- Answer records live under `answer:{unique_id}` and expire with the same TTL.

### 4.5 Edge cases

- **No relevant context found** — if retrieval returns zero chunks, the
  summarizer responds: *"No relevant context was found to answer the question."*
- **LLM failure** — the message is nacked to the dead-letter queue (see
  [Troubleshooting](#7-troubleshooting)); the answer stays `processing`.
- **Empty documents** — text extraction that yields no text is logged and
  skipped.

### 4.6 API summary

| Endpoint | Method | Body / Params | Returns |
|---|---|---|---|
| `/ask` | POST | `{"user_id": str, "question": str}` | `202` `{unique_id, status, cached, response?}` |
| `/answer/{unique_id}` | GET | — | `200` `{unique_id, status, response?}` |
| `/health` | GET | — | `{"status": "ok" \| "unhealthy"}` |
| `/docs` | GET | — | Swagger UI |

---

## 5. Configuration Reference

All settings are read from environment variables (with a `.env` file via
`python-dotenv`). Every setting has a local-dev default, so `.env` only needs
to override what differs from the defaults. See `.env.example` for the full
template.

| Variable | Default | Used by | Description |
|---|---|---|---|
| `RABBITMQ_HOST` | `localhost` | all | RabbitMQ broker host |
| `RABBITMQ_PORT` | `5672` | all | RabbitMQ AMQP port |
| `RABBITMQ_USER` | `guest` | all | RabbitMQ username |
| `RABBITMQ_PASSWORD` | `guest` | all | RabbitMQ password |
| `RABBITMQ_VHOST` | `/` | all | RabbitMQ virtual host |
| `REDIS_HOST` | `localhost` | Gateway, Summarizer | Redis host |
| `REDIS_PORT` | `6379` | Gateway, Summarizer | Redis port |
| `REDIS_DB` | `0` | Gateway, Summarizer | Redis logical DB |
| `CACHE_TTL_SECONDS` | `86400` | Gateway, Summarizer | TTL for cached answers + answer records |
| `CHROMA_DB_PATH` | `./chroma-data` | Vectorizer, Question Processor | On-disk location for embedded ChromaDB |
| `COLLECTION_NAME` | `rag_documents` | Vectorizer, Question Processor | ChromaDB collection name (must match between the two) |
| `EMBEDDING_MODEL_NAME` | `all-MiniLM-L6-v2` | Vectorizer, Question Processor | sentence-transformers model (**must match between the two**) |
| `WATCHED_FOLDER` | `./inbox` | File Monitor | Folder watched for new documents |
| `ALLOWED_EXTENSIONS` | `pdf,jpg,png` | File Monitor | Comma-separated extensions to ingest |
| `CHUNK_SIZE` | `500` | Text Extractor | Target character length of each chunk |
| `CHUNK_OVERLAP` | `50` | Text Extractor | Characters carried over between consecutive chunks |
| `DESCRIPTION_LENGTH` | `200` | Text Extractor | Leading chars stored as the chunk description |
| `TOP_K` | `5` | Question Processor | Number of chunks retrieved per question |
| `LLM_API_URL` | `http://ishaanw-pc:8080/v1` | Summarizer | OpenAI-compatible base URL (**change this**) |
| `LLM_API_KEY` | (empty) | Summarizer | API key; empty ⇒ no `Authorization` header (keyless llama.cpp) |
| `LLM_MODEL` | `local-model` | Summarizer | Model name sent in the request body |
| `LLM_TIMEOUT_SECONDS` | `120` | Summarizer | HTTP timeout for the LLM call |
| `TESSERACT_CMD` | `/opt/homebrew/bin/tesseract` | Text Extractor | Path to the tesseract binary |

### ChromaDB: embedded vs server

The default uses ChromaDB's embedded `PersistentClient` — no separate server,
data lives in `./chroma-data` inside the Vectorizer/Question Processor
processes. **Both services must use the same mode** (they share the same
collection).

To switch to server mode:

1. `docker compose up -d chromadb`
2. In `services/vectorizer/vector_store.py` and
   `services/question_processor/vector_search.py`, replace
   `chromadb.PersistentClient(...)` with `chromadb.HttpClient(...)` using
   `CHROMA_SERVER_HOST` / `CHROMA_SERVER_PORT`.
3. Never mix modes on the same data directory (SQLite lock conflicts).

---

## 6. Testing

```bash
.venv/bin/pytest tests -q
```

Current coverage: the API gateway (ask/cache-hit/health/polling), the question
processor (vector search mapping and scores), and the summarizer (LLM client,
Redis cache, message schema). Test files for the text extractor and vectorizer
are stubs and can be filled in similarly.

---

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `httpx.UnsupportedProtocol: Request URL is missing an 'http://' or 'https://' protocol` | `LLM_API_URL` is empty or missing the scheme in `.env` | Set `LLM_API_URL=http://<host>:<port>/v1` |
| `Illegal header value b'Bearer '` | `LLM_API_KEY` set to empty string while a key is expected, or stale code | Leave `LLM_API_KEY=` blank for keyless servers; restart summarizer |
| `No relevant context was found...` | Nothing in the collection matches, or ChromaDB is empty | Ingest documents; check `vectorizer` logs |
| File dropped in `inbox/` is ignored | Not an allowed extension, still being written, hidden/temp name, or File Monitor not running | Check `ALLOWED_EXTENSIONS`; wait for the write to finish; watch `/tmp/fm.log` |
| Two services can't read ChromaDB | One uses embedded `PersistentClient`, the other server `HttpClient` | Use the same mode everywhere (see [ChromaDB mode](#chromadb-embedded-vs-server)) |
| Nonsensical retrieval / low relevance | Vectorizer and Question Processor use different `EMBEDDING_MODEL_NAME` | Make them identical |
| Messages vanish on handler error | They went to the dead-letter queue | Inspect at <http://localhost:15672> — `<queue>.dlq`; re-publish from there if desired |
| `sentence-transformers` fails on startup | Model download needs internet on first run | Connect to the internet, then restart |
| Port 8000 already in use | Another service (e.g. ChromaDB server) is on 8000 | Change the uvicorn `--port` |

### Dead-letter queues

Every queue has a sibling `<queue>.dlq` plus a `dlx` dead-letter exchange. If a
consumer raises, the message is **nacked without requeue** and lands in the
DLQ. This is the first place to look when an answer stays `processing`.

---

## 8. Architecture Details

See [`docs/architecture.md`](docs/architecture.md) for the full design doc
(message schemas, sequence diagrams, service-by-service breakdown, and planned
future work such as A/B testing and evaluation).

### Queue topology

| Queue | Publisher | Consumer | Payload |
|---|---|---|---|
| `new_file` | File Monitor | Text Extractor | `file_path`, `file_name`, `created_date`, `file_size` |
| `chunks-to-process` | Text Extractor | Vectorizer | `chunk_id`, `chunk_text`, `file_name`, `description`, `original_path`, `chunk_index` |
| `user_questions` | API Gateway | Question Processor | `user_id`, `datetime`, `question`, `unique_id` |
| `to_summarize` | Question Processor | Summarizer | `unique_id`, `user_id`, `question`, `chunks[]`, `datetime` |
| `ai_response` | Summarizer | API Gateway (background thread) | `user_id`, `unique_id`, `datetime`, `question`, `chunks[]`, `response` |

### Repository layout

```
rag/
├── docker-compose.yml          # RabbitMQ + Redis (+ optional ChromaDB)
├── requirements.txt            # Pinned Python dependencies
├── .env.example                # Config template (copy to .env)
├── shared/                     # Cross-service code: message models, RabbitMQ
│   │                           #   base classes, JSON logging, cache hashing
├── services/
│   ├── file_monitor/           # Watches ./inbox, publishes new_file
│   ├── text_extractor/         # PDF/OCR extraction + recursive chunking
│   ├── vectorizer/             # Embeds chunks, upserts into ChromaDB
│   ├── question_processor/     # Embeds questions, retrieves top-k chunks
│   ├── summarizer/             # Calls LLM, caches + publishes answer
│   └── api_gateway/            # FastAPI REST layer (POST /ask, GET /answer)
├── tests/                      # pytest suites
└── docs/
    ├── architecture.md         # Design doc, diagrams, future work
    └── decisions.md            # Recorded technical decisions
```
