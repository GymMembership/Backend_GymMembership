import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException

log = logging.getLogger("gym")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"{what} not found")


def body(status: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "details": details}}, status)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def api_error(_: Request, e: ApiError):
        return body(e.status, e.code, e.message)

    @app.exception_handler(RequestValidationError)
    def invalid(_: Request, e: RequestValidationError):
        details = [{"field": ".".join(map(str, x["loc"][1:])), "message": x["msg"]} for x in e.errors()]
        return body(422, "validation_error", "Invalid request", jsonable_encoder(details))

    @app.exception_handler(HTTPException)
    def http_error(_: Request, e: HTTPException):
        return body(e.status_code, "http_error", str(e.detail))

    @app.exception_handler(IntegrityError)
    def conflict(_: Request, e: IntegrityError):
        log.warning("Integrity error: %s", e.orig)
        return body(409, "conflict", "The change conflicts with existing data")

    # A middleware (not an Exception handler) so that 500s still get CORS headers
    @app.middleware("http")
    async def unexpected(request: Request, call_next):
        try:
            return await call_next(request)
        except Exception:
            log.exception("Unhandled error on %s %s", request.method, request.url.path)
            return body(500, "internal_error", "Something went wrong")
