from hashlib import sha256

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.logging import REQUEST_ID_HEADER


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "request_id": request.state.request_id},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        if request.method == "POST" and request.url.path == "/api/v1/auth/login" and isinstance(exc.body, dict):
            email = exc.body.get("email")
            if isinstance(email, str) and len(email) <= 255:
                try:
                    encoded_email = email.strip().casefold().encode("utf-8")
                except UnicodeEncodeError:
                    # Invalid JSON Unicode cannot identify an email safely.
                    pass
                else:
                    request.state.login_audit = {"email_sha256_prefix": sha256(encoded_email).hexdigest()[:12]}
        errors = [
            {"location": error["loc"], "type": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"detail": errors, "request_id": request.state.request_id},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        identifier = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": identifier},
            headers={REQUEST_ID_HEADER: identifier} if identifier else None,
        )
