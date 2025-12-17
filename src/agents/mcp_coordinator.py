"""
MCP Coordinator
This will soon be implemented with proper MCP client interface at which each the agents will be represented by each MCP server.
"""

import asyncio
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
import logging

from .base_agent import (
    BaseAgent, AgentCapability, AgentRequest, AgentResponse
)
from .content_extraction_agent import ContentExtractionAgent
from .summarization_agent import SummarizationAgent
from .pdf_generation_agent import PDFGenerationAgent
from .general_chat_agent import GeneralChatAgent

import sys
sys.path.insert(0, str(__file__).rsplit('\\', 2)[0])
from core.config import config_manager

logger = logging.getLogger(__name__)


@dataclass
class RoutingDecision:
    """Represents an agent routing decision."""
    agent: BaseAgent
    confidence: float
    reason: str


class MCPCoordinator:
    """
    Central coordinator for the Multi-Agent Control Protocol.
    Routes requests to appropriate agents and handles HITL prompts.
    """
    
    def __init__(self):
        self.agents: List[BaseAgent] = []
        self.config = config_manager.get_config()
        self._initialize_agents()
        
        # HITL callback - will be set by Chainlit
        self.hitl_callback: Optional[callable] = None
    
    def _initialize_agents(self):
        """Initialize all available agents."""
        self.agents = [
            ContentExtractionAgent(),
            SummarizationAgent(),
            PDFGenerationAgent(),
            GeneralChatAgent()
        ]
        logger.info(f"Initialized {len(self.agents)} agents")
    
    def get_agents(self) -> List[Dict[str, Any]]:
        """Get information about all agents."""
        return [agent.get_info() for agent in self.agents]
    
    def get_agent_by_capability(self, capability: AgentCapability) -> Optional[BaseAgent]:
        """Get an agent by capability."""
        for agent in self.agents:
            if agent.has_capability(capability) and agent.enabled:
                return agent
        return None
    
    async def route_request(self, request: AgentRequest) -> Tuple[BaseAgent, float]:
        """
        Route a request to the most appropriate agent.
        Returns the selected agent and confidence score.
        """
        candidates: List[RoutingDecision] = []
        
        # Query all agents for their confidence scores
        for agent in self.agents:
            if not agent.enabled:
                continue
            
            try:
                confidence = await agent.can_handle(request)
                if confidence > 0.1:  # Threshold for consideration
                    candidates.append(RoutingDecision(
                        agent=agent,
                        confidence=confidence,
                        reason=f"{agent.name} can handle with {confidence:.0%} confidence"
                    ))
            except Exception as e:
                logger.error(f"Error querying {agent.name}: {e}")
        
        if not candidates:
            # Fallback to general chat
            return self.agents[-1], 0.3  # GeneralChatAgent
        
        # Sort by confidence
        candidates.sort(key=lambda x: x.confidence, reverse=True)
        
        # Check if HITL is needed
        if self._needs_hitl(candidates):
            selected = await self._handle_hitl(candidates, request)
            if selected:
                return selected.agent, selected.confidence
        
        # Return highest confidence agent
        best = candidates[0]
        logger.info(f"Routing to {best.agent.name} with {best.confidence:.0%} confidence")
        return best.agent, best.confidence
    
    def _needs_hitl(self, candidates: List[RoutingDecision]) -> bool:
        """Determine if human-in-the-loop is needed."""
        if not self.config.hitl_enabled:
            return False
        
        if len(candidates) < 2:
            return False
        
        # If top two candidates are close in confidence
        if candidates[0].confidence - candidates[1].confidence < 0.2:
            return True
        
        # If best confidence is below threshold
        if candidates[0].confidence < self.config.confidence_threshold:
            return True
        
        return False
    
    async def _handle_hitl(self, candidates: List[RoutingDecision], 
                          request: AgentRequest) -> Optional[RoutingDecision]:
        """Handle human-in-the-loop selection."""
        if not self.hitl_callback:
            # No callback set, return best candidate
            return candidates[0]
        
        # Prepare options for user
        options = []
        for i, candidate in enumerate(candidates[:3]):  # Top 3 options
            capability_desc = {
                AgentCapability.CONTENT_EXTRACTION: "Extract content from files",
                AgentCapability.SUMMARIZATION: "Summarize text",
                AgentCapability.PDF_GENERATION: "Generate PDF report",
                AgentCapability.GENERAL_CHAT: "General conversation",
                AgentCapability.CODE_GENERATION: "Generate code",
                AgentCapability.DATA_ANALYSIS: "Analyze data"
            }
            
            main_capability = candidate.agent.capabilities[0] if candidate.agent.capabilities else AgentCapability.GENERAL_CHAT
            desc = capability_desc.get(main_capability, "Process request")
            options.append({
                "id": str(i),
                "label": desc,
                "agent": candidate.agent.name,
                "confidence": candidate.confidence
            })
        
        try:
            # Call HITL callback and wait for user selection
            selection = await self.hitl_callback(
                message="I'm not quite sure what you'd like me to do. Could you clarify?",
                options=options
            )
            
            if selection is not None and 0 <= int(selection) < len(candidates):
                return candidates[int(selection)]
        except Exception as e:
            logger.error(f"HITL failed: {e}")
        
        return candidates[0]
    
    async def process_request(self, query: str, context: Dict[str, Any] = None,
                             attachments: List[str] = None, 
                             session_id: str = "") -> AgentResponse:
        """
        Process a user request through the MCP pipeline.
        """
        request = AgentRequest(
            query=query,
            context=context or {},
            attachments=attachments or [],
            session_id=session_id,
            confidence_required=self.config.confidence_threshold
        )
        
        # Route to appropriate agent
        agent, confidence = await self.route_request(request)
        
        # Process the request
        response = await agent.process(request)
        
        # Check if clarification is needed
        if response.requires_clarification and self.hitl_callback:
            # Handle clarification through HITL
            clarification = await self._request_clarification(response)
            if clarification:
                # Re-process with clarification
                request.context["clarification"] = clarification
                response = await agent.process(request)
        
        return response
    
    async def _request_clarification(self, response: AgentResponse) -> Optional[str]:
        """Request clarification from user."""
        if not self.hitl_callback or not response.clarification_options:
            return None
        
        try:
            options = [
                {"id": str(i), "label": opt} 
                for i, opt in enumerate(response.clarification_options)
            ]
            
            selection = await self.hitl_callback(
                message=response.content,
                options=options
            )
            
            if selection is not None:
                idx = int(selection)
                if 0 <= idx < len(response.clarification_options):
                    return response.clarification_options[idx]
        except Exception as e:
            logger.error(f"Clarification request failed: {e}")
        
        return None
    
    async def process_pipeline(self, query: str, context: Dict[str, Any] = None,
                              session_id: str = "") -> List[AgentResponse]:
        """
        Process a request through a pipeline of agents.
        Useful for complex tasks that require multiple agents.
        """
        responses = []
        current_context = context or {}
        
        # Example pipeline: Extract -> Summarize -> Generate PDF
        if "extract" in query.lower() and "summarize" in query.lower():
            # Step 1: Extract content
            extract_agent = self.get_agent_by_capability(AgentCapability.CONTENT_EXTRACTION)
            if extract_agent:
                request = AgentRequest(query=query, context=current_context, session_id=session_id)
                response = await extract_agent.process(request)
                responses.append(response)
                
                if response.success:
                    current_context["extracted_content"] = response.content
            
            # Step 2: Summarize
            summary_agent = self.get_agent_by_capability(AgentCapability.SUMMARIZATION)
            if summary_agent and "extracted_content" in current_context:
                request = AgentRequest(query="summarize this", context=current_context, session_id=session_id)
                response = await summary_agent.process(request)
                responses.append(response)
                
                if response.success:
                    current_context["summary"] = response.content
        
        # Check for PDF generation
        if "pdf" in query.lower() or "report" in query.lower():
            pdf_agent = self.get_agent_by_capability(AgentCapability.PDF_GENERATION)
            if pdf_agent:
                pdf_context = {
                    "content": current_context.get("summary", current_context.get("extracted_content", "")),
                    "title": "Summary Report"
                }
                request = AgentRequest(query=query, context=pdf_context, session_id=session_id)
                response = await pdf_agent.process(request)
                responses.append(response)
        
        return responses if responses else [await self.process_request(query, context, session_id=session_id)]


# Global coordinator instance
mcp_coordinator = MCPCoordinator()
