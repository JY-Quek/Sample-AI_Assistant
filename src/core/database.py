"""
Database Module
Handles SQLite storage for chat history and application data.
"""

import sqlite3
import json
import asyncio
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any
from dataclasses import dataclass, asdict
import aiosqlite
import logging

from .config import config_manager

logger = logging.getLogger(__name__)


@dataclass
class ChatMessage:
    """Represents a single chat message."""
    id: Optional[int] = None
    session_id: str = ""
    role: str = ""  # "user", "assistant", "system"
    content: str = ""
    timestamp: str = ""
    metadata: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ChatSession:
    """Represents a chat session."""
    id: Optional[int] = None
    session_id: str = ""
    title: str = ""
    created_at: str = ""
    updated_at: str = ""
    model: str = ""
    metadata: Optional[Dict[str, Any]] = None


class DatabaseManager:
    """Manages SQLite database operations for chat history."""
    
    def __init__(self):
        self.db_path = config_manager.db_file
        self._initialized = False
    
    async def initialize(self):
        """Initialize the database schema."""
        if self._initialized:
            return
        
        async with aiosqlite.connect(self.db_path) as db:
            # Create sessions table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS chat_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    model TEXT,
                    metadata TEXT
                )
            """)
            
            # Create messages table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    metadata TEXT,
                    FOREIGN KEY (session_id) REFERENCES chat_sessions(session_id)
                )
            """)
            
            # Create indices for faster queries
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_messages_session 
                ON chat_messages(session_id)
            """)
            
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_messages_timestamp 
                ON chat_messages(timestamp)
            """)
            
            await db.commit()
        
        self._initialized = True
        logger.info("Database initialized")
    
    async def create_session(self, session_id: str, title: str = "New Chat", 
                            model: str = "", metadata: Optional[Dict] = None) -> ChatSession:
        """Create a new chat session."""
        await self.initialize()
        
        now = datetime.now().isoformat()
        session = ChatSession(
            session_id=session_id,
            title=title,
            created_at=now,
            updated_at=now,
            model=model,
            metadata=metadata
        )
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO chat_sessions (session_id, title, created_at, updated_at, model, metadata)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (session.session_id, session.title, session.created_at, 
                  session.updated_at, session.model, json.dumps(metadata or {})))
            await db.commit()
        
        logger.debug(f"Created session: {session_id}")
        return session
    
    async def get_session(self, session_id: str) -> Optional[ChatSession]:
        """Get a chat session by ID."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM chat_sessions WHERE session_id = ?", (session_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if row:
                    return ChatSession(
                        id=row['id'],
                        session_id=row['session_id'],
                        title=row['title'],
                        created_at=row['created_at'],
                        updated_at=row['updated_at'],
                        model=row['model'],
                        metadata=json.loads(row['metadata']) if row['metadata'] else None
                    )
        return None
    
    async def get_all_sessions(self, limit: int = 50) -> List[ChatSession]:
        """Get all chat sessions, ordered by most recent."""
        await self.initialize()
        
        sessions = []
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM chat_sessions ORDER BY updated_at DESC LIMIT ?", (limit,)
            ) as cursor:
                async for row in cursor:
                    sessions.append(ChatSession(
                        id=row['id'],
                        session_id=row['session_id'],
                        title=row['title'],
                        created_at=row['created_at'],
                        updated_at=row['updated_at'],
                        model=row['model'],
                        metadata=json.loads(row['metadata']) if row['metadata'] else None
                    ))
        return sessions
    
    async def update_session_title(self, session_id: str, title: str):
        """Update session title."""
        await self.initialize()
        
        now = datetime.now().isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE session_id = ?",
                (title, now, session_id)
            )
            await db.commit()
    
    async def delete_session(self, session_id: str):
        """Delete a chat session and all its messages."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
            await db.execute("DELETE FROM chat_sessions WHERE session_id = ?", (session_id,))
            await db.commit()
        
        logger.debug(f"Deleted session: {session_id}")
    
    async def add_message(self, session_id: str, role: str, content: str,
                         metadata: Optional[Dict] = None) -> ChatMessage:
        """Add a message to a session."""
        await self.initialize()
        
        timestamp = datetime.now().isoformat()
        message = ChatMessage(
            session_id=session_id,
            role=role,
            content=content,
            timestamp=timestamp,
            metadata=metadata
        )
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                INSERT INTO chat_messages (session_id, role, content, timestamp, metadata)
                VALUES (?, ?, ?, ?, ?)
            """, (session_id, role, content, timestamp, json.dumps(metadata or {})))
            message.id = cursor.lastrowid
            
            # Update session timestamp
            await db.execute(
                "UPDATE chat_sessions SET updated_at = ? WHERE session_id = ?",
                (timestamp, session_id)
            )
            await db.commit()
        
        return message
    
    async def get_messages(self, session_id: str, limit: int = 100) -> List[ChatMessage]:
        """Get all messages for a session."""
        await self.initialize()
        
        messages = []
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """SELECT * FROM chat_messages 
                   WHERE session_id = ? 
                   ORDER BY timestamp ASC 
                   LIMIT ?""", (session_id, limit)
            ) as cursor:
                async for row in cursor:
                    messages.append(ChatMessage(
                        id=row['id'],
                        session_id=row['session_id'],
                        role=row['role'],
                        content=row['content'],
                        timestamp=row['timestamp'],
                        metadata=json.loads(row['metadata']) if row['metadata'] else None
                    ))
        return messages
    
    async def search_messages(self, query: str, limit: int = 50) -> List[ChatMessage]:
        """Search messages by content."""
        await self.initialize()
        
        messages = []
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """SELECT * FROM chat_messages 
                   WHERE content LIKE ? 
                   ORDER BY timestamp DESC 
                   LIMIT ?""", (f"%{query}%", limit)
            ) as cursor:
                async for row in cursor:
                    messages.append(ChatMessage(
                        id=row['id'],
                        session_id=row['session_id'],
                        role=row['role'],
                        content=row['content'],
                        timestamp=row['timestamp'],
                        metadata=json.loads(row['metadata']) if row['metadata'] else None
                    ))
        return messages
    
    async def export_session(self, session_id: str) -> Dict[str, Any]:
        """Export a session with all messages as JSON."""
        session = await self.get_session(session_id)
        if not session:
            return {}
        
        messages = await self.get_messages(session_id, limit=10000)
        
        return {
            "session": {
                "id": session.session_id,
                "title": session.title,
                "created_at": session.created_at,
                "updated_at": session.updated_at,
                "model": session.model
            },
            "messages": [msg.to_dict() for msg in messages]
        }
    
    async def get_statistics(self) -> Dict[str, Any]:
        """Get database statistics."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT COUNT(*) FROM chat_sessions") as cursor:
                session_count = (await cursor.fetchone())[0]
            
            async with db.execute("SELECT COUNT(*) FROM chat_messages") as cursor:
                message_count = (await cursor.fetchone())[0]
        
        return {
            "total_sessions": session_count,
            "total_messages": message_count,
            "db_path": str(self.db_path)
        }


# Global database manager instance
db_manager = DatabaseManager()
