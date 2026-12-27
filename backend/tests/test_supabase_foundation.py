"""Unit tests for Phase 1 Supabase foundation and in-memory PDF extraction.

Uses mocked Supabase clients and synthetic in-memory PDFs only — zero network
calls, zero real credentials, and zero changes to existing storage or data.

Run from repository root:
    backend\\.venv\\Scripts\\python.exe -m unittest backend/tests/test_supabase_foundation.py -v
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import pymupdf

from app.config import Settings
from app.db.supabase_client import (
    SupabaseClientError,
    SupabaseConfigurationError,
    get_supabase_client,
    reset_supabase_client,
    scrub_supabase_secret,
)
from app.ingestion.pdf_extractor import (
    PDFExtractionError,
    extract_pdf_bytes,
    extract_pdf_document,
    get_pdf_page_count,
    get_pdf_page_count_bytes,
)
from app.storage.supabase_storage import (
    SupabaseStorageError,
    create_signed_download_url,
    create_signed_upload_url,
    delete_pdf_object,
    download_pdf_bytes,
)


def _build_pdf_bytes(page_texts) -> bytes:
    """Create a synthetic PDF strictly in memory for testing."""
    doc = pymupdf.open()
    for text in page_texts:
        page = doc.new_page()
        if text:
            page.insert_text((50, 72), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _build_mock_supabase():
    """Return a mocked Supabase client exposing storage.from_(bucket)."""
    client = MagicMock()
    bucket_api = MagicMock()
    client.storage.from_.return_value = bucket_api
    return client, bucket_api


class TestConfigSupabaseDefaults(unittest.TestCase):
    def test_defaults_and_configured_flag(self) -> None:
        cfg = Settings(
            supabase_url="",
            supabase_service_role_key="",
        )
        self.assertEqual(cfg.supabase_storage_bucket, "nexus-pdfs")
        self.assertEqual(cfg.signed_url_ttl_seconds, 300)
        self.assertEqual(cfg.gemini_embedding_model, "gemini-embedding-001")
        self.assertEqual(cfg.embedding_dimensions, 768)
        self.assertEqual(cfg.min_relevance_score, 0.15)
        self.assertFalse(cfg.supabase_configured)

        cfg_ready = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="fake-service-role-token",
        )
        self.assertTrue(cfg_ready.supabase_configured)


class TestSupabaseClient(unittest.TestCase):
    def setUp(self) -> None:
        reset_supabase_client()

    def tearDown(self) -> None:
        reset_supabase_client()

    def test_missing_credentials_raises_clear_error(self) -> None:
        cfg = Settings(supabase_url="", supabase_service_role_key="")
        with patch("app.db.supabase_client.settings", cfg):
            with self.assertRaises(SupabaseConfigurationError) as ctx:
                get_supabase_client()
        msg = str(ctx.exception)
        self.assertIn("SUPABASE_URL", msg)
        self.assertIn("SUPABASE_SERVICE_ROLE_KEY", msg)

    def test_invalid_url_scheme_rejected(self) -> None:
        cfg = Settings(
            supabase_url="ftp://invalid.supabase.co",
            supabase_service_role_key="fake-secret-value",
        )
        with patch("app.db.supabase_client.settings", cfg):
            with self.assertRaises(SupabaseConfigurationError) as ctx:
                get_supabase_client()
        self.assertNotIn("fake-secret-value", str(ctx.exception))

    def test_lazy_singleton_reuses_client(self) -> None:
        fake_client = object()
        fake_module = MagicMock()
        fake_module.create_client.return_value = fake_client

        cfg = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="fake-service-role-key",
        )
        with patch("app.db.supabase_client.settings", cfg), patch.dict(
            sys.modules, {"supabase": fake_module}
        ):
            first = get_supabase_client()
            second = get_supabase_client()

        self.assertIs(first, fake_client)
        self.assertIs(second, fake_client)
        fake_module.create_client.assert_called_once_with(
            "https://example.supabase.co",
            "fake-service-role-key",
        )

    def test_client_init_error_scrubs_secret(self) -> None:
        secret = "ultra-secret-test-key-123"
        fake_module = MagicMock()
        fake_module.create_client.side_effect = RuntimeError(f"bad key {secret}")

        cfg = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key=secret,
        )
        with patch("app.db.supabase_client.settings", cfg), patch.dict(
            sys.modules, {"supabase": fake_module}
        ):
            with self.assertRaises(SupabaseClientError) as ctx:
                get_supabase_client()
            self.assertNotIn(secret, str(ctx.exception))
            self.assertIn("[REDACTED]", str(ctx.exception))
            self.assertEqual(scrub_supabase_secret(f"err {secret}"), "err [REDACTED]")


class TestSupabaseStorageHelpers(unittest.TestCase):
    def setUp(self) -> None:
        self.client, self.bucket_api = _build_mock_supabase()
        self.cfg = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="fake-key-for-scrub",
            supabase_storage_bucket="nexus-pdfs",
            signed_url_ttl_seconds=300,
        )

    def test_create_signed_upload_url(self) -> None:
        self.bucket_api.create_signed_upload_url.return_value = {
            "signed_url": "https://example.supabase.co/storage/v1/upload/sign/nexus-pdfs/doc.pdf?token=abc",
            "token": "abc",
            "path": "doc.pdf",
        }
        with patch("app.storage.supabase_storage.settings", self.cfg):
            result = create_signed_upload_url("doc.pdf", client=self.client)

        self.client.storage.from_.assert_called_once_with("nexus-pdfs")
        self.bucket_api.create_signed_upload_url.assert_called_once_with("doc.pdf")
        self.bucket_api.get_public_url.assert_not_called()
        self.assertEqual(result["bucket"], "nexus-pdfs")
        self.assertEqual(result["path"], "doc.pdf")
        self.assertEqual(result["token"], "abc")
        self.assertIn("token=abc", result["signed_url"])

    def test_create_signed_download_url_uses_default_and_custom_ttl(self) -> None:
        self.bucket_api.create_signed_url.return_value = {
            "signedURL": "https://example.supabase.co/storage/v1/object/sign/nexus-pdfs/doc.pdf?token=xyz"
        }
        with patch("app.storage.supabase_storage.settings", self.cfg):
            url_default = create_signed_download_url("doc.pdf", client=self.client)
            url_custom = create_signed_download_url(
                "doc.pdf", expires_in=120, client=self.client
            )

        self.assertIn("token=xyz", url_default)
        self.assertIn("token=xyz", url_custom)
        self.bucket_api.get_public_url.assert_not_called()
        calls = self.bucket_api.create_signed_url.call_args_list
        self.assertEqual(calls[0].args, ("doc.pdf", 300))
        self.assertEqual(calls[1].args, ("doc.pdf", 120))

    def test_create_signed_download_url_rejects_invalid_ttl(self) -> None:
        with patch("app.storage.supabase_storage.settings", self.cfg):
            with self.assertRaises(ValueError):
                create_signed_download_url("doc.pdf", expires_in=0, client=self.client)

    def test_download_pdf_bytes_and_empty_guard(self) -> None:
        sample = _build_pdf_bytes(["Hello Supabase Storage"])
        self.bucket_api.download.return_value = sample
        with patch("app.storage.supabase_storage.settings", self.cfg):
            downloaded = download_pdf_bytes("doc.pdf", client=self.client)
        self.assertEqual(downloaded, sample)

        self.bucket_api.download.return_value = b""
        with patch("app.storage.supabase_storage.settings", self.cfg):
            with self.assertRaises(SupabaseStorageError):
                download_pdf_bytes("doc.pdf", client=self.client)

    def test_delete_pdf_object(self) -> None:
        self.bucket_api.remove.return_value = [{"name": "doc.pdf"}]
        with patch("app.storage.supabase_storage.settings", self.cfg):
            deleted = delete_pdf_object("doc.pdf", client=self.client)
        self.assertTrue(deleted)
        self.bucket_api.remove.assert_called_once_with(["doc.pdf"])

        self.bucket_api.remove.return_value = []
        with patch("app.storage.supabase_storage.settings", self.cfg):
            self.assertFalse(delete_pdf_object("missing.pdf", client=self.client))

    def test_path_traversal_rejected(self) -> None:
        bad_paths = ["", "   ", "/abs.pdf", "../secret.pdf", "a/../b.pdf", "dir\\doc.pdf"]
        with patch("app.storage.supabase_storage.settings", self.cfg):
            for bad in bad_paths:
                with self.assertRaises(ValueError):
                    create_signed_upload_url(bad, client=self.client)
                with self.assertRaises(ValueError):
                    create_signed_download_url(bad, client=self.client)
                with self.assertRaises(ValueError):
                    download_pdf_bytes(bad, client=self.client)
                with self.assertRaises(ValueError):
                    delete_pdf_object(bad, client=self.client)

    def test_storage_error_scrubs_service_role_key(self) -> None:
        self.bucket_api.download.side_effect = RuntimeError("leaked fake-key-for-scrub")
        with patch("app.storage.supabase_storage.settings", self.cfg), patch(
            "app.db.supabase_client.settings", self.cfg
        ):
            with self.assertRaises(SupabaseStorageError) as ctx:
                download_pdf_bytes("doc.pdf", client=self.client)
        self.assertNotIn("fake-key-for-scrub", str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))


class TestPdfBytesExtractor(unittest.TestCase):
    def test_extract_pdf_bytes_matches_path_extractor(self) -> None:
        pdf_bytes = _build_pdf_bytes(
            ["Page one introduction text.", "", "Page three conclusion text."]
        )
        from_bytes = extract_pdf_bytes(pdf_bytes)
        self.assertEqual(from_bytes["total_pages"], 3)
        self.assertEqual(from_bytes["extracted_pages"], 2)
        self.assertEqual(from_bytes["empty_pages"], [2])
        self.assertEqual(from_bytes["pages"][0]["page_number"], 1)
        self.assertTrue(from_bytes["pages"][1]["is_empty"])
        self.assertIn("Page three conclusion text.", from_bytes["pages"][2]["text"])
        self.assertEqual(get_pdf_page_count_bytes(pdf_bytes), 3)

        # Confirm existing path-based functions used by notebooks 01-05 stay identical
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / "sample.pdf"
            pdf_path.write_bytes(pdf_bytes)
            from_path = extract_pdf_document(pdf_path)
            self.assertEqual(from_bytes, from_path)
            self.assertEqual(get_pdf_page_count(pdf_path), 3)

    def test_empty_and_invalid_pdf_bytes_raise(self) -> None:
        with self.assertRaises(PDFExtractionError):
            extract_pdf_bytes(b"")
        with self.assertRaises(PDFExtractionError):
            extract_pdf_bytes(b"not a real pdf document")
        with self.assertRaises(PDFExtractionError):
            get_pdf_page_count_bytes(b"")
        with self.assertRaises(PDFExtractionError):
            get_pdf_page_count_bytes(b"invalid bytes")


if __name__ == "__main__":
    unittest.main()
