"""ORM(Object-Relational Mapping) models for users, uploaded pharmaceutical documents, access control, chat sessions, and messages."""

from datetime import datetime, timezone  # UTC timestamp helpers
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint  # Column types & constraints
from sqlalchemy.orm import Mapped, mapped_column, relationship  # Typed ORM mappings

from app.database import Base

# PostgreSQL TEXT supports unlimited length for extracted documents and summaries
LongTextType = Text()


def utc_now() -> datetime:
    # Return current timezone-aware UTC datetime
    return datetime.now(timezone.utc)

#Stored user data
class User(Base):
    """Represents an authenticated user with an RBAC role."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)  # Primary key
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)  # Unique login name
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)  # PBKDF2 salt$hash
    role: Mapped[str] = mapped_column(
        String(32), nullable=False, default="user"
    )  # RBAC role: "super_admin" or "user"
    can_upload: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )  # Admin-controlled flag allowing/restricting document uploads for standard users
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


#stored uploaded document data
class Document(Base):
    """Represents an uploaded PDF, DOCX, or TXT document and its cached summary."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)  # Primary key
    filename: Mapped[str] = mapped_column(String(255), nullable=False)  # Original filename
    file_type: Mapped[str] = mapped_column(String(16), nullable=False)  # "pdf", "docx", or "txt"
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)  # Length of extracted text
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)  # PDF page count (None for TXT/DOCX)
    extracted_text: Mapped[str] = mapped_column(LongTextType, nullable=False)  # Full parsed document text
    summary: Mapped[str | None] = mapped_column(LongTextType, nullable=True)  # Cached AI summary
    access_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="all"
    )  # "all" (every user) or "restricted" (only users in document_access)
    ocr_used: Mapped[bool] = mapped_column(
        nullable=False, default=False
    )  # True when Vision OCR was applied to scanned PDF pages
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    # Delete child access rules, chunks, chat sessions, and messages automatically if document is deleted
    access_entries: Mapped[list["DocumentAccess"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
    )
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentChunk.chunk_index",
    )
    sessions: Mapped[list["ChatSession"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="ChatSession.id.desc()",
    )
    messages: Mapped[list["Message"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="Message.id",
    )


#stores users who can access a restricted document
class DocumentAccess(Base):
    """Maps which specific standard users can access a restricted document."""

    __tablename__ = "document_access"
    __table_args__ = (
        UniqueConstraint("document_id", "user_id", name="uq_doc_user_access"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="access_entries")

#stores chunk of document data 
class DocumentChunk(Base):
    """Stores a text chunk and its vector embedding for Traditional Vector RAG."""

    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(LongTextType, nullable=False)
    embedding_json: Mapped[str] = mapped_column(LongTextType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="chunks")

#store chat history
class ChatSession(Base):
    """Represents a preserved conversation thread for a document and user."""

    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)  # Primary key
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )  # Parent document ID
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )  # Owner user ID
    title: Mapped[str] = mapped_column(String(120), nullable=False)  # Short title from first question
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    # Link back to Document and child Message rows
    document: Mapped[Document] = relationship(back_populates="sessions")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="Message.id",
    )

#stores messages 
class Message(Base):
    """Represents a single user question or AI response in a document's Q&A history."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)  # Primary key
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )  # Parent document ID
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )  # Owner user ID (isolates per-user history)
    session_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=True
    )  # Parent ChatSession ID
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # "user" or "assistant"
    content: Mapped[str] = mapped_column(LongTextType, nullable=False)  # Message text
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="messages")
    session: Mapped[ChatSession | None] = relationship(back_populates="messages")
