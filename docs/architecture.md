# RAG Application — Architecture & Development Plan

## 1. Project Structure

```
rag/
├── docker-compose.yml
├── requirements.txt
├── .env
├── README.md
├── docs/
│   └── architecture.md
├── services/
│   ├── file_monitor/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── watcher.py
│   │   └── config.py
│   ├── text_extractor/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── extractors/
│   │   │   ├── __init__.py
│   │   │   ├── pdf_extractor.py
│   │   │   └── image_extractor.py
│   │   ├── chunker.py
│   │   └── config.py
│   ├── vectorizer/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── embeddings.py
│   │   ├── vector_store.py
│   │   └── config.py
│   ├── api_gateway/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── routers/
│   │   │   ├── __init__.py
│   │   │   └── questions.py
│   │   ├── models.py
│   │   └── config.py
│   ├── question_processor/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── embeddings.py
│   │   ├── vector_search.py
│   │   └── config.py
│   └── summarizer/
│       ├── __init__.py
│       ├── main.py
│       ├── llm_client.py
│       ├── redis_cache.py
│       └── config.py
├── shared/
│   ├── __init__.py
│   ├── message_models.py
│   ├── rabbitmq.py
│   └── logging.py
└── tests/
    ├── test_text_extractor.py
    ├── test_vectorizer.py
    ├── test_api_gateway.py
    ├── test_question_processor.py
    └── test_summarizer.py
```

---

## 2. System Architecture Overview

```mermaid
graph TB
    subgraph "Ingestion Pipeline"
        FM[File Monitor Service] -->|"new_file" queue| TE[Text Extractor Service]
        TE -->|"chunks-to-process" queue| VZ[Vectorizer Service]
        VZ --> VDB[(Vector DB)]
    end

    subgraph "Query Pipeline"
        API[FastAPI Gateway] --> RC[(Redis Cache)]
        API -->|"user_questions" queue| QP[Question Processor]
        QP --> VDB
        QP -->|"to_summarize" queue| SUM[Summarizer Service]
        SUM -->|"ai_response" queue| RC
        SUM --> LLM[LLM API]
    end

    FM --> WATCH[Watched Folder]
    API --> USER[User]
```

---

## 3. Mermaid Sequence Diagrams

### 3A. Document Ingestion Flow

```mermaid
sequenceDiagram
    participant User as User
    participant FM as File Monitor
    participant Q1 as Queue: new_file
    participant TE as Text Extractor
    participant Q2 as Queue: chunks-to-process
    participant VZ as Vectorizer
    participant VDB as Vector DB (ChromaDB)

    User->>FM: Drops file into watched folder
    FM->>FM: Detects new file (watchdog)
    FM->>Q1: Publish {file_path, file_name, created_date, file_size}
    Q1->>TE: Consume message
    TE->>TE: Extract text (PyMuPDF for PDF, pytesseract for images)
    TE->>TE: Chunk text (recursive character splitting)
    TE->>Q2: Publish per chunk {chunk_text, file_name, description, original_path}
    Q2->>VZ: Consume message
    VZ->>VZ: Generate embedding (sentence-transformers)
    VZ->>VDB: Store {embedding_vector, metadata}
```

### 3B. Question Answering Flow

```mermaid
sequenceDiagram
    participant User as User
    participant API as FastAPI Gateway
    participant RC as Redis Cache
    participant Q3 as Queue: user_questions
    participant QP as Question Processor
    participant VDB as Vector DB
    participant Q4 as Queue: to_summarize
    participant SUM as Summarizer
    participant LLM as LLM API
    participant Q5 as Queue: ai_response

    User->>API: POST /ask {user_id, question}
    API->>RC: Check semantic cache for question
    alt Cache Hit
        RC-->>API: Return cached response
        API-->>User: {response, cached=true}
    else Cache Miss
        API->>Q3: Publish {user_id, datetime, question, unique_id}
        API-->>User: {status: "processing", unique_id}
        Q3->>QP: Consume message
        QP->>QP: Vectorize question
        QP->>VDB: Similarity search (top-k chunks)
        VDB-->>QP: Return matching text chunks
        QP->>Q4: Publish {unique_id, question, chunks}
        Q4->>SUM: Consume message
        SUM->>LLM: Send {question, context_chunks}
        LLM-->>SUM: Return generated answer
        SUM->>RC: Store {question_hash: response}
        SUM->>Q5: Publish {user_id, unique_id, datetime, question, chunks, response}
    end
```

---

## 4. Service Documentation Breakdown

### Service 1: File Monitor

