"""Regression tests for grounded source filtering and no-answer handling.

Run from repository root:
    backend\\.venv\\Scripts\\python.exe -m unittest backend/tests/test_no_answer_handling.py -v
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.models.schemas import ChatRequest
from app.services.chat_service import handle_chat_request
from app.services.llm_service import GeminiService


class TestStructuredResponseParsing(unittest.TestCase):
    def setUp(self) -> None:
        self.svc = GeminiService(api_key="test-key", model_name="gemini-3.5-flash-lite")

    def test_supported_answer_keeps_only_valid_cited_sources(self) -> None:
        raw = '{"supported": true, "answer": "The Overleaf URL is on page 12 [ASSIGNMENT.pdf, p. 12].", "used_source_numbers": [2, 99, -1, 2]}'
        parsed = self.svc._parse_structured_response(raw, max_source_index=3)
        self.assertTrue(parsed["supported"])
        self.assertEqual(parsed["used_source_numbers"], [2])

    def test_unsupported_json_clears_sources(self) -> None:
        raw = '{"supported": false, "answer": "This answer is not found in the uploaded documents.", "used_source_numbers": [1, 2]}'
        parsed = self.svc._parse_structured_response(raw, max_source_index=5)
        self.assertFalse(parsed["supported"])
        self.assertEqual(parsed["used_source_numbers"], [])

    def test_supported_true_with_no_answer_phrase_still_clears_sources(self) -> None:
        raw = '{"supported": true, "answer": "The provided documents do not contain information about the FIFA World Cup.", "used_source_numbers": [1]}'
        parsed = self.svc._parse_structured_response(raw, max_source_index=5)
        self.assertFalse(parsed["supported"])
        self.assertEqual(parsed["used_source_numbers"], [])

    def test_plain_text_not_found_fallback_clears_sources(self) -> None:
        raw = "I'm sorry, that detail is not found in the uploaded documents."
        parsed = self.svc._parse_structured_response(raw, max_source_index=5)
        self.assertFalse(parsed["supported"])
        self.assertEqual(parsed["used_source_numbers"], [])

    def test_plain_text_with_explicit_source_marker_keeps_only_cited(self) -> None:
        raw = "β0 represents the intercept term [Source 3]."
        parsed = self.svc._parse_structured_response(raw, max_source_index=5)
        self.assertTrue(parsed["supported"])
        self.assertEqual(parsed["used_source_numbers"], [3])


class TestChatServiceNoAnswerGating(unittest.TestCase):
    @patch("app.services.chat_service.gemini_service.generate_grounded_result")
    @patch("app.services.chat_service.search_similar_chunks")
    @patch("app.services.chat_service.list_indexed_documents", return_value=[{"document_id": "33c43472-b69e-4d92-91be-fdb933bc101d", "filename": "ASSIGNMENT.pdf"}])
    @patch("app.services.chat_service.generate_query_embedding", return_value=[0.1, 0.2])
    @patch("app.services.chat_service.count_document_chunks", return_value=12)
    def test_low_relevance_skips_llm_and_returns_empty_sources(
        self, _mock_count, _mock_embed, _mock_list, mock_search, mock_llm
    ) -> None:
        mock_search.return_value = [
            {
                "chunk_id": "c-low",
                "text": "Unrelated regression statistics table.",
                "score": 0.08,
                "metadata": {
                    "document_id": "33c43472-b69e-4d92-91be-fdb933bc101d",
                    "filename": "ASSIGNMENT.pdf",
                    "page_number": 4,
                },
            }
        ]
        response = handle_chat_request(
            ChatRequest(question="Who won the 2022 FIFA World Cup?")
        )
        self.assertEqual(response.status, "not_found")
        self.assertEqual(response.sources, [])
        mock_llm.assert_not_called()

    @patch("app.services.chat_service.gemini_service.generate_grounded_result")
    @patch("app.services.chat_service.search_similar_chunks")
    @patch("app.services.chat_service.list_indexed_documents", return_value=[{"document_id": "33c43472-b69e-4d92-91be-fdb933bc101d", "filename": "ASSIGNMENT.pdf"}])
    @patch("app.services.chat_service.generate_query_embedding", return_value=[0.1, 0.2])
    @patch("app.services.chat_service.count_document_chunks", return_value=12)
    def test_llm_unsupported_above_floor_returns_empty_sources(
        self, _mock_count, _mock_embed, _mock_list, mock_search, mock_llm
    ) -> None:
        mock_search.return_value = [
            {
                "chunk_id": "c-1",
                "text": "EXPERIMENT 1: MLR ANALYSIS.",
                "score": 0.21,
                "metadata": {
                    "document_id": "33c43472-b69e-4d92-91be-fdb933bc101d",
                    "filename": "ASSIGNMENT.pdf",
                    "page_number": 1,
                },
            }
        ]
        mock_llm.return_value = {
            "supported": False,
            "answer": "The answer is not found in the uploaded documents.",
            "used_source_numbers": [],
        }
        response = handle_chat_request(
            ChatRequest(question="Who won the 2022 FIFA World Cup?")
        )
        self.assertEqual(response.status, "not_found")
        self.assertEqual(response.sources, [])
        mock_llm.assert_called_once()

    @patch("app.services.chat_service.gemini_service.generate_grounded_result")
    @patch("app.services.chat_service.search_similar_chunks")
    @patch("app.services.chat_service.list_indexed_documents", return_value=[{"document_id": "33c43472-b69e-4d92-91be-fdb933bc101d", "filename": "ASSIGNMENT.pdf"}])
    @patch("app.services.chat_service.generate_query_embedding", return_value=[0.1, 0.2])
    @patch("app.services.chat_service.count_document_chunks", return_value=12)
    def test_supported_answer_returns_only_used_deduplicated_sources(
        self, _mock_count, _mock_embed, _mock_list, mock_search, mock_llm
    ) -> None:
        mock_search.return_value = [
            {
                "chunk_id": "doc-p12-c11",
                "text": "Overleaf Project URL: https://example.invalid/project",
                "score": 0.44,
                "metadata": {
                    "document_id": "33c43472-b69e-4d92-91be-fdb933bc101d",
                    "filename": "ASSIGNMENT.pdf",
                    "page_number": 12,
                },
            },
            {
                "chunk_id": "doc-p2-c1",
                "text": "Academic Year 2026-2027.",
                "score": 0.19,
                "metadata": {
                    "document_id": "33c43472-b69e-4d92-91be-fdb933bc101d",
                    "filename": "ASSIGNMENT.pdf",
                    "page_number": 2,
                },
            },
        ]
        mock_llm.return_value = {
            "supported": True,
            "answer": "The Overleaf project URL is on page 12 [ASSIGNMENT.pdf, p. 12].",
            "used_source_numbers": [1],
        }
        response = handle_chat_request(
            ChatRequest(question="Where is the Overleaf project URL located?")
        )
        self.assertEqual(response.status, "success")
        self.assertEqual(len(response.sources), 1)
        self.assertEqual(response.sources[0].page_number, 12)
        self.assertEqual(response.sources[0].chunk_id, "doc-p12-c11")


if __name__ == "__main__":
    unittest.main()
