from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.database import get_db
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.user import UserCreate, UserRead, UserUpdate
from app.services.activity import log_activity

router = APIRouter(
    prefix="/users",
    tags=["users"],
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)


@router.get("", response_model=list[UserRead])
def list_users(db: Session = Depends(get_db)) -> list[User]:
    """List all users ordered by creation timestamp (Admin only)."""
    return list(db.scalars(select(User).order_by(User.created_at.desc())))


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> User:
    """Create a new user account (Admin only)."""
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)
    db.flush()

    log_activity(
        db,
        action_type="user.created",
        message=f"Admin {current_admin.email} created user {user.email}",
        actor_id=current_admin.id,
        meta={"target_user_id": str(user.id), "role": user.role.value, "is_active": user.is_active},
    )
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: UUID,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> User:
    """Update user role, active status, email, or password (Admin only)."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    changes: dict[str, object] = {}

    if payload.email is not None and payload.email != user.email:
        conflict = db.scalar(select(User).where(User.email == payload.email))
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists",
            )
        user.email = payload.email
        changes["email"] = payload.email

    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
        changes["password_updated"] = True

    if payload.role is not None and payload.role != user.role:
        user.role = payload.role
        changes["role"] = payload.role.value

    if payload.is_active is not None and payload.is_active != user.is_active:
        user.is_active = payload.is_active
        changes["is_active"] = payload.is_active

    log_activity(
        db,
        action_type="user.updated",
        message=f"Admin {current_admin.email} updated user {user.email}",
        actor_id=current_admin.id,
        meta={"target_user_id": str(user.id), "changes": changes},
    )
    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> Response:
    """Delete a user account (Admin only)."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.id == current_admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admins cannot delete their own account",
        )

    target_email = user.email
    target_id = str(user.id)
    db.delete(user)

    log_activity(
        db,
        action_type="user.deleted",
        message=f"Admin {current_admin.email} deleted user {target_email}",
        actor_id=current_admin.id,
        meta={"target_user_id": target_id, "email": target_email},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
