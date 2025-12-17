"""
Chainlit Application
Main chat interface backend for the AI Assistant.
Handles message routing, HITL prompts, and persistent storage.
"""

import os
import sys
import uuid
import hashlib
import asyncio
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime
from typing import Optional, List, Dict, Any
from pathlib import Path


def setup_chainlit_logging() -> logging.Logger:
    """Setup logging for Chainlit app to both console and file."""
    # Get app data directory for logs
    if os.name == 'nt':  # Windows
        base = os.environ.get('LOCALAPPDATA', os.path.expanduser('~'))
    else:
        base = os.environ.get('XDG_DATA_HOME', os.path.expanduser('~/.local/share'))
    
    logs_dir = Path(base) / "AIAssistant" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    
    # Create log file path with date
    log_file = logs_dir / f"chainlit_{datetime.now().strftime('%Y%m%d')}.log"
    
    # Configure root logger
    root_logger = logging.getLogger()
    
    # Only setup if not already configured (avoid duplicate handlers)
    if not root_logger.handlers:
        root_logger.setLevel(logging.DEBUG)
        
        # Create formatter
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        
        # Console handler - show INFO and above
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        root_logger.addHandler(console_handler)
        
        # File handler - show DEBUG and above with rotation
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=10*1024*1024,  # 10 MB
            backupCount=5,
            encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
    
    # Return logger for this module
    module_logger = logging.getLogger(__name__)
    module_logger.info(f"Chainlit logging initialized. Log file: {log_file}")
    
    return module_logger


# Setup logging
logger = setup_chainlit_logging()

# Set JWT secret before importing chainlit (required for authentication)
# Generate a deterministic secret based on machine-specific info for local desktop app
if "CHAINLIT_AUTH_SECRET" not in os.environ:
    # Create a stable secret for this machine/user combination
    machine_id = f"{os.environ.get('COMPUTERNAME', 'local')}-{os.environ.get('USERNAME', 'user')}"
    secret = hashlib.sha256(f"ai-assistant-desktop-{machine_id}".encode()).hexdigest()
    os.environ["CHAINLIT_AUTH_SECRET"] = secret

import chainlit as cl

# Add parent directory to path for imports
# Handle both frozen (PyInstaller) and normal execution
if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
    # Running as PyInstaller bundle - use executable directory
    app_root = os.path.dirname(sys.executable)
else:
    # Running as script - use file location
    app_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, app_root)

from src.agents.mcp_coordinator import mcp_coordinator
from src.agents.base_agent import AgentRequest
from src.core.config import config_manager
from src.core.database import db_manager
from src.core.ollama_client import ollama_manager
from src.core.chainlit_data_layer import sqlite_data_layer


# ============================================================================
# Data Layer Configuration
# ============================================================================

@cl.data_layer
def get_data_layer():
    """Return the custom SQLite data layer for persistence."""
    return sqlite_data_layer


# ============================================================================
# Authentication (required for chat history)
# ============================================================================

@cl.password_auth_callback
def auth_callback(username: str, password: str) -> Optional[cl.User]:
    """
    Simple authentication callback.
    For local desktop app, we auto-authenticate the local user.
    """
    # For local desktop app, accept any credentials
    # In production, you'd validate against a user database
    if username and password:
        return cl.User(
            identifier=username,
            metadata={"role": "user", "provider": "local"}
        )
    return None


@cl.header_auth_callback
def header_auth_callback(headers: Dict[str, str]) -> Optional[cl.User]:
    """
    Header-based authentication for automatic login.
    This allows the desktop app to auto-authenticate without showing login.
    """
    # For desktop app, auto-authenticate as local user
    # Check for custom header or just auto-login
    return cl.User(
        identifier="local_user",
        metadata={"role": "user", "provider": "desktop"}
    )


# ============================================================================
# Chainlit Lifecycle Events
# ============================================================================

