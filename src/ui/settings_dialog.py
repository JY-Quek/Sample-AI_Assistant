"""
Settings Dialog
PySide6 settings panel for configuring the AI Assistant.
"""

import sys
import subprocess
from typing import List, Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QComboBox, QLineEdit, QPushButton, QProgressBar,
    QGroupBox, QCheckBox, QFrame, QMessageBox, QWidget,
    QScrollArea, QSpinBox, QDoubleSpinBox, QTabWidget
)
from PySide6.QtCore import Qt, Signal, QThread, QTimer
from PySide6.QtGui import QFont, QColor

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.core.config import config_manager, AppConfig
from src.core.ollama_client import OllamaManager


class ModelDownloadWorker(QThread):
    """Background worker for downloading Ollama models."""
    
    progress_updated = Signal(str, int, int)  # status, completed, total
    finished = Signal(bool, str)  # success, message
    
    def __init__(self, model_name: str):
        super().__init__()
        self.model_name = model_name
        self._cancelled = False
    
    def run(self):
        """Download the model."""
        try:
            process = subprocess.Popen(
                ["ollama", "pull", self.model_name],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
            )
            
            while True:
                if self._cancelled:
                    process.terminate()
                    self.finished.emit(False, "Download cancelled")
                    return
                
                line = process.stdout.readline()
                if not line and process.poll() is not None:
                    break
                
                if line:
                    self.progress_updated.emit(line.strip(), 0, 0)
            
            if process.returncode == 0:
                self.finished.emit(True, f"Model {self.model_name} downloaded successfully!")
            else:
                self.finished.emit(False, f"Download failed with code {process.returncode}")
                
        except Exception as e:
            self.finished.emit(False, f"Error: {str(e)}")
    
    def cancel(self):
        """Cancel the download."""
        self._cancelled = True


