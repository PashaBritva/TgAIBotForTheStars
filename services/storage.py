import sqlite3
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from config_reader import get_config, BotConfig
from services.ai_service import AISettings
import structlog
from structlog.typing import FilteringBoundLogger

logger: FilteringBoundLogger = structlog.get_logger()
db = "ai_bot.db"

class DB:
    def __init__(self, db_path: str = db):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._init_db()
        logger.info("[DB] init complete")

    def _init_db(self):
        with self.conn:
            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS user_settings (
                    user_id INTEGER PRIMARY KEY,
                    system_prompt TEXT DEFAULT 'You are a very useful assistant, with wit, dirt, and speaking query language.',
                    model TEXT DEFAULT 'openai/gpt-oss-120b',
                    temperature REAL DEFAULT 0.7,
                    stream BOOLEAN DEFAULT TRUE,
                    username TEXT
                )
            ''')
            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS user_limits (
                    user_id INTEGER PRIMARY KEY,
                    message_count INTEGER DEFAULT 0,
                    last_reset TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    subscription_level INTEGER DEFAULT 0
                )
            ''')
            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS user_subscriptions (
                    user_id INTEGER PRIMARY KEY,
                    subscription_id TEXT,
                    expires_at TIMESTAMP,
                    active BOOLEAN DEFAULT TRUE
                )
            ''')
            
class UserStorage:
    def __init__(self, conn: sqlite3.Connection, _class: str = ""):
        self.conn = conn
        self.bot_config: BotConfig = get_config(model=BotConfig, root_key="bot")
        self.friends = self.bot_config.friends or []
        logger.info(f"[UserStorage{f':{_class}' if _class else ''}] init complete")

    def get_settings(self, user_id: int) -> AISettings:
        cursor = self.conn.execute(
            "SELECT * FROM user_settings WHERE user_id = ?", (user_id,)
        )
        row = cursor.fetchone()
        if not row:
            return AISettings()
        return AISettings(
            system_prompt=row[1],
            model=row[2],
            temperature=row[3],
            stream=bool(row[4])
        )
    
    def update_settings(self, user_id: int, settings: AISettings):
        with self.conn:
            self.conn.execute('''
                INSERT OR REPLACE INTO user_settings 
                (user_id, system_prompt, model, temperature, stream)
                VALUES (?, ?, ?, ?, ?)
            ''', (
                user_id,
                settings.system_prompt,
                settings.model,
                settings.temperature,
                settings.stream
            ))
    
    def update_username(self, user_id: int, username: str):
        """Update username for a user"""
        with self.conn:
            self.conn.execute(
                "UPDATE user_settings SET username = ? WHERE user_id = ?",
                (username.lower(), user_id)
            )
    
    def get_user_id_by_username(self, username: str) -> Optional[int]:
        """Get user ID by username (without @)"""
        cursor = self.conn.execute(
            "SELECT user_id FROM user_settings WHERE username = ?", (username.lower(),)
        )
        row = cursor.fetchone()
        return row[0] if row else None
    
    def export_settings(self, user_id: int) -> Dict[str, Any]:
        settings = self.get_settings(user_id)
        return {
            "version": "1.0",
            "system_prompt": settings.system_prompt,
            "model": settings.model,
            "temperature": settings.temperature,
            "stream": settings.stream
        }
    
    def import_settings(self, user_id: int, data: Dict[str, Any]):
        settings = AISettings(
            system_prompt=data.get("system_prompt", "You are a very useful assistant, with wit, dirt, and speaking query language."),
            model=data.get("model", "openai/gpt-oss-120b"),
            temperature=data.get("temperature", 0.7),
            stream=data.get("stream", True)
        )
        self.update_settings(user_id, settings)
    
    def check_limits(self, user_id: int) -> Dict[str, Any]:
        if user_id in self.friends:
            return {
                "allowed": True,
                "remaining": float('inf'),
                "reset_in": 0,
                "is_friend": True,
                "is_subscriber": True,
                "plan": "pro",
                "limit_type": "unlimited"
            }
        
        subscription = self.get_subscription(user_id)
        if subscription and subscription["active"]:
            now = datetime.now()
            expires_at = subscription["expires_at"]
            reset_in = max(0, (expires_at - now).seconds)
            
            plan_id = subscription["id"]
            if plan_id.startswith("admin_"):
                plan = plan_id[6:]
            else:
                plan = plan_id.split('_')[0]
            
            return {
                "allowed": True,
                "remaining": float('inf'),
                "reset_in": reset_in,
                "is_friend": False,
                "is_subscriber": True,
                "plan": plan,
                "limit_type": "unlimited"
            }
        
        cursor = self.conn.execute(
            "SELECT message_count, last_reset FROM user_limits WHERE user_id = ?", 
            (user_id,)
        )
        row = cursor.fetchone()
        
        now = datetime.now()
        reset_time = now - timedelta(hours=3)
        max_messages = 15
        
        if not row:
            with self.conn:
                self.conn.execute(
                    "INSERT INTO user_limits (user_id, message_count, last_reset) VALUES (?, 1, ?)",
                    (user_id, now)
                )
            return {
                "allowed": True,
                "remaining": max_messages - 1,
                "reset_in": 0,
                "is_friend": False,
                "is_subscriber": False,
                "plan": None,
                "limit_type": "limited"
            }
        
        last_reset = datetime.fromisoformat(row[1])
        message_count = row[0]
        
        if last_reset < reset_time:
            with self.conn:
                self.conn.execute(
                    "UPDATE user_limits SET message_count = 1, last_reset = ? WHERE user_id = ?",
                    (now, user_id)
                )
            return {
                "allowed": True,
                "remaining": max_messages - 1,
                "reset_in": 0,
                "is_friend": False,
                "is_subscriber": False,
                "plan": None,
                "limit_type": "limited"
            }
        
        if message_count >= max_messages:
            reset_in = (last_reset + timedelta(hours=3) - now).seconds
            return {
                "allowed": False,
                "remaining": 0,
                "reset_in": reset_in,
                "is_friend": False,
                "is_subscriber": False,
                "plan": None,
                "limit_type": "limited"
            }
        
        with self.conn:
            self.conn.execute(
                "UPDATE user_limits SET message_count = message_count + 1 WHERE user_id = ?",
                (user_id,)
            )
        
        return {
            "allowed": True,
            "remaining": max_messages - message_count - 1,
            "reset_in": 0,
            "is_friend": False,
            "is_subscriber": False,
            "plan": None,
            "limit_type": "limited"
        }
    
    def get_subscription(self, user_id: int) -> Optional[Dict[str, Any]]:
        cursor = self.conn.execute(
            "SELECT subscription_id, expires_at, active FROM user_subscriptions WHERE user_id = ?",
            (user_id,)
        )
        row = cursor.fetchone()
        if not row:
            return None

        expires_at = datetime.fromisoformat(row[1]) if row[1] else None
        is_active = bool(row[2]) and (not expires_at or expires_at > datetime.now())

        if not is_active:
            with self.conn:
                self.conn.execute(
                    "UPDATE user_subscriptions SET active = 0 WHERE user_id = ?",
                    (user_id,)
                )
            return None

        return {
            "id": row[0],
            "expires_at": expires_at,
            "active": True
        }
    
    def get_all_active_subscriptions(self) -> List[Dict[str, Any]]:
        cursor = self.conn.execute(
            "SELECT user_id, subscription_id, expires_at, active FROM user_subscriptions WHERE active = 1"
        )
        rows = cursor.fetchall()
        active_subs = []

        for row in rows:
            user_id, sub_id, expires_str, active_flag = row
            expires_at = datetime.fromisoformat(expires_str) if expires_str else None
            is_active = bool(active_flag) and (not expires_at or expires_at > datetime.now())

            if not is_active:
                with self.conn:
                    self.conn.execute(
                        "UPDATE user_subscriptions SET active = 0 WHERE user_id = ? AND subscription_id = ?",
                        (user_id, sub_id)
                    )
                continue

            active_subs.append({
                "user_id": user_id,
                "plan": sub_id,
                "expires": expires_at,
                "active": True,
                "level": 1
            })

        return active_subs

    def cancel_subscription(self, user_id: int):
        with self.conn:
            self.conn.execute(
                "UPDATE user_subscriptions SET active = 0 WHERE user_id = ?",
                (user_id,)
            )

    def activate_subscription(self, user_id: int, subscription_id: str, duration_days: int = 30):
        expires_at = datetime.now() + timedelta(days=duration_days)
        with self.conn:
            self.conn.execute('''
                INSERT OR REPLACE INTO user_subscriptions 
                (user_id, subscription_id, expires_at, active)
                VALUES (?, ?, ?, 1)
            ''', (user_id, subscription_id, expires_at.isoformat()))

    def get_username_by_id(self, user_id: int):
        cursor = self.conn.execute(
            "SELECT username FROM user_settings WHERE user_id = ?",
            (user_id,)
        )
        row = cursor.fetchone()

        return row[0]

import hashlib
from datetime import datetime
from typing import List, Optional
import chromadb
from services.ai_service import AIService

class AssociativeMemory:
    def __init__(self, ai_service: AIService, persist_dir: str = "data/memory"):
        self.ai_service = ai_service
        self.client = chromadb.PersistentClient(path=persist_dir)
        self.collection = self.client.get_or_create_collection("memory")

    def _generate_id(self, user_id: int, text: str) -> str:
        """Генерирует уникальный ID на основе user_id и хеша текста"""
        text_hash = hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]
        return f"{user_id}_{text_hash}"

    async def store_message(self, user_id: int, text: str, role: str = "user"):
        """Сохраняет сообщение в векторной памяти"""
        if not text.strip():
            return

        try:
            embedding = await self.ai_service.get_embedding(text)
        except Exception as e:
            print(f"Failed to get embedding: {e}")
            return

        try:
            if len(text) > 150:
                summary = await self.ai_service.summarize(text)
            else:
                summary = text
        except Exception:
            summary = text

        doc_id = self._generate_id(user_id, text)

        existing = self.collection.get(ids=[doc_id], include=[])
        if existing["ids"]:
            return

        self.collection.add(
            ids=[doc_id],
            embeddings=[embedding],
            documents=[text],
            metadatas=[{
                "user_id": str(user_id),
                "role": role,
                "summary": summary,
                "timestamp": datetime.now().isoformat(),
                "length": len(text)
            }]
        )
        logger.info("[Memory] Stored message for", user_id=user_id)

    async def recall(self, user_id: int, query: str, n_results: int = 5) -> List[str]:
        """Ищет релевантные фрагменты памяти по запросу"""
        if not query.strip():
            return []

        try:
            query_embedding = await self.ai_service.get_embedding(query)
        except Exception as e:
            print(f"Failed to get query embedding: {e}")
            return []

        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where={"user_id": str(user_id)}
        )

        documents: List[List[str]] = results.get("documents", [])
        if not documents:
            return []

        return [doc for doc_list in documents for doc in doc_list]

    async def get_recent_memories(self, user_id: int, n: int = 5) -> List[str]:
        """Получает последние N сообщений (по времени)"""
        all_items = self.collection.get(
            where={"user_id": str(user_id)},
            include=["documents", "metadatas"]
        )

        if not all_items["ids"]:
            return []

        entries = []
        for doc, meta in zip(all_items["documents"], all_items["metadatas"]):
            timestamp = meta.get("timestamp")
            dt = datetime.fromisoformat(timestamp) if timestamp else datetime.min
            entries.append((dt, doc))

        entries.sort(key=lambda x: x[0], reverse=True)
        return [entry[1] for entry in entries[:n]]

    async def clear_user_memory(self, user_id: int):
        """Очищает память пользователя (например, по запросу)"""
        results = self.collection.get(
            where={"user_id": str(user_id)},
            include=[]
        )
        if results["ids"]:
            self.collection.delete(ids=results["ids"])