"""Authentication, password hashing, JWT tokens, and RBAC dependencies."""

from datetime import datetime, timedelta, timezone  # Token expiration timestamps
import hashlib  # Built-in PBKDF2-HMAC-SHA256 password hashing
import hmac  # Constant-time hash comparison to prevent timing attacks
import secrets  # Cryptographically secure random salt generator
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer  # Reads Authorization: Bearer <token>
import jwt  # PyJWT for encoding/decoding HS256 tokens
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models import User

# auto_error=False lets us return a custom 401 message when header is missing
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_hex(16)  # 32-char random hex salt
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return f"{salt}${digest}"  # Store salt and hash together


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        salt, expected = stored_hash.split("$", 1)  # Split stored "salt$digest"
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return hmac.compare_digest(digest, expected)  # Constant-time equality check


def create_access_token(user: User, settings: Settings) -> str:
    """Create a signed JWT access token containing user ID and role."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),  # Subject claim stores user ID
        "username": user.username,
        "role": user.role,
        "iat": now,  # Issued-at timestamp
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),  # Expiry timestamp
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm="HS256")


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """Validate Bearer JWT and return the authenticated User."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        # Decode and verify JWT signature + expiration
        payload = jwt.decode(
            credentials.credentials, settings.jwt_secret_key, algorithms=["HS256"]
        )
        user_id = int(payload["sub"])
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc

    # Fetch fresh user record from DB
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found.",
        )
    return user


def require_super_admin(current_user: User = Depends(get_current_user)) -> User:
    """Restrict an endpoint to users with the 'super_admin' role."""
    if current_user.role != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin privileges are required for this action.",
        )
    return current_user


def seed_default_users(db: Session) -> None:
    """Create default Super Admin and User demo accounts if missing."""
    defaults = [
        ("admin", "admin123", "super_admin"),
        ("user", "user123", "user"),
    ]
    created = False
    for username, password, role in defaults:
        # Only insert if username does not already exist
        existing = db.scalar(select(User).where(User.username == username))
        if not existing:
            db.add(
                User(
                    username=username,
                    password_hash=hash_password(password),
                    role=role,
                )
            )
            created = True
    if created:
        db.commit()  # Persist newly seeded accounts