class SettingsDialog(QDialog):
    """Settings dialog for the AI Assistant."""
    
    settings_changed = Signal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.config = config_manager.get_config()
        self.ollama = OllamaManager()
        self.download_worker: Optional[ModelDownloadWorker] = None
        
        self._setup_ui()
        self._load_settings()
        self._refresh_models()
    
    def _setup_ui(self):
        """Setup the settings UI."""
        self.setWindowTitle("Settings")
        self.setMinimumSize(500, 600)
        self.setModal(True)
        
        # Apply dark theme
        self.setStyleSheet("""
            QDialog {
                background-color: #1a1a2e;
                color: #ffffff;
            }
            QGroupBox {
                font-weight: bold;
                border: 1px solid #2d2d44;
                border-radius: 8px;
                margin-top: 12px;
                padding-top: 10px;
                background-color: #16213e;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
                color: #3498db;
            }
            QLabel {
                color: #ffffff;
            }
            QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {
                background-color: #2d2d44;
                border: 1px solid #3d3d5c;
                border-radius: 4px;
                padding: 8px;
                color: #ffffff;
                min-height: 20px;
            }
            QComboBox:hover, QLineEdit:hover {
                border-color: #3498db;
            }
            QComboBox::drop-down {
                border: none;
                padding-right: 10px;
            }
            QComboBox::down-arrow {
                image: none;
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 5px solid #ffffff;
                margin-right: 5px;
            }
            QPushButton {
                background-color: #3498db;
                border: none;
                border-radius: 4px;
                padding: 10px 20px;
                color: #ffffff;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:pressed {
                background-color: #1f618d;
            }
            QPushButton:disabled {
                background-color: #2d2d44;
                color: #666666;
            }
            QCheckBox {
                color: #ffffff;
                spacing: 8px;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border-radius: 3px;
                border: 1px solid #3d3d5c;
                background-color: #2d2d44;
            }
            QCheckBox::indicator:checked {
                background-color: #3498db;
                border-color: #3498db;
            }
            QProgressBar {
                border: 1px solid #3d3d5c;
                border-radius: 4px;
                background-color: #2d2d44;
                text-align: center;
                color: #ffffff;
            }
            QProgressBar::chunk {
                background-color: #3498db;
                border-radius: 3px;
            }
            QTabWidget::pane {
                border: 1px solid #2d2d44;
                border-radius: 4px;
                background-color: #16213e;
            }
            QTabBar::tab {
                background-color: #2d2d44;
                color: #ffffff;
                padding: 10px 20px;
                margin-right: 2px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
            }
            QTabBar::tab:selected {
                background-color: #3498db;
            }
            QScrollArea {
                border: none;
                background-color: transparent;
            }
        """)
        
        # Main layout
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(15)
        main_layout.setContentsMargins(20, 20, 20, 20)
        
        # Tab widget
        tabs = QTabWidget()
        
        # Model Settings Tab
        model_tab = self._create_model_tab()
        tabs.addTab(model_tab, "Models")
        
        # Agent Settings Tab
        agent_tab = self._create_agent_tab()
        tabs.addTab(agent_tab, "Agents")
        
        main_layout.addWidget(tabs)
        
        # Buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self._save_settings)
        button_layout.addWidget(self.save_btn)
        
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d44;
            }
            QPushButton:hover {
                background-color: #3d3d5c;
            }
        """)
        self.cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(self.cancel_btn)
        
        main_layout.addLayout(button_layout)
    
    def _create_model_tab(self) -> QWidget:
        """Create the Models settings tab."""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(15)
        
        # Current Model Selection
        model_group = QGroupBox("Ollama Model")
        model_layout = QFormLayout(model_group)
        
        # Model dropdown
        model_row = QHBoxLayout()
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(300)
        model_row.addWidget(self.model_combo)
        
        self.refresh_btn = QPushButton("↻")
        self.refresh_btn.setFixedSize(40, 36)
        self.refresh_btn.clicked.connect(self._refresh_models)
        self.refresh_btn.setToolTip("Refresh model list")
        model_row.addWidget(self.refresh_btn)
        
        model_layout.addRow("Selected Model:", model_row)
        
        # No models warning
        self.no_models_label = QLabel(
            "⚠️ No Ollama models found. Please download one below."
        )
        self.no_models_label.setStyleSheet("color: #e74c3c; padding: 10px;")
        self.no_models_label.setWordWrap(True)
        self.no_models_label.hide()
        model_layout.addRow(self.no_models_label)
        
        layout.addWidget(model_group)
        
        # Download New Model
        download_group = QGroupBox("Download Model")
        download_layout = QVBoxLayout(download_group)
        
        # Model name input
        input_layout = QHBoxLayout()
        self.model_input = QLineEdit()
        self.model_input.setPlaceholderText("e.g., llama3.2:latest, mistral:7b-instruct")
        input_layout.addWidget(self.model_input)
        
        self.download_btn = QPushButton("Download")
        self.download_btn.clicked.connect(self._start_download)
        input_layout.addWidget(self.download_btn)
        
        download_layout.addLayout(input_layout)
        
        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("Ready")
        self.progress_bar.setValue(0)
        self.progress_bar.setMinimum(0)
        self.progress_bar.setMaximum(0)  # Indeterminate
        self.progress_bar.hide()
        download_layout.addWidget(self.progress_bar)
        
        # Status label
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.hide()
        download_layout.addWidget(self.status_label)
        
        # Cancel button
        self.cancel_download_btn = QPushButton("Cancel Download")
        self.cancel_download_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
            }
            QPushButton:hover {
                background-color: #c0392b;
            }
        """)
        self.cancel_download_btn.clicked.connect(self._cancel_download)
        self.cancel_download_btn.hide()
        download_layout.addWidget(self.cancel_download_btn)
        
        # Suggested models
        suggestions = QLabel(
            "💡 Suggested models: llama3.2, mistral, codellama, phi3"
        )
        suggestions.setStyleSheet("color: #7f8c8d; font-size: 12px;")
        download_layout.addWidget(suggestions)
        
        layout.addWidget(download_group)
        layout.addStretch()
        
        return widget
    
    def _create_agent_tab(self) -> QWidget:
        """Create the Agent settings tab."""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(15)
        
        # HITL Settings
        hitl_group = QGroupBox("Human-in-the-Loop")
        hitl_layout = QFormLayout(hitl_group)
        
        self.hitl_enabled_check = QCheckBox()
        hitl_layout.addRow("Enable HITL prompts:", self.hitl_enabled_check)
        
        self.confidence_spin = QDoubleSpinBox()
        self.confidence_spin.setRange(0.1, 1.0)
        self.confidence_spin.setSingleStep(0.1)
        self.confidence_spin.setDecimals(2)
        hitl_layout.addRow("Confidence threshold:", self.confidence_spin)
        
        hitl_info = QLabel(
            "When agent confidence is below threshold,\n"
            "you'll be asked to confirm the action."
        )
        hitl_info.setStyleSheet("color: #7f8c8d; font-size: 11px;")
        hitl_layout.addRow(hitl_info)
        
        layout.addWidget(hitl_group)
        layout.addStretch()
        
        return widget
    
    def _load_settings(self):
        """Load current settings into UI."""
        self.hitl_enabled_check.setChecked(self.config.hitl_enabled)
        self.confidence_spin.setValue(self.config.confidence_threshold)
    
    def _save_settings(self):
        """Save settings and close dialog."""
        # Update config
        self.config.ollama_model = self.model_combo.currentText() or self.config.ollama_model
        self.config.hitl_enabled = self.hitl_enabled_check.isChecked()
        self.config.confidence_threshold = self.confidence_spin.value()
        
        # Save to file
        config_manager.save_config(self.config)
        
        self.settings_changed.emit()
        self.accept()
    
    def _refresh_models(self):
        """Refresh the list of available models."""
        self.model_combo.clear()
        
        models = self.ollama.list_models_sync()
        
        if models:
            for model in models:
                self.model_combo.addItem(model.name)
            
            # Select current model
            current = self.config.ollama_model
            idx = self.model_combo.findText(current)
            if idx >= 0:
                self.model_combo.setCurrentIndex(idx)
            
            self.no_models_label.hide()
        else:
            self.no_models_label.show()
    
    def _start_download(self):
        """Start downloading a model."""
        model_name = self.model_input.text().strip()
        if not model_name:
            QMessageBox.warning(self, "Error", "Please enter a model name.")
            return
        
        # Update UI
        self.download_btn.setEnabled(False)
        self.model_input.setEnabled(False)
        self.progress_bar.show()
        self.progress_bar.setMaximum(0)  # Indeterminate
        self.cancel_download_btn.show()
        self.status_label.show()
        self.status_label.setText("Starting download...")
        
        # Start worker
        self.download_worker = ModelDownloadWorker(model_name)
        self.download_worker.progress_updated.connect(self._on_download_progress)
        self.download_worker.finished.connect(self._on_download_finished)
        self.download_worker.start()
    
    def _cancel_download(self):
        """Cancel ongoing download."""
        if self.download_worker:
            self.download_worker.cancel()
    
    def _on_download_progress(self, status: str, completed: int, total: int):
        """Handle download progress updates."""
        self.status_label.setText(status)
        
        if total > 0:
            self.progress_bar.setMaximum(total)
            self.progress_bar.setValue(completed)
    
    def _on_download_finished(self, success: bool, message: str):
        """Handle download completion."""
        # Reset UI
        self.download_btn.setEnabled(True)
        self.model_input.setEnabled(True)
        self.progress_bar.hide()
        self.cancel_download_btn.hide()
        
        if success:
            self.status_label.setStyleSheet("color: #27ae60;")
            self._refresh_models()
        else:
            self.status_label.setStyleSheet("color: #e74c3c;")
        
        self.status_label.setText(message)
        
        # Hide status after 5 seconds
        QTimer.singleShot(5000, lambda: self.status_label.hide())
        
        self.download_worker = None
