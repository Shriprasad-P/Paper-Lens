"""Explain a paper and check claims against it. For PaperLens running on its reader's own computer only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..ai.provider import AIProviderError
from ..auth import require_current_user
from ..explain.service import MAX_OWN_CHARS, ExplainError, ExplainService, OwnCheck
from ..explain.setup import SetupError, SetupInput, SetupPublic

EXAMPLE = Path(__file__).parents[1] / "explain" / "examples" / "attention.json"
router = APIRouter()


class StartRequest(BaseModel):
    """Asks for a deliberate yes: a run uses the reader's quota and may send the paper's text to a service."""

    model_config = ConfigDict(extra="forbid")

    confirm: Literal[True]
    fresh: bool = False


class ClaimsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: Literal[True]
    text: str = Field(min_length=1, max_length=MAX_OWN_CHARS)


class SetupReply(BaseModel):
    setup: SetupPublic | None


class SetupResult(BaseModel):
    ok: bool
    message: str


def _service(request: Request) -> tuple[ExplainService, str]:
    if request.app.state.settings.requires_authentication:
        raise HTTPException(status_code=403, detail="Explaining your own papers works only when PaperLens runs on your own computer.")
    return request.app.state.explain_service, require_current_user(request).id


def _refused(exc: ExplainError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


@router.get("/api/explain/example")
async def example() -> dict[str, Any]:
    if not EXAMPLE.exists():
        raise HTTPException(status_code=404, detail="The example page is missing.")
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


@router.get("/api/explain/setup", response_model=SetupReply)
async def get_setup(request: Request) -> SetupReply:
    return SetupReply(setup=_service(request)[0].setup.public())


@router.put("/api/explain/setup", response_model=SetupReply)
async def save_setup(payload: SetupInput, request: Request) -> SetupReply:
    try:
        return SetupReply(setup=_service(request)[0].setup.save(payload))
    except SetupError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/api/explain/setup", response_model=SetupReply)
async def forget_setup(request: Request) -> SetupReply:
    _service(request)[0].setup.forget()
    return SetupReply(setup=None)


class _Ping(BaseModel):
    ok: bool


@router.post("/api/explain/setup/test", response_model=SetupResult)
async def test_setup(request: Request) -> SetupResult:
    """One tiny request to each model, without the long waits a real run allows for."""

    try:
        providers = {provider.model: provider for provider in _service(request)[0].setup.providers()}
    except SetupError as exc:
        return SetupResult(ok=False, message=str(exc))
    for provider in providers.values():
        provider.busy_waits = ()
        try:
            await provider.generate_structured('Reply with the JSON {"ok": true}.', _Ping)
        except AIProviderError as exc:
            return SetupResult(ok=False, message=str(exc))
    return SetupResult(ok=True, message=f"{' and '.join(providers)} answered.")


@router.get("/api/papers/{paper_id}/explanation")
async def get_explanation(paper_id: str, request: Request) -> dict[str, Any]:
    service, owner_id = _service(request)
    try:
        return service.current(paper_id, owner_id)
    except ExplainError as exc:
        raise _refused(exc) from exc


@router.post("/api/papers/{paper_id}/explanation", status_code=202)
async def start_explanation(paper_id: str, payload: StartRequest, request: Request) -> dict[str, Any]:
    service, owner_id = _service(request)
    try:
        return await service.start(paper_id, owner_id, fresh=payload.fresh)
    except ExplainError as exc:
        raise _refused(exc) from exc


@router.post("/api/papers/{paper_id}/explanation/stop")
async def stop_explanation(paper_id: str, request: Request) -> dict[str, Any]:
    service, owner_id = _service(request)
    try:
        return await service.stop(paper_id, owner_id)
    except ExplainError as exc:
        raise _refused(exc) from exc


@router.get("/api/papers/{paper_id}/claims", response_model=list[OwnCheck])
async def get_claims(paper_id: str, request: Request) -> list[OwnCheck]:
    service, owner_id = _service(request)
    try:
        return service.own_checks(paper_id, owner_id)
    except ExplainError as exc:
        raise _refused(exc) from exc


@router.post("/api/papers/{paper_id}/claims", response_model=list[OwnCheck])
async def post_claims(paper_id: str, payload: ClaimsRequest, request: Request) -> list[OwnCheck]:
    service, owner_id = _service(request)
    try:
        return await service.check_own(paper_id, owner_id, payload.text)
    except ExplainError as exc:
        raise _refused(exc) from exc
