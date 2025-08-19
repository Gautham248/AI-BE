from service.mcp.chatbot_manager import chatbot_manager


async def chat_with_ai_agent(request):
    return await chatbot_manager.process_chat(request)




# @app.get("/session/{session_id}")
# async def get_session_info(session_id: str):
#     """Get information about a chat session"""
#     return await chatbot_manager.get_session_info(session_id)


# @app.get("/sessions")
# async def list_sessions():
#     """List all active chat sessions"""
#     return {
#         "sessions": list(chatbot_manager.sessions.keys()),
#         "total_sessions": len(chatbot_manager.sessions),
#     }


# @app.get("/tools")
# async def list_available_tools():
#     """List all available MCP tools"""
#     tools_info = {}
#     for server_name, tools in chatbot_manager.tools_registry.items():
#         tools_info[server_name] = [
#             {
#                 "name": tool.name,
#                 "description": tool.description,
#             }
#             for tool in tools
#         ]
#     return tools_info


# @app.get("/servers")
# async def list_mcp_servers():
#     """List all connected MCP servers"""
#     return {
#         "servers": {
#             name: {
#                 "name": config.name,
#                 "command": config.command,
#                 "enabled": config.enabled,
#                 "connected": name in chatbot_manager.mcp_sessions,
#             }
#             for name, config in chatbot_manager.server_configs.items()
#         }
#     }


# @app.post("/servers")
# async def add_mcp_server(config: MCPServerConfig):
#     """Add a new MCP server"""
#     success = await chatbot_manager.add_mcp_server(config)
#     if success:
#         return {"message": f"Successfully added MCP server: {config.name}"}
#     else:
#         raise HTTPException(
#             status_code=400, detail=f"Failed to add MCP server: {config.name}"
#         )
