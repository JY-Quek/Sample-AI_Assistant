"""
Base Agent Module
Defines the base class for all MCP agents.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class AgentCapability(Enum):
    """Enumeration of agent capabilities."""
    CONTENT_EXTRACTION = "content_extraction"
    SUMMARIZATION = "summarization"
    PDF_GENERATION = "pdf_generation"
    CODE_GENERATION = "code_generation"
    WEB_SEARCH = "web_search"
    DATA_ANALYSIS = "data_analysis"
    GENERAL_CHAT = "general_chat"


@dataclass
class AgentRequest:
    """Represents a request to an agent."""
    query: str
    context: Dict[str, Any] = field(default_factory=dict)
    attachments: List[str] = field(default_factory=list)
    session_id: str = ""
    confidence_required: float = 0.7


@dataclass
class AgentResponse:
    """Represents a response from an agent."""
    success: bool
    content: str
    agent_name: str
    capability: AgentCapability
    confidence: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)
    requires_clarification: bool = False
    clarification_options: List[str] = field(default_factory=list)
    artifacts: Dict[str, str] = field(default_factory=dict)  # name -> file path


class BaseAgent(ABC):
    """Base class for all MCP agents."""
    
    def __init__(self, name: str, capabilities: List[AgentCapability]):
        self.name = name
        self.capabilities = capabilities
        self._enabled = True
        logger.info(f"Initialized agent: {name}")
    
    @property
    def enabled(self) -> bool:
        return self._enabled
    
    @enabled.setter
    def enabled(self, value: bool):
        self._enabled = value
    
    def has_capability(self, capability: AgentCapability) -> bool:
        """Check if agent has a specific capability."""
        return capability in self.capabilities
    
    @abstractmethod
    async def can_handle(self, request: AgentRequest) -> float:
        """
        Determine if this agent can handle the request.
        Returns confidence score (0.0 to 1.0).
        """
        pass
    
    @abstractmethod
    async def process(self, request: AgentRequest) -> AgentResponse:
        """Process the request and return a response."""
        pass
    
    def get_info(self) -> Dict[str, Any]:
        """Get agent information."""
        return {
            "name": self.name,
            "capabilities": [c.value for c in self.capabilities],
            "enabled": self.enabled
        }
