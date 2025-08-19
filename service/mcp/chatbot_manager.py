from contextlib import AsyncExitStack
import json
import logging
import os
import traceback
from datetime import datetime, timedelta
from typing import AsyncGenerator, Dict, List, Optional

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

# LangChain imports
from langchain_aws import ChatBedrock
# MEMORY OPTIMIZATION: Import LLM manager for singleton pattern
from util.llm_manager import llm_manager
from langchain_core.prompts import ChatPromptTemplate
from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core.callbacks import AsyncCallbackHandler

# MCP imports
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from langchain_mcp_adapters.tools import load_mcp_tools

from fastmcp import Client

from service.models import TOOL_TYPE, ChatRequest, ChatResponse, MCPServerConfig

try:
    from fastmcp import FastMCPClient
except ImportError:
    FastMCPClient = None


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class StreamingCallbackHandler(AsyncCallbackHandler):
    """Custom callback handler for streaming responses"""

    def __init__(self):
        self.tokens = []
        self.current_response = ""

    async def on_llm_new_token(self, token: str, **kwargs) -> None:
        """Called when a new token is generated"""
        self.tokens.append(token)
        self.current_response += token

    async def on_agent_action(self, action, **kwargs):
        """Called when agent takes an action (uses a tool)"""
        tool_name = action.tool
        tool_input = action.tool_input
        # You can emit tool usage information here if needed

    async def on_agent_finish(self, finish, **kwargs):
        """Called when agent finishes"""
        pass


