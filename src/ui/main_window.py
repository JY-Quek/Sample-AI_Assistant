"""
Main Window Module
Native PySide6 window hosting Chainlit via QWebEngineView.
Designed to look 100% like a desktop application with resize support.
"""

import sys
from pathlib import Path
from typing import Optional
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFrame, QSizePolicy, QApplication,
    QSizeGrip, QMenu, QGraphicsOpacityEffect, QStackedWidget
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor
from PySide6.QtCore import Qt, QUrl, QSize, Signal, QTimer, QPoint, QRect, QEvent, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, QCursor, QMouseEvent, QAction, QPen, QConicalGradient
from PySide6.QtSvg import QSvgRenderer

from src.ui.settings_dialog import SettingsDialog


# Resize edge detection margin
RESIZE_MARGIN = 4

# Get the project root directory
PROJECT_ROOT = Path(__file__).parent.parent.parent
ICON_PATH = PROJECT_ROOT / "assets" / "icon.svg"


class LoadingOverlay(QFrame):
    """Loading overlay with animated spinner and text."""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
        self._animation_angle = 0
        self._animation_timer = QTimer(self)
        self._animation_timer.timeout.connect(self._update_animation)
    
    def _setup_ui(self):
        """Setup the loading overlay UI."""
        self.setStyleSheet("""
            LoadingOverlay {
                background-color: #1a1a2e;
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        
        # Spinner container
        self.spinner_label = QLabel()
        self.spinner_label.setFixedSize(80, 80)
        self.spinner_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.spinner_label, alignment=Qt.AlignCenter)
        
        layout.addSpacing(20)
        
        # Loading text
        self.loading_label = QLabel("Loading AI Assistant...")
        self.loading_label.setStyleSheet("""
            QLabel {
                color: #ffffff;
                font-size: 18px;
                font-weight: bold;
            }
        """)
        self.loading_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.loading_label, alignment=Qt.AlignCenter)
        
        # Subtitle
        subtitle = QLabel("Please wait while we initialize your workspace")
        subtitle.setStyleSheet("""
            QLabel {
                color: #888888;
                font-size: 12px;
            }
        """)
        subtitle.setAlignment(Qt.AlignCenter)
        layout.addWidget(subtitle, alignment=Qt.AlignCenter)
    
    def _draw_spinner(self) -> QPixmap:
        """Draw an animated spinner with the app icon in the center."""
        size = 80
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        
        # Draw spinning arc
        pen_width = 4
        painter.setPen(Qt.NoPen)
        
        # Background circle
        painter.setBrush(QColor("#2d2d44"))
        painter.drawEllipse(pen_width, pen_width, size - 2*pen_width, size - 2*pen_width)
        
        # Spinning arc
        gradient = QConicalGradient(size/2, size/2, self._animation_angle)
        gradient.setColorAt(0, QColor("#3498db"))
        gradient.setColorAt(0.5, QColor("#1a1a2e"))
        gradient.setColorAt(1, QColor("#3498db"))
        
        pen = QPen()
        pen.setWidth(pen_width)
        pen.setBrush(gradient)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(pen_width, pen_width, size - 2*pen_width, size - 2*pen_width)
        
        # Center icon from SVG
        center_size = 40
        center_offset = (size - center_size) // 2
        
        if ICON_PATH.exists():
            renderer = QSvgRenderer(str(ICON_PATH))
            renderer.render(painter, QRect(center_offset, center_offset, center_size, center_size))
        else:
            # Fallback: draw circle with AI text
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#3498db"))
            painter.drawEllipse(center_offset, center_offset, center_size, center_size)
            
            painter.setPen(QColor("#ffffff"))
            font = painter.font()
            font.setPixelSize(14)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(pixmap.rect(), Qt.AlignCenter, "AI")
        
        painter.end()
        return pixmap
    
    def _update_animation(self):
        """Update spinner animation."""
        self._animation_angle = (self._animation_angle + 10) % 360
        self.spinner_label.setPixmap(self._draw_spinner())
    
    def start_animation(self):
        """Start the loading animation."""
        self._animation_timer.start(50)  # 20 FPS
        self.spinner_label.setPixmap(self._draw_spinner())
    
    def stop_animation(self):
        """Stop the loading animation."""
        self._animation_timer.stop()
    
    def showEvent(self, event):
        """Start animation when shown."""
        super().showEvent(event)
        self.start_animation()
    
    def hideEvent(self, event):
        """Stop animation when hidden."""
        super().hideEvent(event)
        self.stop_animation()


class CustomUrlRequestInterceptor(QWebEngineUrlRequestInterceptor):
    """Intercept URL requests to add custom headers for auto-authentication."""
    
    def interceptRequest(self, info):
        """Add custom header for desktop app authentication."""
        # Add a custom header that the Chainlit header_auth_callback can use
        info.setHttpHeader(b"X-Desktop-App", b"true")
        info.setHttpHeader(b"X-Auth-User", b"local_user")


class CustomWebPage(QWebEnginePage):
    """Custom web page to intercept navigation and disable context menu."""
    
    def __init__(self, profile: QWebEngineProfile, parent=None):
        super().__init__(profile, parent)
        self._allowed_host = "127.0.0.1"
    
    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
        """Only allow navigation to localhost."""
        if url.host() == self._allowed_host or url.scheme() in ['data', 'blob']:
            return True
        return False
    
    def javaScriptConsoleMessage(self, level, message, line, source):
        """Suppress JavaScript console messages."""
        pass


class CustomTitleBar(QFrame):
    """Custom frameless window title bar."""
    
    minimize_requested = Signal()
    maximize_requested = Signal()
    settings_requested = Signal()
    exit_requested = Signal()
    
    def __init__(self, parent=None, title: str = "AI Assistant"):
        super().__init__(parent)
        self.parent_window = parent
        self._drag_pos = None
        self._setup_ui(title)
    
    def _setup_ui(self, title: str):
        """Setup the title bar UI."""
        self.setFixedHeight(40)
        self.setStyleSheet("""
            CustomTitleBar {
                background-color: #1a1a2e;
                border-bottom: 1px solid #16213e;
            }
        """)
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 5, 0)
        layout.setSpacing(0)
        
        # App icon
        icon_label = QLabel()
        icon_pixmap = self._create_icon()
        icon_label.setPixmap(icon_pixmap.scaled(24, 24, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        layout.addWidget(icon_label)
        
        layout.addSpacing(8)
        
        # Title
        self.title_label = QLabel(title)
        self.title_label.setStyleSheet("""
            QLabel {
                color: #ffffff;
                font-size: 14px;
                font-weight: bold;
            }
        """)
        layout.addWidget(self.title_label)
        
        layout.addStretch()
        
        # Window control button styles
        btn_style = """
            QPushButton {
                background-color: transparent;
                border: none;
                color: #ffffff;
                font-size: 14px;
                font-weight: bold;
                min-width: 46px;
                min-height: 32px;
            }
            QPushButton:hover {
                background-color: #3d3d5c;
            }
        """
        
        # Minimize button
        self.min_btn = QPushButton("─")
        self.min_btn.setStyleSheet(btn_style)
        self.min_btn.setToolTip("Minimize")
        self.min_btn.clicked.connect(self._on_minimize_clicked)
        layout.addWidget(self.min_btn)
        
        # Maximize button
        self.max_btn = QPushButton("□")
        self.max_btn.setStyleSheet(btn_style)
        self.max_btn.setToolTip("Maximize")
        self.max_btn.clicked.connect(self.maximize_requested.emit)
        layout.addWidget(self.max_btn)
        
        # Settings button (gear icon) - opens context menu
        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setStyleSheet(btn_style)
        self.settings_btn.setToolTip("Menu")
        self.settings_btn.clicked.connect(self._show_settings_menu)
        layout.addWidget(self.settings_btn)
        
        # Create context menu for settings button
        self._setup_settings_menu()
    
    def _setup_settings_menu(self):
        """Setup the context menu for the settings/gear button."""
        self.settings_menu = QMenu(self)
        self.settings_menu.setStyleSheet("""
            QMenu {
                background-color: #1a1a2e;
                border: 1px solid #2d2d44;
                border-radius: 4px;
                padding: 5px;
            }
            QMenu::item {
                background-color: transparent;
                color: #ffffff;
                padding: 8px 20px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #3498db;
            }
            QMenu::separator {
                height: 1px;
                background-color: #2d2d44;
                margin: 5px 10px;
            }
        """)
        
        # Settings action
        settings_action = QAction("⚙  Settings", self)
        settings_action.triggered.connect(self.settings_requested.emit)
        self.settings_menu.addAction(settings_action)
        
        self.settings_menu.addSeparator()
        
        # Exit action
        exit_action = QAction("✕  Exit", self)
        exit_action.triggered.connect(self.exit_requested.emit)
        self.settings_menu.addAction(exit_action)
    
    def _show_settings_menu(self):
        """Show the settings context menu below the gear button."""
        # Position the menu below the button
        btn_pos = self.settings_btn.mapToGlobal(QPoint(0, self.settings_btn.height()))
        # Adjust to align right edge of menu with right edge of button
        menu_width = self.settings_menu.sizeHint().width()
        btn_width = self.settings_btn.width()
        btn_pos.setX(btn_pos.x() + btn_width - menu_width)
        self.settings_menu.exec(btn_pos)
    
    def _on_minimize_clicked(self):
        """Handle minimize button click."""
        self.minimize_requested.emit()
    
    def update_maximize_button(self, is_maximized: bool):
        """Update maximize button icon based on state."""
        if is_maximized:
            self.max_btn.setText("❐")
            self.max_btn.setToolTip("Restore")
        else:
            self.max_btn.setText("□")
            self.max_btn.setToolTip("Maximize")
    
    def _create_icon(self) -> QPixmap:
        """Load app icon from assets/icon.svg."""
        if ICON_PATH.exists():
            # Load SVG and render to pixmap
            pixmap = QPixmap(32, 32)
            pixmap.fill(Qt.transparent)
            renderer = QSvgRenderer(str(ICON_PATH))
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
            return pixmap
        else:
            # Fallback to creating a default icon
            return self._create_fallback_icon()
    
    def _create_fallback_icon(self) -> QPixmap:
        """Create a fallback icon if SVG not found."""
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.transparent)
        
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor("#3498db"))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(2, 2, 28, 28)
        
        painter.setPen(QColor("#ffffff"))
        font = painter.font()
        font.setPixelSize(12)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignCenter, "AI")
        painter.end()
        
        return pixmap
    
    def mousePressEvent(self, event):
        """Handle mouse press for window dragging."""
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.parent_window.frameGeometry().topLeft()
            event.accept()
    
    def mouseMoveEvent(self, event):
        """Handle mouse move for window dragging."""
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            # If maximized, restore first then drag
            if self.parent_window._is_maximized:
                # Calculate relative position within title bar
                relative_x = event.position().x() / self.width()
                self.parent_window._toggle_maximize()
                # Adjust drag position after restore
                new_width = self.parent_window.width()
                new_x = int(new_width * relative_x)
                self._drag_pos = QPoint(new_x, event.position().toPoint().y())
            
            self.parent_window.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
    
    def mouseReleaseEvent(self, event):
        """Handle mouse release."""
        self._drag_pos = None
        event.accept()
    
    def mouseDoubleClickEvent(self, event):
        """Toggle maximize on double-click."""
        if event.button() == Qt.LeftButton:
            self.maximize_requested.emit()
            event.accept()


class ResizeFrame(QFrame):
    """A frame that provides resize handles around the window content."""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_window = parent
        self._resize_edge = None
        self._resize_start_pos = None
        self._resize_start_geometry = None
        self.setMouseTracking(True)
    
    def get_resize_edge(self, pos: QPoint) -> Optional[str]:
        """Determine which edge/corner the mouse is near."""
        if self.parent_window._is_maximized:
            return None
            
        rect = self.rect()
        x, y = pos.x(), pos.y()
        w, h = rect.width(), rect.height()
        
        edges = []
        
        if y < RESIZE_MARGIN:
            edges.append("top")
        elif y > h - RESIZE_MARGIN:
            edges.append("bottom")
        
        if x < RESIZE_MARGIN:
            edges.append("left")
        elif x > w - RESIZE_MARGIN:
            edges.append("right")
        
        if edges:
            return "-".join(edges)
        return None
    
    def update_cursor(self, edge: Optional[str]):
        """Update cursor based on resize edge."""
        if edge is None:
            self.setCursor(Qt.ArrowCursor)
        elif edge in ("top", "bottom"):
            self.setCursor(Qt.SizeVerCursor)
        elif edge in ("left", "right"):
            self.setCursor(Qt.SizeHorCursor)
        elif edge in ("top-left", "bottom-right"):
            self.setCursor(Qt.SizeFDiagCursor)
        elif edge in ("top-right", "bottom-left"):
            self.setCursor(Qt.SizeBDiagCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
    
    def mousePressEvent(self, event):
        """Start resize operation."""
        if event.button() == Qt.LeftButton:
            edge = self.get_resize_edge(event.position().toPoint())
            if edge:
                self._resize_edge = edge
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geometry = self.parent_window.geometry()
                event.accept()
                return
        super().mousePressEvent(event)
    
    def mouseMoveEvent(self, event):
        """Handle resize or update cursor."""
        if self._resize_edge and self._resize_start_pos:
            # Perform resize
            delta = event.globalPosition().toPoint() - self._resize_start_pos
            geo = QRect(self._resize_start_geometry)
            min_w, min_h = self.parent_window.minimumWidth(), self.parent_window.minimumHeight()
            
            if "left" in self._resize_edge:
                new_left = geo.left() + delta.x()
                new_width = geo.right() - new_left + 1
                if new_width >= min_w:
                    geo.setLeft(new_left)
            
            if "right" in self._resize_edge:
                new_width = geo.width() + delta.x()
                if new_width >= min_w:
                    geo.setWidth(new_width)
            
            if "top" in self._resize_edge:
                new_top = geo.top() + delta.y()
                new_height = geo.bottom() - new_top + 1
                if new_height >= min_h:
                    geo.setTop(new_top)
            
            if "bottom" in self._resize_edge:
                new_height = geo.height() + delta.y()
                if new_height >= min_h:
                    geo.setHeight(new_height)
            
            self.parent_window.setGeometry(geo)
            event.accept()
        else:
            # Update cursor based on position
            edge = self.get_resize_edge(event.position().toPoint())
            self.update_cursor(edge)
            super().mouseMoveEvent(event)
    
    def mouseReleaseEvent(self, event):
        """End resize operation."""
        self._resize_edge = None
        self._resize_start_pos = None
        self._resize_start_geometry = None
        super().mouseReleaseEvent(event)
    
    def leaveEvent(self, event):
        """Reset cursor when leaving."""
        self.setCursor(Qt.ArrowCursor)
        super().leaveEvent(event)


class MainWindow(QMainWindow):
    """
    Main application window with embedded Chainlit web view.
    Frameless design with resize support to look like a native desktop app.
    """
    
    closed = Signal()
    exit_app_requested = Signal()
    
    def __init__(self, chainlit_port: int = 8765):
        super().__init__()
        self.chainlit_port = chainlit_port
        self.chainlit_url = f"http://127.0.0.1:{chainlit_port}"
        self._is_maximized = False
        self._normal_geometry = None
        self._loading_timer_done = False
        self._page_load_done = False
        
        self._setup_window()
        self._setup_ui()
    
    def _setup_window(self):
        """Configure window properties."""
        # Frameless window with minimize support
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window | Qt.WindowMinimizeButtonHint)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        
        # Window size
        self.setMinimumSize(800, 600)
        
        # Start maximized
        screen = QApplication.primaryScreen().availableGeometry()
        self._normal_geometry = QRect(
            (screen.width() - 1200) // 2,
            (screen.height() - 800) // 2,
            1200, 800
        )
        self.setGeometry(screen)
        self._is_maximized = True
        
        # Set window title (for taskbar)
        self.setWindowTitle("AI Assistant")
    
    def _setup_ui(self):
        """Setup the main UI."""
        # Create resize frame as central widget
        self.resize_frame = ResizeFrame(self)
        self.setCentralWidget(self.resize_frame)
        
        # Main layout inside resize frame (no margins when maximized)
        main_layout = QVBoxLayout(self.resize_frame)
        main_layout.setContentsMargins(0, 0, 0, 0)  # Start with no margins (maximized)
        main_layout.setSpacing(0)
        
        # Content container (holds title bar and web view)
        content_container = QFrame()
        content_container.setObjectName("contentContainer")
        content_container.setStyleSheet("""
            #contentContainer {
                background-color: #1a1a2e;
                border: none;
                border-radius: 8px;
            }
        """)
        
        content_layout = QVBoxLayout(content_container)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        
        # Custom title bar
        self.title_bar = CustomTitleBar(self, "AI Assistant")
        self.title_bar.maximize_requested.connect(self._toggle_maximize)
        self.title_bar.minimize_requested.connect(self._on_minimize)
        self.title_bar.settings_requested.connect(self._on_settings)
        self.title_bar.exit_requested.connect(self._on_exit)
        self.title_bar.update_maximize_button(True)  # Start maximized
        content_layout.addWidget(self.title_bar)
        
        # Stacked widget for web view and loading overlay
        self.content_stack = QStackedWidget()
        self.content_stack.setStyleSheet("""
            QStackedWidget {
                background-color: #1a1a2e;
                border: none;
                border-bottom-left-radius: 8px;
                border-bottom-right-radius: 8px;
            }
        """)
        
        # Create loading overlay
        self.loading_overlay = LoadingOverlay()
        
        # Web view container
        web_container = QFrame()
        web_container.setStyleSheet("""
            QFrame {
                background-color: #1a1a2e;
                border: none;
                border-bottom-left-radius: 8px;
                border-bottom-right-radius: 8px;
            }
        """)
        web_layout = QVBoxLayout(web_container)
        web_layout.setContentsMargins(1, 0, 1, 1)
        
        # Create web view
        self._setup_web_view()
        web_layout.addWidget(self.web_view)
        
        # Add pages to stack (loading=0, web_container=1)
        self.content_stack.addWidget(self.loading_overlay)
        self.content_stack.addWidget(web_container)
        
        # Start with loading overlay
        self.content_stack.setCurrentIndex(0)
        
        content_layout.addWidget(self.content_stack)
        main_layout.addWidget(content_container)
        
        # Apply dark theme to main window
        self.setStyleSheet("""
            QMainWindow {
                background-color: transparent;
            }
        """)
        
        # Enable mouse tracking for resize
        self.setMouseTracking(True)
    
    def _setup_web_view(self):
        """Setup the QWebEngineView for Chainlit."""
        # Create custom profile
        profile = QWebEngineProfile.defaultProfile()
        profile.setHttpCacheType(QWebEngineProfile.MemoryHttpCache)
        
        # Install request interceptor for auto-authentication
        self.url_interceptor = CustomUrlRequestInterceptor()
        profile.setUrlRequestInterceptor(self.url_interceptor)
        
        # Create web view
        self.web_view = QWebEngineView()
        
        # Create custom page to restrict navigation
        page = CustomWebPage(profile, self.web_view)
        self.web_view.setPage(page)
        
        # Disable context menu
        self.web_view.setContextMenuPolicy(Qt.NoContextMenu)
        
        # Style the web view
        self.web_view.setStyleSheet("""
            QWebEngineView {
                background-color: #1a1a2e;
                border-bottom-left-radius: 8px;
                border-bottom-right-radius: 8px;
            }
        """)
        
        # Connect load signals
        self.web_view.loadFinished.connect(self._on_load_finished)
        self.web_view.loadStarted.connect(self._on_load_started)
    
    def load_chainlit(self):
        """Load the Chainlit interface."""
        # Reset state flags
        self._loading_timer_done = False
        self._page_load_done = False
        
        # Ensure loading overlay is shown
        self.content_stack.setCurrentIndex(0)
        self.loading_overlay.start_animation()
        
        # Load the URL
        url = QUrl(self.chainlit_url)
        self.web_view.setUrl(url)
        
        # Set timer for minimum loading display (2 seconds)
        QTimer.singleShot(2000, self._on_loading_timer_done)
    
    def _on_loading_timer_done(self):
        """Called when the minimum loading time has passed."""
        self._loading_timer_done = True
        self._try_hide_loading_overlay()
    
    def _try_hide_loading_overlay(self):
        """Hide the loading overlay only when both timer and page load are done."""
        if self._loading_timer_done and self._page_load_done:
            self.loading_overlay.stop_animation()
            self.content_stack.setCurrentIndex(1)
    
    def _hide_loading_overlay(self):
        """Hide the loading overlay and show web content."""
        self.loading_overlay.stop_animation()
        self.content_stack.setCurrentIndex(1)
    
    def _on_load_started(self):
        """Handle page load start."""
        self._page_load_done = False
    
    def _on_load_finished(self, ok: bool):
        """Handle page load completion."""
        self._page_load_done = True
        
        if ok:
            # Inject CSS to match desktop style
            css = """
                /* Custom scrollbars */
                ::-webkit-scrollbar {
                    width: 8px;
                    height: 8px;
                }
                ::-webkit-scrollbar-track {
                    background: #1a1a2e;
                }
                ::-webkit-scrollbar-thumb {
                    background: #3d3d5c;
                    border-radius: 4px;
                }
                ::-webkit-scrollbar-thumb:hover {
                    background: #4d4d6c;
                }
                
                /* Ensure full height */
                html, body {
                    height: 100%;
                }
            """
            script = f"""
                (function() {{
                    var style = document.createElement('style');
                    style.textContent = `{css}`;
                    document.head.appendChild(style);
                }})();
            """
            self.web_view.page().runJavaScript(script)
        
        # Try to hide loading overlay (will only work if timer is also done)
        self._try_hide_loading_overlay()
    
    def _on_minimize(self):
        """Handle minimize request."""
        self.showMinimized()
    
    def _on_settings(self):
        """Handle settings button click - open settings dialog."""
        dialog = SettingsDialog(self)
        dialog.settings_changed.connect(self._on_settings_changed)
        dialog.exec()
    
    def _on_settings_changed(self):
        """Handle settings change - reload the web view to apply new settings."""
        # Reload the chainlit page to pick up new config
        if self.web_view:
            self.web_view.reload()
    
    def _on_exit(self):
        """Handle exit request from menu - quit the entire application."""
        self.exit_app_requested.emit()
    
    def _toggle_maximize(self):
        """Toggle window maximize state."""
        if self._is_maximized:
            # Restore to normal
            if self._normal_geometry:
                self.setGeometry(self._normal_geometry)
            self._is_maximized = False
            # Show resize margins
            self.resize_frame.layout().setContentsMargins(
                RESIZE_MARGIN, RESIZE_MARGIN, RESIZE_MARGIN, RESIZE_MARGIN
            )
        else:
            # Save current geometry and maximize
            self._normal_geometry = self.geometry()
            screen = QApplication.primaryScreen().availableGeometry()
            self.setGeometry(screen)
            self._is_maximized = True
            # Hide resize margins when maximized
            self.resize_frame.layout().setContentsMargins(0, 0, 0, 0)
        
        # Update title bar button
        self.title_bar.update_maximize_button(self._is_maximized)
    
    def _on_close(self):
        """Handle close request - hide instead of close."""
        self.hide()
        self.closed.emit()
    
    def closeEvent(self, event):
        """Override close event to hide window instead."""
        event.ignore()
        self._on_close()
    
    def changeEvent(self, event):
        """Handle window state changes."""
        if event.type() == QEvent.WindowStateChange:
            # When restored from minimized, ensure proper state
            if self.windowState() == Qt.WindowNoState:
                pass
        super().changeEvent(event)
    
    def show_and_focus(self):
        """Show window and bring to front."""
        # Restore if minimized
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        
        self.raise_()
        self.activateWindow()
