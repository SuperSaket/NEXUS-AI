"""Unit tests for Phase 2 Gemini embeddings and Supabase pgvector store.

Uses mocked Gemini and Supabase clients strictly — zero live API calls, zero
network access, zero real credentials, and zero changes to existing storage.

Run from repository root:
    backend\\.venv\\Scripts\\python.exe -m unittest backend/tests/test_phase2_gemini_pgvector.py -v
"""

import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings
from app.db.pgvector_store import (
    MATCH_RPC,
    STORAGE_BYTES_RPC,
    PgVectorStoreError,
    add_document_chunks,
    count_document_chunks,
    delete_document_chunks,
    get_document_chunks,
    get_first_page_chunk,
    get_vector_storage_bytes,
    list_indexed_documents,
    replace_document_chunks,
    search_similar_chunks,
)
from app.ingestion.chunker import chunk_document_pages
from app.vectorstore.gemini_embeddings import (
    GeminiEmbeddingAuthError,
    GeminiEmbeddingConfigError,
    GeminiEmbeddingError,
    GeminiEmbeddingQuotaError,
    generate_gemini_embedding,
    generate_gemini_embeddings,
    generate_gemini_query_embedding,
)

DOC_1 = "11111111-1111-1111-1111-111111111111"
DOC_2 = "22222222-2222-2222-2222-222222222222"


def _unit_vec(seed: float = 1.0, dim: int = 768):
    raw = [seed + (i % 7) * 0.1 for i in range(dim)]
    norm = math.sqrt(sum(v * v for v in raw))
    return [v / norm for v in raw]


def _make_fake_gemini_response(vectors):
    return SimpleNamespace(
        embeddings=[SimpleNamespace(values=vec) for vec in vectors]
    )


def _make_query_chain(data=None, count=None):
    chain = MagicMock()
    for method in ("upsert", "delete", "select", "eq", "in_", "order", "limit"):
        getattr(chain, method).return_value = chain
    chain.execute.return_value = SimpleNamespace(data=data if data is not None else [], count=count)
    return chain


def _make_fake_supabase(table_chain=None, rpc_data=None):
    client = MagicMock()
    client.table.return_value = table_chain or _make_query_chain()
    rpc_chain = MagicMock()
    rpc_chain.execute.return_value = SimpleNamespace(data=rpc_data)
    client.rpc.return_value = rpc_chain
    return client, rpc_chain


