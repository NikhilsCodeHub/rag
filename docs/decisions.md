# Architecture Decision Record — Comparative Analysis

## 1. Architecture: Your RAG vs Enterprise RAG

| Aspect | Enterprise RAG (Uber, Netflix, Databricks) | Your Architecture |
|---|---|---|
| **Orchestration** | Kubernetes (K8s + Helm) | Docker Compose |
| **Streaming** | Kafka (real-time, replayable) | RabbitMQ (adequate for this scale) |
| **Retrieval** | Multi-stage: hybrid search + re-ranking | Single-stage vector search |
| **Experimentation** | A/B testing pipeline for retrieval quality | Not present |
| **Observability** | Prometheus + Grafana + OpenTelemetry | Not included yet |
| **Indexing** | Data versioning, incremental, CDC-based | File watch + queues (good) |

**What you're doing right:**
- Decoupled ingestion & query pipelines via queues
- Semantic Redis cache to avoid redundant LLM calls
- Idempotent message design (unique_id) for safe retries
- Async polling pattern (POST returns id, GET retrieves) — correct for LLM latency

**Future additions (not needed now):**
- Dead-letter queues for failed messages
- Re-ranking stage (Cross-Encoder) between retrieval and LLM
- Health check + metrics endpoints per service
- **A/B testing pipeline for retrieval quality** — see [Future Enhancements in architecture.md](architecture.md#8a-ab-testing-pipeline-for-retrieval-quality)

## 2. Vector DB: ChromaDB vs Milvus

| Factor | ChromaDB | Milvus |
|---|---|---|
| **Deployment** | Embedded (in-process, no server) | Client-server (needs cluster/standalone) |
| **Setup effort** | `pip install chromadb`, ~5 lines of code | Docker Compose with etcd, minio, milvus — ~30 min |
| **Persistence** | On-disk files (PersistentClient) | External storage (minio/S3) |
| **Scale ceiling** | Single machine, ~1M vectors | Multi-node, billions of vectors |
| **API** | Simple Python-native API | gRPC + REST |
| **Filtering** | Basic metadata filtering | Advanced scalar + hybrid search |

**Recommendation:** Start with ChromaDB. Milvus adds 3 extra containers (standalone, etcd, minio) with no benefit at this scale. The abstraction in `vector_store.py` makes swapping trivial later.

## 3. Text Extraction: CLI Tools vs LLM

| Approach | Pros | Cons |
|---|---|---|
| **CLI tools (PyMuPDF + Tesseract)** | Fast (ms/page), free, deterministic, no API call | No layout understanding; poor with handwriting |
| **LLM (GPT-4V / Gemini)** | Understands tables, figures, handwriting, layout | ~$0.01–0.10/page, 3–10s latency, rate limits, output noise |

**Recommendation:** CLI tools for extraction, LLM for understanding (summarization step). This is the pattern used by Google SGE, Notion AI, and Glean. If you have many scanned PDFs with complex tables, add LLM as a fallback when Tesseract confidence is low.
