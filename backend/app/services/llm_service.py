"""Google Gemini service using the official google-genai Python SDK.

Security & reliability guarantees:
- Reads GEMINI_API_KEY and GEMINI_MODEL strictly from backend settings (.env).
- Reuses a single genai.Client instance instead of creating one per request.
- Never logs, prints, or returns the API key (even inside error messages).
- Uses an explicit system instruction requiring strictly grounded answers.
"""

import json
import re
from typing import Dict, List, Optional

from app.config import settings

GROUNDED_SYSTEM_INSTRUCTION = (
    "You are NEXUS AI, an intelligent document research assistant. "
    "Answer the user's question strictly using ONLY the supplied document context excerpts. "
    "Never invent missing facts, assumptions, or external knowledge. "
    "If the supplied context does not contain enough information to answer the question, "
    "set supported to false, set used_source_numbers to [], and explicitly state in answer "
    "that the answer is not found in the uploaded documents. "
    "When the context DOES support the answer, set supported to true, include ONLY the "
    "1-based source numbers from [Source N] that directly support your answer in "
    "used_source_numbers, preserve exact technical terms, variable symbols (such as β0), "
    "equations, and numbers, and cite actual filename and page number inline "
    "(for example: [ASSIGNMENT.pdf, p. 8]). "
    "Never fabricate citations or page numbers. "
    "Respond strictly as a JSON object with keys: supported (boolean), answer (string), "
    "used_source_numbers (array of integers)."
)

_UNSUPPORTED_PHRASE_RE = re.compile(
    r"\b("
    r"not found in the (?:uploaded|provided) documents?|"
    r"does not contain (?:enough |the )?(?:information|answer)|"
    r"do not contain (?:enough |the )?(?:information|answer)|"
    r"not mentioned in the (?:uploaded|provided|supplied)|"
    r"no information about|"
    r"cannot answer this question (?:based on|from)|"
    r"context does not (?:provide|mention|include|contain)"
    r")\b",
    re.IGNORECASE,
)


class LLMServiceError(RuntimeError):
    """Base safe, user-facing error raised when Gemini cannot fulfill a request."""


class LLMConfigurationError(LLMServiceError):
    """Raised when GEMINI_API_KEY is missing or empty."""


class LLMAuthError(LLMServiceError):
    """Raised when Gemini rejects the configured API key."""


class LLMQuotaError(LLMServiceError):
    """Raised when Gemini rate limits or quota are exceeded."""


class LLMModelError(LLMServiceError):
    """Raised when the configured Gemini model is unavailable or invalid."""


