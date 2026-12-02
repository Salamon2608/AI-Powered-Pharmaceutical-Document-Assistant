"""REST API endpoints for document upload, access control, summarization, and multi-session Q&A."""

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models import ChatSession, Document, DocumentAccess, Message, User
from app.schemas import (
    AskRequest,
    AskResponse,
    ChatSessionOut,
    DocumentAccessOut,
    DocumentAccessUpdate,
    DocumentOut,
    MessageOut,
    SummaryResponse,
)
from app.services.ai_service import AIServiceError, answer_question, generate_summary
from app.services.auth_service import get_current_user, require_super_admin
from app.services.document_parser import DocumentValidationError, parse_document
from app.services.rag_service import index_document_chunks, retrieve_relevant_chunks

router = APIRouter(prefix="/api/documents", tags=["documents"])  # All routes under /api/documents


def _to_document_out(doc: Document) -> DocumentOut:
    # Convert ORM Document model to API response schema
    return DocumentOut(
        id=doc.id,
        filename=doc.filename,
        file_type=doc.file_type,
        char_count=doc.char_count,
        page_count=doc.page_count,
        has_summary=bool(doc.summary),
        summary=doc.summary,
        access_mode=doc.access_mode,
        ocr_used=bool(doc.ocr_used),
        created_at=doc.created_at,
    )


def _to_message_out(m: Message) -> MessageOut:
    # Convert ORM Message model to API response schema
    return MessageOut(
        id=m.id,
        document_id=m.document_id,
        session_id=m.session_id,
        role=m.role,
        content=m.content,
        created_at=m.created_at,
    )


def _get_document_or_404(db: Session, doc_id: int) -> Document:
    # Fetch document by primary key or raise 404 Not Found
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document with id {doc_id} was not found.",
        )
    return doc

#_require_document_access is a function that checks if the user has access to the document
def _require_document_access(db: Session, doc: Document, user: User) -> None:
    # Super Admin and documents set to 'all' are always accessible
    if user.role == "super_admin" or doc.access_mode == "all":
        return
    # For restricted documents, verify explicit grant in document_access table
    granted = db.scalar(
        select(DocumentAccess).where(
            DocumentAccess.document_id == doc.id,
            DocumentAccess.user_id == user.id,
        )
    )
    if not granted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this document.",
        )


def _make_session_title(question: str) -> str:
    # Generate a concise sidebar title from the first question in a chat session
    cleaned = " ".join(question.strip().split())
    return cleaned[:77] + "..." if len(cleaned) > 80 else cleaned


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),  # Any logged-in user can upload; Super Admin controls access
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    """Upload a PDF, DOCX, or TXT file, extract text, and store it.

    Super Admin uploads default to 'all' access; standard user uploads default to
    'restricted' (visible to the uploader and Super Admin until Super Admin changes access).
    """
    if current_user.role != "super_admin" and not current_user.can_upload:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Upload permission has been restricted by an administrator.",
        )

    raw_bytes = await file.read()  # Read uploaded file bytes into memory
    try:
        parsed = parse_document(  # Validate extension/size and extract text + tables + Vision OCR
            filename=file.filename or "",
            content=raw_bytes,
            max_size_bytes=settings.max_file_size_bytes,
            settings=settings,
        )
    except DocumentValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    is_admin = current_user.role == "super_admin"
    # Persist document metadata, extracted text, and RAG vector chunks to PostgreSQL
    doc = Document(
        filename=parsed.filename,
        file_type=parsed.file_type,
        char_count=parsed.char_count,
        page_count=parsed.page_count,
        extracted_text=parsed.text,
        access_mode="all" if is_admin else "restricted",  # Admin controls visibility of user uploads
        ocr_used=parsed.ocr_used,
    )
    db.add(doc)
    db.flush()  # Obtain doc.id before inserting child DocumentAccess / DocumentChunk rows
    if not is_admin:
        # Grant the uploading user access to their own uploaded document
        db.add(DocumentAccess(document_id=doc.id, user_id=current_user.id))
    try:
        index_document_chunks(db, settings, doc.id, parsed.text)  # Chunk text & store embeddings for RAG
    except AIServiceError as exc:
        db.rollback()  # Roll back the Document row if embedding fails so no partial record remains
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    db.commit()       # Commit Document + DocumentChunk rows atomically
    db.refresh(doc)   # Reload to get auto-generated ID and timestamp
    return _to_document_out(doc)


