from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, Response, status
from starlette.concurrency import run_in_threadpool

from app.core.memory_service import (
    MemoryLimitError,
    MemoryNotFoundError,
    approve_candidate,
    clear_user_memories,
    correct_memory,
    create_candidate,
    delete_memory,
    list_memories,
    list_pending_candidates,
    reject_candidate,
)
from app.core.sqlite_store import SQLiteStore
from app.schemas.memory import (
    MemoryCandidateCollection,
    MemoryCandidateCreate,
    MemoryCandidateResponse,
    MemoryCandidateSubmission,
    MemoryCollection,
    MemoryCorrection,
    MemoryRecord,
)

router = APIRouter(prefix="/api/v1/memory", tags=["memory"])
MemoryPathId = Annotated[str, Path(pattern=r"^[a-f0-9]{32}$")]


def _memory_context(request: Request) -> tuple[SQLiteStore, str]:
    store = getattr(request.app.state, "memory_store", None)
    user_id = getattr(request.app.state, "memory_user_id", None)
    if not isinstance(store, SQLiteStore) or not isinstance(user_id, str):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Persistent memory is unavailable.",
        )
    return store, user_id


def _raise_service_error(error: Exception) -> None:
    if isinstance(error, MemoryNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from None
    if isinstance(error, MemoryLimitError):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    if isinstance(error, ValueError):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    raise error


@router.get("", response_model=MemoryCollection)
async def get_memories(request: Request) -> MemoryCollection:
    store, user_id = _memory_context(request)
    return MemoryCollection(memories=await run_in_threadpool(list_memories, store, user_id))


@router.get("/pending", response_model=MemoryCandidateCollection)
async def get_pending_candidates(request: Request) -> MemoryCandidateCollection:
    store, user_id = _memory_context(request)
    candidates = await run_in_threadpool(list_pending_candidates, store, user_id)
    return MemoryCandidateCollection(candidates=candidates)


@router.post(
    "/pending",
    response_model=MemoryCandidateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_pending_candidate(
    submission: MemoryCandidateSubmission, request: Request
) -> MemoryCandidateResponse:
    store, user_id = _memory_context(request)
    candidate = MemoryCandidateCreate(
        category=submission.category,
        content=submission.content,
        confidence=submission.confidence,
    )
    try:
        created = await run_in_threadpool(create_candidate, store, user_id, candidate)
    except (MemoryLimitError, ValueError) as error:
        _raise_service_error(error)
    return MemoryCandidateResponse(id=created.id)


@router.post("/{memory_id}/approve", response_model=MemoryRecord)
async def approve_pending_candidate(memory_id: MemoryPathId, request: Request) -> MemoryRecord:
    store, user_id = _memory_context(request)
    try:
        return await run_in_threadpool(approve_candidate, store, user_id, memory_id)
    except (MemoryNotFoundError, MemoryLimitError, ValueError) as error:
        _raise_service_error(error)


@router.delete("/{memory_id}/pending", status_code=status.HTTP_204_NO_CONTENT)
async def delete_pending_candidate(memory_id: MemoryPathId, request: Request) -> Response:
    store, user_id = _memory_context(request)
    try:
        await run_in_threadpool(reject_candidate, store, user_id, memory_id)
    except (MemoryNotFoundError, ValueError) as error:
        _raise_service_error(error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{memory_id}", response_model=MemoryRecord)
async def update_memory(
    memory_id: MemoryPathId, correction: MemoryCorrection, request: Request
) -> MemoryRecord:
    store, user_id = _memory_context(request)
    try:
        return await run_in_threadpool(correct_memory, store, user_id, memory_id, correction)
    except (MemoryNotFoundError, MemoryLimitError, ValueError) as error:
        _raise_service_error(error)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_memory(memory_id: MemoryPathId, request: Request) -> Response:
    store, user_id = _memory_context(request)
    try:
        await run_in_threadpool(delete_memory, store, user_id, memory_id)
    except (MemoryNotFoundError, ValueError) as error:
        _raise_service_error(error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def remove_all_memories(request: Request) -> Response:
    store, user_id = _memory_context(request)
    await run_in_threadpool(clear_user_memories, store, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
