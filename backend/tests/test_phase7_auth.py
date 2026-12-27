"""Phase 7 automated tests: ES256 JWKS auth, ownership isolation, and open signup flow.

Generates ephemeral EC P-256 test keys strictly in memory — zero network calls,
zero real credentials, zero SQL executed, and zero changes to existing data.

Run from repository root:
    backend\\.venv\\Scripts\\python.exe -m unittest backend/tests/test_phase7_auth.py -v
"""

import importlib
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.auth.security import verify_supabase_jwt
from app.config import Settings
from app.db.document_repository import (
    create_document_record,
    delete_document_record,
    get_document_record,
    list_document_records,
    update_document_record,
)
from app.db.pgvector_store import MATCH_RPC, search_similar_chunks
from app.main import app

ADMIN_UID = "3438b9d8-f2db-4d53-b02b-ecab0fb1f234"
USER_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
DOC_A = "33c43472-b69e-4d92-91be-fdb933bc101d"
ISSUER = "https://example.supabase.co/auth/v1"


def _make_es256_pair():
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_key = private_key.public_key()
    return private_key, public_key


def _sign_token(
    private_key,
    *,
    sub=ADMIN_UID,
    email="admin@example.com",
    iss=ISSUER,
    aud="authenticated",
    exp_offset=3600,
    kid="test-kid-1",
):
    now = int(time.time())
    payload = {
        "sub": sub,
        "email": email,
        "role": "authenticated",
        "iss": iss,
        "aud": aud,
        "iat": now,
        "exp": now + exp_offset,
    }
    return jwt.encode(payload, private_key, algorithm="ES256", headers={"kid": kid})


def _mock_jwks(public_key):
    client = MagicMock()
    client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=public_key)
    return client


def _unit_vec(dim=768):
    import math

    val = 1.0 / math.sqrt(dim)
    return [val] * dim


class TestSupabaseES256JWT(unittest.TestCase):
    def setUp(self) -> None:
        self.priv, self.pub = _make_es256_pair()
        self.other_priv, _ = _make_es256_pair()
        self.jwks = _mock_jwks(self.pub)

    def test_valid_es256_jwt_returns_verified_user(self) -> None:
        token = _sign_token(self.priv, sub=ADMIN_UID, email="owner@nexus.test")
        user = verify_supabase_jwt(token, jwks_client=self.jwks, issuer=ISSUER)
        self.assertEqual(user.user_id, ADMIN_UID)
        self.assertEqual(user.email, "owner@nexus.test")
        self.assertEqual(user.role, "authenticated")

    def test_rejects_expired_wrong_iss_aud_sig_malformed_and_bad_sub(self) -> None:
        bad_tokens = [
            "",
            "not-a-jwt",
            _sign_token(self.priv, exp_offset=-60),
            _sign_token(self.priv, iss="https://evil.example/auth/v1"),
            _sign_token(self.priv, aud="anon"),
            _sign_token(self.other_priv),
            _sign_token(self.priv, sub="not-a-valid-uuid"),
        ]
        for tok in bad_tokens:
            with self.assertRaises(HTTPException) as ctx:
                verify_supabase_jwt(tok, jwks_client=self.jwks, issuer=ISSUER)
            self.assertEqual(ctx.exception.status_code, 401)


