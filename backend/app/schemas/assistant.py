from pydantic import BaseModel, Field


class AssistantMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    # Les reponses de l'assistant peuvent depasser 1000 caracteres : la limite
    # est plus large ici, le service tronque de toute facon chaque element.
    content: str = Field(max_length=4000)


class AssistantChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    # Derniers echanges de la conversation en cours (cote client uniquement -
    # rien n'est stocke en base, voir app/services/assistant.py).
    history: list[AssistantMessage] = Field(default_factory=list, max_length=20)


class AssistantChatResponse(BaseModel):
    reply: str
