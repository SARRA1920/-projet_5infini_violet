from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import get_current_user
from app.core.rate_limit import ASSISTANT_LIMIT, limiter
from app.models.models import User
from app.schemas.assistant import AssistantChatRequest, AssistantChatResponse
from app.services import assistant as assistant_service

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post("/chat", response_model=AssistantChatResponse)
@limiter.limit(ASSISTANT_LIMIT)
def chat(
    body: AssistantChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> AssistantChatResponse:
    """Question libre a l'agent conversationnel (perimetre : app + finance).

    Reserve aux utilisateurs connectes (via get_current_user) : evite qu'un
    visiteur non authentifie consomme le quota API gratuit de l'equipe.
    """
    try:
        reply = assistant_service.ask(
            body.message,
            history=[m.model_dump() for m in body.history],
        )
    except assistant_service.AssistantError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    return AssistantChatResponse(reply=reply)
