from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.core.config import settings

security = HTTPBasic()


def require_admin(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    is_user_correct = credentials.username == settings.admin_username
    is_pass_correct = credentials.password == settings.admin_password

    if not (is_user_correct and is_pass_correct):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kredensial Admin tidak valid",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username