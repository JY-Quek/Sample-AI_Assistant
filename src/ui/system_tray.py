"""
System Tray Application
Handles the system tray icon and menu for the AI Assistant.
"""

import sys
from pathlib import Path
from typing import Optional, Callable
from PySide6.QtWidgets import (
    QApplication, QSystemTrayIcon, QMenu
)
from PySide6.QtGui import QIcon, QAction, QPixmap, QPainter, QColor
from PySide6.QtCore import QObject, Signal, Qt

# Get the project root directory
PROJECT_ROOT = Path(__file__).parent.parent.parent
ICON_PATH = PROJECT_ROOT / "assets" / "icon.svg"


class SystemTray(QObject):
    """System tray icon and menu management."""
    
    # Signals
    open_app_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()
    
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.tray_icon: Optional[QSystemTrayIcon] = None
        self._setup_tray()
    
    def _setup_tray(self):
        """Initialize the system tray icon and menu."""
        # Create tray icon
        self.tray_icon = QSystemTrayIcon(self.app)
        
        # Set icon from assets/icon.svg
        icon = self._load_icon()
        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip("AI Assistant")
        
        # Create context menu
        menu = QMenu()
        
        # Open App action
        open_action = QAction("Open App", self)
        open_action.triggered.connect(self._on_open_app)
        menu.addAction(open_action)
        
        # Settings action
        settings_action = QAction("Settings", self)
        settings_action.triggered.connect(self._on_settings)
        menu.addAction(settings_action)
        
        menu.addSeparator()
        
        # Quit action
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._on_quit)
        menu.addAction(quit_action)
        
        self.tray_icon.setContextMenu(menu)
        
        # Handle double-click
        self.tray_icon.activated.connect(self._on_tray_activated)
    
    def _load_icon(self) -> QIcon:
        """Load the app icon from assets/icon.svg."""
        if ICON_PATH.exists():
            return QIcon(str(ICON_PATH))
        else:
            # Fallback to creating a default icon if file not found
            return self._create_fallback_icon()
    
    def _create_fallback_icon(self) -> QIcon:
        """Create a fallback icon if the SVG file is not found."""
        # Create a 64x64 pixmap with a gradient background
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.transparent)
        
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        
        # Draw background circle
        painter.setBrush(QColor("#3498db"))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(4, 4, 56, 56)
        
        # Draw "AI" text
        painter.setPen(QColor("#ffffff"))
        font = painter.font()
        font.setPixelSize(24)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignCenter, "AI")
        
        painter.end()
        
        return QIcon(pixmap)
    
    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason):
        """Handle tray icon activation."""
        if reason == QSystemTrayIcon.DoubleClick:
            self.open_app_requested.emit()
    
    def _on_open_app(self):
        """Handle Open App menu action."""
        self.open_app_requested.emit()
    
    def _on_settings(self):
        """Handle Settings menu action."""
        self.settings_requested.emit()
    
    def _on_quit(self):
        """Handle Quit menu action."""
        self.quit_requested.emit()
    
    def show(self):
        """Show the system tray icon."""
        if self.tray_icon:
            self.tray_icon.show()
    
    def hide(self):
        """Hide the system tray icon."""
        if self.tray_icon:
            self.tray_icon.hide()
    
    def show_message(self, title: str, message: str, 
                    icon: QSystemTrayIcon.MessageIcon = QSystemTrayIcon.Information,
                    duration: int = 3000):
        """Show a notification message from the tray."""
        if self.tray_icon:
            self.tray_icon.showMessage(title, message, icon, duration)
    
    def set_icon(self, icon_path: str):
        """Set custom icon from file path."""
        if self.tray_icon:
            icon = QIcon(icon_path)
            if not icon.isNull():
                self.tray_icon.setIcon(icon)