@router.get("", response_model=list[DocumentOut])
def list_documents(
    current_user: User = Depends(get_current_user),  # RBAC: Any authenticated user
    db: Session = Depends(get_db),
) -> list[DocumentOut]:
    """List documents visible to the current user (all for Super Admin, permitted for User)."""
    docs = db.scalars(select(Document).order_by(Document.id.desc())).all()  # Newest documents first
    if current_user.role == "super_admin":  # Super Admin sees every uploaded document
        return [_to_document_out(doc) for doc in docs]

    # Filter restricted documents to those explicitly granted to this user
    granted_ids = set(
        db.scalars(
            select(DocumentAccess.document_id).where(
                DocumentAccess.user_id == current_user.id
            )
        ).all()
    )
    return [
        _to_document_out(doc)
        for doc in docs
        if doc.access_mode == "all" or doc.id in granted_ids  # Allow public ('all') or explicitly granted docs
    ]


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(
    doc_id: int,
    current_user: User = Depends(get_current_user),  # RBAC: Any authenticated user
    db: Session = Depends(get_db),
) -> DocumentOut:
    """Retrieve metadata and cached summary for a single permitted document."""
    doc = _get_document_or_404(db, doc_id)          # Fetch document or raise 404
    _require_document_access(db, doc, current_user) # Enforce RBAC / document_access check
    return _to_document_out(doc)


@router.get("/{doc_id}/access", response_model=DocumentAccessOut)
def get_document_access(
    doc_id: int,
    _: User = Depends(require_super_admin),  # RBAC: Super Admin only
    db: Session = Depends(get_db),
) -> DocumentAccessOut:
    """Super Admin only: Get access mode and allowed user IDs for a document."""
    doc = _get_document_or_404(db, doc_id)
    user_ids = list(  # Fetch all user IDs currently granted access to this document
        db.scalars(
            select(DocumentAccess.user_id).where(
                DocumentAccess.document_id == doc.id
            )
        ).all()
    )
    return DocumentAccessOut(
        document_id=doc.id,
        access_mode=doc.access_mode,
        allowed_user_ids=user_ids,
    )


@router.put("/{doc_id}/access", response_model=DocumentAccessOut)
def update_document_access(
    doc_id: int,
    payload: DocumentAccessUpdate,
    _: User = Depends(require_super_admin),  # RBAC: Super Admin only
    db: Session = Depends(get_db),
) -> DocumentAccessOut:
    """Super Admin only: Set whether all users or specific users can access a document."""
    doc = _get_document_or_404(db, doc_id)
    doc.access_mode = payload.access_mode  # Update mode to "all" or "restricted"

    # Replace existing explicit access rows for this document
    db.query(DocumentAccess).filter(
        DocumentAccess.document_id == doc.id
    ).delete(synchronize_session=False)

    valid_ids: list[int] = []
    if payload.access_mode == "restricted" and payload.allowed_user_ids:
        # Only grant access to valid existing standard user accounts
        valid_ids = list(
            db.scalars(
                select(User.id).where(
                    User.id.in_(payload.allowed_user_ids),
                    User.role == "user",
                )
            ).all()
        )
        for uid in valid_ids:  # Insert one DocumentAccess row per permitted user
            db.add(DocumentAccess(document_id=doc.id, user_id=uid))

    db.commit()  # Save access_mode and updated permission rows
    return DocumentAccessOut(
        document_id=doc.id,
        access_mode=doc.access_mode,
        allowed_user_ids=valid_ids,
    )


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: int,
    _: User = Depends(require_super_admin),  # RBAC: Super Admin only
    db: Session = Depends(get_db),
) -> None:
    """Super Admin only: Delete a document and its Q&A history."""
    doc = _get_document_or_404(db, doc_id)
    db.delete(doc)  # Cascades to chunks, sessions, messages, and access rules
    db.commit()