class MCPChatbotManager:
    def __init__(self):
        self.sessions: Dict[str, Dict] = {}
        self.mcp_sessions: Dict[str, ClientSession] = {}
        self.agents: Dict[str, AgentExecutor] = {}
        self.tools_registry: Dict[str, List] = {}
        self.server_configs: Dict[str, MCPServerConfig] = {}
        # Keep track of exit stacks to manage session lifecycle
        self.exit_stacks: Dict[str, AsyncExitStack] = {}

        # MEMORY OPTIMIZATION: Use LLM manager singleton instead of creating new instance
        # This prevents duplicate model loading and reduces memory usage significantly
        self.llm = llm_manager.get_haiku_model(temperature=0.1, max_tokens=10000)
        
        # MEMORY OPTIMIZATION: Session cleanup configuration
        self.max_sessions = 100  # Maximum number of sessions to keep
        self.session_ttl_hours = 24  # Session time-to-live in hours
        self.max_messages_per_session = 50  # Maximum messages per session

        # Create conversation directories
        os.makedirs("conversations", exist_ok=True)
        os.makedirs("mcp_logs", exist_ok=True)

    async def add_mcp_server(self, config: MCPServerConfig) -> bool:
        """Add and connect to an MCP server"""
        try:
            if not config.enabled:
                logger.info(f"MCP server {config.name} is disabled")
                return False

            logger.info(f"Connecting to MCP server: {config.name}")

            # Create exit stack that will persist
            exit_stack = AsyncExitStack()

            if FastMCPClient and config.command == "uvx":
                # FastMCP approach
                client = FastMCPClient()
                session = await exit_stack.enter_async_context(
                    client.connect(config.args[0])
                )
            else:
                # Direct MCP approach
                server_params = StdioServerParameters(
                    command=config.command, args=config.args, env=config.env or {}
                )
                stdio_transport = await exit_stack.enter_async_context(
                    stdio_client(server_params)
                )
                session = await exit_stack.enter_async_context(
                    ClientSession(*stdio_transport)
                )
                await session.initialize()

            # Load tools from MCP session
            tools = await load_mcp_tools(session)

            # Store session, tools, and exit stack
            self.mcp_sessions[config.name] = session
            self.tools_registry[config.name] = tools
            self.server_configs[config.name] = config
            self.exit_stacks[config.name] = exit_stack

            logger.info(
                f"Successfully connected to {config.name} with {len(tools)} tools"
            )
            return True

        except Exception as e:
            logger.error(f"Failed to connect to MCP server {config.name}: {e}")
            traceback.print_exc()
            # Clean up exit stack if connection failed
            if config.name in self.exit_stacks:
                try:
                    await self.exit_stacks[config.name].aclose()
                except Exception:
                    pass
                del self.exit_stacks[config.name]
            return False

    def _create_agent(
        self,
        session_id: str,
        notebook_id: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: int = 3000,
        enabled_servers: Optional[List[str]] = None,
    ) -> AgentExecutor:
        """Create a LangChain agent with all available MCP tools"""

        all_tools = []

        neo4j_tools = self.tools_registry.get("neo4j-mcp")
        all_tools.extend(neo4j_tools)

        if enabled_servers is not None:
            for enabled_server in set(enabled_servers):
                tools = self.tools_registry.get(TOOL_TYPE.get(enabled_server))
                if tools is None:
                    print("##### No tools for provided MCP Server")
                else:
                    all_tools.extend(tools)

        # for server_name, tools in self.tools_registry.items():
        #     all_tools.extend(tools)

        if not all_tools:
            logger.warning("No MCP tools available, creating agent without tools")

        # Update LLM parameters
        llm = self.llm.bind(temperature=temperature, max_tokens=max_tokens)

        # Create system prompt with MCP context
        system_prompt = """You are RegGPT, a helpful AI assistant with access to various tools and services through MCP (Model Context Protocol) servers.

Be conversational and helpful. Don't over-explain the technical details unless asked.
Always prioritize accuracy and helpfulness in your responses.

To satisfy the user query, your go-to tool is neo4j. Only use other tools if you think you won't be able to satisfy the user query using neo4j.
To get maximum information, you can use the properties of nodes and relations.

"""

        if notebook_id is not None:
            neo4j_notebook_limit_prompt = f"""
If your task is to create neo4j queries, then you should follow these instructions:
Each node and relationship ahould have this graph_id property: {notebook_id}.
"""
            system_prompt += "\n" + neo4j_notebook_limit_prompt

        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", system_prompt),
                ("placeholder", "{chat_history}"),
                ("human", "{input}"),
                ("placeholder", "{agent_scratchpad}"),
            ]
        )

        # Create agent
        if all_tools:
            agent = create_tool_calling_agent(llm, all_tools, prompt)
            return AgentExecutor(
                agent=agent,
                tools=all_tools,
                verbose=True,
                handle_parsing_errors=True,
                # max_iterations=5,
                max_iterations=10,
            )
        else:
            # Create a simple agent without tools
            return AgentExecutor(
                agent=create_tool_calling_agent(llm, [], prompt), tools=[], verbose=True
            )

    async def process_chat_stream(
        self, request: ChatRequest
    ) -> AsyncGenerator[str, None]:
        """Process a chat request with streaming response"""
        try:
            session_id = request.session_id

            # Initialize session if new
            if session_id not in self.sessions:
                self.sessions[session_id] = {
                    "messages": [],
                    "created_at": datetime.now(),
                }

            # Create or get agent for this session
            # if session_id not in self.agents:
            #     self.agents[session_id] = self._create_agent(
            #         session_id, request.temperature, request.max_tokens
            #     )

            # TODO Conversation history might be missing when the tools are changed because
            # the agents are created, stored and retrieved based on the session id (which
            # would be different if the tools change).
            agent_key = (
                f"{session_id}_{hash(tuple(request.tools) if request.tools else None)}"
            )
            if agent_key not in self.agents:
                self.agents[agent_key] = self._create_agent(
                    session_id,
                    request.notebook_id,
                    request.temperature,
                    request.max_tokens,
                    request.tools,
                )

            # Get conversation history
            chat_history = []
            for msg in self.sessions[session_id]["messages"][-10:]:
                if msg["role"] == "user":
                    chat_history.append(HumanMessage(content=msg["content"]))
                else:
                    chat_history.append(AIMessage(content=msg["content"]))

            # Create streaming callback handler
            callback_handler = StreamingCallbackHandler()

            # Process with agent
            # agent = self.agents[session_id]
            agent = self.agents[agent_key]

            logger.info(
                f"Processing streaming message for session {session_id}: {request.message}"
            )

            # Store the user message immediately
            self.sessions[session_id]["messages"].append(
                {
                    "role": "user",
                    "content": request.message,
                    "timestamp": datetime.now(),
                }
            )

            full_response = ""
            tools_used = []

            # Stream the agent response
            async for event in agent.astream_events(
                {"input": request.message, "chat_history": chat_history},
                version="v1",
                include_names=["ChatBedrock"],
            ):
                print("Event: ", event)
                kind = event["event"]

                if kind == "on_chat_model_stream":
                    try:
                        content = event["data"]["chunk"].content[0]["text"]
                        # content = event["data"]["chunk"].content
                        # if len(content) == 0 and content[0]["type"]
                        if content:
                            # Send each token as it arrives
                            # chunk_data = {
                            #     "type": "token",
                            #     "content": content,
                            #     "session_id": session_id,
                            #     "timestamp": datetime.now().isoformat(),
                            # }
                            chunk_data = {
                                "role": "assistant",
                                "content": content,
                                "sessionId": session_id,
                            }
                            yield f"data: {json.dumps(chunk_data)}\n\n"
                            full_response += content
                    except IndexError:
                        pass
                    except Exception as e:
                        print("Exception Occured: ", e)

                elif kind == "on_tool_start":
                    print("\n\n########### Tool Start")
                    # Tool is being called
                    tool_name = event.get("name", "unknown_tool")
                    tool_input = event.get("data", {}).get("input", {})
                    tools_used.append(tool_name)

                    tool_data = {
                        "type": "tool_start",
                        "tool_name": tool_name,
                        "tool_input": tool_input,
                        "session_id": session_id,
                        "timestamp": datetime.now().isoformat(),
                    }
                    # yield f"data: {json.dumps(tool_data)}\n\n"

                elif kind == "on_tool_end":
                    # Tool call completed
                    tool_name = event.get("name", "unknown_tool")
                    tool_output = event.get("data", {}).get("output", "")

                    tool_data = {
                        "type": "tool_end",
                        "tool_name": tool_name,
                        "tool_output": str(tool_output)[:500],  # Limit output size
                        "session_id": session_id,
                        "timestamp": datetime.now().isoformat(),
                    }
                    # yield f"data: {json.dumps(tool_data)}\n\n"

            # Store the complete assistant response
            self.sessions[session_id]["messages"].append(
                {
                    "role": "assistant",
                    "content": full_response,
                    "timestamp": datetime.now(),
                }
            )

            # Send completion signal
            completion_data = {
                "type": "completion",
                "session_id": session_id,
                "tools_used": tools_used,
                "timestamp": datetime.now().isoformat(),
            }
            yield f"data: {json.dumps(completion_data)}\n\n"

            # MEMORY OPTIMIZATION: Enforce session message limits and cleanup
            await self.limit_session_messages(session_id)
            await self.enforce_session_limits()
            
            # Log conversation (background task)
            await self._log_conversation(session_id)

        except Exception as e:
            logger.error(f"Error processing streaming chat request: {e}")
            traceback.print_exc()
            error_data = {
                "type": "error",
                "error": str(e),
                "session_id": request.session_id,
                "timestamp": datetime.now().isoformat(),
            }
            yield f"data: {json.dumps(error_data)}\n\n"

    def create_streaming_response(self, request: ChatRequest) -> StreamingResponse:
        """Create a FastAPI StreamingResponse for Server-Sent Events"""
        return StreamingResponse(
            self.process_chat_stream(request),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "*",
            },
        )

    async def process_chat(self, request: ChatRequest) -> ChatResponse:
        """Process a chat request with MCP tool integration"""
        try:
            session_id = request.session_id

            # Initialize session if new
            if session_id not in self.sessions:
                self.sessions[session_id] = {
                    "messages": [],
                    "created_at": datetime.now(),
                }

            # Create or get agent for this session
            if session_id not in self.agents:
                self.agents[session_id] = self._create_agent(
                    session_id, request.temperature, request.max_tokens
                )

            # Get conversation history
            chat_history = []
            for msg in self.sessions[session_id]["messages"][-10:]:
                if msg["role"] == "user":
                    chat_history.append(HumanMessage(content=msg["content"]))
                else:
                    chat_history.append(AIMessage(content=msg["content"]))

            # Process with agent
            agent = self.agents[session_id]

            logger.info(
                f"Processing message for session {session_id}: {request.message}"
            )

            result = await agent.ainvoke(
                {"input": request.message, "chat_history": chat_history}
            )

            print("Result from AI: ", result)

            # Handle different result formats
            response_text = ""
            if isinstance(result.get("output"), list) and len(result["output"]) > 0:
                # If output is a list
                if hasattr(result["output"][0], "text"):
                    response_text = result["output"][0].text
                elif isinstance(result["output"][0], dict):
                    response_text = result["output"][0].get(
                        "text", str(result["output"][0])
                    )
                else:
                    response_text = str(result["output"][0])
            elif isinstance(result.get("output"), str):
                # If output is a string
                response_text = result["output"]
            else:
                # Fallback
                response_text = str(result.get("output", "No response generated"))

            # Extract tools used (this is a simplified extraction)
            tools_used = []
            if "intermediate_steps" in result:
                for step in result["intermediate_steps"]:
                    if hasattr(step[0], "tool"):
                        tools_used.append(step[0].tool)

            # Store messages
            self.sessions[session_id]["messages"].extend(
                [
                    {
                        "role": "user",
                        "content": request.message,
                        "timestamp": datetime.now(),
                    },
                    {
                        "role": "assistant",
                        "content": response_text,
                        "timestamp": datetime.now(),
                    },
                ]
            )

            # Log conversation (background task)
            await self._log_conversation(session_id)

            return ChatResponse(
                response=response_text,
                session_id=session_id,
                tools_used=tools_used,
                timestamp=datetime.now(),
            )

        except Exception as e:
            logger.error(f"Error processing chat request: {e}")
            traceback.print_exc()
            raise HTTPException(
                status_code=500, detail=f"Error processing request: {str(e)}"
            )

    async def _log_conversation(self, session_id: str):
        """Log conversation to file"""
        try:
            if session_id in self.sessions:
                conversation = self.sessions[session_id]
                timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                filename = f"conversation_{session_id}_{timestamp}.json"
                filepath = os.path.join("conversations", filename)

                with open(filepath, "w") as f:
                    json.dump(
                        {
                            "session_id": session_id,
                            "created_at": conversation["created_at"].isoformat(),
                            "messages": [
                                {
                                    **msg,
                                    "timestamp": (
                                        msg["timestamp"].isoformat()
                                        if isinstance(msg["timestamp"], datetime)
                                        else msg["timestamp"]
                                    ),
                                }
                                for msg in conversation["messages"]
                            ],
                        },
                        f,
                        indent=2,
                        default=str,
                    )

        except Exception as e:
            logger.error(f"Error logging conversation: {e}")

    async def get_session_info(self, session_id: str) -> Dict:
        """Get information about a chat session"""
        if session_id not in self.sessions:
            return {"error": "Session not found"}

        session = self.sessions[session_id]
        return {
            "session_id": session_id,
            "created_at": session["created_at"],
            "message_count": len(session["messages"]),
            "available_tools": len(
                [tool for tools in self.tools_registry.values() for tool in tools]
            ),
            "connected_servers": list(self.server_configs.keys()),
        }

    async def cleanup(self):
        """Cleanup MCP connections with robust error handling"""
        # Close all exit stacks (which will close the sessions)
        for server_name, exit_stack in list(self.exit_stacks.items()):
            try:
                await exit_stack.aclose()
                logger.info(f"Closed exit stack for {server_name}")
            except Exception as e:
                logger.error(f"Error closing exit stack for {server_name}: {e}")

        # Clear all resources
        self.exit_stacks.clear()
        self.mcp_sessions.clear()
        self.tools_registry.clear()
        self.server_configs.clear()

    async def reconnect_mcp_server(self, server_name: str) -> bool:
        """Reconnect to a specific MCP server"""
        if server_name not in self.server_configs:
            logger.error(f"No configuration found for server: {server_name}")
            return False

        # Clean up existing connection
        if server_name in self.exit_stacks:
            try:
                await self.exit_stacks[server_name].aclose()
            except Exception as e:
                logger.error(
                    f"Error closing existing connection for {server_name}: {e}"
                )

        # Remove from all registries
        self.exit_stacks.pop(server_name, None)
        self.mcp_sessions.pop(server_name, None)
        self.tools_registry.pop(server_name, None)

        # Reconnect
        config = self.server_configs[server_name]
        return await self.add_mcp_server(config)

    async def check_mcp_connection(self, server_name: str) -> bool:
        """Check if an MCP server connection is still active"""
        if server_name not in self.mcp_sessions:
            return False

        try:
            session = self.mcp_sessions[server_name]
            # Try to list tools as a health check
            await session.list_tools()
            return True
        except Exception as e:
            logger.warning(f"MCP connection {server_name} appears to be dead: {e}")
            return False
    
    # MEMORY OPTIMIZATION: Session cleanup methods
    async def cleanup_old_sessions(self) -> int:
        """Clean up old sessions and agents to free memory."""
        now = datetime.now()
        cutoff_time = now - timedelta(hours=self.session_ttl_hours)
        sessions_removed = 0
        agents_removed = 0
        
        # Clean up old sessions
        sessions_to_remove = []
        for session_id, session_data in self.sessions.items():
            if session_data["created_at"] < cutoff_time:
                sessions_to_remove.append(session_id)
        
        for session_id in sessions_to_remove:
            del self.sessions[session_id]
            sessions_removed += 1
            logger.info(f"Removed expired session: {session_id}")
        
        # Clean up agents for removed sessions
        agents_to_remove = []
        for agent_key in self.agents.keys():
            session_id = agent_key.split('_')[0]
            if session_id not in self.sessions:
                agents_to_remove.append(agent_key)
        
        for agent_key in agents_to_remove:
            del self.agents[agent_key]
            agents_removed += 1
            logger.info(f"Removed orphaned agent: {agent_key}")
        
        logger.info(f"Cleanup completed: {sessions_removed} sessions, {agents_removed} agents removed")
        return sessions_removed + agents_removed
    
    async def limit_session_messages(self, session_id: str) -> None:
        """Limit the number of messages in a session to prevent memory bloat."""
        if session_id in self.sessions:
            messages = self.sessions[session_id]["messages"]
            if len(messages) > self.max_messages_per_session:
                # Keep only the most recent messages
                self.sessions[session_id]["messages"] = messages[-self.max_messages_per_session:]
                logger.info(f"Trimmed session {session_id} to {self.max_messages_per_session} messages")
    
    async def enforce_session_limits(self) -> int:
        """Enforce maximum number of sessions by removing oldest if needed."""
        if len(self.sessions) <= self.max_sessions:
            return 0
        
        # Sort sessions by creation time and remove oldest
        sorted_sessions = sorted(
            self.sessions.items(),
            key=lambda x: x[1]["created_at"]
        )
        
        sessions_to_remove = sorted_sessions[:len(self.sessions) - self.max_sessions]
        removed_count = 0
        
        for session_id, _ in sessions_to_remove:
            del self.sessions[session_id]
            removed_count += 1
            logger.info(f"Removed session due to limit: {session_id}")
        
        return removed_count
    
    async def get_memory_stats(self) -> Dict[str, int]:
        """Get current memory usage statistics."""
        total_messages = sum(len(session["messages"]) for session in self.sessions.values())
        
        return {
            "total_sessions": len(self.sessions),
            "total_agents": len(self.agents),
            "total_messages": total_messages,
            "mcp_connections": len(self.mcp_sessions),
            "llm_cache_instances": len(llm_manager.get_cache_info()["cache_keys"])
        }


chatbot_manager = MCPChatbotManager()
