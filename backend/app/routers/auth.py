"""Authentication endpoints for signup, login, user listing, and current profile."""

from fastapi import APIRouter, Depends, HTTPException, status  # Routing & HTTP error helpers
from sqlalchemy import select  # Typed SQL SELECT builder
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models import User
from app.schemas import LoginRequest, LoginResponse, RegisterRequest, UserOut
from app.services.auth_service import (
    create_access_token,
    get_current_user,
    hash_password,
    require_super_admin,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])  # All routes under /api/auth


@router.post("/register", response_model=LoginResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    """Register a new standard user account and return a JWT token."""
    existing = db.scalar(select(User).where(User.username == payload.username))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username is already taken.",
        )

    # New sign-ups always receive the standard 'user' role (never super_admin)
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role="user",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user, settings)
    return LoginResponse(
        access_token=token,
        user=UserOut(id=user.id, username=user.username, role=user.role),
    )


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    """Authenticate user with username/password and return a JWT token."""
    # Look up user by trimmed username
    user = db.scalar(select(User).where(User.username == payload.username.strip()))
    # Reject unknown username or wrong password with 401 Unauthorized
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    # Sign a new JWT containing user id, username, and role
    token = create_access_token(user, settings)
    return LoginResponse(
        access_token=token,
        user=UserOut(id=user.id, username=user.username, role=user.role),
    )


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return the currently authenticated user's profile and role."""
    return UserOut(
        id=current_user.id,
        username=current_user.username,
        role=current_user.role,
    )


@router.get("/users", response_model=list[UserOut])
def list_standard_users(
    _: User = Depends(require_super_admin),  # RBAC: Super Admin only
    db: Session = Depends(get_db),
) -> list[UserOut]:
    """Super Admin only: List all standard user accounts for document access control."""
    users = db.scalars(
        select(User).where(User.role == "user").order_by(User.username.asc())
    ).all()
    return [UserOut(id=u.id, username=u.username, role=u.role) for u in users]