@router.post("/{doc_id}/summarize", response_model=SummaryResponse)
def summarize_document(
    doc_id: int,
    force: bool = Query(default=False, description="Regenerate even if cached"),
    _: User = Depends(require_super_admin),  # RBAC: Super Admin only
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SummaryResponse:
    """Super Admin only: Generate (or return cached) AI summary for the document."""
    doc = _get_document_or_404(db, doc_id)
    if doc.summary and not force:  # Return cached summary without calling the LLM again
        return SummaryResponse(document_id=doc.id, summary=doc.summary, cached=True)

    try:
        summary = generate_summary(settings, doc.extracted_text)  # Generate 4-section summary via LLM
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    doc.summary = summary  # Cache generated summary on the Document row
    db.commit()
    db.refresh(doc)
    return SummaryResponse(document_id=doc.id, summary=summary, cached=False)


@router.get("/{doc_id}/sessions", response_model=list[ChatSessionOut])
def list_chat_sessions(
    doc_id: int,
    current_user: User = Depends(get_current_user),  # Scoped to current user
    db: Session = Depends(get_db),
) -> list[ChatSessionOut]:
    """Authenticated users: List their saved chat sessions for a permitted document."""
    doc = _get_document_or_404(db, doc_id)
    _require_document_access(db, doc, current_user)
    sessions = db.scalars(  # Fetch only this user's sessions for this document, newest first
        select(ChatSession)
        .where(
            ChatSession.document_id == doc.id,
            ChatSession.user_id == current_user.id,
        )
        .order_by(ChatSession.id.desc())
    ).all()
    return [
        ChatSessionOut(
            id=s.id,
            document_id=s.document_id,
            title=s.title,
            created_at=s.created_at,
        )
        for s in sessions
    ]


@router.post("/{doc_id}/ask", response_model=AskResponse)
def ask_document_question(
    doc_id: int,
    payload: AskRequest,
    current_user: User = Depends(get_current_user),  # Scoped to current user
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AskResponse:
    """Authenticated users: Ask a question in an existing or newly created chat session."""
    doc = _get_document_or_404(db, doc_id)
    _require_document_access(db, doc, current_user)

    # Validate existing session if session_id was supplied
    session: ChatSession | None = None
    if payload.session_id is not None:
        session = db.get(ChatSession, payload.session_id)
        if (  # Prevent accessing another user's or another document's session
            not session
            or session.document_id != doc.id
            or session.user_id != current_user.id
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chat session not found.",
            )

    # Load prior messages in this session for conversational context
    if session is not None:
        prior_messages = db.scalars(
            select(Message)
            .where(
                Message.document_id == doc.id,
                Message.user_id == current_user.id,
                Message.session_id == session.id,
            )
            .order_by(Message.id.asc())  # Chronological order for conversation history
        ).all()
        history_pairs = [(m.role, m.content) for m in prior_messages]
    else:
        history_pairs = []

    try:
        # Traditional Vector RAG: embed question and retrieve top-K matching chunks
        retrieved = retrieve_relevant_chunks(
            db=db,
            settings=settings,
            document_id=doc.id,
            document_text=doc.extracted_text,
            question=payload.question,
        )
        # Format top-K chunks with similarity scores into the prompt context
        rag_context = "\n\n---\n\n".join(
            f"[Excerpt {idx + 1} | similarity={score:.3f}]\n{chunk_text}"
            for idx, chunk_text, score in retrieved
        )
        answer = answer_question(  # Call LLM with RAG excerpts (fallback to full text if empty)
            settings=settings,
            document_text=rag_context or doc.extracted_text,
            question=payload.question,
            history=history_pairs,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # Create a new ChatSession if this is the first message in a New Chat
    if session is None:
        session = ChatSession(
            document_id=doc.id,
            user_id=current_user.id,
            title=_make_session_title(payload.question),  # Title derived from first question
        )
        db.add(session)
        db.flush()  # Populate session.id before inserting child Message rows

    # Persist both the user's question and the AI's answer
    user_msg = Message(
        document_id=doc.id,
        user_id=current_user.id,
        session_id=session.id,
        role="user",
        content=payload.question,
    )
    assistant_msg = Message(
        document_id=doc.id,
        user_id=current_user.id,
        session_id=session.id,
        role="assistant",
        content=answer,
    )
    db.add_all([user_msg, assistant_msg])  # Insert both turns in one transaction
    db.commit()

    # Return full updated message list for this session
    updated_history = db.scalars(
        select(Message)
        .where(
            Message.document_id == doc.id,
            Message.user_id == current_user.id,
            Message.session_id == session.id,
        )
        .order_by(Message.id.asc())
    ).all()

    return AskResponse(
        document_id=doc.id,
        session_id=session.id,
        answer=answer,
        history=[_to_message_out(m) for m in updated_history],
    )


@router.get("/{doc_id}/history", response_model=list[MessageOut])
def get_document_history(
    doc_id: int,
    session_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MessageOut]:
    """Authenticated users: Return Q&A history for a session (or latest session)."""
    doc = _get_document_or_404(db, doc_id)
    _require_document_access(db, doc, current_user)

    target_session_id = session_id
    if target_session_id is None:  # If no session_id passed, default to user's most recent session
        latest = db.scalar(
            select(ChatSession)
            .where(
                ChatSession.document_id == doc.id,
                ChatSession.user_id == current_user.id,
            )
            .order_by(ChatSession.id.desc())
        )
        if latest:
            target_session_id = latest.id

    query = select(Message).where(  # Base query scoped to document and current user
        Message.document_id == doc.id,
        Message.user_id == current_user.id,
    )
    if target_session_id is not None:  # Filter by selected/latest session
        query = query.where(Message.session_id == target_session_id)
    else:  # Legacy fallback if no ChatSession exists yet
        query = query.where(Message.session_id.is_(None))

    messages = db.scalars(query.order_by(Message.id.asc())).all()  # Return chronological messages
    return [_to_message_out(m) for m in messages]
