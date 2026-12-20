"""Router class that translates the JSON answers of the study-content endpoints for learners who use ru / de / ar.

The web app sends `X-Content-Language`; without it (or for English) nothing changes. See app/services/translate.py for what is translated.
"""

from __future__ import annotations

import json

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool

from app.services import translate
from app.core.languages import ACTIVE_LANGUAGES


class LocalizedRoute(APIRoute):
    def get_route_handler(self):  # noqa: ANN201
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            response = await original(request)
            lang = (request.headers.get("x-content-language") or "").strip().lower()
            if lang not in ACTIVE_LANGUAGES or lang not in translate.TARGET_LANGS or not isinstance(response, JSONResponse) or not 200 <= response.status_code < 300:
                return response
            try:
                data = json.loads(response.body)
            except ValueError:
                return response
            data = await run_in_threadpool(translate.localize, data, lang)
            headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "content-type")}
            headers["Content-Language"] = lang
            return JSONResponse(data, status_code=response.status_code, headers=headers)

        return handler
