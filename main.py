import logging
import os
from fastapi import FastAPI
from contextlib import asynccontextmanager
# MEMORY OPTIMIZATION: Import memory monitoring
from util.memory_monitor import memory_monitor

from controller.api.graph_api import router as graph_router
from controller.api.summary_api import router as summary_router
from controller.api.diff_api import router as diff_router
from controller.api.chat_api import router as chat_router

# from controller.api.audio_api import router as audio_api
from service.mcp.chatbot_manager import chatbot_manager
from service.models import MCPServerConfig


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager"""
    try:
        logger.info("Starting FastAPI MCP Chatbot Application")
        
        # MEMORY OPTIMIZATION: Log initial memory usage
        memory_monitor.log_memory_usage("Application startup")

        # Initialize default MCP servers with error handling
        neo4j_config = MCPServerConfig(
            name="neo4j-mcp",
            command="uvx",
            args=["mcp-neo4j-cypher@0.2.2", "--transport", "stdio"],
            enabled=True,  # Ensure this is set
            env={
                "NEO4J_URI": os.getenv("NEO4J_URL", "bolt://3.137.216.172:7687"),
                "NEO4J_USERNAME": os.getenv("NEO4J_USERNAME", "neo4j"),
                "NEO4J_PASSWORD": os.getenv("NEO4J_PASSWORD", "compare123"),
                "NEO4J_DATABASE": os.getenv("NEO4J_DATABASE", "neo4j"),
            },
        )

        tavily_config = MCPServerConfig(
            name="tavily-mcp",
            command="npx",
            args=["-y", "tavily-mcp@0.1.3"],
            enabled=True,  # Ensure this is set
            env={
                "TAVILY_API_KEY": os.getenv(
                    "TAVILY_API_KEY", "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"
                )
            },
        )

        servers_to_add = [neo4j_config, tavily_config]
        for server_config in servers_to_add:
            try:
                success = await chatbot_manager.add_mcp_server(server_config)
                if success:
                    logger.info(
                        f"Successfully initialized MCP server: {server_config.name}"
                    )
                else:
                    logger.warning(
                        f"Failed to initialize MCP server: {server_config.name}"
                    )
            except Exception as e:
                logger.error(f"Error initializing {server_config.name}: {e}")

        yield
    except Exception as e:
        logger.error(f"Lifespan startup error: {e}")
        raise
    finally:
        # Ensure cleanup happens even if an exception occurs
        logger.info("Shutting down FastAPI MCP Chatbot Application")
        try:
            await chatbot_manager.cleanup()
        except Exception as cleanup_error:
            logger.error(f"Error during cleanup: {cleanup_error}")


app = FastAPI(lifespan=lifespan)

app.include_router(graph_router)
app.include_router(summary_router)
app.include_router(diff_router)
app.include_router(chat_router)