| Aspect | Detail |
|---|---|
| **Purpose** | Monitors a configurable directory for new files |
| **Trigger** | File system events (create/move) via `watchdog` library |
| **Tech** | Python, `watchdog` |
| **Output** | Publishes to RabbitMQ queue `new_file` |
| **Message Schema** | `{file_path: str, file_name: str, created_date: str, file_size: int}` |
| **Config** | `WATCHED_FOLDER`, `RABBITMQ_*`, `ALLOWED_EXTENSIONS` (["pdf","jpg","png"]) |
| **Key Logic** | Only publishes on file **close** event (not while being written). Skips temp files. Debounce to avoid duplicate events. |

### Service 2: Text Extractor

| Aspect | Detail |
|---|---|
| **Purpose** | Consumes `new_file`, extracts text, chunks it |
| **Input Queue** | `new_file` |
| **Output Queue** | `chunks-to-process` |
| **Tech** | Python, `PyMuPDF` (fitz) for PDF, `pytesseract` + `Pillow` for JPG/PNG, `langchain-text-splitters` or custom chunker |
| **Message In** | Same as File Monitor output |
| **Message Out** | `{chunk_id, chunk_text, file_name, description, original_path, chunk_index}` (one message per chunk) |
| **Key Logic** | PDF: extract page-by-page, Image: OCR via tesseract. Chunking: recursive character splitting with overlap (e.g., 500 chars, 50 overlap). Description: first N chars or empty. |
| **Dependencies** | Tesseract CLI must be installed on the system |

### Service 3: Vectorizer

| Aspect | Detail |
|---|---|
| **Purpose** | Converts text chunks to embeddings and stores in vector DB |
| **Input Queue** | `chunks-to-process` |
| **Tech** | Python, `sentence-transformers` (e.g., `all-MiniLM-L6-v2`), `chromadb` |
| **Output** | Writes to ChromaDB collection |
| **Key Logic** | Generates embedding for each chunk text. Stores `id=chunk_id`, `embedding`, `metadata={file_name, description, original_path, chunk_index, chunk_text}`. Uses ChromaDB's persistent client with `PersistentClient` for on-disk storage. |
| **Config** | `EMBEDDING_MODEL_NAME`, `CHROMA_DB_PATH`, `COLLECTION_NAME` |

### Service 4: API Gateway (FastAPI)

| Aspect | Detail |
|---|---|
| **Purpose** | RESTful interface for user questions |
| **Endpoints** | `POST /ask` — submit question; `GET /answer/{unique_id}` — poll for result; `GET /health` |
| **Tech** | Python, `FastAPI`, `uvicorn`, `redis-py`, `pika` |
| **Input** | JSON body: `{user_id: str, question: str}` |
| **Cache Check** | Uses semantic cache: compute embedding of question via same model, hash it, check Redis for `{embedding_hash: serialized_response}`. Alternative: simpler approach — hash the question text itself. |
| **Output on Miss** | Generates `uuid4`, publishes to `user_questions`, returns `202 Accepted` with `{unique_id, status: "processing"}` |
| **Output on Hit** | Returns `200 OK` with `{unique_id, response, cached=True}` |
| **Config** | `REDIS_*`, `RABBITMQ_*`, `CACHE_TTL_SECONDS` |

### Service 5: Question Processor

| Aspect | Detail |
|---|---|
| **Purpose** | Vectorizes user questions, searches vector DB, passes results to summarizer |
| **Input Queue** | `user_questions` |
| **Output Queue** | `to_summarize` |
| **Tech** | Python, `sentence-transformers`, `chromadb`, `pika` |
| **Message In** | `{user_id, datetime, question, unique_id}` |
| **Message Out** | `{unique_id, question, chunks: [{text, file_name, original_path, score}], datetime}` |
| **Key Logic** | Vectorizes question with same model as vectorizer. Queries ChromaDB with `n_results=5`. Returns top-k matching chunks with similarity scores. |
| **Config** | `EMBEDDING_MODEL_NAME` (must match Vectorizer), `CHROMA_DB_PATH`, `TOP_K` |

### Service 6: Summarizer

| Aspect | Detail |
|---|---|
| **Purpose** | Sends question + context to LLM, caches + publishes result |
| **Input Queue** | `to_summarize` |
| **Output Queue** | `ai_response` |
| **Tech** | Python, `openai` or `httpx` (for any LLM API), `redis-py`, `pika` |
| **Message In** | `{unique_id, question, chunks, datetime}` |
| **LLM Call** | Sends prompt: `"Answer the question based on context. Context: {chunks}. Question: {question}"` |
| **Post-Processing** | On success: store in Redis (key=`{question_hash}`, value=`response_json`, TTL=configurable). Publish to `ai_response` queue. On failure: publish error message. |
| **Config** | `LLM_API_URL`, `LLM_API_KEY`, `LLM_MODEL`, `REDIS_*`, `CACHE_TTL_SECONDS` |

