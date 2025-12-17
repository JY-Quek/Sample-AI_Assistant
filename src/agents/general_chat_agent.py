"""
General Chat Agent
Handles general conversation and queries using Ollama LLMs.
"""

import re
from typing import Dict, Any, List
import logging

from .base_agent import BaseAgent, AgentCapability, AgentRequest, AgentResponse
import sys
sys.path.insert(0, str(__file__).rsplit('\\', 2)[0])
from core.ollama_client import ollama_manager

logger = logging.getLogger(__name__)


class GeneralChatAgent(BaseAgent):
    """Agent for handling general conversation and queries."""
    
    def __init__(self):
        super().__init__(
            name="GeneralChatAgent",
            capabilities=[AgentCapability.GENERAL_CHAT]
        )
        self.ollama = ollama_manager
        
        # System prompt for general chat
        self.system_prompt = """You are a helpful AI assistant running locally on the user's computer.
You provide clear, accurate, and helpful responses.
You can help with various tasks including answering questions, explaining concepts, 
writing text, and general assistance.
Be concise but thorough in your responses."""
    
    async def can_handle(self, request: AgentRequest) -> float:
        """
        This agent handles general queries as a fallback.
        Returns medium-low confidence to let specialized agents take precedence.
        """
        # Always can handle, but with low priority
        return 0.3
    
    async def process(self, request: AgentRequest) -> AgentResponse:
        """Process general chat request."""
        try:
            # Check if Ollama is available
            if not await self.ollama.is_ollama_running():
                return AgentResponse(
                    success=False,
                    content="⚠️ Ollama is not running. Please start Ollama to enable chat functionality.",
                    agent_name=self.name,
                    capability=AgentCapability.GENERAL_CHAT,
                    confidence=0.0
                )
            
            models = await self.ollama.list_models()
            if not models:
                return AgentResponse(
                    success=False,
                    content="⚠️ No Ollama models found. Please download a model in Settings.",
                    agent_name=self.name,
                    capability=AgentCapability.GENERAL_CHAT,
                    confidence=0.0
                )
            
            # Build message history if available
            messages = []
            
            # Add system message
            messages.append({
                "role": "system",
                "content": self.system_prompt
            })
            
            # Add context from previous messages if available
            if "history" in request.context:
                for msg in request.context["history"][-10:]:  # Last 10 messages
                    messages.append({
                        "role": msg["role"],
                        "content": msg["content"]
                    })
            
            # Add current user message
            messages.append({
                "role": "user",
                "content": request.query
            })
            
            # Generate response
            response_text = ""
            async for chunk in self.ollama.chat(messages, stream=False):
                response_text += chunk
            
            return AgentResponse(
                success=True,
                content=response_text,
                agent_name=self.name,
                capability=AgentCapability.GENERAL_CHAT,
                confidence=0.85
            )
            
        except Exception as e:
            logger.error(f"General chat failed: {e}")
            return AgentResponse(
                success=False,
                content=f"Error processing your request: {str(e)}",
                agent_name=self.name,
                capability=AgentCapability.GENERAL_CHAT,
                confidence=0.0
            )
