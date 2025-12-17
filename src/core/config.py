"""
Application Configuration Module
Handles all application settings and configuration management.
"""

import os
import json
from pathlib import Path
from dataclasses import dataclass, asdict, field
from typing import Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class AppConfig:
    """Application configuration settings."""
    
    # Ollama settings
    ollama_model: str = "qwen3:0.6b"
    ollama_host: str = "http://localhost:11434"
    
    # Chainlit server settings
    chainlit_host: str = "127.0.0.1"
    chainlit_port: int = 8765
    
    # UI settings
    theme: str = "dark"  # "dark" or "light"
    window_width: int = 1200
    window_height: int = 800
    start_minimized: bool = False
    start_with_windows: bool = False
    
    # Storage settings
    chat_history_enabled: bool = True
    max_history_items: int = 1000
    
    # Agent settings
    hitl_enabled: bool = True  # Human-in-the-loop
    confidence_threshold: float = 0.7
    
    def to_dict(self) -> dict:
        """Convert config to dictionary."""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: dict) -> "AppConfig":
        """Create config from dictionary."""
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


class ConfigManager:
    """Manages application configuration persistence."""
    
    def __init__(self):
        self.app_data_dir = self._get_app_data_dir()
        self.config_file = self.app_data_dir / "config.json"
        self.db_file = self.app_data_dir / "chat_history.db"
        self.logs_dir = self.app_data_dir / "logs"
        
        # Ensure directories exist
        self.app_data_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        
        self._config: Optional[AppConfig] = None
    
    def _get_app_data_dir(self) -> Path:
        """Get the application data directory."""
        if os.name == 'nt':  # Windows
            base = os.environ.get('LOCALAPPDATA', os.path.expanduser('~'))
        else:
            base = os.environ.get('XDG_DATA_HOME', os.path.expanduser('~/.local/share'))
        return Path(base) / "AIAssistant"
    
    def load_config(self) -> AppConfig:
        """Load configuration from file or create default."""
        if self._config is not None:
            return self._config
        
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self._config = AppConfig.from_dict(data)
                logger.info("Configuration loaded from file")
            except Exception as e:
                logger.error(f"Failed to load config: {e}")
                self._config = AppConfig()
        else:
            self._config = AppConfig()
            self.save_config()
        
        return self._config
    
    def save_config(self, config: Optional[AppConfig] = None) -> bool:
        """Save configuration to file."""
        if config is not None:
            self._config = config
        
        if self._config is None:
            self._config = AppConfig()
        
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self._config.to_dict(), f, indent=2)
            logger.info("Configuration saved")
            return True
        except Exception as e:
            logger.error(f"Failed to save config: {e}")
            return False
    
    def get_config(self) -> AppConfig:
        """Get current configuration."""
        if self._config is None:
            return self.load_config()
        return self._config
    
    def update_config(self, **kwargs) -> AppConfig:
        """Update specific configuration values."""
        config = self.get_config()
        for key, value in kwargs.items():
            if hasattr(config, key):
                setattr(config, key, value)
        self.save_config()
        return config


# Global config manager instance
config_manager = ConfigManager()
