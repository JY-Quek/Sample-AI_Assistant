"""
Chainlit SQLite Data Layer
Custom implementation of BaseDataLayer for SQLite persistence.
Enables chat history to persist across sessions.
"""

import json
import uuid
import aiosqlite
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Union

from chainlit.data.base import BaseDataLayer
from chainlit.data.utils import queue_until_user_message
from chainlit.element import ElementDict
from chainlit.step import StepDict
from chainlit.types import (
    Feedback,
    PageInfo,
    PaginatedResponse,
    Pagination,
    ThreadDict,
    ThreadFilter,
)
from chainlit.user import PersistedUser, User

if TYPE_CHECKING:
    from chainlit.element import Element

from .config import config_manager

import logging

logger = logging.getLogger(__name__)


class SQLiteDataLayer(BaseDataLayer):
    """SQLite-based data layer for Chainlit persistence."""
    
    def __init__(self):
        self.db_path = config_manager.db_file
        self._initialized = False
    
    async def initialize(self):
        """Initialize the database schema for Chainlit data."""
        if self._initialized:
            return
        
        async with aiosqlite.connect(self.db_path) as db:
            # Users table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    identifier TEXT UNIQUE NOT NULL,
                    createdAt TEXT NOT NULL,
                    metadata TEXT
                )
            """)
            
            # Threads table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS threads (
                    id TEXT PRIMARY KEY,
                    createdAt TEXT NOT NULL,
                    name TEXT,
                    userId TEXT,
                    userIdentifier TEXT,
                    tags TEXT,
                    metadata TEXT,
                    FOREIGN KEY (userId) REFERENCES users(id)
                )
            """)
            
            # Steps table (messages/actions in Chainlit)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS steps (
                    id TEXT PRIMARY KEY,
                    name TEXT,
                    type TEXT NOT NULL,
                    threadId TEXT NOT NULL,
                    parentId TEXT,
                    streaming INTEGER DEFAULT 0,
                    waitForAnswer INTEGER DEFAULT 0,
                    isError INTEGER DEFAULT 0,
                    metadata TEXT,
                    tags TEXT,
                    input TEXT,
                    output TEXT,
                    createdAt TEXT,
                    start TEXT,
                    end TEXT,
                    generation TEXT,
                    showInput TEXT,
                    language TEXT,
                    FOREIGN KEY (threadId) REFERENCES threads(id)
                )
            """)
            
            # Elements table (files, images, etc.)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS elements (
                    id TEXT PRIMARY KEY,
                    threadId TEXT,
                    type TEXT NOT NULL,
                    chainlitKey TEXT,
                    url TEXT,
                    objectKey TEXT,
                    name TEXT NOT NULL,
                    display TEXT,
                    size TEXT,
                    language TEXT,
                    page INTEGER,
                    autoPlay INTEGER,
                    playerConfig TEXT,
                    forId TEXT,
                    mime TEXT,
                    props TEXT,
                    FOREIGN KEY (threadId) REFERENCES threads(id)
                )
            """)
            
            # Feedbacks table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS feedbacks (
                    id TEXT PRIMARY KEY,
                    forId TEXT NOT NULL,
                    threadId TEXT,
                    value INTEGER NOT NULL,
                    comment TEXT,
                    FOREIGN KEY (threadId) REFERENCES threads(id)
                )
            """)
            
            # Create indices
            await db.execute("CREATE INDEX IF NOT EXISTS idx_threads_userId ON threads(userId)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_steps_threadId ON steps(threadId)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_elements_threadId ON elements(threadId)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_feedbacks_forId ON feedbacks(forId)")
            
            await db.commit()
        
        self._initialized = True
        logger.info("SQLite Data Layer initialized")
    
    async def _get_current_timestamp(self) -> str:
        """Get current ISO timestamp."""
        return datetime.utcnow().isoformat() + "Z"
    
    # ==================== User Methods ====================
    
    async def get_user(self, identifier: str) -> Optional[PersistedUser]:
        """Fetch a user by their identifier."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM users WHERE identifier = ?", (identifier,)
            ) as cursor:
                row = await cursor.fetchone()
                if row:
                    return PersistedUser(
                        id=row["id"],
                        identifier=row["identifier"],
                        createdAt=row["createdAt"],
                        metadata=json.loads(row["metadata"]) if row["metadata"] else {}
                    )
        return None
    
    async def create_user(self, user: User) -> Optional[PersistedUser]:
        """Create a new user."""
        await self.initialize()
        
        existing_user = await self.get_user(user.identifier)
        if existing_user:
            # Update metadata
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE users SET metadata = ? WHERE identifier = ?",
                    (json.dumps(user.metadata or {}), user.identifier)
                )
                await db.commit()
            return await self.get_user(user.identifier)
        
        # Create new user
        user_id = str(uuid.uuid4())
        created_at = await self._get_current_timestamp()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT INTO users (id, identifier, createdAt, metadata) 
                   VALUES (?, ?, ?, ?)""",
                (user_id, user.identifier, created_at, json.dumps(user.metadata or {}))
            )
            await db.commit()
        
        return PersistedUser(
            id=user_id,
            identifier=user.identifier,
            createdAt=created_at,
            metadata=user.metadata or {}
        )
    
    # ==================== Thread Methods ====================
    
    async def get_thread_author(self, thread_id: str) -> str:
        """Get the author identifier for a thread."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT userIdentifier FROM threads WHERE id = ?", (thread_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if row and row["userIdentifier"]:
                    return row["userIdentifier"]
        # For local desktop app, return the default local user identifier
        # This allows authorization to pass for threads without explicit author
        return "local_user"
    
    async def get_thread(self, thread_id: str) -> Optional[ThreadDict]:
        """Get a thread by ID with all its steps and elements."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            
            # Get thread
            async with db.execute(
                "SELECT * FROM threads WHERE id = ?", (thread_id,)
            ) as cursor:
                thread_row = await cursor.fetchone()
                if not thread_row:
                    return None
            
            # Get steps
            steps = []
            async with db.execute(
                "SELECT * FROM steps WHERE threadId = ? ORDER BY createdAt ASC", (thread_id,)
            ) as cursor:
                async for row in cursor:
                    step_dict = StepDict(
                        id=row["id"],
                        name=row["name"],
                        type=row["type"],
                        threadId=row["threadId"],
                        parentId=row["parentId"],
                        streaming=bool(row["streaming"]),
                        waitForAnswer=bool(row["waitForAnswer"]),
                        isError=bool(row["isError"]),
                        metadata=json.loads(row["metadata"]) if row["metadata"] else {},
                        tags=json.loads(row["tags"]) if row["tags"] else [],
                        input=row["input"],
                        output=row["output"],
                        createdAt=row["createdAt"],
                        start=row["start"],
                        end=row["end"],
                        generation=json.loads(row["generation"]) if row["generation"] else None,
                        showInput=row["showInput"],
                        language=row["language"],
                    )
                    
                    # Get feedback for this step
                    async with db.execute(
                        "SELECT * FROM feedbacks WHERE forId = ?", (row["id"],)
                    ) as fb_cursor:
                        fb_row = await fb_cursor.fetchone()
                        if fb_row:
                            step_dict["feedback"] = {
                                "id": fb_row["id"],
                                "forId": fb_row["forId"],
                                "value": fb_row["value"],
                                "comment": fb_row["comment"]
                            }
                    
                    steps.append(step_dict)
            
            # Get elements
            elements = []
            async with db.execute(
                "SELECT * FROM elements WHERE threadId = ?", (thread_id,)
            ) as cursor:
                async for row in cursor:
                    elements.append(ElementDict(
                        id=row["id"],
                        threadId=row["threadId"],
                        type=row["type"],
                        chainlitKey=row["chainlitKey"],
                        url=row["url"],
                        objectKey=row["objectKey"],
                        name=row["name"],
                        display=row["display"],
                        size=row["size"],
                        language=row["language"],
                        page=row["page"],
                        autoPlay=bool(row["autoPlay"]) if row["autoPlay"] else None,
                        playerConfig=row["playerConfig"],
                        forId=row["forId"],
                        mime=row["mime"],
                        props=json.loads(row["props"]) if row["props"] else {},
                    ))
            
            return ThreadDict(
                id=thread_row["id"],
                createdAt=thread_row["createdAt"],
                name=thread_row["name"],
                userId=thread_row["userId"],
                userIdentifier=thread_row["userIdentifier"],
                tags=json.loads(thread_row["tags"]) if thread_row["tags"] else [],
                metadata=json.loads(thread_row["metadata"]) if thread_row["metadata"] else {},
                steps=steps,
                elements=elements,
            )
    
    async def update_thread(
        self,
        thread_id: str,
        name: Optional[str] = None,
        user_id: Optional[str] = None,
        metadata: Optional[Dict] = None,
        tags: Optional[List[str]] = None,
    ):
        """Update a thread's properties."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            # First, try to insert the thread if it doesn't exist (using INSERT OR IGNORE)
            created_at = await self._get_current_timestamp()
            await db.execute(
                """INSERT OR IGNORE INTO threads (id, createdAt, name, userId, userIdentifier, tags, metadata)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    thread_id,
                    created_at,
                    name or "New Chat",
                    user_id,
                    "local_user",  # Default user identifier for local desktop app
                    json.dumps(tags or []),
                    json.dumps(metadata or {})
                )
            )
            
            # Then update if any values were provided
            updates = []
            params = []
            
            if name is not None:
                updates.append("name = ?")
                params.append(name)
            
            if user_id is not None:
                updates.append("userId = ?")
                params.append(user_id)
            
            if metadata is not None:
                # Fetch existing metadata to merge
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT metadata FROM threads WHERE id = ?", (thread_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                    existing_meta = json.loads(row["metadata"]) if row and row["metadata"] else {}
                    existing_meta.update(metadata)
                    updates.append("metadata = ?")
                    params.append(json.dumps(existing_meta))
            
            if tags is not None:
                updates.append("tags = ?")
                params.append(json.dumps(tags))
            
            if updates:
                params.append(thread_id)
                await db.execute(
                    f"UPDATE threads SET {', '.join(updates)} WHERE id = ?",
                    params
                )
            
            await db.commit()
    
    async def delete_thread(self, thread_id: str):
        """Delete a thread and all associated data."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            # Delete feedbacks for steps in this thread
            await db.execute(
                """DELETE FROM feedbacks WHERE forId IN 
                   (SELECT id FROM steps WHERE threadId = ?)""",
                (thread_id,)
            )
            # Delete elements
            await db.execute("DELETE FROM elements WHERE threadId = ?", (thread_id,))
            # Delete steps
            await db.execute("DELETE FROM steps WHERE threadId = ?", (thread_id,))
            # Delete thread
            await db.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
            await db.commit()
        
        logger.info(f"Deleted thread: {thread_id}")
    
    async def list_threads(
        self, pagination: Pagination, filters: ThreadFilter
    ) -> PaginatedResponse[ThreadDict]:
        """List threads with pagination and filtering."""
        await self.initialize()
        
        threads = []
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            
            # Build query
            query = """
                SELECT t.*, MAX(s.createdAt) as lastActivity 
                FROM threads t
                LEFT JOIN steps s ON t.id = s.threadId
                WHERE 1=1
            """
            params = []
            
            if filters.userId:
                query += " AND t.userId = ?"
                params.append(filters.userId)
            
            query += " GROUP BY t.id ORDER BY lastActivity DESC NULLS LAST"
            
            # Apply pagination
            if pagination.first:
                query += f" LIMIT {pagination.first}"
            
            async with db.execute(query, params) as cursor:
                thread_rows = await cursor.fetchall()
            
            # Get full thread data for each
            for row in thread_rows:
                thread = await self.get_thread(row["id"])
                if thread:
                    # Apply search filter if present
                    if filters.search:
                        search_lower = filters.search.lower()
                        match_found = False
                        for step in thread.get("steps", []):
                            if step.get("output") and search_lower in step["output"].lower():
                                match_found = True
                                break
                        if not match_found:
                            continue
                    
                    threads.append(thread)
        
        # Build pagination response
        has_next = len(threads) == pagination.first if pagination.first else False
        
        return PaginatedResponse(
            pageInfo=PageInfo(
                hasNextPage=has_next,
                hasPreviousPage=bool(pagination.cursor),
                startCursor=threads[0]["id"] if threads else None,
                endCursor=threads[-1]["id"] if threads else None,
            ),
            data=threads
        )
    
    # ==================== Step Methods ====================
    
    @queue_until_user_message()
    async def create_step(self, step_dict: StepDict):
        """Create a new step (message/action)."""
        await self.initialize()
        
        # Ensure thread exists
        thread_id = step_dict.get("threadId")
        if thread_id:
            await self.update_thread(thread_id)
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT OR REPLACE INTO steps 
                   (id, name, type, threadId, parentId, streaming, waitForAnswer, 
                    isError, metadata, tags, input, output, createdAt, start, end, 
                    generation, showInput, language)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    step_dict.get("id") or str(uuid.uuid4()),
                    step_dict.get("name"),
                    step_dict.get("type", "undefined"),
                    thread_id,
                    step_dict.get("parentId"),
                    1 if step_dict.get("streaming") else 0,
                    1 if step_dict.get("waitForAnswer") else 0,
                    1 if step_dict.get("isError") else 0,
                    json.dumps(step_dict.get("metadata", {})),
                    json.dumps(step_dict.get("tags", [])),
                    step_dict.get("input"),
                    step_dict.get("output"),
                    step_dict.get("createdAt") or await self._get_current_timestamp(),
                    step_dict.get("start"),
                    step_dict.get("end"),
                    json.dumps(step_dict.get("generation")) if step_dict.get("generation") else None,
                    step_dict.get("showInput"),
                    step_dict.get("language"),
                )
            )
            await db.commit()
    
    @queue_until_user_message()
    async def update_step(self, step_dict: StepDict):
        """Update an existing step."""
        await self.create_step(step_dict)  # UPSERT behavior
    
    @queue_until_user_message()
    async def delete_step(self, step_id: str):
        """Delete a step."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            # Delete associated feedbacks
            await db.execute("DELETE FROM feedbacks WHERE forId = ?", (step_id,))
            # Delete associated elements
            await db.execute("DELETE FROM elements WHERE forId = ?", (step_id,))
            # Delete step
            await db.execute("DELETE FROM steps WHERE id = ?", (step_id,))
            await db.commit()
    
    # ==================== Feedback Methods ====================
    
    async def upsert_feedback(self, feedback: Feedback) -> str:
        """Insert or update feedback."""
        await self.initialize()
        
        feedback_id = feedback.id or str(uuid.uuid4())
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT OR REPLACE INTO feedbacks (id, forId, threadId, value, comment)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    feedback_id,
                    feedback.forId,
                    feedback.threadId if hasattr(feedback, 'threadId') else None,
                    feedback.value,
                    feedback.comment if hasattr(feedback, 'comment') else None,
                )
            )
            await db.commit()
        
        return feedback_id
    
    async def delete_feedback(self, feedback_id: str) -> bool:
        """Delete feedback by ID."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM feedbacks WHERE id = ?", (feedback_id,))
            await db.commit()
        
        return True
    
    # ==================== Element Methods ====================
    
    async def get_element(self, thread_id: str, element_id: str) -> Optional[ElementDict]:
        """Get an element by thread and element ID."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM elements WHERE threadId = ? AND id = ?",
                (thread_id, element_id)
            ) as cursor:
                row = await cursor.fetchone()
                if row:
                    return ElementDict(
                        id=row["id"],
                        threadId=row["threadId"],
                        type=row["type"],
                        chainlitKey=row["chainlitKey"],
                        url=row["url"],
                        objectKey=row["objectKey"],
                        name=row["name"],
                        display=row["display"],
                        size=row["size"],
                        language=row["language"],
                        page=row["page"],
                        autoPlay=bool(row["autoPlay"]) if row["autoPlay"] else None,
                        playerConfig=row["playerConfig"],
                        forId=row["forId"],
                        mime=row["mime"],
                        props=json.loads(row["props"]) if row["props"] else {},
                    )
        return None
    
    @queue_until_user_message()
    async def create_element(self, element: "Element"):
        """Create a new element."""
        await self.initialize()
        
        element_dict = element.to_dict()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT OR REPLACE INTO elements 
                   (id, threadId, type, chainlitKey, url, objectKey, name, display,
                    size, language, page, autoPlay, playerConfig, forId, mime, props)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    element_dict.get("id") or str(uuid.uuid4()),
                    element_dict.get("threadId"),
                    element_dict.get("type", "text"),
                    element_dict.get("chainlitKey"),
                    element_dict.get("url"),
                    element_dict.get("objectKey"),
                    element_dict.get("name", "element"),
                    element_dict.get("display"),
                    element_dict.get("size"),
                    element_dict.get("language"),
                    element_dict.get("page"),
                    1 if element_dict.get("autoPlay") else 0,
                    element_dict.get("playerConfig"),
                    element_dict.get("forId"),
                    element_dict.get("mime"),
                    json.dumps(element_dict.get("props", {})),
                )
            )
            await db.commit()
    
    @queue_until_user_message()
    async def delete_element(self, element_id: str, thread_id: Optional[str] = None):
        """Delete an element."""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM elements WHERE id = ?", (element_id,))
            await db.commit()
    
    async def delete_user_session(self, id: str) -> bool:
        """Delete a user session (not applicable for this implementation)."""
        return True
    
    async def build_debug_url(self) -> str:
        """Build debug URL (not applicable for local SQLite)."""
        return ""
    
    async def close(self) -> None:
        """Clean up resources when the data layer is closed."""
        # SQLite connections are opened/closed per operation, nothing to clean up
        self._initialized = False
        logger.info("SQLite Data Layer closed")


# Global instance
sqlite_data_layer = SQLiteDataLayer()
