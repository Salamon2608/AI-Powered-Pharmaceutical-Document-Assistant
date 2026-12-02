"""AI service for document summarization, grounded Q&A, and Vision OCR."""

import base64
import time  # Used for brief backoff between fallback model attempts
from typing import Any, Sequence
from app.config import Settings
#set constants for context and history turns
MAX_CONTEXT_CHARS = 120_000  # Safety cap so very large files fit in prompt context
MAX_HISTORY_TURNS = 8        # Number of recent messages included for follow-up context

# System prompt enforcing factual, document-only summarization
SUMMARY_SYSTEM_PROMPT = (
    "You are Pharmsight, an expert pharmaceutical market and medical research analyst. "
    "Summarize only the facts present in the provided document. Do not invent figures, "
    "products, or claims not supported by the text."
)

# Structured 4-section summary prompt matching case study requirements
SUMMARY_USER_TEMPLATE = """Analyze the following pharmaceutical document and produce a clear, well-structured summary in Markdown with these exact four sections:

## Brief Overview
Provide a concise 2-3 sentence overview of the document's scope and purpose.

## Key Findings
- Bullet list of the most important quantitative and qualitative findings.

## Important Insights
- Bullet list of strategic, clinical, or competitive insights derived from the text.

## Relevant Business Information
- Bullet list of products, therapeutic areas, market performance, competitors, opportunities, and challenges mentioned.

If any section has limited information in the document, state that clearly rather than speculating.

Document Content:
\"\"\"
{document_text}
\"\"\"
"""

# System prompt for grounded Q&A with a friendly redirect only for truly off-topic queries
QA_SYSTEM_PROMPT = """You are Pharmsight AI, a friendly and helpful document research assistant.

RULES:
1. Answer the user's question using the provided document excerpts and conversation context whenever possible.
2. Requests like "summarize this", "summaries this", "what is this about", "give an overview", or "explain this PDF/document" ARE about the loaded document — ALWAYS answer them by summarizing or explaining the provided document excerpts clearly.
3. If the user asks about a term, topic, product, or condition that IS mentioned in the document excerpts (e.g., "diabetes", "GLP-1", "Keytruda") even if the document does not define it in detail, ALWAYS answer: first state how it appears in the document, and then provide a helpful, accurate general explanation of that term. Never fabricate document-specific statistics, sales figures, or claims.
4. ONLY if the question is completely unrelated to the loaded document and none of its topics/keywords appear in the excerpts (e.g., coding questions like "write a C++ program", weather, sports, unrelated trivia), respond warmly:
   "I'm Pharmsight AI, your document assistant! I'm best at helping you explore the insights, findings, and data within the uploaded report. Try asking me things like 'What are the key findings?' or 'Summarize this document' 😊"
5. Keep answers clear, concise, and conversational."""

# System prompt for Vision OCR — tells the model to transcribe verbatim and preserve tables as Markdown
OCR_SYSTEM_PROMPT = (
    "You are a precision document OCR transcription engine. Transcribe every word, heading, "
    "and number visible on the page verbatim. Format any tables as clean Markdown tables using "
    "'|' column separators. If the page is completely blank, reply with an empty string only. "
    "Never summarize, interpret, or invent content."
)