@cl.on_chat_start
async def on_chat_start():
    """Initialize a new chat session."""
    logger.info("Starting new chat session")
    
    try:
        # Initialize the data layer
        await sqlite_data_layer.initialize()
        
        # Get the current thread ID from Chainlit context
        thread_id = cl.context.session.thread_id
        cl.user_session.set("session_id", thread_id)
        cl.user_session.set("message_history", [])
        cl.user_session.set("pending_clarification", None)  # Track pending clarification state
        logger.info(f"Chat session initialized with thread_id: {thread_id}")
        
        # Initialize legacy database as well
        await db_manager.initialize()
        
        # Create session in legacy database for backward compatibility
        await db_manager.create_session(
            session_id=thread_id,
            title="New Chat",
            model=config_manager.get_config().ollama_model
        )
        
        # Set HITL callback on coordinator
        mcp_coordinator.hitl_callback = handle_hitl_prompt
        
        # Check Ollama status
        ollama_running = await ollama_manager.is_ollama_running()
        models = await ollama_manager.list_models() if ollama_running else []
        logger.info(f"Ollama status - running: {ollama_running}, models available: {len(models)}")
        
        # Welcome message
        if not ollama_running:
            logger.warning("Ollama is not running")
            await cl.Message(
                content="⚠️ **Ollama is not running.** Please start Ollama to enable AI chat functionality.\n\n"
                        "You can start it by running `ollama serve` in a terminal.",
                author="System"
            ).send()
        elif not models:
            logger.warning("No Ollama models found")
            await cl.Message(
                content="⚠️ **No Ollama models found.** Please download a model using the Settings panel.\n\n"
                        "For example, you can download llama3.2 by running: `ollama pull llama3.2`",
                author="System"
            ).send()
        else:
            model_name = config_manager.get_config().ollama_model
            logger.info(f"Chat ready with model: {model_name}")
            await cl.Message(
                content=f"👋 **Welcome to AI Assistant!**\n\n"
                        f"I'm ready to help you with:\n"
                        f"- 📄 **Content extraction** from PDFs, documents, and files\n"
                        f"- 📝 **Summarization** of text and documents\n"
                        f"- 📊 **PDF report generation**\n"
                        f"- 💬 **General chat** and questions\n\n"
                        f"Currently using model: `{model_name}`\n\n"
                        f"How can I help you today?",
                author="Assistant"
            ).send()
    except Exception as e:
        logger.error(f"Error in on_chat_start: {e}", exc_info=True)
        raise


