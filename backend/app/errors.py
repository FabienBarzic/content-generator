"""Format d'erreur homogene pour toute l'API.

`specs/components/11-backend-api.md#principes` impose que **toute** erreur HTTP
renvoie un corps `{"error_code": str, "message": str}`. Ce module est le point
unique qui garantit cette forme, y compris pour les erreurs levees par FastAPI
lui-meme (validation Pydantic, 404 de routage) — sans quoi le contrat serait
respecte endpoint par endpoint, donc tot ou tard rompu.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class ErrorResponse(BaseModel):
    """Forme du corps de toute reponse d'erreur — voir la docstring de module.

    Documentee dans le schema OpenAPI (`ERROR_RESPONSES`, injectee sur
    chaque routeur dans `app/main.py`) plutot que laissee implicite :
    `17-pratiques-ingenierie.md#dry` impose que les types consommes par le
    frontend soient generes depuis ce schema, jamais retapes a la main. Sans
    cette documentation, FastAPI n'aurait documente que la reponse de succes
    de chaque endpoint (et un 422 par defaut jamais reellement renvoye, cf.
    `_handle_validation_error` ci-dessous qui retombe toujours sur 400), et
    le frontend aurait du deviner la forme de toute reponse d'erreur.
    """

    error_code: str
    message: str


# A fusionner dans chaque `app.include_router(..., responses=ERROR_RESPONSES)`
# (`app/main.py`) : documente qu'importe quelle route peut repondre une
# erreur sous cette forme, sans repeter le modele endpoint par endpoint.
ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    "4XX": {"model": ErrorResponse, "description": "Erreur homogene."},
    "5XX": {"model": ErrorResponse, "description": "Erreur homogene."},
}

# Codes par defaut quand l'erreur ne vient pas d'un `ApiError` explicite.
_DEFAULT_ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    501: "not_implemented",
}


class ApiError(Exception):
    """Erreur metier destinee a etre rendue au format d'erreur homogene."""

    def __init__(self, status_code: int, error_code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


def _error_response(status_code: int, error_code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error_code": error_code, "message": message},
    )


async def _handle_api_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return _error_response(exc.status_code, exc.error_code, exc.message)


async def _handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # 400 et non 422 : `11-backend-api.md#principes` associe explicitement la
    # validation au code 400.
    return _error_response(400, "validation_error", "Requete invalide.")


async def _handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    error_code = _DEFAULT_ERROR_CODES.get(exc.status_code, "error")
    message = exc.detail if isinstance(exc.detail, str) else error_code
    return _error_response(exc.status_code, error_code, message)


async def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Filet de securite : toute exception non prevue garde le format homogene.

    Sans ce handler, une exception echappee (violation de cle etrangere, valeur
    hors enum lue depuis la base, erreur de conversion) sort en 500 texte brut
    et rompt le contrat de `11-backend-api.md#principes`, qui impose le format
    a **toute** erreur HTTP.

    Le detail de l'exception n'est jamais renvoye au client : il pourrait
    contenir un fragment de requete SQL, un nom de secret ou un chemin interne.
    """
    logger.exception("Erreur non geree sur %s %s", request.method, request.url.path)
    return _error_response(500, "internal_error", "Une erreur interne est survenue.")


def register_error_handlers(app: FastAPI) -> None:
    """Monte les handlers d'erreur sur l'application.

    L'ordre importe peu (FastAPI resout par type, du plus specifique au plus
    general), mais `Exception` doit etre enregistre pour que le format homogene
    couvre aussi l'imprevu.
    """
    app.add_exception_handler(ApiError, _handle_api_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(Exception, _handle_unexpected_error)