class AIServiceError(Exception):
    """Raised when the AI provider is misconfigured or fails to respond."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)  # Store the human-readable error message on Exception
        self.message = message     # Expose .message for FastAPI HTTPException detail
        self.status_code = status_code  # HTTP status code (503 for missing key/overload, 502 for bad gateway)


def _truncate_document(text: str) -> str:
    # Truncate oversized documents cleanly with an explicit note
    if len(text) <= MAX_CONTEXT_CHARS:  # Fast path: document already fits within context budget
        return text
    return (
        text[:MAX_CONTEXT_CHARS]  # Slice to the first 120,000 characters
        + "\n\n[Note: Document truncated due to length limit.]"  # Warn the LLM that tail content was cut
    )


def _generate_gemini_with_fallback(
    settings: Settings, contents: Any, system_instruction: str | None = None
) -> str:
    """Call Gemini with automatic fallback from primary model to gemini-3.5-flash on 503/429."""
    from google import genai  # Lazy-import Google GenAI SDK so OpenAI-only setups don't need it
    from google.genai import types  # Configuration & multimodal Part types

    client = genai.Client(api_key=settings.gemini_api_key)  # Initialize Gemini client with API key
    candidate_models = [settings.gemini_model]  # Start with the configured primary Gemini model
    if settings.gemini_model != "gemini-3.5-flash":  # Add flash model as backup if primary is different
        candidate_models.append("gemini-3.5-flash")

    config = types.GenerateContentConfig(
        system_instruction=system_instruction,  # Attach system prompt rules
        temperature=0.2,  # Low temperature for factual, deterministic answers
    )

    last_exc: Exception | None = None  # Track the last transient error if all models fail
    for model_name in candidate_models:
        try:
            response = client.models.generate_content(  # Call Gemini API (supports text or multimodal parts)
                model=model_name,
                contents=contents,
                config=config,
            )
            return (response.text or "").strip()  # Return trimmed text or empty string
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            # Retry on transient 503 overload or 429 rate-limit errors using the fallback model
            if "503" in msg or "UNAVAILABLE" in msg or "429" in msg:
                time.sleep(0.5)  # Brief 500ms backoff before trying the next model
                continue
            raise  # Immediately re-raise non-transient errors (e.g., invalid API key)
    assert last_exc is not None
    raise last_exc  # Surface the final exception if every candidate model failed


#call LLM 
def _call_llm(settings: Settings, system_prompt: str, user_prompt: str) -> str:
    # Fail fast with 503 if no API key is configured in backend/.env
    if not settings.is_ai_configured:
        raise AIServiceError(
            "AI API key is not configured. Please set GEMINI_API_KEY or OPENAI_API_KEY in backend/.env.",
            status_code=503,
        )

    provider = settings.ai_provider.strip().lower()  # Normalize provider name ("gemini" or "openai")
    try:
        if provider == "openai":
            from openai import OpenAI  # Lazy-import OpenAI SDK

            client = OpenAI(api_key=settings.openai_api_key)  # Initialize OpenAI client
            response = client.chat.completions.create(  # Call OpenAI Chat Completions API
                model=settings.openai_model,
                temperature=0.2,  # Low temperature for factual output
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = response.choices[0].message.content  # Extract assistant message text
            if not content:
                raise AIServiceError("OpenAI returned an empty response.")
            return content.strip()

        # Default path: call Gemini with automatic fallback
        text = _generate_gemini_with_fallback(
            settings=settings,
            contents=user_prompt,
            system_instruction=system_prompt,
        )
        if not text:
            raise AIServiceError("Gemini returned an empty response.")
        return text
    except AIServiceError:
        raise  # Preserve already-formatted AIServiceError without wrapping
    except Exception as exc:
        detail = str(exc)
        if "503" in detail or "UNAVAILABLE" in detail:  # Friendly 503 message when model is overloaded
            raise AIServiceError(
                f"The AI model ({settings.gemini_model}) is temporarily overloaded (503). Please try again in a few seconds.",
                status_code=503,
            ) from exc
        raise AIServiceError(  # Wrap unexpected SDK/network errors into a clean 502 error
            f"Failed to get a response from the AI service ({provider}). Please check your API key, model name, and network."
        ) from exc


#extract text from image
def extract_text_from_image(
    settings: Settings, image_bytes: bytes, page_num: int
) -> str:
    """Transcribe text and Markdown tables from a rendered PDF page image using Vision AI."""
    if not settings.is_ai_configured:  # Skip OCR silently if no AI key is configured
        return ""

    provider = settings.ai_provider.strip().lower()  # Select Vision provider
    prompt = f"Transcribe all text and tables from page {page_num} verbatim."  # Page-specific OCR instruction

    try:
        if provider == "openai":
            from openai import OpenAI

            b64 = base64.b64encode(image_bytes).decode("ascii")  # Encode PNG bytes as base64 data URI
            client = OpenAI(api_key=settings.openai_api_key)
            response = client.chat.completions.create(  # Send image + OCR prompt to OpenAI Vision
                model=settings.openai_model,
                temperature=0.1,  # Very low temperature for exact verbatim transcription
                messages=[
                    {"role": "system", "content": OCR_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/png;base64,{b64}"},
                            },
                        ],
                    },
                ],
            )
            return (response.choices[0].message.content or "").strip()

        from google.genai import types

        # Build multimodal payload: text instruction + raw PNG bytes
        parts = [
            prompt,
            types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
        ]
        return _generate_gemini_with_fallback(  # Run Gemini Vision with automatic fallback
            settings=settings,
            contents=parts,
            system_instruction=OCR_SYSTEM_PROMPT,
        )
    except Exception as exc:
        raise AIServiceError(  # Surface Vision OCR failure with page number and provider
            f"Vision OCR failed on page {page_num} ({provider}): {exc}"
        ) from exc


def generate_summary(settings: Settings, document_text: str) -> str:
    """Generate a structured 4-section pharmaceutical summary."""
    prompt = SUMMARY_USER_TEMPLATE.format(  # Inject truncated document text into the 4-section template
        document_text=_truncate_document(document_text)
    )
    return _call_llm(settings, SUMMARY_SYSTEM_PROMPT, prompt)  # Call configured LLM


def answer_question(
    settings: Settings,
    document_text: str,
    question: str,
    history: Sequence[tuple[str, str]] = (),
) -> str:
    """Answer a user question strictly grounded in the uploaded document."""
    recent_history = list(history)[-MAX_HISTORY_TURNS:]  # Keep only the last 8 turns for context
    history_block = ""
    if recent_history:
        formatted = "\n".join(  # Format each past turn as "User: ..." or "Assistant: ..."
            f"{role.capitalize()}: {content}" for role, content in recent_history
        )
        history_block = f"\nRecent Conversation:\n{formatted}\n"

    # Combine RAG-retrieved document excerpts, chat history, and the current question
    user_prompt = (
        f"Retrieved Document Excerpts (Vector RAG):\n\"\"\"\n{_truncate_document(document_text)}\n\"\"\"\n"
        f"{history_block}"
        f"\nUser Question: {question}"
    )
    return _call_llm(settings, QA_SYSTEM_PROMPT, user_prompt)  # Generate grounded Q&A response
