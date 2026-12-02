"""Pydantic schemas for API request validation and response serialization."""

from datetime import datetime
from pydantic import BaseModel, Field, field_validator

#stores document data to return to clients  
class DocumentOut(BaseModel):
    """Serialized document metadata and optional summary returned to clients."""

    id: int
    filename: str
    file_type: str
    char_count: int
    page_count: int | None = None
    has_summary: bool
    summary: str | None = None
    access_mode: str = "all"  # "all" or "restricted"
    ocr_used: bool = False
    created_at: datetime

# stores document access data to return to super admin
class DocumentAccessOut(BaseModel):
    """Document-level access configuration returned to Super Admin."""

    document_id: int
    access_mode: str
    allowed_user_ids: list[int]

#stores document access update data to update access mode and allowed users  
class DocumentAccessUpdate(BaseModel):
    """Payload to update which standard users can access a document."""

    access_mode: str = Field(..., pattern="^(all|restricted)$")
    allowed_user_ids: list[int] = Field(default_factory=list)

#stores summary of document to return to client
class SummaryResponse(BaseModel):
    """Response returned by POST /api/documents/{doc_id}/summarize."""

    document_id: int
    summary: str
    cached: bool  # True if returned from DB cache, False if freshly generated

#stores question and session id to ask question about a document
class AskRequest(BaseModel):
    """Request body for asking a question about a document."""

    question: str = Field(..., min_length=1, max_length=2000)  # Required non-empty question
    session_id: int | None = None  # Optional existing chat session; None starts a new session

    @field_validator("question")
    @classmethod
    def strip_and_validate(cls, value: str) -> str:
        # Reject whitespace-only questions with 422 Unprocessable Entity
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty or whitespace.")
        return cleaned

#stores chat session data to return to client
class ChatSessionOut(BaseModel):
    """Serialized chat session metadata for the sidebar history list."""

    id: int
    document_id: int
    title: str
    created_at: datetime

#stores message data to return to client
class MessageOut(BaseModel):
    """Serialized single Q&A message."""

    id: int
    document_id: int
    session_id: int | None = None
    role: str
    content: str
    created_at: datetime

#stores response data to return to client
class AskResponse(BaseModel):
    """Response returned after answering a question, including updated session history."""

    document_id: int
    session_id: int
    answer: str
    history: list[MessageOut]

#stores response data to return to client
class HealthResponse(BaseModel):
    """Response returned by GET /api/health."""

    status: str
    ai_provider: str
    ai_configured: bool
    database: str

#stores response data to return to client
class UserOut(BaseModel):
    """Public user profile (never includes password_hash)."""

    id: int
    username: str
    role: str
    can_upload: bool = True


class UserUploadPermissionUpdate(BaseModel):
    """Super Admin payload for toggling whether a standard user can upload documents."""

    can_upload: bool

#stores login credentials to return to client
class LoginRequest(BaseModel):
    """Credentials payload for POST /api/auth/login."""

    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)

#stores register data to return to client
class RegisterRequest(BaseModel):
    """Payload for POST /api/auth/register to create a new standard user."""

    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3 or " " in cleaned:
            raise ValueError("Username must be at least 3 characters with no spaces.")
        return cleaned

#stores response data to return to client
class LoginResponse(BaseModel):
    """JWT access token and user profile returned on successful login."""

    access_token: str
    token_type: str = "bearer"
    user: UserOut
