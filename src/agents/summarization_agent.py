"""
Summarization Agent
Handles text summarization using Ollama LLMs.
"""

import re
from typing import Dict, Any, List
import logging

from .base_agent import BaseAgent, AgentCapability, AgentRequest, AgentResponse
import sys
sys.path.insert(0, str(__file__).rsplit('\\', 2)[0])
from core.ollama_client import ollama_manager

logger = logging.getLogger(__name__)


class SummarizationAgent(BaseAgent):
    """Agent for summarizing text content using LLMs."""
    
    # Keywords that suggest summarization
    SUMMARIZATION_KEYWORDS = [
        "summarize", "summary", "brief", "overview", "tldr",
        "main points", "key points", "condense", "shorten",
        "gist", "highlights", "abstract", "recap"
    ]
    
    def __init__(self):
        super().__init__(
            name="SummarizationAgent",
            capabilities=[AgentCapability.SUMMARIZATION]
        )
        self.ollama = ollama_manager
    
    async def can_handle(self, request: AgentRequest) -> float:
        """Determine if this agent can handle the request."""
        query_lower = request.query.lower()
        
        # Check for summarization keywords
        keyword_match = any(kw in query_lower for kw in self.SUMMARIZATION_KEYWORDS)
        
        # Check for content in context (from extraction agent)
        has_content = "extracted_content" in request.context
        
        # Check for long text that might need summarization
        has_long_text = len(request.query) > 1000
        
        if keyword_match and has_content:
            return 0.95
        elif keyword_match:
            return 0.85
        elif has_content and has_long_text:
            return 0.6
        
        return 0.1
    
    async def process(self, request: AgentRequest) -> AgentResponse:
        """Process summarization request."""
        # Determine what to summarize
        content_to_summarize = ""
        
        # Check if there's extracted content in context
        if "extracted_content" in request.context:
            content_to_summarize = request.context["extracted_content"]
        else:
            # Extract any content after common summarization keywords
            for keyword in self.SUMMARIZATION_KEYWORDS:
                if keyword in request.query.lower():
                    # Get text after the keyword pattern
                    pattern = rf'{keyword}\s*:?\s*(.+)'
                    match = re.search(pattern, request.query, re.IGNORECASE | re.DOTALL)
                    if match:
                        content_to_summarize = match.group(1).strip()
                        break
        
        # If still no content, check for quoted text
        if not content_to_summarize:
            quoted = re.findall(r'["\'](.+?)["\']', request.query, re.DOTALL)
            if quoted:
                content_to_summarize = " ".join(quoted)
        
        # If still no content, ask for clarification
        if not content_to_summarize or len(content_to_summarize) < 50:
            return AgentResponse(
                success=False,
                content="I need some content to summarize. Please provide the text you'd like me to summarize.",
                agent_name=self.name,
                capability=AgentCapability.SUMMARIZATION,
                confidence=0.4,
                requires_clarification=True,
                clarification_options=[
                    "Paste the text you want summarized",
                    "Upload a document to summarize",
                    "Extract from clipboard first"
                ]
            )
        
        # Determine summary type from query
        summary_type = self._determine_summary_type(request.query)
        
        # Generate summary using Ollama
        summary = await self._generate_summary(content_to_summarize, summary_type)
        
        return AgentResponse(
            success=True,
            content=summary,
            agent_name=self.name,
            capability=AgentCapability.SUMMARIZATION,
            confidence=0.9,
            metadata={
                "original_length": len(content_to_summarize),
                "summary_type": summary_type
            }
        )
    
    def _determine_summary_type(self, query: str) -> str:
        """Determine the type of summary requested."""
        query_lower = query.lower()
        
        if any(w in query_lower for w in ["bullet", "points", "list"]):
            return "bullet_points"
        elif any(w in query_lower for w in ["brief", "short", "tldr", "one sentence"]):
            return "brief"
        elif any(w in query_lower for w in ["detailed", "comprehensive", "thorough"]):
            return "detailed"
        elif any(w in query_lower for w in ["key", "main", "important"]):
            return "key_points"
        
        return "standard"
    
    async def _generate_summary(self, content: str, summary_type: str) -> str:
        """Generate summary using Ollama."""
        prompts = {
            "bullet_points": """Summarize the following content as a clear bullet-point list. 
            Extract the main points and present them in order of importance.
            
            Content to summarize:
            {content}
            
            Bullet point summary:""",
            
            "brief": """Provide a very brief summary (2-3 sentences max) of the following content:
            
            {content}
            
            Brief summary:""",
            
            "detailed": """Provide a comprehensive summary of the following content. 
            Include all major points, key details, and maintain the logical structure.
            
            Content to summarize:
            {content}
            
            Detailed summary:""",
            
            "key_points": """Extract and list the key points from the following content.
            Focus on the most important information.
            
            Content:
            {content}
            
            Key points:""",
            
            "standard": """Summarize the following content clearly and concisely:
            
            {content}
            
            Summary:"""
        }
        
        prompt = prompts.get(summary_type, prompts["standard"]).format(content=content)
        
        try:
            # Check if Ollama is available
            if not await self.ollama.is_ollama_running():
                return "⚠️ Ollama is not running. Please start Ollama to enable summarization."
            
            models = await self.ollama.list_models()
            if not models:
                return "⚠️ No Ollama models found. Please download a model in Settings."
            
            response = await self.ollama.generate(prompt)
            return response
            
        except Exception as e:
            logger.error(f"Summarization failed: {e}")
            return f"Error generating summary: {str(e)}"
