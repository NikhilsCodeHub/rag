from unittest.mock import MagicMock, patch

from shared import RetrievedChunk
from services.question_processor.vector_search import VectorSearch

SAMPLE_DOC = "The capital of France is Paris."


def _fake_collection():
    collection = MagicMock()
    collection.query.return_value = {
        "documents": [[SAMPLE_DOC]],
        "metadatas": [[{"file_name": "qa_demo.pdf", "original_path": "/inbox/qa_demo.pdf"}]],
        "distances": [[0.0]],
    }
    return collection


def test_query_maps_results_to_retrieved_chunks():
    fake_client = MagicMock()
    fake_client.get_or_create_collection.return_value = _fake_collection()

    with patch("services.question_processor.vector_search.chromadb.PersistentClient", return_value=fake_client):
        search = VectorSearch(top_k=1)
        chunks = search.query([0.1, 0.2, 0.3])

    assert len(chunks) == 1
    chunk = chunks[0]
    assert isinstance(chunk, RetrievedChunk)
    assert chunk.text == SAMPLE_DOC
    assert chunk.file_name == "qa_demo.pdf"
    assert chunk.original_path == "/inbox/qa_demo.pdf"
    # distance 0.0 on normalized vectors => cosine similarity 1.0
    assert chunk.score == 1.0


def test_query_uses_top_k():
    fake_client = MagicMock()
    fake_client.get_or_create_collection.return_value = _fake_collection()

    with patch("services.question_processor.vector_search.chromadb.PersistentClient", return_value=fake_client):
        search = VectorSearch(top_k=5)
        search.query([0.1, 0.2, 0.3], top_k=3)

    fake_client.get_or_create_collection().query.assert_called_once()
    _, kwargs = fake_client.get_or_create_collection().query.call_args
    assert kwargs["n_results"] == 3