class TestGeminiEmbeddings(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = Settings(
            gemini_api_key="fake-gemini-key-secret",
            gemini_embedding_model="gemini-embedding-001",
            embedding_dimensions=768,
        )

    def test_single_and_query_embedding_are_768d_and_normalized(self) -> None:
        mock_client = MagicMock()
        # Deliberately unnormalized vector (length != 1.0)
        unnormalized = [2.0] * 768
        mock_client.models.embed_content.return_value = _make_fake_gemini_response(
            [unnormalized]
        )

        with patch("app.vectorstore.gemini_embeddings.settings", self.cfg):
            doc_vec = generate_gemini_embedding("Hello document", client=mock_client)
            q_vec = generate_gemini_query_embedding("Hello query", client=mock_client)

        self.assertEqual(len(doc_vec), 768)
        self.assertEqual(len(q_vec), 768)
        self.assertAlmostEqual(math.sqrt(sum(v * v for v in doc_vec)), 1.0, places=6)
        self.assertAlmostEqual(math.sqrt(sum(v * v for v in q_vec)), 1.0, places=6)

        calls = mock_client.models.embed_content.call_args_list
        self.assertEqual(calls[0].kwargs["model"], "gemini-embedding-001")
        self.assertEqual(calls[0].kwargs["config"].task_type, "RETRIEVAL_DOCUMENT")
        self.assertEqual(calls[0].kwargs["config"].output_dimensionality, 768)
        self.assertEqual(calls[1].kwargs["config"].task_type, "RETRIEVAL_QUERY")
        self.assertEqual(calls[1].kwargs["config"].output_dimensionality, 768)

    def test_batch_embedding_splits_batches_and_preserves_order(self) -> None:
        mock_client = MagicMock()
        mock_client.models.embed_content.side_effect = [
            _make_fake_gemini_response([[1.0] * 768, [2.0] * 768]),
            _make_fake_gemini_response([[3.0] * 768]),
        ]
        with patch("app.vectorstore.gemini_embeddings.settings", self.cfg):
            vectors = generate_gemini_embeddings(
                ["chunk one", "chunk two", "chunk three"],
                batch_size=2,
                client=mock_client,
            )

        self.assertEqual(len(vectors), 3)
        self.assertEqual(mock_client.models.embed_content.call_count, 2)
        self.assertTrue(all(len(v) == 768 for v in vectors))

    def test_validation_rejects_empty_and_wrong_dimension(self) -> None:
        mock_client = MagicMock()
        with patch("app.vectorstore.gemini_embeddings.settings", self.cfg):
            self.assertEqual(generate_gemini_embeddings([], client=mock_client), [])
            with self.assertRaises(ValueError):
                generate_gemini_embedding("   ", client=mock_client)
            with self.assertRaises(ValueError):
                generate_gemini_query_embedding("", client=mock_client)
            with self.assertRaises(ValueError):
                generate_gemini_embeddings(["ok", "   "], client=mock_client)

            mock_client.models.embed_content.return_value = _make_fake_gemini_response(
                [[0.5] * 384]  # Wrong dim (384 instead of 768)
            )
            with self.assertRaises(GeminiEmbeddingError):
                generate_gemini_embedding("dimension check", client=mock_client)

    def test_retry_on_rate_limit_succeeds(self) -> None:
        class Fake429Error(Exception):
            code = 429

        mock_client = MagicMock()
        mock_client.models.embed_content.side_effect = [
            Fake429Error("RESOURCE_EXHAUSTED"),
            _make_fake_gemini_response([[1.0] * 768]),
        ]
        sleeps = []

        with patch("app.vectorstore.gemini_embeddings.settings", self.cfg):
            vec = generate_gemini_embedding(
                "retry test",
                max_retries=2,
                base_delay=0.5,
                sleep_fn=sleeps.append,
                client=mock_client,
            )

        self.assertEqual(len(vec), 768)
        self.assertEqual(mock_client.models.embed_content.call_count, 2)
        self.assertEqual(sleeps, [0.5])

    def test_exhausted_quota_and_auth_errors_are_scrubbed(self) -> None:
        class Fake429Error(Exception):
            code = 429

        class Fake401Error(Exception):
            code = 401

        mock_client = MagicMock()
        mock_client.models.embed_content.side_effect = Fake429Error(
            "quota exceeded fake-gemini-key-secret"
        )
        with patch("app.vectorstore.gemini_embeddings.settings", self.cfg):
            with self.assertRaises(GeminiEmbeddingQuotaError) as ctx:
                generate_gemini_embedding(
                    "quota test",
                    max_retries=1,
                    sleep_fn=lambda _: None,
                    client=mock_client,
                )
        self.assertNotIn("fake-gemini-key-secret", str(ctx.exception))

        mock_client.models.embed_content.reset_mock()
        mock_client.models.embed_content.side_effect = Fake401Error(
            "API_KEY_INVALID fake-gemini-key-secret"
        )
        with patch("app.vectorstore.gemini_embeddings.settings", self.cfg):
            with self.assertRaises(GeminiEmbeddingAuthError) as ctx2:
                generate_gemini_embedding("auth test", client=mock_client)
        self.assertEqual(mock_client.models.embed_content.call_count, 1)
        self.assertNotIn("fake-gemini-key-secret", str(ctx2.exception))

    def test_missing_api_key_raises_config_error(self) -> None:
        empty_cfg = Settings(gemini_api_key="")
        with patch("app.vectorstore.gemini_embeddings.settings", empty_cfg), patch(
            "app.services.llm_service.settings", empty_cfg
        ):
            with self.assertRaises(GeminiEmbeddingConfigError):
                generate_gemini_query_embedding("hello")


class TestPgVectorStore(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="fake-service-role-secret",
            embedding_dimensions=768,
        )

    def test_add_preserves_metadata_and_chunker_compatibility(self) -> None:
        # Verify production 800/120 chunker output feeds directly into pgvector_store
        pages = [
            {"page_number": 1, "text": " ".join(f"word{i}" for i in range(900))},
        ]
        chunks = chunk_document_pages(
            pages=pages,
            document_id=DOC_1,
            filename="ASSIGNMENT.pdf",
            chunk_size=800,
            chunk_overlap=120,
        )
        self.assertEqual(len(chunks), 2)
        embs = [_unit_vec(1.0), _unit_vec(2.0)]

        chain = _make_query_chain(data=[])
        client, _ = _make_fake_supabase(table_chain=chain)

        with patch("app.db.pgvector_store.settings", self.cfg):
            inserted = add_document_chunks(chunks, embs, client=client, batch_size=1)

        self.assertEqual(inserted, 2)
        client.table.assert_called_with("document_chunks")
        self.assertEqual(chain.upsert.call_count, 2)

        first_row = chain.upsert.call_args_list[0].args[0][0]
        self.assertEqual(first_row["document_id"], DOC_1)
        self.assertEqual(first_row["filename"], "ASSIGNMENT.pdf")
        self.assertEqual(first_row["page_number"], 1)
        self.assertEqual(first_row["chunk_index"], 0)
        self.assertEqual(first_row["word_count"], 800)
        self.assertEqual(first_row["char_count"], len(chunks[0]["text"]))
        self.assertEqual(first_row["content"], chunks[0]["text"])
        self.assertEqual(len(first_row["embedding"]), 768)

    def test_add_rejects_mismatched_counts_and_wrong_dim(self) -> None:
        client, _ = _make_fake_supabase()
        chunk = {
            "chunk_id": f"{DOC_1}-p1-c0",
            "text": "Sample text",
            "metadata": {"document_id": DOC_1, "filename": "a.pdf", "page_number": 1},
        }
        with patch("app.db.pgvector_store.settings", self.cfg):
            with self.assertRaises(ValueError):
                add_document_chunks([chunk], [], client=client)
            with self.assertRaises(ValueError):
                add_document_chunks([chunk], [[0.1] * 384], client=client)

    def test_delete_and_replace_document_chunks(self) -> None:
        chain = _make_query_chain(data=[{"chunk_id": f"{DOC_1}-p1-c0"}])
        client, _ = _make_fake_supabase(table_chain=chain)

        with patch("app.db.pgvector_store.settings", self.cfg):
            deleted = delete_document_chunks(DOC_1, client=client)
            replaced = replace_document_chunks(
                DOC_1,
                [
                    {
                        "chunk_id": f"{DOC_1}-p1-c0",
                        "text": "Updated chunk",
                        "metadata": {
                            "document_id": DOC_1,
                            "filename": "a.pdf",
                            "page_number": 1,
                            "chunk_index": 0,
                            "word_count": 2,
                            "char_count": 13,
                        },
                    }
                ],
                [_unit_vec(1.0)],
                client=client,
            )

        self.assertEqual(deleted, 1)
        self.assertEqual(replaced, 1)
        chain.delete.assert_called()
        chain.upsert.assert_called_once()

    def test_count_and_list_and_inspect_helpers(self) -> None:
        count_chain = _make_query_chain(data=[], count=12)
        count_client, _ = _make_fake_supabase(table_chain=count_chain)
        with patch("app.db.pgvector_store.settings", self.cfg):
            self.assertEqual(
                count_document_chunks(document_ids=[DOC_1, DOC_2], client=count_client),
                12,
            )
        count_chain.in_.assert_called_once_with("document_id", [DOC_1, DOC_2])

        list_chain = _make_query_chain(
            data=[
                {"document_id": DOC_1, "filename": "ASSIGNMENT.pdf"},
                {"document_id": DOC_1, "filename": "ASSIGNMENT.pdf"},
                {"document_id": DOC_2, "filename": "cn2.2.pdf"},
            ]
        )
        list_client, _ = _make_fake_supabase(table_chain=list_chain)
        with patch("app.db.pgvector_store.settings", self.cfg):
            docs = list_indexed_documents(client=list_client)
        self.assertEqual(
            docs,
            [
                {"document_id": DOC_1, "filename": "ASSIGNMENT.pdf"},
                {"document_id": DOC_2, "filename": "cn2.2.pdf"},
            ],
        )

        inspect_chain = _make_query_chain(
            data=[
                {
                    "chunk_id": f"{DOC_1}-p1-c0",
                    "document_id": DOC_1,
                    "filename": "ASSIGNMENT.pdf",
                    "page_number": 1,
                    "chunk_index": 0,
                    "word_count": 42,
                    "char_count": 337,
                }
            ]
        )
        inspect_client, _ = _make_fake_supabase(table_chain=inspect_chain)
        with patch("app.db.pgvector_store.settings", self.cfg):
            info = get_document_chunks(DOC_1, client=inspect_client)
        self.assertEqual(info["ids"], [f"{DOC_1}-p1-c0"])
        self.assertEqual(info["metadatas"][0]["page_number"], 1)

    def test_first_page_chunk_parses_stringified_pgvector(self) -> None:
        vec = _unit_vec(1.5)
        chain = _make_query_chain(
            data=[
                {
                    "chunk_id": f"{DOC_1}-p1-c0",
                    "document_id": DOC_1,
                    "filename": "ASSIGNMENT.pdf",
                    "page_number": 1,
                    "chunk_index": 0,
                    "word_count": 42,
                    "char_count": 337,
                    "content": "Overview page",
                    "embedding": "[" + ",".join(f"{x:.6f}" for x in vec) + "]",
                }
            ]
        )
        client, _ = _make_fake_supabase(table_chain=chain)
        with patch("app.db.pgvector_store.settings", self.cfg):
            match = get_first_page_chunk(DOC_1, query_embedding=vec, client=client)

        self.assertIsNotNone(match)
        self.assertEqual(match["text"], "Overview page")
        self.assertAlmostEqual(match["score"], 1.0, places=3)
        self.assertAlmostEqual(match["distance"], 0.0, places=3)

    def test_search_calls_match_document_chunks_rpc_with_exact_params(self) -> None:
        query_vec = _unit_vec(1.0)
        rpc_rows = [
            {
                "chunk_id": f"{DOC_1}-p12-c11",
                "document_id": DOC_1,
                "filename": "ASSIGNMENT.pdf",
                "page_number": 12,
                "chunk_index": 11,
                "word_count": 27,
                "char_count": 234,
                "content": "Overleaf project link",
                "similarity": 0.8123,
            }
        ]
        client, _ = _make_fake_supabase(rpc_data=rpc_rows)

        with patch("app.db.pgvector_store.settings", self.cfg):
            matches = search_similar_chunks(
                query_embedding=query_vec,
                top_k=5,
                document_ids=[DOC_1],
                client=client,
            )

        client.rpc.assert_called_once_with(
            MATCH_RPC,
            {
                "query_embedding": query_vec,
                "match_count": 5,
                "filter_document_ids": [DOC_1],
                "filter_owner_id": None,
            },
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["chunk_id"], f"{DOC_1}-p12-c11")
        self.assertEqual(matches[0]["text"], "Overleaf project link")
        self.assertEqual(matches[0]["metadata"]["page_number"], 12)
        self.assertAlmostEqual(matches[0]["score"], 0.8123, places=4)
        self.assertAlmostEqual(matches[0]["distance"], 0.1877, places=4)

    def test_get_vector_storage_bytes_and_secret_scrubbing(self) -> None:
        client, _ = _make_fake_supabase(rpc_data=40960)
        with patch("app.db.pgvector_store.settings", self.cfg):
            self.assertEqual(get_vector_storage_bytes(client=client), 40960)
        client.rpc.assert_called_once_with(STORAGE_BYTES_RPC, {})

        bad_client = MagicMock()
        bad_client.rpc.side_effect = RuntimeError("fail fake-service-role-secret")
        with patch("app.db.pgvector_store.settings", self.cfg), patch(
            "app.db.supabase_client.settings", self.cfg
        ):
            with self.assertRaises(PgVectorStoreError) as ctx:
                search_similar_chunks(_unit_vec(1.0), top_k=3, client=bad_client)
        self.assertNotIn("fake-service-role-secret", str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
