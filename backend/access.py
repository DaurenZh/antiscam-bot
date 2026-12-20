import os
from secrets import compare_digest

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

session = APIRouter(prefix="/api/session", tags=["session"])


class SignIn(BaseModel):
    password: str = Field(min_length=1, max_length=512)


def signed_in(request: Request) -> bool:
    if not os.getenv("APP_SHARED_PASSWORD"):
        return True
    return request.session.get("signed_in") is True


def require_access(request: Request) -> None:
    if not signed_in(request):
        raise HTTPException(status_code=401, detail="sign_in_required")


@session.get("")
def session_state(request: Request):
    return {"signed_in": signed_in(request)}


@session.post("")
def sign_in(payload: SignIn, request: Request):
    password = os.getenv("APP_SHARED_PASSWORD")
    if password:
        if not compare_digest(payload.password.encode(), password.encode()):
            raise HTTPException(status_code=401, detail="wrong_password")
        request.session["signed_in"] = True
    return {"signed_in": True}
