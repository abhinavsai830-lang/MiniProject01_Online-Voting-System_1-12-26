from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db import get_db
from app.schemas.ai import (
    AiAdminDraftRequest,
    AiAdminDraftResponse,
    AiAssistantRequest,
    AiAssistantResponse,
    AiStatusResponse,
)
from app.security.auth import Principal, get_current_principal
from app.services.ai_assistant import answer_voter_question, generate_admin_draft

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status", response_model=AiStatusResponse)
def get_ai_status(
    _: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
) -> AiStatusResponse:
    return AiStatusResponse(
        enabled=settings.ai_assistant_enabled,
        admin_drafting_enabled=(
            settings.ai_assistant_enabled and settings.ai_admin_drafting_enabled
        ),
        provider_configured=settings.ai_api_key is not None,
    )


@router.post("/assistant", response_model=AiAssistantResponse)
async def ask_ai_assistant(
    payload: AiAssistantRequest,
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AiAssistantResponse:
    return await answer_voter_question(
        db,
        principal=principal,
        payload=payload,
        settings=settings,
    )


@router.post("/admin/draft", response_model=AiAdminDraftResponse)
async def create_admin_draft(
    payload: AiAdminDraftRequest,
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AiAdminDraftResponse:
    return await generate_admin_draft(
        db,
        principal=principal,
        payload=payload,
        settings=settings,
    )

