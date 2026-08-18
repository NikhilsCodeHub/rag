from collections import defaultdict
from datetime import datetime, timezone

import chromadb
import pika
from chromadb.config import Settings
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from shared import Queues, get_logger
from services.api_gateway.config import Config

log = get_logger("api_gateway")

router = APIRouter()

# Main queues plus their dead-letter queues, for the queue-depth panel.
_ALL_QUEUES = [
    Queues.NEW_FILE,
    Queues.CHUNKS_TO_PROCESS,
    Queues.USER_QUESTIONS,
    Queues.TO_SUMMARIZE,
    Queues.AI_RESPONSE,
    f"{Queues.NEW_FILE}.dlq",
    f"{Queues.CHUNKS_TO_PROCESS}.dlq",
    f"{Queues.USER_QUESTIONS}.dlq",
    f"{Queues.TO_SUMMARIZE}.dlq",
    f"{Queues.AI_RESPONSE}.dlq",
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _chroma_collection(config: Config):
    client = chromadb.PersistentClient(
        path=config.CHROMA_DB_PATH,
        settings=Settings(anonymized_telemetry=False),
    )
    return client.get_or_create_collection(name=config.COLLECTION_NAME)


def _document_stats(config: Config) -> tuple[int, list[dict]]:
    # Aggregate per-file totals from the chunk metadata the vectorizer writes.
    collection = _chroma_collection(config)
    total_records = collection.count()
    if total_records == 0:
        return 0, []
    result = collection.get(limit=total_records, include=["metadatas"])
    by_file: dict[str, dict] = {}
    for meta in result.get("metadatas") or []:
        if not meta:
            continue
        name = meta.get("file_name", "unknown")
        entry = by_file.setdefault(
            name,
            {
                "file_name": name,
                "original_path": meta.get("original_path", ""),
                "file_size": meta.get("file_size", 0),
                "embedded_at": meta.get("embedded_at", ""),
                "chunk_count": 0,
            },
        )
        entry["chunk_count"] += 1
        # First chunk seen for a file carries the size/date (all share them).
        if not entry["file_size"] and meta.get("file_size"):
            entry["file_size"] = meta["file_size"]
        if not entry["embedded_at"] and meta.get("embedded_at"):
            entry["embedded_at"] = meta["embedded_at"]
    documents = sorted(by_file.values(), key=lambda d: d["file_name"].lower())
    return total_records, documents


def _queue_depths(config: Config) -> dict[str, int | str]:
    # Passive queue declares report message counts without consuming anything.
    depths: dict[str, int | str] = {}
    try:
        connection = pika.BlockingConnection(
            pika.ConnectionParameters(
                host=config.RABBITMQ_HOST,
                port=config.RABBITMQ_PORT,
                virtual_host=config.RABBITMQ_VHOST,
                credentials=pika.PlainCredentials(config.RABBITMQ_USER, config.RABBITMQ_PASSWORD),
                socket_timeout=5,
            )
        )
        try:
            channel = connection.channel()
            for queue in _ALL_QUEUES:
                try:
                    count = channel.queue_declare(queue=queue, passive=True).method.message_count
                    depths[queue] = count
                except pika.exceptions.ChannelClosedByBroker:
                    depths[queue] = "missing"
                    channel = connection.channel()
        finally:
            connection.close()
    except Exception as exc:  # Broker unreachable: report rather than fail the page.
        log.warning("Failed to query queue depths: %s", exc)
        for queue in _ALL_QUEUES:
            depths[queue] = "n/a"
    return depths


def _svg_bars(weekly: list[dict]) -> str:
    # Minimal dependency-free bar chart rendered server-side as inline SVG.
    width, height, pad = 560, 160, 8
    if not weekly:
        return f'<div class="empty">No data yet.</div>'
    max_count = max((w["count"] for w in weekly), default=1) or 1
    bar_w = (width - 2 * pad) / len(weekly)
    parts = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" aria-label="Weekly questions">']
    for i, week in enumerate(weekly):
        x = pad + i * bar_w
        h = (week["count"] / max_count) * (height - 40)
        y = height - pad - h
        parts.append(
            f'<rect x="{x + 2:.1f}" y="{y:.1f}" width="{bar_w - 4:.1f}" '
            f'height="{h:.1f}" rx="3" fill="#4f8cff"/>'
        )
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{height - pad + 14}" '
            f'text-anchor="middle" class="tick">{week["count"]}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _human_size(size: int) -> str:
    if not size:
        return "-"
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request) -> str:
    state = request.app.state
    config: Config = state.config
    metrics = state.metrics

    total_records, documents = _document_stats(config)
    doc_count = len(documents)
    total_chunks = sum(d["chunk_count"] for d in documents)
    questions_total = metrics.count()
    questions_completed = metrics.count("completed")
    weekly = metrics.weekly_counts()
    recent = metrics.recent_questions(20)
    depths = _queue_depths(config)

    rows = "".join(
        f"<tr><td class='mono'>{d['file_name']}</td>"
        f"<td>{_human_size(d['file_size'])}</td>"
        f"<td>{d['chunk_count']}</td>"
        f"<td>{d['embedded_at'].replace('T', ' ')[:16] if d['embedded_at'] else '-'}</td></tr>"
        for d in documents
    )
    question_rows = "".join(
        f"<tr><td>{q['asked_at'].replace('T', ' ')[:16]}</td>"
        f"<td class='mono'>{q['user_id']}</td>"
        f"<td class='q'>{q['question'][:80]}</td>"
        f"<td><span class='pill {"ok" if q["status"] == "completed" else "wait"}'>"
        f"{q["status"]}</span></td></tr>"
        for q in recent
    )
    queue_rows = "".join(
        f"<tr><td class='mono'>{name}</td><td>{depth}</td></tr>"
        for name, depth in depths.items()
    )
    main_queues = {name: depth for name, depth in depths.items() if not name.endswith(".dlq")}
    dlq_total = sum(
        depth for name, depth in depths.items()
        if name.endswith(".dlq") and isinstance(depth, int)
    )

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RAG Dashboard</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, "Segoe UI", Roboto, sans-serif;
         background: #0f1419; color: #e6e6e6; }}
  header {{ padding: 20px 28px; border-bottom: 1px solid #232a33;
           display: flex; align-items: baseline; gap: 16px; }}
  header h1 {{ margin: 0; font-size: 20px; }}
  header .sub {{ color: #8b949e; font-size: 13px; }}
  main {{ padding: 24px 28px; max-width: 1100px; margin: 0 auto; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
           gap: 14px; margin-bottom: 24px; }}
  .card {{ background: #161c24; border: 1px solid #232a33; border-radius: 10px;
          padding: 16px; }}
  .card .label {{ color: #8b949e; font-size: 12px; text-transform: uppercase;
                 letter-spacing: .05em; }}
  .card .value {{ font-size: 26px; font-weight: 600; margin-top: 6px; }}
  .panel {{ background: #161c24; border: 1px solid #232a33; border-radius: 10px;
           padding: 18px; margin-bottom: 24px; }}
  .panel h2 {{ margin: 0 0 12px; font-size: 15px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #1f2630; }}
  th {{ color: #8b949e; font-weight: 500; font-size: 11px;
       text-transform: uppercase; letter-spacing: .05em; }}
  .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }}
  .q {{ max-width: 340px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .pill {{ padding: 2px 8px; border-radius: 999px; font-size: 11px; }}
  .ok {{ background: #123524; color: #4ade80; }}
  .wait {{ background: #3b2f0a; color: #fbbf24; }}
  .chart {{ width: 100%; height: auto; }}
  .tick {{ fill: #8b949e; font-size: 11px; }}
  .empty {{ color: #8b949e; font-size: 13px; padding: 12px 0; }}
  .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }}
  @media (max-width: 800px) {{ .grid2 {{ grid-template-columns: 1fr; }} }}
</style></head>
<body>
<header><h1>RAG Pipeline Dashboard</h1>
<span class="sub">Generated {_now().replace('T', ' ')[:19]} UTC</span></header>
<main>
  <div class="cards">
    <div class="card"><div class="label">Documents embedded</div>
      <div class="value">{doc_count}</div></div>
    <div class="card"><div class="label">Vector records</div>
      <div class="value">{total_records}</div></div>
    <div class="card"><div class="label">Questions asked</div>
      <div class="value">{questions_total}</div></div>
    <div class="card"><div class="label">Questions answered</div>
      <div class="value">{questions_completed}</div></div>
    <div class="card"><div class="label">Main queue depth</div>
      <div class="value">{sum(d for d in main_queues.values() if isinstance(d, int))}</div></div>
    <div class="card"><div class="label">Dead-letter total</div>
      <div class="value">{dlq_total}</div></div>
  </div>

  <div class="grid2">
    <div class="panel"><h2>Weekly questions</h2>
      {_svg_bars(weekly)}
    </div>
    <div class="panel"><h2>Queue depths</h2>
      <table><thead><tr><th>Queue</th><th>Messages</th></tr></thead>
      <tbody>{queue_rows}</tbody></table>
    </div>
  </div>

  <div class="panel"><h2>Documents embedded ({doc_count})</h2>
    <table><thead><tr><th>File name</th><th>Size</th><th>Chunks</th>
      <th>Embedded at (UTC)</th></tr></thead>
    <tbody>{rows}</tbody></table>
  </div>

  <div class="panel"><h2>Recent questions ({len(recent)})</h2>
    <table><thead><tr><th>Asked at (UTC)</th><th>User</th><th>Question</th>
      <th>Status</th></tr></thead>
    <tbody>{question_rows}</tbody></table>
  </div>
</main></body></html>"""