"""
Content Extraction Agent
Handles extraction of content from various file formats.
"""

import os
import re
from pathlib import Path
from typing import Dict, Any, Optional, List
import logging

try:
    import pdfplumber
except ImportError:
    pdfplumber = None

try:
    from docx import Document as DocxDocument
except ImportError:
    DocxDocument = None

try:
    import openpyxl
except ImportError:
    openpyxl = None

try:
    from pptx import Presentation
except ImportError:
    Presentation = None

try:
    import pyperclip
except ImportError:
    pyperclip = None

from .base_agent import BaseAgent, AgentCapability, AgentRequest, AgentResponse

logger = logging.getLogger(__name__)


class ContentExtractionAgent(BaseAgent):
    """Agent for extracting content from various file formats."""
    
    # Keywords that suggest content extraction
    EXTRACTION_KEYWORDS = [
        "extract", "read", "get content", "parse", "open file",
        "from pdf", "from document", "from file", "clipboard",
        "copy", "text from"
    ]
    
    SUPPORTED_EXTENSIONS = {
        ".pdf": "pdf",
        ".txt": "text",
        ".md": "markdown",
        ".docx": "word",
        ".xlsx": "excel",
        ".csv": "csv",
        ".pptx": "powerpoint",
        ".json": "json"
    }
    
    def __init__(self):
        super().__init__(
            name="ContentExtractionAgent",
            capabilities=[AgentCapability.CONTENT_EXTRACTION]
        )
    
    async def can_handle(self, request: AgentRequest) -> float:
        """Determine if this agent can handle the request."""
        query_lower = request.query.lower()
        
        # Check for extraction keywords
        keyword_match = any(kw in query_lower for kw in self.EXTRACTION_KEYWORDS)
        
        # Check for file attachments
        has_attachments = len(request.attachments) > 0
        
        # Check if attachments have supported extensions
        supported_attachments = any(
            Path(f).suffix.lower() in self.SUPPORTED_EXTENSIONS 
            for f in request.attachments
        )
        
        # Check for clipboard mention
        clipboard_mention = "clipboard" in query_lower
        
        if supported_attachments:
            return 0.95
        elif keyword_match and has_attachments:
            return 0.85
        elif clipboard_mention:
            return 0.9
        elif keyword_match:
            return 0.6
        
        return 0.1
    
    async def process(self, request: AgentRequest) -> AgentResponse:
        """Process content extraction request."""
        query_lower = request.query.lower()
        extracted_content = []
        
        # Handle clipboard extraction
        if "clipboard" in query_lower:
            clipboard_content = self._extract_clipboard()
            if clipboard_content:
                extracted_content.append({
                    "source": "clipboard",
                    "content": clipboard_content
                })
        
        # Handle file attachments
        for file_path in request.attachments:
            path = Path(file_path)
            if path.exists():
                content = await self._extract_from_file(path)
                if content:
                    extracted_content.append({
                        "source": str(path),
                        "content": content
                    })
            else:
                extracted_content.append({
                    "source": str(path),
                    "content": f"Error: File not found - {path}"
                })
        
        # Check for file paths in the query
        file_paths = self._find_file_paths(request.query)
        for file_path in file_paths:
            path = Path(file_path)
            if path.exists() and str(path) not in request.attachments:
                content = await self._extract_from_file(path)
                if content:
                    extracted_content.append({
                        "source": str(path),
                        "content": content
                    })
        
        if not extracted_content:
            return AgentResponse(
                success=False,
                content="No content could be extracted. Please provide a file path or use the clipboard.",
                agent_name=self.name,
                capability=AgentCapability.CONTENT_EXTRACTION,
                confidence=0.3,
                requires_clarification=True,
                clarification_options=[
                    "Please provide a file path",
                    "Extract from clipboard",
                    "Upload a file"
                ]
            )
        
        # Format the response
        response_text = self._format_extracted_content(extracted_content)
        
        return AgentResponse(
            success=True,
            content=response_text,
            agent_name=self.name,
            capability=AgentCapability.CONTENT_EXTRACTION,
            confidence=0.95,
            metadata={"extracted_items": len(extracted_content)}
        )
    
    def _extract_clipboard(self) -> Optional[str]:
        """Extract content from clipboard."""
        if pyperclip is None:
            return "Clipboard access not available (pyperclip not installed)"
        
        try:
            return pyperclip.paste()
        except Exception as e:
            logger.error(f"Clipboard extraction failed: {e}")
            return None
    
    async def _extract_from_file(self, path: Path) -> Optional[str]:
        """Extract content from a file based on its type."""
        ext = path.suffix.lower()
        
        try:
            if ext == ".pdf":
                return self._extract_pdf(path)
            elif ext in [".txt", ".md"]:
                return self._extract_text(path)
            elif ext == ".docx":
                return self._extract_docx(path)
            elif ext == ".xlsx":
                return self._extract_xlsx(path)
            elif ext == ".csv":
                return self._extract_csv(path)
            elif ext == ".pptx":
                return self._extract_pptx(path)
            elif ext == ".json":
                return self._extract_json(path)
            else:
                return f"Unsupported file format: {ext}"
        except Exception as e:
            logger.error(f"File extraction failed for {path}: {e}")
            return f"Error extracting content: {str(e)}"
    
    def _extract_pdf(self, path: Path) -> str:
        """Extract text from PDF file."""
        if pdfplumber is None:
            return "PDF extraction not available (pdfplumber not installed)"
        
        text_content = []
        with pdfplumber.open(path) as pdf:
            for i, page in enumerate(pdf.pages):
                text = page.extract_text()
                if text:
                    text_content.append(f"--- Page {i + 1} ---\n{text}")
        
        return "\n\n".join(text_content) if text_content else "No text found in PDF"
    
    def _extract_text(self, path: Path) -> str:
        """Extract text from plain text file."""
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()
    
    def _extract_docx(self, path: Path) -> str:
        """Extract text from Word document."""
        if DocxDocument is None:
            return "Word extraction not available (python-docx not installed)"
        
        doc = DocxDocument(path)
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        return "\n\n".join(paragraphs)
    
    def _extract_xlsx(self, path: Path) -> str:
        """Extract text from Excel file."""
        if openpyxl is None:
            return "Excel extraction not available (openpyxl not installed)"
        
        wb = openpyxl.load_workbook(path, data_only=True)
        content = []
        
        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            content.append(f"=== Sheet: {sheet_name} ===")
            
            rows = []
            for row in sheet.iter_rows(values_only=True):
                row_text = "\t".join(str(cell) if cell is not None else "" for cell in row)
                if row_text.strip():
                    rows.append(row_text)
            
            content.append("\n".join(rows))
        
        return "\n\n".join(content)
    
    def _extract_csv(self, path: Path) -> str:
        """Extract text from CSV file."""
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()
    
    def _extract_pptx(self, path: Path) -> str:
        """Extract text from PowerPoint file."""
        if Presentation is None:
            return "PowerPoint extraction not available (python-pptx not installed)"
        
        prs = Presentation(path)
        content = []
        
        for i, slide in enumerate(prs.slides):
            slide_text = []
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    slide_text.append(shape.text)
            
            if slide_text:
                content.append(f"--- Slide {i + 1} ---\n" + "\n".join(slide_text))
        
        return "\n\n".join(content) if content else "No text found in presentation"
    
    def _extract_json(self, path: Path) -> str:
        """Extract and format JSON content."""
        import json
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return json.dumps(data, indent=2)
    
    def _find_file_paths(self, text: str) -> List[str]:
        """Find file paths mentioned in text."""
        # Match Windows and Unix style paths
        patterns = [
            r'[A-Za-z]:\\[^\s"\'<>|]+',  # Windows absolute
            r'/[^\s"\'<>|]+',  # Unix absolute
            r'\.{1,2}/[^\s"\'<>|]+'  # Relative paths
        ]
        
        paths = []
        for pattern in patterns:
            matches = re.findall(pattern, text)
            paths.extend(matches)
        
        return paths
    
    def _format_extracted_content(self, items: List[Dict[str, Any]]) -> str:
        """Format extracted content for display."""
        if len(items) == 1:
            return f"**Content from {items[0]['source']}:**\n\n{items[0]['content']}"
        
        formatted = []
        for item in items:
            formatted.append(f"**Source: {item['source']}**\n\n{item['content']}")
        
        return "\n\n---\n\n".join(formatted)
