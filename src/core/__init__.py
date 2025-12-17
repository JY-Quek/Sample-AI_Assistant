# Core modules initialization

from .config import config_manager
from .database import db_manager
from .ollama_client import ollama_manager

__all__ = [
    "config_manager",
    "db_manager",
    "ollama_manager",
]
