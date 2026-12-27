"""Unit tests for multi-PDF balanced retrieval, filename matching, and count scoping.

Run from repository root:
    backend\\.venv\\Scripts\\python.exe -m unittest backend/tests/test_multi_pdf_rag.py -v
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.models.schemas import ChatRequest
from app.services.chat_service import (
    _find_mentioned_documents,
    _is_multi_doc_overview_query,
    handle_chat_request,
)

DOC_A = "33c43472-b69e-4d92-91be-fdb933bc101d"
DOC_B = "611c63d8-fb9a-4a85-9c8f-774defbfd4e0"
INDEXED = [
    {"document_id": DOC_A, "filename": "ASSIGNMENT.pdf"},
    {"document_id": DOC_B, "filename": "cn2.2.pdf"},
]


class TestMultiDocHelpers(unittest.TestCase):
    def test_detects_exact_and_case_insensitive_filename_mentions(self) -> None:
        self.assertEqual(
            _find_mentioned_documents("What is inside cn2.2.pdf?", INDEXED),
            [DOC_B],
        )
        self.assertEqual(
            _find_mentioned_documents("Compare assignment.pdf and CN2.2", INDEXED),
            [DOC_A, DOC_B],
        )
        self.assertEqual(
            _find_mentioned_documents("Who won the 2022 FIFA World Cup?", INDEXED),
            [],
        )

    def test_detects_multi_doc_overview_intents(self) -> None:
        self.assertTrue(_is_multi_doc_overview_query("Summarize both documents"))
        self.assertTrue(_is_multi_doc_overview_query("Compare ASSIGNMENT.pdf and cn2.2.pdf"))
        self.assertTrue(_is_multi_doc_overview_query("What are all the uploaded documents about?"))
        self.assertFalse(_is_multi_doc_overview_query("Who won the 2022 FIFA World Cup?"))
        self.assertFalse(_is_multi_doc_overview_query("What does beta zero represent?"))


class TestMultiDocRetrievalFlow(unittest.TestCase):
    @patch("app.services.chat_service.gemini_service.generate_grounded_result")
    @patch("app.services.chat_service.get_first_page_chunk")
    @patch("app.services.chat_service.search_similar_chunks")
    @patch("app.services.chat_service.list_indexed_documents", return_value=INDEXED)
    @patch("app.services.chat_service.generate_query_embedding", return_value=[0.1, 0.2])
    @patch("app.services.chat_service.count_document_chunks", return_value=20)
    def test_summarize_both_includes_both_pdfs(
        self, _cnt, _emb, _list, mock_search, mock_first, mock_llm
    ) -> None:
        def search_side_effect(query_embedding, top_k, document_ids=None):
            if document_ids == [DOC_A]:
                return [
                    {
                        "chunk_id": "a-p3",
                        "text": "MLR contents summary",
                        "score": 0.14,
                        "metadata": {"document_id": DOC_A, "filename": "ASSIGNMENT.pdf", "page_number": 3},
                    }
                ]
            if document_ids == [DOC_B]:
                return [
                    {
                        "chunk_id": "b-p2",
                        "text": "Guided media twisted pair",
                        "score": 0.11,
                        "metadata": {"document_id": DOC_B, "filename": "cn2.2.pdf", "page_number": 2},
                    }
                ]
            return []

        mock_search.side_effect = search_side_effect
        mock_first.side_effect = lambda did, query_embedding=None: {
            "chunk_id": f"{did}-p1",
            "text": "Title page",
            "score": 0.0,
            "metadata": {
                "document_id": did,
                "filename": "ASSIGNMENT.pdf" if did == DOC_A else "cn2.2.pdf",
                "page_number": 1,
            },
        }
        mock_llm.return_value = {
            "supported": True,
            "answer": "ASSIGNMENT.pdf covers MLR and cn2.2.pdf covers transmission media.",
            "used_source_numbers": [1, 2],
        }

        res = handle_chat_request(ChatRequest(question="Summarize both documents"))
        self.assertEqual(res.status, "success")
        cited_files = {s.filename for s in res.sources}
        self.assertEqual(cited_files, {"ASSIGNMENT.pdf", "cn2.2.pdf"})
        passed_chunks = mock_llm.call_args.kwargs["context_chunks"]
        passed_files = {c["metadata"]["filename"] for c in passed_chunks}
        self.assertEqual(passed_files, {"ASSIGNMENT.pdf", "cn2.2.pdf"})

    @patch("app.services.chat_service.gemini_service.generate_grounded_result")
    @patch("app.services.chat_service.search_similar_chunks")
    @patch("app.services.chat_service.list_indexed_documents", return_value=INDEXED)
    @patch("app.services.chat_service.generate_query_embedding", return_value=[0.1, 0.2])
    @patch("app.services.chat_service.count_document_chunks", return_value=20)
    def test_unrelated_multi_doc_query_still_returns_not_found(
        self, _cnt, _emb, _list, mock_search, mock_llm
    ) -> None:
        mock_search.return_value = [
            {
                "chunk_id": "low-1",
                "text": "Unrelated academic text",
                "score": 0.06,
                "metadata": {"document_id": DOC_A, "filename": "ASSIGNMENT.pdf", "page_number": 1},
            }
        ]
        res = handle_chat_request(ChatRequest(question="Who won the 2022 FIFA World Cup?"))
        self.assertEqual(res.status, "not_found")
        self.assertEqual(res.sources, [])
        mock_llm.assert_not_called()


if __name__ == "__main__":
    unittest.main()
