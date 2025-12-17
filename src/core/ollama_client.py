"""
Ollama Integration Module
Handles all interactions with Ollama for local LLM inference.
"""

import subprocess
import json
import asyncio
import re
from typing import List, Optional, Dict, Any, AsyncGenerator
from dataclasses import dataclass
import httpx
import logging

from .config import config_manager

logger = logging.getLogger(__name__)


@dataclass
class OllamaModel:
    """Represents an Ollama model."""
    name: str
    modified_at: str = ""
    size: int = 0
    digest: str = ""
    details: Optional[Dict[str, Any]] = None


class OllamaManager:
    """Manages Ollama operations and LLM inference."""
    
    def __init__(self):
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def base_url(self) -> str:
        """Always get the current base URL from config."""
        return config_manager.get_config().ollama_host
    
    @property
    def config(self):
        """Always get the current config to reflect settings changes."""
        return config_manager.get_config()
    
    @property
    def client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=120.0)
        return self._client
    
    async def close(self):
        """Close the HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
    
    def is_ollama_installed(self) -> bool:
        """Check if Ollama is installed on the system."""
        try:
            result = subprocess.run(
                ["ollama", "--version"],
                capture_output=True,
                text=True,
                timeout=10
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
    
    async def is_ollama_running(self) -> bool:
        """Check if Ollama server is running."""
        try:
            response = await self.client.get(f"{self.base_url}/api/tags")
            return response.status_code == 200
        except Exception:
            return False
    
    async def start_ollama_server(self) -> bool:
        """Start Ollama server if not running."""
        if await self.is_ollama_running():
            return True
        
        try:
            # Start ollama serve in background
            subprocess.Popen(
                ["ollama", "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
            )
            
            # Wait for server to start
            for _ in range(30):  # Wait up to 30 seconds
                await asyncio.sleep(1)
                if await self.is_ollama_running():
                    logger.info("Ollama server started")
                    return True
            
            return False
        except Exception as e:
            logger.error(f"Failed to start Ollama server: {e}")
            return False
    
    async def list_models(self) -> List[OllamaModel]:
        """List all installed Ollama models."""
        try:
            response = await self.client.get(f"{self.base_url}/api/tags")
            if response.status_code == 200:
                data = response.json()
                models = []
                for model in data.get("models", []):
                    models.append(OllamaModel(
                        name=model.get("name", ""),
                        modified_at=model.get("modified_at", ""),
                        size=model.get("size", 0),
                        digest=model.get("digest", ""),
                        details=model.get("details")
                    ))
                return models
        except Exception as e:
            logger.error(f"Failed to list models: {e}")
        return []
    
    def list_models_sync(self) -> List[OllamaModel]:
        """Synchronously list all installed Ollama models using CLI."""
        try:
            result = subprocess.run(
                ["ollama", "list"],
                capture_output=True,
                text=True,
                timeout=30
            )
            
            if result.returncode == 0:
                models = []
                lines = result.stdout.strip().split('\n')
                
                # Skip header line
                for line in lines[1:]:
                    if line.strip():
                        parts = line.split()
                        if parts:
                            models.append(OllamaModel(
                                name=parts[0],
                                size=int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
                            ))
                return models
        except Exception as e:
            logger.error(f"Failed to list models (sync): {e}")
        return []
    
    async def pull_model(self, model_name: str, 
                        progress_callback: Optional[callable] = None) -> bool:
        """Pull/download an Ollama model with progress reporting."""
        try:
            async with self.client.stream(
                "POST",
                f"{self.base_url}/api/pull",
                json={"name": model_name},
                timeout=None  # No timeout for downloads
            ) as response:
                if response.status_code != 200:
                    return False
                
                async for line in response.aiter_lines():
                    if line:
                        try:
                            data = json.loads(line)
                            if progress_callback:
                                status = data.get("status", "")
                                completed = data.get("completed", 0)
                                total = data.get("total", 0)
                                progress_callback(status, completed, total)
                            
                            if data.get("status") == "success":
                                logger.info(f"Model {model_name} downloaded successfully")
                                return True
                        except json.JSONDecodeError:
                            pass
                
                return True
        except Exception as e:
            logger.error(f"Failed to pull model {model_name}: {e}")
            return False
    
    def pull_model_sync(self, model_name: str) -> subprocess.Popen:
        """Start pulling a model synchronously (returns process for progress monitoring)."""
        process = subprocess.Popen(
            ["ollama", "pull", model_name],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
        )
        return process
    
    async def generate(self, prompt: str, model: Optional[str] = None,
                      system_prompt: Optional[str] = None,
                      context: Optional[List[int]] = None) -> str:
        """Generate a response from the model."""
        model = model or self.config.ollama_model
        
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False
        }
        
        if system_prompt:
            payload["system"] = system_prompt
        
        if context:
            payload["context"] = context
        
        try:
            response = await self.client.post(
                f"{self.base_url}/api/generate",
                json=payload,
                timeout=300.0  # 5 minutes for generation
            )
            
            if response.status_code == 200:
                data = response.json()
                return data.get("response", "")
            else:
                logger.error(f"Generation failed: {response.status_code}")
                return f"Error: Generation failed with status {response.status_code}"
        except Exception as e:
            logger.error(f"Generation error: {e}")
            return f"Error: {str(e)}"
    
    async def generate_stream(self, prompt: str, model: Optional[str] = None,
                             system_prompt: Optional[str] = None,
                             context: Optional[List[int]] = None) -> AsyncGenerator[str, None]:
        """Generate a streaming response from the model."""
        model = model or self.config.ollama_model
        
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": True
        }
        
        if system_prompt:
            payload["system"] = system_prompt
        
        if context:
            payload["context"] = context
        
        try:
            async with self.client.stream(
                "POST",
                f"{self.base_url}/api/generate",
                json=payload,
                timeout=None
            ) as response:
                async for line in response.aiter_lines():
                    if line:
                        try:
                            data = json.loads(line)
                            token = data.get("response", "")
                            if token:
                                yield token
                        except json.JSONDecodeError:
                            pass
        except Exception as e:
            logger.error(f"Stream generation error: {e}")
            yield f"Error: {str(e)}"
    
    async def chat(self, messages: List[Dict[str, str]], model: Optional[str] = None,
                  stream: bool = True) -> AsyncGenerator[str, None]:
        """Chat with the model using message history."""
        model = model or self.config.ollama_model
        
        payload = {
            "model": model,
            "messages": messages,
            "stream": stream
        }
        
        try:
            if stream:
                async with self.client.stream(
                    "POST",
                    f"{self.base_url}/api/chat",
                    json=payload,
                    timeout=None
                ) as response:
                    async for line in response.aiter_lines():
                        if line:
                            try:
                                data = json.loads(line)
                                content = data.get("message", {}).get("content", "")
                                if content:
                                    yield content
                            except json.JSONDecodeError:
                                pass
            else:
                response = await self.client.post(
                    f"{self.base_url}/api/chat",
                    json=payload,
                    timeout=300.0
                )
                if response.status_code == 200:
                    data = response.json()
                    yield data.get("message", {}).get("content", "")
        except Exception as e:
            logger.error(f"Chat error: {e}")
            yield f"Error: {str(e)}"
    
    async def get_model_info(self, model_name: str) -> Optional[Dict[str, Any]]:
        """Get detailed information about a model."""
        try:
            response = await self.client.post(
                f"{self.base_url}/api/show",
                json={"name": model_name}
            )
            if response.status_code == 200:
                return response.json()
        except Exception as e:
            logger.error(f"Failed to get model info: {e}")
        return None


# Global Ollama manager instance
ollama_manager = OllamaManager()
