"""Endpoint admin untuk menu "Riwayat Chat".

Semua endpoint di router ini otomatis terproteksi oleh `require_admin_session`
(sesi cookie login /admin) karena dependency-nya dideklarasikan di level router
— sama seperti /api/admin/* pada admin_kb.py.

Sengaja dipisah dari admin_kb.py supaya: (a) modul KB tidak membengkak,
(b) bila query audit lambat, endpoint KB tidak ikut tertahan, (c) mudah
di-undo satu file.
"""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.routers.admin_kb import require_admin_session  # gerbang auth yang sama (sesi cookie)
from app.services import chat_history_service as svc


router = APIRouter(
    prefix="/api/admin/chat",
    tags=["Admin Chat History"],
    dependencies=[Depends(require_admin_session)],
)


@router.get("/summary")
def chat_summary(days: int = Query(default=7, ge=1, le=90)):
    return svc.summary(days=days)


@router.get("/unanswered")
def chat_unanswered(
    days: int = Query(default=90, ge=1, le=90),
    limit: int = Query(default=40, ge=1, le=200),
    mask: bool = True,
):
    return svc.unanswered_groups(days=days, limit=limit, mask=mask)


@router.get("/history")
def chat_history(
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: int | None = None,
    keyword: str | None = Query(default=None, max_length=120),
    intent: str | None = Query(default=None, max_length=40),
    status: str | None = Query(default=None, max_length=20),
    unique_only: bool = False,
    mask: bool = True,
):
    return svc.history(
        days=days,
        limit=limit,
        cursor=cursor,
        keyword=keyword,
        intent=intent,
        status=status,
        unique_only=unique_only,
        mask=mask,
    )


@router.get("/export")
def chat_export(
    days: int = Query(default=7, ge=1, le=90),
    keyword: str | None = Query(default=None, max_length=120),
    intent: str | None = Query(default=None, max_length=40),
    status: str | None = Query(default=None, max_length=20),
    unique_only: bool = False,
    mask: bool = True,
):
    payload = svc.export_csv(
        days=days,
        keyword=keyword,
        intent=intent,
        status=status,
        unique_only=unique_only,
        mask=mask,
    )
    filename = f"riwayat-chat-{days}hari.csv"
    return Response(
        content=payload,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/intents")
def chat_intents(days: int = Query(default=90, ge=1, le=90)):
    payload = svc.summary(days=days)
    return payload["intents"]
