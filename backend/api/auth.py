"""
Authentication router — POST /auth/login
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from backend.core.config import settings
from backend.core.security import create_access_token, verify_password, hash_password
from backend.schemas.api import LoginRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["auth"])

# Lazy-init to avoid module-level hashing cost / bcrypt import issues
_admin_hash: str | None = None


def _get_admin_hash() -> str:
    global _admin_hash
    if _admin_hash is None:
        _admin_hash = hash_password(settings.ADMIN_PASSWORD)
    return _admin_hash


@router.post("/login", 
    response_model=TokenResponse,
    summary="User Login",
    description="""
    Authenticate with username and password to obtain a JWT access token.
    
    The token should be included in subsequent requests as a Bearer token in the Authorization header.
    
    **Token Lifetime:** 24 hours (configurable via ACCESS_TOKEN_EXPIRE_MINUTES)
    
    **Example:**
    ```json
    {
      "username": "admin",
      "password": "yourpassword"
    }
    ```
    """,
    responses={
        200: {
            "description": "Login successful, returns JWT token",
            "content": {
                "application/json": {
                    "example": {
                        "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                        "token_type": "bearer"
                    }
                }
            }
        },
        401: {
            "description": "Invalid credentials",
            "content": {
                "application/json": {
                    "example": {"detail": "Invalid credentials"}
                }
            }
        }
    }
)
async def login(body: LoginRequest) -> TokenResponse:
    if body.username != settings.ADMIN_USERNAME or not verify_password(
        body.password, _get_admin_hash()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    token = create_access_token(data={"sub": body.username})
    return TokenResponse(access_token=token)