class GeminiService:
    """Reusable client wrapper around the official google-genai SDK."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> None:
        self._explicit_api_key = api_key
        self._explicit_model_name = model_name
        self._client = None
        self._client_key: Optional[str] = None

    @property
    def api_key(self) -> str:
        """Resolve the configured API key safely without exposing it publicly."""
        if self._explicit_api_key is not None:
            return self._explicit_api_key.strip()
        return settings.gemini_api_key.strip()

    @property
    def model_name(self) -> str:
        """Return the configurable Gemini model name."""
        if self._explicit_model_name:
            return self._explicit_model_name.strip()
        return settings.gemini_model.strip()

    def is_configured(self) -> bool:
        """Return True if a non-empty GEMINI_API_KEY is configured."""
        return bool(self.api_key)

    def _get_client(self):
        """Lazily initialize and reuse a single google.genai.Client instance."""
        key = self.api_key
        if not key:
            raise LLMConfigurationError(
                "GEMINI_API_KEY is not configured in backend/.env. "
                "Add your Gemini API key and restart the backend server."
            )

        if self._client is None or self._client_key != key:
            from google import genai

            self._client = genai.Client(api_key=key)
            self._client_key = key

        return self._client

    def _scrub_secret(self, message: str) -> str:
        """Ensure the API key substring can never leak inside an error message."""
        key = self.api_key
        if key and key in message:
            return message.replace(key, "[REDACTED]")
        return message

    def _classify_error(self, exc: Exception) -> LLMServiceError:
        """Translate SDK/HTTP exceptions into clean, safe, actionable errors."""
        status_code = getattr(exc, "code", None)
        raw_text = self._scrub_secret(str(exc)).upper()

        if (
            status_code in (401, 403)
            or "API_KEY_INVALID" in raw_text
            or "PERMISSION_DENIED" in raw_text
            or "UNAUTHENTICATED" in raw_text
        ):
            return LLMAuthError(
                "Gemini rejected the configured API key. Please check GEMINI_API_KEY in backend/.env."
            )

        if status_code == 429 or "RESOURCE_EXHAUSTED" in raw_text or "QUOTA" in raw_text:
            return LLMQuotaError(
                "Gemini API quota or rate limit was exceeded. Please try again shortly."
            )

        if status_code == 404 or "NOT_FOUND" in raw_text or "MODEL" in raw_text and "INVALID" in raw_text:
            return LLMModelError(
                f"Configured Gemini model '{self.model_name}' is unavailable or invalid. "
                "Update GEMINI_MODEL in backend/.env to a supported model."
            )

        return LLMServiceError(
            f"Gemini API request failed safely ({type(exc).__name__})."
        )

    def build_context_prompt(
        self,
        question: str,
        context_chunks: List[Dict[str, object]],
    ) -> str:
        """Format retrieved ChromaDB chunks into a clearly labeled context block."""
        formatted_sources: List[str] = []
        for idx, chunk in enumerate(context_chunks, start=1):
            meta = chunk.get("metadata") or {}
            filename = str(meta.get("filename") or "Unknown document")
            page_number = meta.get("page_number", "?")
            chunk_id = str(chunk.get("chunk_id") or "")
            text = str(chunk.get("text") or "").strip()
            formatted_sources.append(
                f"[Source {idx}] Filename: {filename} | Page: {page_number} | Chunk: {chunk_id}\n{text}"
            )

        context_block = "\n\n---\n\n".join(formatted_sources)
        return (
            f"Document Context:\n{context_block}\n\n"
            f"User Question:\n{question.strip()}\n\n"
            "Provide a concise, accurate answer grounded strictly in the Document Context above. "
            "Include inline citations like [filename, p. page_number]. "
            "If the context does not contain the answer, explicitly say so."
        )

    def _parse_structured_response(
        self,
        raw_text: str,
        max_source_index: int,
    ) -> Dict[str, object]:
        """Parse Gemini's structured JSON output and validate source indices.

        Guarantees that returned source indices are strictly within
        [1, max_source_index] so citations can never be fabricated.
        """
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()

        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and "answer" in parsed:
                answer = str(parsed.get("answer") or "").strip()
                supported = bool(parsed.get("supported", False))
                raw_nums = parsed.get("used_source_numbers") or []

                valid_indices: List[int] = []
                if supported and isinstance(raw_nums, list):
                    seen = set()
                    for item in raw_nums:
                        try:
                            num = int(item)
                        except (TypeError, ValueError):
                            continue
                        if 1 <= num <= max_source_index and num not in seen:
                            valid_indices.append(num)
                            seen.add(num)

                # If Gemini claims supported=False or cited zero valid sources,
                # never return unrelated source chunks.
                if not supported or not valid_indices or _UNSUPPORTED_PHRASE_RE.search(answer):
                    return {
                        "supported": False,
                        "answer": answer or "This answer was not found in the uploaded documents.",
                        "used_source_numbers": [],
                    }

                return {
                    "supported": True,
                    "answer": answer,
                    "used_source_numbers": valid_indices,
                }
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

        # Safe fallback if response was plain text instead of JSON.
        if _UNSUPPORTED_PHRASE_RE.search(cleaned):
            return {
                "supported": False,
                "answer": cleaned,
                "used_source_numbers": [],
            }

        # Fallback: extract explicitly cited [Source N] markers if present, else
        # keep empty rather than guessing irrelevant chunks.
        cited = []
        for match in re.finditer(r"\[Source\s+(\d+)\]", cleaned, re.IGNORECASE):
            num = int(match.group(1))
            if 1 <= num <= max_source_index and num not in cited:
                cited.append(num)

        return {
            "supported": bool(cited),
            "answer": cleaned,
            "used_source_numbers": cited,
        }

    def generate_grounded_result(
        self,
        question: str,
        context_chunks: List[Dict[str, object]],
    ) -> Dict[str, object]:
        """Generate a grounded answer plus exact 1-based supporting source indices."""
        if not question or not question.strip():
            raise ValueError("Question cannot be empty.")
        if not context_chunks:
            raise ValueError("Context chunks are required for grounded generation.")

        prompt = self.build_context_prompt(
            question=question,
            context_chunks=context_chunks,
        )

        try:
            from google.genai import types

            client = self._get_client()
            config = types.GenerateContentConfig(
                system_instruction=GROUNDED_SYSTEM_INSTRUCTION,
                temperature=0.1,
                response_mime_type="application/json",
            )
            response = client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=config,
            )
            answer_text = getattr(response, "text", None)
            if not answer_text or not answer_text.strip():
                raise LLMServiceError("Gemini returned an empty answer.")
            return self._parse_structured_response(
                raw_text=answer_text,
                max_source_index=len(context_chunks),
            )
        except LLMServiceError:
            raise
        except Exception as exc:
            raise self._classify_error(exc) from exc

    def generate_grounded_answer(
        self,
        question: str,
        context_chunks: List[Dict[str, object]],
    ) -> str:
        """Backward-compatible helper returning only the grounded answer text."""
        result = self.generate_grounded_result(
            question=question,
            context_chunks=context_chunks,
        )
        return str(result["answer"])


gemini_service = GeminiService()
