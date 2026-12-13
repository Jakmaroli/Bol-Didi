"""Keep validation errors for a body that is not a JSON object exactly as they were with payload: dict."""
from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    if not any(e.get("type") == "model_attributes_type" and tuple(e.get("loc", ())) == ("body",) for e in errors):
        return await request_validation_exception_handler(request, exc)
    fixed = [{**e, "type": "dict_type", "msg": "Input should be a valid dictionary"}
             if e.get("type") == "model_attributes_type" and tuple(e.get("loc", ())) == ("body",) else e
             for e in errors]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(fixed)})
