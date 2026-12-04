import json
import logging
from collections.abc import Callable
from time import perf_counter
from typing import TypeVar

from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from starlette.requests import Request

from app.core.client_ip import client_ip

from app.modules.audit.models import AuditLog

_logger = logging.getLogger(__name__)
Endpoint = TypeVar("Endpoint", bound=Callable)


def audit_action(action: str, *, failures_only: bool = False) -> Callable[[Endpoint], Endpoint]:
    def mark_endpoint(endpoint: Endpoint) -> Endpoint:
        setattr(endpoint, "__audit_action__", action)
        setattr(endpoint, "__audit_failures_only__", failures_only)
        return endpoint

    return mark_endpoint


class AuditMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started_at = perf_counter()
        status_code = 500
        response_complete = False

        async def record() -> None:
            endpoint = scope.get("endpoint")
            action = getattr(endpoint, "__audit_action__", None)
            if action is not None and (status_code >= 400 or not getattr(endpoint, "__audit_failures_only__", False)):
                duration_ms = round((perf_counter() - started_at) * 1000, 2)
                await run_in_threadpool(self._record, scope, action, status_code, duration_ms)

        async def send_with_audit(message: Message) -> None:
            nonlocal status_code, response_complete
            if message["type"] == "http.response.start":
                status_code = message["status"]
            if message["type"] == "http.response.pathsend" or (
                message["type"] == "http.response.body" and not message.get("more_body", False)
            ):
                response_complete = True
                await record()
            await send(message)

        try:
            await self.app(scope, receive, send_with_audit)
        finally:
            if not response_complete:
                await record()

    @staticmethod
    def _record(scope: Scope, action: str, status_code: int, duration_ms: float) -> None:
        state = scope["state"]
        payload = {
            "method": scope["method"],
            "endpoint": scope["route"].path,
            "status_code": status_code,
            "duration_ms": duration_ms,
        }
        if action == "login":
            if status_code >= 400:
                payload.update(state.get("login_audit", {}))
            payload["client_ip"] = client_ip(Request(scope), scope["app"].state.settings.trusted_proxies)
        try:
            # Persist failures even when the endpoint's transaction was rolled back.
            with scope["app"].state.session_factory.begin() as session:
                session.add(AuditLog(
                    action=action,
                    entity_type="endpoint",
                    user_id=state.get("user_id"),
                    request_id=state.get("request_id"),
                    payload=json.dumps(payload),
                ))
        except SQLAlchemyError:
            _logger.exception("audit_log_write_failed action=%s endpoint=%s", action, payload["endpoint"])
