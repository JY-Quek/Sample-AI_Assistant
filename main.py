"""
AI Assistant - Main Application Entry Point
Launches the desktop application with system tray, Chainlit backend, and Qt UI.
"""

import os
import sys
import socket
import subprocess
import signal
import time
import logging
import threading
import multiprocessing
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional
from datetime import datetime


def is_frozen():
    """Check if running as a PyInstaller bundle."""
    return getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS')


def setup_logging() -> logging.Logger:
    """Setup logging to both console and file."""
    # Get app data directory for logs
    if os.name == 'nt':  # Windows
        base = os.environ.get('LOCALAPPDATA', os.path.expanduser('~'))
    else:
        base = os.environ.get('XDG_DATA_HOME', os.path.expanduser('~/.local/share'))
    
    logs_dir = Path(base) / "AIAssistant" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    
    # Create log file path with date
    log_file = logs_dir / f"ai_assistant_{datetime.now().strftime('%Y%m%d')}.log"
    
    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)  # Capture all levels
    
    # Clear any existing handlers
    root_logger.handlers.clear()
    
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
    module_logger.info(f"Logging initialized. Log file: {log_file}")
    
    return module_logger


# Setup logging
logger = setup_logging()

# Add project root to path - handle both frozen and non-frozen cases
if is_frozen():
    # When frozen, use the directory containing the executable
    project_root = Path(sys.executable).parent
else:
    project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer, Qt

from src.ui.system_tray import SystemTray
from src.ui.main_window import MainWindow
from src.ui.settings_dialog import SettingsDialog
from src.core.config import config_manager
from src.core.ollama_client import OllamaManager


class ChainlitServer:
    """Manages the Chainlit backend server process."""
    
    def __init__(self, port: int):
        self.port = port
        self.process: Optional[subprocess.Popen] = None
        self.chainlit_script = project_root / "chainlit_app.py"
        self._stdout_thread: Optional[threading.Thread] = None
        self._stderr_thread: Optional[threading.Thread] = None
        self._server_thread: Optional[threading.Thread] = None
    
    def find_free_port(self, start: int = 8000, end: int = 8999) -> int:
        """Find a free port in the given range."""
        for port in range(start, end):
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.bind(('127.0.0.1', port))
                sock.close()
                return port
            except OSError:
                continue
        return start
    
    def _log_stream(self, stream, level: str = "INFO"):
        """Read from a stream and log each line."""
        try:
            for line in iter(stream.readline, b''):
                if line:
                    line_str = line.decode('utf-8', errors='replace').rstrip()
                    if line_str:
                        if level == "ERROR":
                            # Use warning for stderr since some apps write normal logs to stderr
                            logger.warning(f"[Chainlit] {line_str}")
                        else:
                            logger.info(f"[Chainlit] {line_str}")
        except Exception as e:
            logger.error(f"Error reading Chainlit stream: {e}")
        finally:
            stream.close()
    
    def _run_chainlit_embedded(self):
        """Run Chainlit server embedded (for frozen applications)."""
        try:
            # Change to project root directory for chainlit to find config files
            os.chdir(str(project_root))
            
            # Set environment variables that chainlit CLI would normally set
            os.environ['CHAINLIT_HOST'] = '127.0.0.1'
            os.environ['CHAINLIT_PORT'] = str(self.port)
            
            # Import and run chainlit's server directly
            from chainlit.server import app
            import uvicorn
            
            config = uvicorn.Config(
                app=app,
                host='127.0.0.1',
                port=self.port,
                log_level='info',
            )
            server = uvicorn.Server(config)
            server.run()
            
        except Exception as e:
            logger.error(f"Error running embedded Chainlit: {e}", exc_info=True)
    
    def start(self) -> bool:
        """Start the Chainlit server."""
        if self.process and self.process.poll() is None:
            logger.info("Chainlit server already running")
            return True
        
        if self._server_thread and self._server_thread.is_alive():
            logger.info("Chainlit server already running (embedded)")
            return True
        
        # Find free port
        self.port = self.find_free_port()
        logger.info(f"Starting Chainlit on port {self.port}")
        
        try:
            if is_frozen():
                # When frozen, run Chainlit embedded in a thread
                logger.info("Running in frozen mode - starting embedded Chainlit server")
                self._server_thread = threading.Thread(
                    target=self._run_chainlit_embedded,
                    daemon=True
                )
                self._server_thread.start()
            else:
                # When not frozen, run as subprocess
                cmd = [
                    sys.executable, "-m", "chainlit", "run",
                    str(self.chainlit_script),
                    "--host", "127.0.0.1",
                    "--port", str(self.port),
                    "--headless"  # Don't open browser
                ]
                
                # Start process with pipes for logging
                self.process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
                )
                
                # Start threads to read stdout and stderr
                self._stdout_thread = threading.Thread(
                    target=self._log_stream, 
                    args=(self.process.stdout, "INFO"),
                    daemon=True
                )
                self._stderr_thread = threading.Thread(
                    target=self._log_stream, 
                    args=(self.process.stderr, "ERROR"),
                    daemon=True
                )
                self._stdout_thread.start()
                self._stderr_thread.start()
            
            # Wait for server to be ready
            return self._wait_for_server()
            
        except Exception as e:
            logger.error(f"Failed to start Chainlit: {e}", exc_info=True)
            return False
    
    def _wait_for_server(self, timeout: int = 30) -> bool:
        """Wait for the server to be ready."""
        import urllib.request
        
        start_time = time.time()
        url = f"http://127.0.0.1:{self.port}"
        
        while time.time() - start_time < timeout:
            try:
                urllib.request.urlopen(url, timeout=1)
                logger.info("Chainlit server is ready")
                return True
            except Exception:
                # Check if the server process/thread died
                if is_frozen():
                    # In frozen mode, check if the server thread is still alive
                    if self._server_thread and not self._server_thread.is_alive():
                        logger.error("Chainlit server thread died unexpectedly")
                        return False
                else:
                    # In normal mode, check if subprocess died
                    if self.process and self.process.poll() is not None:
                        logger.error("Chainlit process died unexpectedly")
                        return False
                time.sleep(0.5)
        
        logger.error("Chainlit server startup timeout")
        return False
    
    def stop(self):
        """Stop the Chainlit server."""
        if self.process:
            logger.info("Stopping Chainlit server")
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
            self.process = None
        # Note: For embedded server (frozen mode), the thread is daemon=True
        # so it will automatically terminate when the main process exits
    
    def is_running(self) -> bool:
        """Check if server is running."""
        if is_frozen():
            return self._server_thread is not None and self._server_thread.is_alive()
        return self.process is not None and self.process.poll() is None


