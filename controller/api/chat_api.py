from fastapi import APIRouter

from service.chat_service import chat_with_ai_agent
from service.models import ChatRequest
from service.mcp.chatbot_manager import chatbot_manager


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/")
async def chat_with_agent(chat_model: ChatRequest):
    chat_response = await chat_with_ai_agent(request=chat_model)
    print("Chat Response: ", chat_response)

    return chat_response


@router.post("/stream")
async def chat_stream(request: ChatRequest):
    """Streaming chat endpoint using Server-Sent Events"""
    return chatbot_manager.create_streaming_response(request)
