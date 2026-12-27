"""Phase 3 integration tests for Supabase Storage, Gemini embeddings, and pgvector.

Tests the full backend service and FastAPI route integration under
`STORAGE_BACKEND=supabase` using mocks only — zero live Gemini calls, zero
network calls, zero real credentials, and zero touches to local PDFs/ChromaDB.

Run from repository root:
    backend\\.venv\\Scripts\\python.exe -m unittest backend/tests/test_phase3_integration.py -v
"""

import math
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import pymupdf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app

DOC_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
DOC_2 = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"


def _make_pdf_bytes(text: str = "Phase 3 Supabase RAG integration test document.") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _unit_vec(dim: int = 768):
    val = 1.0 / math.sqrt(dim)
    return [val] * dim


class TestPhase3SupabaseBackendIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.supa_cfg = Settings(
            storage_backend="supabase",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="fake-service-role-key",
            supabase_storage_bucket="nexus-pdfs",
            signed_url_ttl_seconds=300,
            gemini_api_key="fake-gemini-key",
            gemini_embedding_model="gemini-embedding-001",
            embedding_dimensions=768,
            min_relevance_score=0.55,
            max_upload_size_mb=1,
        )
        self.settings_patches = [
            patch("app.routes.health.settings", self.supa_cfg),
            patch("app.routes.documents.settings", self.supa_cfg),
            patch("app.routes.evaluation.settings", self.supa_cfg),
            patch("app.services.document_processing_service.settings", self.supa_cfg),
            patch("app.services.storage_provider.settings", self.supa_cfg),
            patch("app.services.chat_service.settings", self.supa_cfg),
            patch("app.storage.supabase_storage.settings", self.supa_cfg),
            patch("app.db.pgvector_store.settings", self.supa_cfg),
        ]
        for p in self.settings_patches:
            p.start()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        for p in self.settings_patches:
            p.stop()

    def test_health_reports_supabase_ready_without_local_dirs(self) -> None:
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["storage_ready"])
        self.assertTrue(body["gemini_configured"])
        self.assertNotIn("fake-service-role-key", str(body))
        self.assertNotIn("fake-gemini-key", str(body))

    def test_signed_upload_url_validation_and_creation(self) -> None:
        # Rejects non-PDF extension
        r_ext = self.client.post(
            "/api/documents/upload-url",
            json={"filename": "notes.txt", "size_bytes": 100, "content_type": "text/plain"},
        )
        self.assertEqual(r_ext.status_code, 400)

        # Rejects oversized PDF (> 1 MB test limit)
        r_big = self.client.post(
            "/api/documents/upload-url",
            json={
                "filename": "huge.pdf",
                "size_bytes": 2 * 1024 * 1024,
                "content_type": "application/pdf",
            },
        )
        self.assertEqual(r_big.status_code, 413)

        # Valid request creates pending_upload row & returns signed URL without leaking key
        created_rows = []
        with patch(
            "app.routes.documents.create_signed_upload_url",
            return_value={
                "signed_url": "https://example.supabase.co/upload/sign/nexus-pdfs/test.pdf?token=tok1",
                "token": "tok1",
                "path": "test.pdf",
                "bucket": "nexus-pdfs",
            },
        ) as mock_sign, patch(
            "app.routes.documents.create_document_record",
            side_effect=lambda rec: (created_rows.append(rec) or rec),
        ):
            r_ok = self.client.post(
                "/api/documents/upload-url",
                json={
                    "filename": "research paper.pdf",
                    "size_bytes": 4096,
                    "content_type": "application/pdf",
                },
            )

        self.assertEqual(r_ok.status_code, 201)
        data = r_ok.json()
        self.assertEqual(data["status"], "pending_upload")
        self.assertEqual(data["bucket"], "nexus-pdfs")
        self.assertEqual(data["expires_in"], 300)
        self.assertIn("token=tok1", data["signed_url"])
        self.assertNotIn("fake-service-role-key", str(data))
        self.assertEqual(len(created_rows), 1)
        self.assertEqual(created_rows[0]["status"], "pending_upload")
        mock_sign.assert_called_once()

    def test_signed_upload_url_blocked_in_local_mode(self) -> None:
        local_cfg = Settings(storage_backend="local")
        with patch("app.routes.documents.settings", local_cfg):
            r = self.client.post(
                "/api/documents/upload-url",
                json={"filename": "paper.pdf", "size_bytes": 100},
            )
        self.assertEqual(r.status_code, 503)

    def test_confirm_upload_valid_and_invalid_pdf_cleanup(self) -> None:
        sample_pdf = _make_pdf_bytes("Valid confirmed PDF")
        record = {
            "document_id": DOC_ID,
            "filename": "confirmed.pdf",
            "storage_path": f"{DOC_ID}.pdf",
            "size_bytes": len(sample_pdf),
            "status": "pending_upload",
        }

        with patch(
            "app.services.document_processing_service.get_document_record",
            return_value=record,
        ), patch(
            "app.routes.documents.download_pdf_bytes", return_value=sample_pdf
        ), patch(
            "app.routes.documents.update_document_record", return_value=record
        ) as mock_update:
            r_ok = self.client.post(f"/api/documents/{DOC_ID}/confirm")

        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.json()["status"], "uploaded")
        self.assertEqual(r_ok.json()["size_bytes"], len(sample_pdf))
        mock_update.assert_called_once()
        self.assertEqual(mock_update.call_args.args[1]["page_count"], 1)

        # Invalid bytes trigger immediate cleanup in Storage + DB
        with patch(
            "app.services.document_processing_service.get_document_record",
            return_value=record,
        ), patch(
            "app.routes.documents.download_pdf_bytes", return_value=b"not a pdf"
        ), patch("app.routes.documents.delete_pdf_object") as mock_del_obj, patch(
            "app.routes.documents.delete_document_record"
        ) as mock_del_row:
            r_bad = self.client.post(f"/api/documents/{DOC_ID}/confirm")

        self.assertEqual(r_bad.status_code, 400)
        mock_del_obj.assert_called_once_with(f"{DOC_ID}.pdf")
        mock_del_row.assert_called_once_with(DOC_ID, owner_id=None)

    def test_signed_file_preview_redirect_and_json(self) -> None:
        record = {
            "document_id": DOC_ID,
            "filename": "preview.pdf",
            "storage_path": f"{DOC_ID}.pdf",
            "status": "indexed",
        }
        signed = "https://example.supabase.co/object/sign/nexus-pdfs/preview.pdf?token=readtok"

        with patch(
            "app.services.document_processing_service.get_document_record",
            return_value=record,
        ), patch(
            "app.routes.documents.create_signed_download_url", return_value=signed
        ):
            r_redir = self.client.get(
                f"/api/documents/{DOC_ID}/file", follow_redirects=False
            )
            r_json = self.client.get(f"/api/documents/{DOC_ID}/file?format=json")

        self.assertEqual(r_redir.status_code, 307)
        self.assertEqual(r_redir.headers["location"], signed)
        self.assertIn("no-store", r_redir.headers.get("cache-control", ""))

        self.assertEqual(r_json.status_code, 200)
        self.assertEqual(r_json.json()["signed_url"], signed)
        self.assertEqual(r_json.json()["expires_in"], 300)

    def test_process_and_index_use_supabase_and_gemini_embeddings(self) -> None:
        sample_pdf = _make_pdf_bytes("Regression intercept beta zero equals baseline.")
        record = {
            "document_id": DOC_ID,
            "filename": "ASSIGNMENT.pdf",
            "storage_path": f"{DOC_ID}.pdf",
            "status": "uploaded",
        }
        updates = []

        with patch(
            "app.services.document_processing_service.get_document_record",
            return_value=record,
        ), patch(
            "app.services.document_processing_service.download_pdf_bytes",
            return_value=sample_pdf,
        ), patch(
            "app.services.document_processing_service.update_document_record",
            side_effect=lambda doc_id, upd, owner_id=None: updates.append((doc_id, upd)),
        ), patch(
            "app.services.storage_provider.gemini_embeddings.generate_gemini_embeddings",
            return_value=[_unit_vec()],
        ) as mock_embed, patch(
            "app.services.storage_provider.pgvector_store.replace_document_chunks",
            return_value=1,
        ) as mock_replace:
            r_proc = self.client.post(f"/api/documents/{DOC_ID}/process")
            r_idx = self.client.post(f"/api/documents/{DOC_ID}/index")

        self.assertEqual(r_proc.status_code, 200)
        self.assertEqual(r_proc.json()["chunk_size_words"], 800)
        self.assertEqual(r_proc.json()["chunk_overlap_words"], 120)
        self.assertEqual(r_proc.json()["total_chunks"], 1)

        self.assertEqual(r_idx.status_code, 200)
        self.assertEqual(r_idx.json()["indexing_status"], "indexed")
        self.assertEqual(r_idx.json()["indexed_chunks"], 1)
        self.assertIn("document_chunks", r_idx.json()["message"])
        mock_embed.assert_called_once()
        mock_replace.assert_called_once()
        self.assertTrue(any(u[1].get("status") == "indexed" for u in updates))

    def test_search_chat_threshold_evaluation_and_delete_in_supabase_mode(self) -> None:
        vec = _unit_vec()
        # 1. Semantic search routes through Gemini query embedding + pgvector_store
        with patch(
            "app.services.storage_provider.gemini_embeddings.generate_gemini_query_embedding",
            return_value=vec,
        ), patch(
            "app.services.storage_provider.pgvector_store.search_similar_chunks",
            return_value=[
                {
                    "chunk_id": f"{DOC_ID}-p8-c7",
                    "text": "Beta zero represents intercept.",
                    "distance": 0.25,
                    "score": 0.75,
                    "metadata": {
                        "document_id": DOC_ID,
                        "filename": "ASSIGNMENT.pdf",
                        "page_number": 8,
                        "chunk_index": 7,
                        "word_count": 5,
                        "char_count": 31,
                    },
                }
            ],
        ):
            r_search = self.client.post(
                "/api/search",
                json={"question": "What does beta zero represent?", "top_k": 3},
            )
        self.assertEqual(r_search.status_code, 200)
        self.assertEqual(r_search.json()["total_results"], 1)
        self.assertEqual(r_search.json()["results"][0]["page_number"], 8)

        # 2. Chat respects configurable MIN_RELEVANCE_SCORE (0.55 filters out 0.40!)
        with patch(
            "app.services.storage_provider.pgvector_store.count_document_chunks",
            return_value=12,
        ), patch(
            "app.services.storage_provider.pgvector_store.list_indexed_documents",
            return_value=[{"document_id": DOC_ID, "filename": "ASSIGNMENT.pdf"}],
        ), patch(
            "app.services.storage_provider.gemini_embeddings.generate_gemini_query_embedding",
            return_value=vec,
        ), patch(
            "app.services.storage_provider.pgvector_store.search_similar_chunks",
            return_value=[
                {
                    "chunk_id": f"{DOC_ID}-p1-c0",
                    "text": "Irrelevant text",
                    "distance": 0.60,
                    "score": 0.40,
                    "metadata": {
                        "document_id": DOC_ID,
                        "filename": "ASSIGNMENT.pdf",
                        "page_number": 1,
                    },
                }
            ],
        ), patch(
            "app.services.chat_service.gemini_service.generate_grounded_result"
        ) as mock_llm:
            r_chat = self.client.post(
                "/api/chat", json={"question": "Unrelated question"}
            )
        self.assertEqual(r_chat.status_code, 200)
        self.assertEqual(r_chat.json()["status"], "not_found")
        self.assertEqual(r_chat.json()["sources"], [])
        self.assertIn("0.55", r_chat.json()["note"])
        mock_llm.assert_not_called()

        # 3. Evaluation stats use Supabase metadata + get_vector_storage_bytes()
        with patch(
            "app.services.document_processing_service.list_document_records",
            return_value=[
                {
                    "document_id": DOC_ID,
                    "filename": "ASSIGNMENT.pdf",
                    "status": "indexed",
                    "page_count": 12,
                    "size_bytes": 1247246,
                }
            ],
        ), patch(
            "app.routes.evaluation.get_all_chunk_metadatas",
            return_value=[
                {"document_id": DOC_ID, "word_count": 100},
                {"document_id": DOC_ID, "word_count": 200},
            ],
        ), patch(
            "app.routes.evaluation.get_vector_storage_bytes", return_value=81920
        ):
            r_stats = self.client.get("/api/evaluation/stats")
        self.assertEqual(r_stats.status_code, 200)
        stats = r_stats.json()
        self.assertEqual(stats["embedding_model"], "gemini-embedding-001")
        self.assertEqual(stats["collection_name"], "document_chunks")
        self.assertEqual(stats["total_vectors"], 2)
        self.assertEqual(stats["total_indexed_words"], 300)
        self.assertEqual(stats["avg_words_per_chunk"], 150.0)
        self.assertEqual(stats["chroma_storage_bytes"], 81920)
        self.assertEqual(stats["min_relevance_score"], 0.55)

        # 4. Delete removes Storage object + pgvector chunks + DB row
        with patch(
            "app.services.document_processing_service.get_document_record",
            return_value={
                "document_id": DOC_ID,
                "filename": "ASSIGNMENT.pdf",
                "storage_path": f"{DOC_ID}.pdf",
            },
        ), patch(
            "app.routes.documents.delete_pdf_object", return_value=True
        ) as mock_del_obj, patch(
            "app.services.storage_provider.pgvector_store.delete_document_chunks",
            return_value=12,
        ) as mock_del_vecs, patch(
            "app.routes.documents.delete_document_record", return_value=True
        ) as mock_del_row:
            r_del = self.client.delete(f"/api/documents/{DOC_ID}")
        self.assertEqual(r_del.status_code, 200)
        self.assertTrue(r_del.json()["file_deleted"])
        self.assertEqual(r_del.json()["vectors_deleted"], 12)
        mock_del_obj.assert_called_once_with(f"{DOC_ID}.pdf")
        mock_del_vecs.assert_called_once_with(DOC_ID)
        mock_del_row.assert_called_once_with(DOC_ID, owner_id=None)


if __name__ == "__main__":
    unittest.main()