### Shared Components (`shared/`)

- **`message_models.py`**: Pydantic models for all queue message schemas (ensures type safety across services)
- **`rabbitmq.py`**: Base RabbitMQ consumer/publisher class with reconnection logic, heartbeat, dead-letter setup
- **`logging.py`**: Structured JSON logging setup for all services

---

## 5. Queue Summary

| Queue Name | Publisher | Consumer(s) | Message Content |
|---|---|---|---|
| `new_file` | File Monitor | Text Extractor | path, name, created_date, file_size |
| `chunks-to-process` | Text Extractor | Vectorizer | chunk_id, chunk_text, file_name, description, original_path, chunk_index |
| `user_questions` | API Gateway | Question Processor | user_id, datetime, question, unique_id |
| `to_summarize` | Question Processor | Summarizer | unique_id, question, chunks, datetime |
| `ai_response` | Summarizer | (API Gateway polls or push) | user_id, unique_id, datetime, question, chunks, response |

---

## 6. Required Tools & Installation Guide

### System Dependencies

| Tool | Purpose | Installation |
|---|---|---|
| **Python 3.11+** | Runtime for all services | `brew install python@3.11` (macOS), `apt install python3.11` (Linux) |
| **Docker** | Run RabbitMQ, Redis, and ChromaDB | `brew install --cask docker` (macOS) |
| **RabbitMQ** | Message broker | `docker run -d --name rabbitmq -p 5672:5672 -p 15672:15672 rabbitmq:4-management` |
| **Redis** | Cache layer | `docker run -d --name redis -p 6379:6379 redis:7-alpine` |
| **ChromaDB** | Vector database | `docker run -d --name chromadb -p 8000:8000 chromadb/chroma:latest` (server mode) — or use `PersistentClient` for on-disk storage with no server needed |
| **Tesseract** | OCR for images (Text Extractor) | `brew install tesseract` (macOS), `apt install tesseract-ocr` (Linux) |
| **Poppler** | PDF rendering dependency | `brew install poppler` (macOS, for pdf2image if needed) |

### Python Dependencies (`requirements.txt`)

```
fastapi==0.115.0
uvicorn[standard]==0.30.6
pydantic==2.9.2
pika==1.3.2
redis==5.2.0
watchdog==5.0.3
sentence-transformers==3.1.1
chromadb==0.5.5
PyMuPDF==1.24.12
Pillow==11.0.0
pytesseract==0.3.13
openai==1.51.0
python-dotenv==1.0.1
uuid7==0.1.0
httpx==0.27.2
```

### docker-compose.yml (infrastructure)

```yaml
version: "3.9"
services:
  rabbitmq:
    image: rabbitmq:4-management
    ports: ["5672:5672", "15672:15672"]

  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]

  chromadb:
    image: chromadb/chroma:latest
    ports: ["8000:8000"]
    volumes:
      - ./chroma-data:/data
```

### Start All Infrastructure

```bash
docker compose up -d rabbitmq redis chromadb
```

---

## 7. Suggested Development Order (5 Phases)

| Phase | Tasks | Why First |
|---|---|---|
| **Phase 1** | Project scaffolding, `docker-compose.yml`, shared message models, RabbitMQ base class, `.env` | Foundation all services depend on |
| **Phase 2** | Text Extractor + Chunker (standalone, test with manual file drops) | Core ingestion; testable in isolation |
| **Phase 3** | Vectorizer + ChromaDB integration | Completes ingestion pipeline |
| **Phase 4** | File Monitor + integration test of full ingestion pipeline | Ties ingestion together |
| **Phase 5** | API Gateway + Question Processor + Summarizer (full query pipeline) | Remaining services, all at once since they're interdependent |

---

## 8. Future Enhancements (Not in First Build)

### 8A. A/B Testing Pipeline for Retrieval Quality

The goal is to answer: *"Does retrieval strategy B return better context chunks than strategy A?"*

#### Three-Layer Architecture

