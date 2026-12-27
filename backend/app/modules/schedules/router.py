"""FastAPI router for customer recurring meal schedules."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.core.authorization import require_permission
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.modules.schedules.schemas import (
    MealScheduleCreateRequest,
    MealSchedulePreviewRequest,
    MealSchedulePreviewResponse,
    MealScheduleResponse,
    MealScheduleRunResponse,
    MealScheduleTriggerRequest,
    MealScheduleUpdateRequest,
    ScheduleRunApproveRequest,
    ScheduleRunReviewResponse,
)
from app.modules.schedules.service import (
    approve_schedule_run_revision,
    create_meal_schedule,
    execute_schedule_occurrence,
    get_meal_schedule,
    list_meal_schedules,
    list_schedule_runs,
    preview_meal_schedule,
    review_schedule_run,
    set_schedule_status,
    skip_next_schedule_occurrence,
    skip_schedule_run,
    update_meal_schedule,
)

router = APIRouter(prefix="/customer/schedules", tags=["customer-schedules"])


@router.post("/preview", response_model=MealSchedulePreviewResponse)
def api_preview_schedule(
    payload: MealSchedulePreviewRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> MealSchedulePreviewResponse:
    return preview_meal_schedule(str(user.id), payload)


@router.get("", response_model=list[MealScheduleResponse])
def api_list_schedules(
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> list[MealScheduleResponse]:
    return list_meal_schedules(str(user.id))


@router.post("", response_model=MealScheduleResponse, status_code=status.HTTP_201_CREATED)
def api_create_schedule(
    payload: MealScheduleCreateRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> MealScheduleResponse:
    return create_meal_schedule(str(user.id), payload)


@router.get("/{schedule_id}", response_model=MealScheduleResponse)
def api_get_schedule(
    schedule_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> MealScheduleResponse:
    return get_meal_schedule(str(user.id), schedule_id)


@router.patch("/{schedule_id}", response_model=MealScheduleResponse)
def api_update_schedule(
    schedule_id: str,
    payload: MealScheduleUpdateRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> MealScheduleResponse:
    return update_meal_schedule(str(user.id), schedule_id, payload)


@router.post("/{schedule_id}/pause", response_model=MealScheduleResponse)
def api_pause_schedule(
    schedule_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> MealScheduleResponse:
    return set_schedule_status(str(user.id), schedule_id, "PAUSED")


@router.post("/{schedule_id}/resume", response_model=MealScheduleResponse)
def api_resume_schedule(
    schedule_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> MealScheduleResponse:
    return set_schedule_status(str(user.id), schedule_id, "ACTIVE")


@router.post("/{schedule_id}/skip", response_model=MealScheduleResponse)
def api_skip_schedule(
    schedule_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> MealScheduleResponse:
    return skip_next_schedule_occurrence(str(user.id), schedule_id)


@router.post("/{schedule_id}/cancel", response_model=MealScheduleResponse)
def api_cancel_schedule(
    schedule_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> MealScheduleResponse:
    return set_schedule_status(str(user.id), schedule_id, "CANCELLED")


@router.get("/{schedule_id}/runs", response_model=list[MealScheduleRunResponse])
def api_list_schedule_runs(
    schedule_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> list[MealScheduleRunResponse]:
    return list_schedule_runs(str(user.id), schedule_id)


@router.get("/{schedule_id}/runs/{run_id}/review", response_model=ScheduleRunReviewResponse)
def api_review_schedule_run(
    schedule_id: str,
    run_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> ScheduleRunReviewResponse:
    return review_schedule_run(str(user.id), schedule_id, run_id)


@router.post("/{schedule_id}/runs/{run_id}/approve")
def api_approve_schedule_run(
    schedule_id: str,
    run_id: str,
    payload: ScheduleRunApproveRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> dict:
    return approve_schedule_run_revision(str(user.id), schedule_id, run_id, payload)


@router.post("/{schedule_id}/runs/{run_id}/skip", response_model=MealScheduleRunResponse)
def api_skip_schedule_run(
    schedule_id: str,
    run_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> MealScheduleRunResponse:
    return skip_schedule_run(str(user.id), schedule_id, run_id)


@router.post("/{schedule_id}/trigger-now")
def api_trigger_schedule_now(
    schedule_id: str,
    payload: MealScheduleTriggerRequest | None = None,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> dict:
    # Enforce ownership before triggering
    get_meal_schedule(str(user.id), schedule_id)
    req = payload or MealScheduleTriggerRequest()
    return execute_schedule_occurrence(
        schedule_id,
        occurrence_key=req.occurrence_key,
        trigger="MANUAL_DEMO",
        ignore_skip=req.ignore_skip,
    )
