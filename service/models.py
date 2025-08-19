from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional
from uuid import uuid4
from pydantic import BaseModel, Field


class MCPServerConfig(BaseModel):
    name: str
    command: str
    args: List[str]
    env: Optional[Dict[str, str]] = None
    enabled: bool = True


class ChatMessage(BaseModel):
    role: str = Field(..., description="Role of the message (user/assistant)")
    content: str = Field(..., description="Content of the message")
    timestamp: Optional[datetime] = Field(default_factory=datetime.now)


TOOL_TYPE = {"WEB_SEARCH": "tavily-mcp"}


class ChatRequest(BaseModel):
    notebook_id: str
    message: str = None
    session_id: Optional[str] = Field(
        default_factory=lambda: str(uuid4()),
        description="Session ID for conversation continuity",
    )
    tools: Optional[List[str]] = None
    temperature: Optional[float] = Field(
        default=0.1, ge=0, le=1, description="Temperature for LLM"
    )
    max_tokens: Optional[int] = Field(
        default=3000, gt=0, description="Maximum tokens for response"
    )

    class Config:
        use_enum_values = False


class ChatResponse(BaseModel):
    response: str = Field(..., description="Assistant response")
    session_id: str = Field(..., description="Session ID")
    tools_used: List[str] = Field(
        default_factory=list, description="List of tools used in response"
    )
    timestamp: datetime = Field(default_factory=datetime.now)