```
                     ┌──────────────────┐
                     │   Traffic Split   │
                     │   (Feature Flag)  │
                     └──────┬───────────┘
                            │
                    ┌───────┴────────┐
                    │  Experiment A   │  vs  │  Experiment B  │
                    │ (baseline)      │      │ (variant)      │
                    │ top_k=5,        │      │ top_k=3,       │
                    │ MiniLM          │      │ BGE-large,     │
                    │ cosine sim      │      │ re-ranker      │
                    └────────────────┘      └────────────────┘
                            │                        │
                    ┌───────┴────────────────────────┘
                    │         Telemetry Collector
                    │  (question, experiment_id, chunks,
                    │   latency, user_feedback)
                    └────────────────┬────────────────┘
                                     ▼
                             Evaluation Pipeline
                         (offline metrics + online metrics)
```

#### Offline Evaluation (before live A/B test)

Create a **golden test set**:
```python
[
    {
        "question": "What is the capital of France?",
        "ground_truth_chunks": ["Paris is the capital of France..."],
        "relevant_docs": ["doc_id_123"]
    },
    ...
]
```

Evaluate any retrieval config against this set:

| Metric | What it measures | Formula |
|---|---|---|
| **Recall@k** | Did we retrieve the right chunk at all? | relevant_retrieved / total_relevant |
| **MRR** | How high was the first correct result? | 1 / rank_of_first_relevant |
| **NDCG@k** | How well-ranked are all relevant results? | Discounted cumulative gain |

**Implementation**: CLI script `tests/evaluate_retrieval.py` that takes a config file and returns these metrics.

#### Online A/B Testing (live traffic split)

**Experiment Config** (stored in Redis):
```json
{
    "experiment_id": "exp_003",
    "traffic_percentage": 10,
    "variants": {
        "control": {"top_k": 5, "model": "all-MiniLM-L6-v2", "rerank": false},
        "treatment": {"top_k": 10, "model": "BAAI/bge-large-en-v1.5", "rerank": true}
    }
}
```

**Traffic split in Question Processor**:
- Check experiment config in Redis
- Hash `user_id` → assign to control or treatment (deterministic)
- Use variant's retrieval config
- Emit telemetry event: `{unique_id, experiment_id, variant, question, retrieved_chunks, latency, timestamp}`

**Telemetry collection**: Events published to a dedicated RabbitMQ queue `retrieval_telemetry`, consumed by an evaluation service that writes results to local SQLite/DuckDB.

#### Evaluation Metrics (online)

| Metric | Data Source | What it tells you |
|---|---|---|
| **Answer relevance score** | LLM-as-judge: ask summarizer LLM "rate relevance of context on 1-5" | Quality of retrieved context |
| **User thumbs up/down** | `POST /feedback {unique_id, rating}` endpoint | Real user satisfaction |
| **Follow-up rate** | % of conversations with 2+ questions | Engagement proxy |
| **Response latency** | Telemetry data | Speed trade-off |
| **Cache hit rate** | Redis stats | Are we retrieving good enough chunks to cache? |

#### LLM-as-Judge (automated quality scoring)

After summarization, send a second lightweight LLM call:
```
Prompt: "Rate how well the retrieved context supports answering the question
         on a scale of 1-5. Context: {chunks} Question: {question}
         Answer: {response} Score:"
```

#### New Service: Retrieval Evaluator

```
services/
└── retrieval_evaluator/
    ├── __init__.py
    ├── main.py                # Consumes retrieval_telemetry queue
    ├── experiment_config.py   # Reads/writes experiment configs from Redis
    ├── metrics.py             # Computes recall, MRR, NDCG
    ├── llm_judge.py           # Optional: ask LLM to rate relevance
    └── reporter.py            # Generates comparison reports
```

#### New Queues

| Queue Name | Publisher | Consumer | Message Content |
|---|---|---|---|
| `retrieval_telemetry` | Question Processor | Retrieval Evaluator | unique_id, experiment_id, variant, question, chunks, latency, timestamp |

#### New API Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /admin/experiment` | Create/update experiment config |
| `GET /admin/experiment/{id}/results` | Get comparison report |

#### Development Order (for this enhancement)

| Step | What to build |
|---|---|
| 1 | Create golden test dataset (50-100 QA pairs with known relevant chunks) |
| 2 | Build `evaluate_retrieval.py` for offline comparison of two configs |
| 3 | Add telemetry emission to Question Processor |
| 4 | Build Retrieval Evaluator service |
| 5 | Add LLM-as-judge call in Summarizer (feature-flagged) |
| 6 | Build reporter for side-by-side comparison |
| 7 | Add user feedback endpoint (`POST /feedback`) |

#### Simplified Minimum Viable Version

If you want the bare minimum (no extra service):
1. Store experiment config in `question_processor/config.py` as a hardcoded dict
2. Publish telemetry to `ai_response` queue (extend schema with `experiment_id`, `variant`, `latency`)
3. Summarizer writes a side-by-side report to a file once a day
4. Manually compare the reports
