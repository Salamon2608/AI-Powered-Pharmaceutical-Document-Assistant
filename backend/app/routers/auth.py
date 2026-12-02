"""Authentication endpoints for signup, login, user listing, and current profile."""

from fastapi import APIRouter, Depends, HTTPException, status  # Routing & HTTP error helpers
from sqlalchemy import select  # Typed SQL SELECT builder
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models import User
from app.schemas import (
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    UserOut,
    UserUploadPermissionUpdate,
)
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
    # Check if the requested username is already taken in PostgreSQL
    existing = db.scalar(select(User).where(User.username == payload.username))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,  # 409 Conflict for duplicate username
            detail="Username is already taken.",
        )

    # New sign-ups always receive the standard 'user' role (never super_admin)
    user = User(
        username=payload.username,                  # Validated & trimmed username from schema
        password_hash=hash_password(payload.password),  # PBKDF2-HMAC-SHA256 salted hash
        role="user",                                # Enforce standard user role on self-signup
    )
    db.add(user)      # Stage new User row in SQLAlchemy session
    db.commit()       # Persist user to database
    db.refresh(user)  # Reload to populate auto-generated user.id

    token = create_access_token(user, settings)  # Issue signed JWT so user is logged in immediately
    return LoginResponse(
        access_token=token,
        user=UserOut(
            id=user.id,
            username=user.username,
            role=user.role,
            can_upload=user.can_upload,
        ),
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
        user=UserOut(
            id=user.id,
            username=user.username,
            role=user.role,
            can_upload=user.can_upload,
        ),
    )


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return the currently authenticated user's profile and role."""
    return UserOut(  # Built directly from the validated JWT user dependency
        id=current_user.id,
        username=current_user.username,
        role=current_user.role,
        can_upload=current_user.can_upload,
    )


@router.get("/users", response_model=list[UserOut])
def list_standard_users(
    _: User = Depends(require_super_admin),  # RBAC: Super Admin only
    db: Session = Depends(get_db),
) -> list[UserOut]:
    """Super Admin only: List all standard user accounts for document access control."""
    users = db.scalars(  # Query all standard users sorted alphabetically by username
        select(User).where(User.role == "user").order_by(User.username.asc())
    ).all()
    return [
        UserOut(id=u.id, username=u.username, role=u.role, can_upload=u.can_upload)
        for u in users
    ]


@router.put("/users/{user_id}/upload-permission", response_model=UserOut)
def update_user_upload_permission(
    user_id: int,
    payload: UserUploadPermissionUpdate,
    _: User = Depends(require_super_admin),  # RBAC: Super Admin only
    db: Session = Depends(get_db),
) -> UserOut:
    """Super Admin only: Allow or restrict document uploads for a standard user."""
    user = db.get(User, user_id)
    if not user or user.role != "user":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Standard user not found.",
        )
    user.can_upload = payload.can_upload
    db.commit()
    db.refresh(user)
    return UserOut(
        id=user.id,
        username=user.username,
        role=user.role,
        can_upload=user.can_upload,
    )