class AIAssistantApp:
    """Main application class."""
    
    def __init__(self):
        self.app: Optional[QApplication] = None
        self.tray: Optional[SystemTray] = None
        self.main_window: Optional[MainWindow] = None
        self.settings_dialog: Optional[SettingsDialog] = None
        self.chainlit_server: Optional[ChainlitServer] = None
        self.config = config_manager.get_config()
        self._is_quitting = False  # Flag to track if app is quitting
    
    def run(self) -> int:
        """Run the application."""
        # Create Qt application
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        self.app.setApplicationName("AI Assistant")
        self.app.setOrganizationName("AIAssistant")
        
        # Check Ollama installation
        if not self._check_ollama():
            return 1
        
        # Start Chainlit server
        self.chainlit_server = ChainlitServer(8765)
        if not self.chainlit_server.start():
            QMessageBox.critical(
                None,
                "Startup Error",
                "Failed to start the chat backend.\n\n"
                "Please check if Python and Chainlit are properly installed."
            )
            return 1
        
        # Setup UI components
        self._setup_ui()
        
        # Show based on config
        if not self.config.start_minimized:
            self.main_window.show_and_focus()
            # Load chainlit immediately - the loading overlay handles the transition
            self._load_chainlit()
        
        # Run event loop
        return self.app.exec()
    
    def _check_ollama(self) -> bool:
        """Check if Ollama is installed and running."""
        ollama = OllamaManager()
        
        if not ollama.is_ollama_installed():
            result = QMessageBox.warning(
                None,
                "Ollama Not Found",
                "Ollama is not installed on your system.\n\n"
                "Would you like to open the Ollama download page?",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if result == QMessageBox.Yes:
                import webbrowser
                webbrowser.open("https://ollama.com/download")
            
            # Continue anyway - user might install later
        
        return True
    
    def _setup_ui(self):
        """Setup all UI components."""
        # Create main window
        self.main_window = MainWindow(self.chainlit_server.port)
        self.main_window.closed.connect(self._on_main_window_closed)
        self.main_window.exit_app_requested.connect(self._on_quit)
        
        # Create system tray
        self.tray = SystemTray(self.app)
        self.tray.open_app_requested.connect(self._on_open_app)
        self.tray.settings_requested.connect(self._on_settings)
        self.tray.quit_requested.connect(self._on_quit)
        self.tray.show()
    
    def _load_chainlit(self):
        """Load Chainlit in the main window."""
        if self.main_window:
            self.main_window.load_chainlit()
    
    def _on_main_window_closed(self):
        """Handle main window close."""
        # Only show notification if not quitting the app entirely
        if not self._is_quitting:
            self.tray.show_message(
                "AI Assistant",
                "Application minimized to system tray. Right-click the icon to open.",
                duration=3000
            )
    
    def _on_open_app(self):
        """Handle Open App request."""
        if self.main_window:
            self.main_window.show_and_focus()
            self._load_chainlit()
    
    def _on_settings(self):
        """Handle Settings request."""
        if not self.settings_dialog:
            self.settings_dialog = SettingsDialog()
            self.settings_dialog.settings_changed.connect(self._on_settings_changed)
        
        self.settings_dialog.exec()
    
    def _on_settings_changed(self):
        """Handle settings changed."""
        # Reload config
        self.config = config_manager.get_config()
        
        # Notify user
        self.tray.show_message(
            "Settings Updated",
            "Your settings have been saved.",
            duration=2000
        )
    
    def _on_quit(self):
        """Handle quit request."""
        # Set flag to prevent "minimized to tray" notification
        self._is_quitting = True
        
        # Stop Chainlit server
        if self.chainlit_server:
            self.chainlit_server.stop()
        
        # Close windows
        if self.main_window:
            self.main_window.close()
        
        # Quit app
        self.app.quit()


def main():
    """Main entry point."""
    # Required for Windows PyInstaller builds with multiprocessing
    multiprocessing.freeze_support()
    
    app = AIAssistantApp()
    sys.exit(app.run())


if __name__ == "__main__":
    main()