class TestProtectedRoutesAndIsolation(unittest.TestCase):
    def setUp(self) -> None:
        self.priv, self.pub = _make_es256_pair()
        self.jwks = _mock_jwks(self.pub)
        self.cfg = Settings(
            storage_backend="supabase",
            auth_enabled=True,
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="fake-service-role-secret",
            gemini_api_key="fake-gemini-key",
            min_relevance_score=0.55,
            max_upload_size_mb=1,
        )
        self.patches = [
            patch("app.auth.security.settings", self.cfg),
            patch("app.auth.security._get_jwks_client", return_value=self.jwks),
            patch("app.routes.documents.settings", self.cfg),
            patch("app.routes.evaluation.settings", self.cfg),
            patch("app.routes.health.settings", self.cfg),
            patch("app.services.document_processing_service.settings", self.cfg),
            patch("app.services.storage_provider.settings", self.cfg),
            patch("app.services.chat_service.settings", self.cfg),
            patch("app.db.pgvector_store.settings", self.cfg),
            patch("app.storage.supabase_storage.settings", self.cfg),
        ]
        for p in self.patches:
            p.start()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()

    def _auth_header(self, user_id: str):
        tok = _sign_token(self.priv, sub=user_id, iss=ISSUER)
        return {"Authorization": f"Bearer {tok}"}

    def test_public_endpoints_open_and_all_12_protected_return_401(self) -> None:
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/health").status_code, 200)

        protected_calls = [
            ("GET", "/api/documents", {}),
            ("POST", "/api/documents/upload-url", {"json": {"filename": "a.pdf", "size_bytes": 100}}),
            ("POST", f"/api/documents/{DOC_A}/confirm", {}),
            ("POST", "/api/documents/upload", {"files": {"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}}),
            ("GET", f"/api/documents/{DOC_A}/file?format=json", {}),
            ("POST", f"/api/documents/{DOC_A}/process", {}),
            ("POST", f"/api/documents/{DOC_A}/index", {}),
            ("DELETE", f"/api/documents/{DOC_A}", {}),
            ("POST", "/api/search", {"json": {"question": "hello"}}),
            ("POST", "/api/chat", {"json": {"question": "hello"}}),
            ("GET", "/api/evaluation/stats", {}),
            ("POST", "/api/evaluation/run-retrieval", {"json": {"cases": [{"question": "hello"}]}}),
        ]
        for method, path, kwargs in protected_calls:
            resp = self.client.request(method, path, **kwargs)
            self.assertEqual(resp.status_code, 401, f"{method} {path} did not return 401")
            # Non-Bearer scheme must also return 401
            resp2 = self.client.request(
                method, path, headers={"Authorization": "Basic abc123"}, **kwargs
            )
            self.assertEqual(resp2.status_code, 401)

    def test_upload_ignores_spoofed_owner_id_and_uses_owner_scoped_path(self) -> None:
        captured = {}

        def fake_create(rec):
            captured["record"] = dict(rec)
            return rec

        with patch(
            "app.routes.documents.create_signed_upload_url",
            side_effect=lambda sp: {
                "signed_url": f"https://example.supabase.co/upload/{sp}?token=t",
                "token": "t",
                "path": sp,
                "bucket": "nexus-pdfs",
            },
        ), patch("app.routes.documents.create_document_record", side_effect=fake_create):
            r = self.client.post(
                "/api/documents/upload-url",
                headers=self._auth_header(ADMIN_UID),
                json={
                    "filename": "notes.pdf",
                    "size_bytes": 500,
                    "content_type": "application/pdf",
                    "owner_id": USER_B,  # spoofed!
                    "user_id": USER_B,   # spoofed!
                },
            )

        self.assertEqual(r.status_code, 201)
        self.assertEqual(captured["record"]["owner_id"], ADMIN_UID)
        self.assertTrue(captured["record"]["storage_path"].startswith(f"{ADMIN_UID}/"))
        self.assertTrue(captured["record"]["storage_path"].endswith(".pdf"))

    def test_cross_user_document_isolation_and_legacy_flat_path(self) -> None:
        # In-memory fake documents table holding legacy flat path owned by ADMIN_UID
        db_docs = {
            DOC_A: {
                "document_id": DOC_A,
                "owner_id": ADMIN_UID,
                "filename": "ASSIGNMENT.pdf",
                "storage_path": f"{DOC_A}.pdf",  # legacy flat path!
                "size_bytes": 1247246,
                "page_count": 12,
                "status": "indexed",
                "uploaded_at": "2026-12-26T17:42:23+00:00",
            }
        }

        def fake_list(owner_id=None):
            return [r for r in db_docs.values() if owner_id is None or r["owner_id"] == owner_id]

        def fake_get(doc_id, owner_id=None):
            rec = db_docs.get(doc_id)
            if rec and (owner_id is None or rec["owner_id"] == owner_id):
                return rec
            return None

        with patch(
            "app.services.document_processing_service.list_document_records",
            side_effect=fake_list,
        ), patch(
            "app.services.document_processing_service.get_document_record",
            side_effect=fake_get,
        ), patch(
            "app.routes.documents.create_signed_download_url",
            return_value="https://example.supabase.co/sign/legacy.pdf?token=ok",
        ) as mock_sign_dl:
            # Admin sees their legacy flat-path document and can preview it
            r_admin_list = self.client.get("/api/documents", headers=self._auth_header(ADMIN_UID))
            self.assertEqual(r_admin_list.status_code, 200)
            self.assertEqual(r_admin_list.json()["total"], 1)
            r_admin_file = self.client.get(
                f"/api/documents/{DOC_A}/file?format=json",
                headers=self._auth_header(ADMIN_UID),
            )
            self.assertEqual(r_admin_file.status_code, 200)
            mock_sign_dl.assert_called_once_with(f"{DOC_A}.pdf", expires_in=300)

            # User B sees empty library and gets 404 (not 403!) on every DOC_A action
            r_b_list = self.client.get("/api/documents", headers=self._auth_header(USER_B))
            self.assertEqual(r_b_list.status_code, 200)
            self.assertEqual(r_b_list.json()["total"], 0)
            for method, path in [
                ("POST", f"/api/documents/{DOC_A}/confirm"),
                ("GET", f"/api/documents/{DOC_A}/file?format=json"),
                ("POST", f"/api/documents/{DOC_A}/process"),
                ("POST", f"/api/documents/{DOC_A}/index"),
                ("DELETE", f"/api/documents/{DOC_A}"),
            ]:
                resp = self.client.request(method, path, headers=self._auth_header(USER_B))
                self.assertEqual(resp.status_code, 404, f"User B expected 404 on {method} {path}")

    def test_search_chat_and_evaluation_pass_filter_owner_id(self) -> None:
        vec = _unit_vec()
        fake_supabase = MagicMock()
        rpc_chain = MagicMock()
        rpc_chain.execute.return_value = SimpleNamespace(data=[])
        fake_supabase.rpc.return_value = rpc_chain

        # Verify pgvector_store passes exact 4th arg `filter_owner_id`
        with patch("app.db.pgvector_store.settings", self.cfg):
            search_similar_chunks(
                query_embedding=vec,
                top_k=5,
                document_ids=[DOC_A],
                owner_id=USER_B,
                client=fake_supabase,
            )
        fake_supabase.rpc.assert_called_once_with(
            MATCH_RPC,
            {
                "query_embedding": vec,
                "match_count": 5,
                "filter_document_ids": [DOC_A],
                "filter_owner_id": USER_B,
            },
        )

        # Verify routes forward JWT owner_id (never body owner_id)
        with patch(
            "app.services.storage_provider.gemini_embeddings.generate_gemini_query_embedding",
            return_value=vec,
        ), patch(
            "app.services.storage_provider.pgvector_store.search_similar_chunks",
            return_value=[],
        ) as mock_search, patch(
            "app.services.storage_provider.pgvector_store.count_document_chunks",
            return_value=0,
        ) as mock_count, patch(
            "app.services.document_processing_service.list_document_records",
            return_value=[],
        ) as mock_list_docs, patch(
            "app.routes.evaluation.get_all_chunk_metadatas",
            return_value=[],
        ) as mock_metas, patch(
            "app.routes.evaluation.get_vector_storage_bytes",
            return_value=0,
        ):
            r_s = self.client.post(
                "/api/search",
                headers=self._auth_header(USER_B),
                json={"question": "secret", "document_id": DOC_A, "owner_id": ADMIN_UID},
            )
            self.assertEqual(r_s.status_code, 200)
            self.assertEqual(mock_search.call_args.kwargs["owner_id"], USER_B)

            r_c = self.client.post(
                "/api/chat",
                headers=self._auth_header(USER_B),
                json={"question": "secret", "document_id": DOC_A, "owner_id": ADMIN_UID},
            )
            self.assertEqual(r_c.status_code, 200)
            self.assertEqual(r_c.json()["status"], "no_documents")
            self.assertEqual(mock_count.call_args.kwargs["owner_id"], USER_B)

            r_stats = self.client.get(
                "/api/evaluation/stats",
                headers=self._auth_header(USER_B),
            )
            self.assertEqual(r_stats.status_code, 200)
            mock_list_docs.assert_called_once_with(owner_id=USER_B)
            mock_metas.assert_called_once_with(owner_id=USER_B)

            r_eval = self.client.post(
                "/api/evaluation/run-retrieval",
                headers=self._auth_header(USER_B),
                json={"cases": [{"question": "secret"}]},
            )
            self.assertEqual(r_eval.status_code, 200)
            self.assertEqual(mock_search.call_args.kwargs["owner_id"], USER_B)


class TestDocumentRepositoryOwnerScoping(unittest.TestCase):
    def test_owner_id_applied_and_cannot_be_overwritten(self) -> None:
        chain = MagicMock()
        for m in ("insert", "select", "update", "delete", "eq", "order", "limit"):
            getattr(chain, m).return_value = chain
        chain.execute.return_value = SimpleNamespace(data=[{"document_id": DOC_A, "owner_id": ADMIN_UID}])
        client = MagicMock()
        client.table.return_value = chain

        create_document_record(
            {"document_id": DOC_A, "owner_id": ADMIN_UID, "filename": "a.pdf", "storage_path": f"{ADMIN_UID}/{DOC_A}.pdf"},
            client=client,
        )
        list_document_records(owner_id=ADMIN_UID, client=client)
        get_document_record(DOC_A, owner_id=ADMIN_UID, client=client)
        update_document_record(
            DOC_A,
            {"status": "indexed", "owner_id": USER_B},  # owner_id MUST be stripped!
            owner_id=ADMIN_UID,
            client=client,
        )
        delete_document_record(DOC_A, owner_id=ADMIN_UID, client=client)

        update_payload = chain.update.call_args.args[0]
        self.assertNotIn("owner_id", update_payload)
        self.assertEqual(update_payload["status"], "indexed")
        # Confirm eq("owner_id", ADMIN_UID) was enforced on list/get/update/delete
        eq_calls = [c.args for c in chain.eq.call_args_list]
        self.assertGreaterEqual(eq_calls.count(("owner_id", ADMIN_UID)), 4)


class TestAuthDefaultsAndLocalCompatibility(unittest.TestCase):
    def test_auth_defaults_to_false(self) -> None:
        fresh = Settings()
        self.assertFalse(fresh.auth_enabled)

    def test_production_with_auth_enabled_hides_api_docs(self) -> None:
        prod_auth_cfg = Settings(app_env="production", auth_enabled=True)
        import app.main as main_mod

        try:
            with patch("app.config.settings", prod_auth_cfg):
                importlib.reload(main_mod)
                self.assertIsNone(main_mod.app.docs_url)
                self.assertIsNone(main_mod.app.redoc_url)
                self.assertIsNone(main_mod.app.openapi_url)
        finally:
            importlib.reload(main_mod)

    def test_authenticated_upload_and_search_work_without_quota_rpcs(self) -> None:
        priv, pub = _make_es256_pair()
        jwks = _mock_jwks(pub)
        cfg = Settings(
            storage_backend="supabase",
            auth_enabled=True,
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="fake-service-role-secret",
            gemini_api_key="fake-gemini-key",
            min_relevance_score=0.55,
            max_upload_size_mb=1,
        )
        client = TestClient(app)
        tok = _sign_token(priv, sub=USER_B, iss=ISSUER)
        headers = {"Authorization": f"Bearer {tok}"}

        with patch("app.auth.security.settings", cfg), patch(
            "app.auth.security._get_jwks_client", return_value=jwks
        ), patch("app.routes.documents.settings", cfg), patch(
            "app.services.storage_provider.settings", cfg
        ), patch(
            "app.routes.documents.create_signed_upload_url",
            side_effect=lambda sp: {
                "signed_url": f"https://example.supabase.co/upload/{sp}?token=t",
                "token": "t",
                "path": sp,
                "bucket": "nexus-pdfs",
            },
        ), patch(
            "app.routes.documents.create_document_record",
            side_effect=lambda rec: rec,
        ) as mock_create, patch(
            "app.services.storage_provider.gemini_embeddings.generate_gemini_query_embedding",
            return_value=_unit_vec(),
        ), patch(
            "app.services.storage_provider.pgvector_store.search_similar_chunks",
            return_value=[],
        ) as mock_search:
            # Verify no quota cap blocks uploads and owner_id comes strictly from JWT
            r_up = client.post(
                "/api/documents/upload-url",
                headers=headers,
                json={"filename": "paper.pdf", "size_bytes": 100, "content_type": "application/pdf"},
            )
            self.assertEqual(r_up.status_code, 201)
            self.assertEqual(mock_create.call_args.args[0]["owner_id"], USER_B)

            # Verify search works with ownership scoping and no quota RPC
            r_search = client.post(
                "/api/search",
                headers=headers,
                json={"question": "test query"},
            )
            self.assertEqual(r_search.status_code, 200)
            self.assertEqual(mock_search.call_args.kwargs["owner_id"], USER_B)

    def test_local_development_compatibility_skips_auth(self) -> None:
        import tempfile

        client = TestClient(app)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            local_cfg = Settings(
                storage_backend="local",
                auth_enabled=False,
                upload_dir=tmp_path / "uploads",
                chroma_dir=tmp_path / "chroma",
                registry_path=tmp_path / "documents_registry.json",
            )
            with patch("app.auth.security.settings", local_cfg), patch(
                "app.routes.documents.settings", local_cfg
            ), patch(
                "app.services.document_processing_service.settings", local_cfg
            ), patch(
                "app.services.storage_provider.settings", local_cfg
            ), patch(
                "app.db.document_repository.get_supabase_client"
            ) as mock_repo_sb, patch(
                "app.services.storage_provider.embeddings.generate_query_embedding",
                return_value=_unit_vec(384),
            ), patch(
                "app.services.storage_provider.chroma_store.search_similar_chunks",
                return_value=[],
            ):
                r_search = client.post("/api/search", json={"question": "local query"})
                self.assertEqual(r_search.status_code, 200)

                r_upload = client.post(
                    "/api/documents/upload",
                    files={"file": ("local_test.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")},
                )
                self.assertEqual(r_upload.status_code, 201)
                self.assertEqual(mock_repo_sb.call_count, 0)


if __name__ == "__main__":
    unittest.main()
