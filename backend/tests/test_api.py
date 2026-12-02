"""API & RBAC tests for Pharmsight Pharmaceutical Document Assistant."""

from collections.abc import Generator
import io
import docx
import fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.database import Base, get_db
from app.main import app
from app.services.auth_service import seed_default_users
from app.services.rag_service import chunk_text, cosine_similarity


@pytest.fixture(autouse=True)
def mock_rag_embeddings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide deterministic offline embeddings for all API tests."""

    def fake_embed_texts(settings: Settings, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for t in texts:
            lower = t.lower()
            vectors.append(
                [
                    1.0 if "keytruda" in lower or "ozempic" in lower else 0.1,
                    1.0 if "revenue" in lower or "market" in lower else 0.1,
                    float(len(t) % 10 + 1) / 10.0,
                ]
            )
        return vectors

    monkeypatch.setattr("app.services.rag_service.embed_texts", fake_embed_texts)
    monkeypatch.setattr(
        "app.services.document_parser.extract_text_from_image",
        lambda settings, image_bytes, page_num: "",
    )


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        seed_default_users(db)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    def override_get_settings() -> Settings:
        return Settings(
            ai_provider="gemini",
            gemini_api_key="test-key-for-mocked-calls",
            max_file_size_mb=1,
            jwt_secret_key="test-jwt-secret",
        )

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert res.status_code == 200
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _make_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    return doc.tobytes()


def test_unauthenticated_requests_rejected(client: TestClient) -> None:
    assert client.get("/api/documents").status_code == 401
    assert (
        client.post(
            "/api/documents/upload",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        ).status_code
        == 401
    )


def test_user_can_upload_but_admin_controls_access_delete_and_summarize(
    client: TestClient,
) -> None:
    admin_headers = _login(client, "admin", "admin123")
    user_headers = _login(client, "user", "user123")

    # Standard user can upload, and it defaults to 'restricted' (admin controls access)
    res = client.post(
        "/api/documents/upload",
        headers=user_headers,
        files={"file": ("user_notes.txt", b"User pharma data", "text/plain")},
    )
    assert res.status_code == 201
    user_doc_id = res.json()["id"]
    assert res.json()["access_mode"] == "restricted"

    # Standard user cannot summarize, delete, or change access control
    assert (
        client.post(f"/api/documents/{user_doc_id}/summarize", headers=user_headers).status_code
        == 403
    )
    assert (
        client.delete(f"/api/documents/{user_doc_id}", headers=user_headers).status_code == 403
    )
    assert (
        client.put(
            f"/api/documents/{user_doc_id}/access",
            headers=user_headers,
            json={"access_mode": "all", "allowed_user_ids": []},
        ).status_code
        == 403
    )

    # Admin can see the user's upload and control its access
    assert client.get(f"/api/documents/{user_doc_id}", headers=admin_headers).status_code == 200
    acc = client.put(
        f"/api/documents/{user_doc_id}/access",
        headers=admin_headers,
        json={"access_mode": "restricted", "allowed_user_ids": []},
    )
    assert acc.status_code == 200
    # Once admin revokes access, standard user gets 403
    assert client.get(f"/api/documents/{user_doc_id}", headers=user_headers).status_code == 403

    # Admin can restrict a standard user from uploading documents
    users = client.get("/api/auth/users", headers=admin_headers).json()
    std_user = next(u for u in users if u["username"] == "user")
    restrict = client.put(
        f"/api/auth/users/{std_user['id']}/upload-permission",
        headers=admin_headers,
        json={"can_upload": False},
    )
    assert restrict.status_code == 200
    assert restrict.json()["can_upload"] is False

    blocked_upload = client.post(
        "/api/documents/upload",
        headers=user_headers,
        files={"file": ("blocked.txt", b"Blocked", "text/plain")},
    )
    assert blocked_upload.status_code == 403

    # Admin can re-enable upload permission
    allow = client.put(
        f"/api/auth/users/{std_user['id']}/upload-permission",
        headers=admin_headers,
        json={"can_upload": True},
    )
    assert allow.status_code == 200
    assert allow.json()["can_upload"] is True


def test_upload_rejects_unsupported_file_type(client: TestClient) -> None:
    admin_headers = _login(client, "admin", "admin123")
    response = client.post(
        "/api/documents/upload",
        headers=admin_headers,
        files={"file": ("malware.exe", b"binary", "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "Unsupported file type" in response.json()["detail"]


def test_upload_rejects_empty_txt_and_blank_pdf(client: TestClient) -> None:
    admin_headers = _login(client, "admin", "admin123")

    res_txt = client.post(
        "/api/documents/upload",
        headers=admin_headers,
        files={"file": ("empty.txt", b"   \n\t ", "text/plain")},
    )
    assert res_txt.status_code == 400
    assert "No readable text" in res_txt.json()["detail"]

    res_pdf = client.post(
        "/api/documents/upload",
        headers=admin_headers,
        files={"file": ("scanned.pdf", _make_pdf_bytes(""), "application/pdf")},
    )
    assert res_pdf.status_code == 400
    assert "No readable text" in res_pdf.json()["detail"]


def test_admin_uploads_and_user_chats_with_isolated_history(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.routers.documents.generate_summary",
        lambda settings, text: "## Brief Overview\nMocked pharma summary.",
    )
    monkeypatch.setattr(
        "app.routers.documents.answer_question",
        lambda settings, document_text, question, history: (
            "Keytruda and Ozempic are mentioned."
        ),
    )

    admin_headers = _login(client, "admin", "admin123")
    user_headers = _login(client, "user", "user123")

    pdf_bytes = _make_pdf_bytes("Keytruda and Ozempic led 2024 pharmaceutical revenue.")
    upload_res = client.post(
        "/api/documents/upload",
        headers=admin_headers,
        files={"file": ("report.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_res.status_code == 201
    doc = upload_res.json()

    # Admin summarizes
    sum_res = client.post(
        f"/api/documents/{doc['id']}/summarize", headers=admin_headers
    )
    assert sum_res.status_code == 200
    assert sum_res.json()["cached"] is False

    # User sees document and asks question
    list_res = client.get("/api/documents", headers=user_headers)
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1
    assert "Mocked pharma summary" in list_res.json()[0]["summary"]

    ask_res = client.post(
        f"/api/documents/{doc['id']}/ask",
        headers=user_headers,
        json={"question": "Which pharmaceutical products are mentioned?"},
    )
    assert ask_res.status_code == 200
    session_1 = ask_res.json()["session_id"]
    assert "Keytruda" in ask_res.json()["answer"]
    assert len(ask_res.json()["history"]) == 2

    # Starting a new chat (session_id=None) preserves the old session
    ask_res_2 = client.post(
        f"/api/documents/{doc['id']}/ask",
        headers=user_headers,
        json={"question": "Summarize the revenue."},
    )
    assert ask_res_2.status_code == 200
    session_2 = ask_res_2.json()["session_id"]
    assert session_2 != session_1

    sessions_res = client.get(
        f"/api/documents/{doc['id']}/sessions", headers=user_headers
    )
    assert sessions_res.status_code == 200
    assert len(sessions_res.json()) == 2

    # User can still load session 1's preserved history; admin's own history is separate
    assert (
        len(
            client.get(
                f"/api/documents/{doc['id']}/history?session_id={session_1}",
                headers=user_headers,
            ).json()
        )
        == 2
    )
    assert len(client.get(f"/api/documents/{doc['id']}/history", headers=admin_headers).json()) == 0


def test_ask_rejects_blank_question_and_missing_doc(client: TestClient) -> None:
    admin_headers = _login(client, "admin", "admin123")
    user_headers = _login(client, "user", "user123")

    upload_res = client.post(
        "/api/documents/upload",
        headers=admin_headers,
        files={"file": ("notes.txt", b"Pharma market grew 7.4%.", "text/plain")},
    )
    doc_id = upload_res.json()["id"]

    assert (
        client.post(
            f"/api/documents/{doc_id}/ask",
            headers=user_headers,
            json={"question": "   "},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/documents/9999/summarize", headers=admin_headers
        ).status_code
        == 404
    )


def test_upload_docx_extracts_paragraphs_and_tables(client: TestClient) -> None:
    admin_headers = _login(client, "admin", "admin123")
    word_doc = docx.Document()
    word_doc.add_paragraph("Global Pharmaceutical Market Report")
    table = word_doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Product"
    table.cell(0, 1).text = "2025 Sales"
    table.cell(1, 0).text = "Keytruda"
    table.cell(1, 1).text = "$31.7B"

    buf = io.BytesIO()
    word_doc.save(buf)

    res = client.post(
        "/api/documents/upload",
        headers=admin_headers,
        files={
            "file": (
                "report.docx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["file_type"] == "docx"
    assert data["char_count"] > 40


def test_signup_creates_standard_user_and_rejects_duplicate(client: TestClient) -> None:
    res = client.post(
        "/api/auth/register",
        json={"username": "alice", "password": "secret123"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["user"]["username"] == "alice"
    assert body["user"]["role"] == "user"
    assert body["access_token"]

    dup = client.post(
        "/api/auth/register",
        json={"username": "alice", "password": "secret123"},
    )
    assert dup.status_code == 409


def test_super_admin_document_access_control(client: TestClient) -> None:
    admin_headers = _login(client, "admin", "admin123")
    user_headers = _login(client, "user", "user123")

    # Register a second standard user "alice"
    alice_res = client.post(
        "/api/auth/register",
        json={"username": "alice", "password": "secret123"},
    )
    alice_id = alice_res.json()["user"]["id"]
    alice_headers = {"Authorization": f"Bearer {alice_res.json()['access_token']}"}

    # Admin uploads a confidential report
    up = client.post(
        "/api/documents/upload",
        headers=admin_headers,
        files={"file": ("secret.txt", b"Internal oncology pipeline.", "text/plain")},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Restrict document to only "alice"
    acc = client.put(
        f"/api/documents/{doc_id}/access",
        headers=admin_headers,
        json={"access_mode": "restricted", "allowed_user_ids": [alice_id]},
    )
    assert acc.status_code == 200
    assert acc.json()["allowed_user_ids"] == [alice_id]

    # "user" cannot see or access the document
    assert len(client.get("/api/documents", headers=user_headers).json()) == 0
    assert client.get(f"/api/documents/{doc_id}", headers=user_headers).status_code == 403
    assert (
        client.post(
            f"/api/documents/{doc_id}/ask",
            headers=user_headers,
            json={"question": "What is in this file?"},
        ).status_code
        == 403
    )

    # "alice" CAN see the document
    alice_docs = client.get("/api/documents", headers=alice_headers).json()
    assert len(alice_docs) == 1
    assert alice_docs[0]["id"] == doc_id


def test_rag_chunking_and_cosine_similarity() -> None:
    sample = ("Pharmaceutical market grew 7.4%.\n" * 60).strip()
    chunks = chunk_text(sample, chunk_size=300, overlap=50)
    assert len(chunks) > 1
    assert all(len(c) <= 300 for c in chunks)

    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)


def test_upload_scanned_pdf_uses_vision_ocr(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_headers = _login(client, "admin", "admin123")
    monkeypatch.setattr(
        "app.services.document_parser.extract_text_from_image",
        lambda settings, image_bytes, page_num: (
            "| Drug | 2025 Revenue |\n| Keytruda | $31.7B |"
        ),
    )

    scanned_pdf = _make_pdf_bytes("")
    res = client.post(
        "/api/documents/upload",
        headers=admin_headers,
        files={"file": ("scanned_report.pdf", scanned_pdf, "application/pdf")},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["file_type"] == "pdf"
    assert body["ocr_used"] is True
    assert body["char_count"] > 20