@cl.on_message
async def on_message(message: cl.Message):
    """Handle incoming user messages."""
    logger.info(f"Received message: {message.content[:100]}...")
    
    try:
        session_id = cl.user_session.get("session_id")
        history = cl.user_session.get("message_history", [])
        pending_clarification = cl.user_session.get("pending_clarification")
        
        # Save user message to legacy database
        await db_manager.add_message(
            session_id=session_id,
            role="user",
            content=message.content
        )
        
        # Add to session history
        history.append({"role": "user", "content": message.content})
        
        # Handle file attachments
        attachments = []
        if message.elements:
            for element in message.elements:
                if hasattr(element, 'path') and element.path:
                    attachments.append(element.path)
                    logger.info(f"File attachment: {element.path}")
        
        # Create streaming message for response
        response_msg = cl.Message(content="", author="Assistant")
        await response_msg.send()
        
        # Check if Ollama is available
        if not await ollama_manager.is_ollama_running():
            response_msg.content = "⚠️ Ollama is not running. Please start Ollama to enable chat functionality."
            await response_msg.update()
            return
        
        models = await ollama_manager.list_models()
        if not models:
            response_msg.content = "⚠️ No Ollama models found. Please download a model in Settings."
            await response_msg.update()
            return
        
        # Build context for MCP coordinator
        context = {
            "history": history[-10:],  # Last 10 messages for context
        }
        
        # Use MCP coordinator to route to appropriate agent
        from src.agents.base_agent import AgentRequest, AgentCapability
        
        # Check if there's a pending clarification request
        if pending_clarification:
            # User is responding to a clarification request
            agent_name = pending_clarification.get("agent_name")
            original_query = pending_clarification.get("original_query", "")
            
            logger.info(f"Handling clarification response for {agent_name}")
            
            # Add the user's response as content for the pending action
            context["content"] = message.content
            context["clarification_response"] = message.content
            context["original_query"] = original_query
            
            # Create request with the clarification context
            request = AgentRequest(
                query=original_query,  # Use original query
                context=context,
                attachments=attachments,
                session_id=session_id
            )
            
            # Get the agent that was waiting for clarification
            agent = None
            for a in mcp_coordinator.agents:
                if a.name == agent_name:
                    agent = a
                    break
            
            if agent:
                # Clear pending clarification state
                cl.user_session.set("pending_clarification", None)
                
                # Process with the clarification
                response = await agent.process(request)
                
                if response.success:
                    full_response = response.content
                    
                    # If there are artifacts (like PDF files), attach them
                    if response.artifacts:
                        for artifact_name, artifact_path in response.artifacts.items():
                            if artifact_path and os.path.exists(artifact_path):
                                file_element = cl.File(
                                    name=os.path.basename(artifact_path),
                                    path=artifact_path,
                                    display="inline"
                                )
                                response_msg.elements = response_msg.elements or []
                                response_msg.elements.append(file_element)
                else:
                    full_response = response.content or "I encountered an issue processing your request."
                
                response_msg.content = full_response
                await response_msg.update()
                
                # Save assistant response to database
                await db_manager.add_message(
                    session_id=session_id,
                    role="assistant",
                    content=full_response,
                    metadata={
                        "agent": agent.name,
                        "confidence": response.confidence
                    }
                )
                
                # Add to session history
                history.append({"role": "assistant", "content": full_response})
                cl.user_session.set("message_history", history)
                return
        
        # Normal request routing
        request = AgentRequest(
            query=message.content,
            context=context,
            attachments=attachments,
            session_id=session_id
        )
        
        # Route request to determine which agent should handle it
        agent, confidence = await mcp_coordinator.route_request(request)
        logger.info(f"Routed to {agent.name} with {confidence:.0%} confidence")
        
        # Check if this is a specialized agent (not general chat)
        if agent.name != "GeneralChatAgent":
            # Use the specialized agent
            response = await agent.process(request)
            
            if response.success:
                full_response = response.content
                
                # If there are artifacts (like PDF files), attach them
                if response.artifacts:
                    for artifact_name, artifact_path in response.artifacts.items():
                        if artifact_path and os.path.exists(artifact_path):
                            # Create file element for the artifact
                            file_element = cl.File(
                                name=os.path.basename(artifact_path),
                                path=artifact_path,
                                display="inline"
                            )
                            response_msg.elements = response_msg.elements or []
                            response_msg.elements.append(file_element)
            elif response.requires_clarification:
                # Agent needs more information from the user
                full_response = response.content
                
                # Store the pending clarification state
                cl.user_session.set("pending_clarification", {
                    "agent_name": agent.name,
                    "original_query": message.content,
                    "clarification_options": response.clarification_options
                })
                logger.info(f"Stored pending clarification for {agent.name}")
            else:
                full_response = response.content or "I encountered an issue processing your request."
            
            response_msg.content = full_response
            await response_msg.update()
            
            # Save assistant response to database
            await db_manager.add_message(
                session_id=session_id,
                role="assistant",
                content=full_response,
                metadata={
                    "agent": agent.name,
                    "confidence": confidence
                }
            )
        else:
            # Use general chat with streaming
            # Build message history for chat
            messages = []
            
            # Add system message
            system_prompt = """You are a helpful AI assistant running locally on the user's computer.
You provide clear, accurate, and helpful responses.
You can help with various tasks including answering questions, explaining concepts, 
writing text, and general assistance.
Be concise but thorough in your responses."""
            
            messages.append({
                "role": "system",
                "content": system_prompt
            })
            
            # Add context from previous messages
            for msg in history[-10:]:  # Last 10 messages
                messages.append({
                    "role": msg["role"],
                    "content": msg["content"]
                })
            
            # Add current user message
            messages.append({
                "role": "user",
                "content": message.content
            })
            
            # Stream the response
            full_response = ""
            async for chunk in ollama_manager.chat(messages, stream=True):
                full_response += chunk
                response_msg.content = full_response
                await response_msg.update()
            
            logger.info("Response sent successfully")
            
            # Save assistant response to database
            await db_manager.add_message(
                session_id=session_id,
                role="assistant",
                content=full_response,
                metadata={
                    "agent": "GeneralChatAgent",
                    "confidence": confidence
                }
            )
        
        # Add to session history
        history.append({"role": "assistant", "content": full_response})
        cl.user_session.set("message_history", history)
        
        # Update session title based on first message
        if len(history) == 2:  # First exchange
            title = message.content[:50] + ("..." if len(message.content) > 50 else "")
            await db_manager.update_session_title(session_id, title)
            
    except Exception as e:
        logger.error(f"Error processing message: {e}", exc_info=True)
        await cl.Message(
            content=f"❌ An error occurred while processing your message: {str(e)}",
            author="System"
        ).send()
        # Also update in Chainlit data layer
        await sqlite_data_layer.update_thread(session_id, name=title)


