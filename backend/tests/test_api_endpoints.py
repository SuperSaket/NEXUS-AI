"""Isolated FastAPI TestClient integration tests for NEXUS AI backend.

Uses temporary storage paths so real uploaded PDFs and ChromaDB vectors are
never touched.

Run from repository root:
    backend\\.venv\\Scripts\\python.exe -m unittest backend/tests/test_api_endpoints.py -v
"""

import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import pymupdf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app


def _make_sample_pdf(text: str = "NEXUS AI automated endpoint test PDF.") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


class TestApiEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        tmp_root = Path(self.tmp.name)
        self.upload_dir = tmp_root / "uploads"
        self.chroma_dir = tmp_root / "chroma"
        self.registry_path = tmp_root / "documents_registry.json"
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)

        self.test_settings = Settings(
            storage_dir=tmp_root,
            upload_dir=self.upload_dir,
            chroma_dir=self.chroma_dir,
            registry_path=self.registry_path,
            max_upload_size_mb=1,
        )
        self.patches = [
            patch("app.routes.documents.settings", self.test_settings),
            patch("app.routes.health.settings", self.test_settings),
            patch("app.routes.evaluation.settings", self.test_settings),
            patch("app.services.document_processing_service.settings", self.test_settings),
            patch("app.vectorstore.chroma_store.settings", self.test_settings),
        ]
        for p in self.patches:
            p.start()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_health_and_root_and_cors(self) -> None:
        r_root = self.client.get("/")
        self.assertEqual(r_root.status_code, 200)
        self.assertEqual(r_root.json()["health"], "/api/health")

        r_health = self.client.get(
            "/api/health",
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(
            r_health.headers.get("access-control-allow-origin"),
            "http://127.0.0.1:5173",
        )
        body = r_health.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("gemini_configured", body)
        self.assertNotIn("gemini_api_key", body)

    def test_upload_validation_rejects_bad_files(self) -> None:
        r_txt = self.client.post(
            "/api/documents/upload",
            files={"file": ("bad.txt", b"hello", "text/plain")},
        )
        self.assertEqual(r_txt.status_code, 400)

        r_empty = self.client.post(
            "/api/documents/upload",
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
        self.assertEqual(r_empty.status_code, 400)

        r_fake = self.client.post(
            "/api/documents/upload",
            files={"file": ("fake.pdf", b"NOT A REAL PDF", "application/pdf")},
        )
        self.assertEqual(r_fake.status_code, 400)

        oversized = b"%PDF-" + (b"0" * (self.test_settings.max_upload_size_bytes + 10))
        r_big = self.client.post(
            "/api/documents/upload",
            files={"file": ("huge.pdf", oversized, "application/pdf")},
        )
        self.assertEqual(r_big.status_code, 413)

    def test_document_lifecycle_and_error_guards(self) -> None:
        pdf_bytes = _make_sample_pdf()
        up = self.client.post(
            "/api/documents/upload",
            files={"file": ("unit_test.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(up.status_code, 201)
        doc_id = up.json()["document_id"]

        ls = self.client.get("/api/documents")
        self.assertEqual(ls.status_code, 200)
        self.assertEqual(ls.json()["total"], 1)

        f = self.client.get(f"/api/documents/{doc_id}/file")
        self.assertEqual(f.status_code, 200)
        self.assertEqual(f.headers.get("content-type"), "application/pdf")
        self.assertEqual(f.headers.get("x-content-type-options"), "nosniff")
        self.assertIn("inline", f.headers.get("content-disposition", ""))
        self.assertTrue(f.content.startswith(b"%PDF-"))

        pr = self.client.post(f"/api/documents/{doc_id}/process")
        self.assertEqual(pr.status_code, 200)
        self.assertEqual(pr.json()["processing_status"], "processed")
        self.assertEqual(pr.json()["total_chunks"], 1)

        st = self.client.get("/api/evaluation/stats")
        self.assertEqual(st.status_code, 200)
        self.assertEqual(st.json()["total_documents"], 1)
        self.assertEqual(st.json()["processed_documents"], 1)

        dl = self.client.delete(f"/api/documents/{doc_id}")
        self.assertEqual(dl.status_code, 200)
        self.assertTrue(dl.json()["file_deleted"])

        missing = str(uuid.uuid4())
        self.assertEqual(self.client.get("/api/documents/bad-id/file").status_code, 400)
        self.assertEqual(self.client.get(f"/api/documents/{missing}/file").status_code, 404)
        self.assertEqual(self.client.post(f"/api/documents/{missing}/process").status_code, 404)
        self.assertEqual(self.client.post(f"/api/documents/{missing}/index").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/documents/{missing}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