@cl.on_chat_end
async def on_chat_end():
    """Handle chat session end."""
    session_id = cl.user_session.get("session_id")
    if session_id:
        # Session data is already persisted via the data layer
        pass


@cl.on_chat_resume
async def on_chat_resume(thread: Dict[str, Any]):
    """Resume a previous chat session."""
    thread_id = thread.get("id") if thread else None
    
    if thread_id:
        cl.user_session.set("session_id", thread_id)
        
        # Initialize the data layer if needed
        await sqlite_data_layer.initialize()
        
        # Try to load from Chainlit data layer first
        thread_data = await sqlite_data_layer.get_thread(thread_id)
        if thread_data and thread_data.get("steps"):
            # Rebuild history from steps
            history = []
            for step in thread_data["steps"]:
                if step.get("type") == "user_message":
                    history.append({"role": "user", "content": step.get("output", "")})
                elif step.get("type") == "assistant_message":
                    history.append({"role": "assistant", "content": step.get("output", "")})
            cl.user_session.set("message_history", history)
        else:
            # Fallback to legacy database
            messages = await db_manager.get_messages(thread_id)
            history = [{"role": msg.role, "content": msg.content} for msg in messages]
            cl.user_session.set("message_history", history)
        
        # Restore HITL callback
        mcp_coordinator.hitl_callback = handle_hitl_prompt


# ============================================================================
# Human-in-the-Loop (HITL) Handling
# ============================================================================

async def handle_hitl_prompt(message: str, options: List[Dict[str, Any]]) -> Optional[str]:
    """
    Handle human-in-the-loop prompts.
    Shows options to user and waits for selection.
    """
    # Create action buttons for each option
    actions = []
    for opt in options:
        actions.append(
            cl.Action(
                name=f"option_{opt['id']}",
                value=opt['id'],
                label=opt['label'],
                description=opt.get('agent', '')
            )
        )
    
    # Send message with actions
    response = await cl.AskActionMessage(
        content=f"🤔 {message}\n\nPlease select an option:",
        actions=actions,
        timeout=60
    ).send()
    
    if response:
        return response.get("value")
    
    return None


# ============================================================================
# Custom Actions
# ============================================================================

@cl.action_callback("export_chat")
async def export_chat_action(action: cl.Action):
    """Export current chat history."""
    session_id = cl.user_session.get("session_id")
    if session_id:
        export_data = await db_manager.export_session(session_id)
        
        # Create downloadable file
        import json
        content = json.dumps(export_data, indent=2)
        
        elements = [
            cl.Text(name="chat_export.json", content=content, display="inline")
        ]
        
        await cl.Message(
            content="Here's your chat export:",
            elements=elements
        ).send()


@cl.action_callback("generate_pdf")
async def generate_pdf_action(action: cl.Action):
    """Generate PDF from current conversation."""
    session_id = cl.user_session.get("session_id")
    history = cl.user_session.get("message_history", [])
    
    # Build content for PDF
    content = "\n\n".join([
        f"**{msg['role'].title()}:** {msg['content']}" 
        for msg in history
    ])
    
    # Use PDF agent
    from src.agents.pdf_generation_agent import PDFGenerationAgent
    pdf_agent = PDFGenerationAgent()
    
    request = AgentRequest(
        query="Generate PDF report",
        context={
            "content": content,
            "title": "Chat Conversation Export"
        },
        session_id=session_id
    )
    
    response = await pdf_agent.process(request)
    await cl.Message(content=response.content).send()


# ============================================================================
# Settings and Chat Settings
# ============================================================================

@cl.on_settings_update
async def on_settings_update(settings: Dict[str, Any]):
    """Handle settings updates from the UI."""
    config = config_manager.get_config()
    
    if "model" in settings:
        config.ollama_model = settings["model"]
    
    if "theme" in settings:
        config.theme = settings["theme"]
    
    config_manager.save_config()
    
    await cl.Message(
        content=f"✅ Settings updated. Model: `{config.ollama_model}`",
        author="System"
    ).send()


# ============================================================================
# Utility Functions
# ============================================================================

async def get_available_models() -> List[str]:
    """Get list of available Ollama models."""
    try:
        models = await ollama_manager.list_models()
        return [m.name for m in models]
    except Exception:
        return []


# ============================================================================
# Main Entry Point
# ============================================================================

if __name__ == "__main__":
    # This file is meant to be run via chainlit
    # chainlit run chainlit_app.py --host 127.0.0.1 --port 8765 --no-browser
    pass
