import aiohttp
import json
from typing import Dict, Any, AsyncGenerator, List
from config_reader import get_config, BotConfig
from pydantic import BaseModel
from asyncio import Lock
import asyncio

class AISettings(BaseModel):
    system_prompt: str = "You are a very useful assistant, with wit, dirt, and speaking query language."
    model: str = "openai/gpt-oss-120b"
    temperature: float = 0.7
    stream: bool = True

class AIModelInfo(BaseModel):
    id: str
    name: str
    max_tokens: int
    context_window: int

class AIService:
    BASE_URL = "https://api.intelligence.io.solutions/api/v1/chat/completions"
    MODELS_URL = "https://api.intelligence.io.solutions/api/v1/models"
    EMBEDDINGS_URL = "https://api.intelligence.io.solutions/api/v1/embeddings"

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._session: aiohttp.ClientSession | None = None
        self._models: List[AIModelInfo] | None = None
        self._models_lock = Lock()
        self._session_lock = Lock()

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            async with self._session_lock:
                if self._session is None:
                    timeout = aiohttp.ClientTimeout(total=30)
                    self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def close(self):
        if self._session:
            await self._session.close()

    async def generate_response(self, user_id: int, prompt: str, settings: AISettings) -> AsyncGenerator[str, None]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": settings.model,
            "messages": [
                {"role": "system", "content": settings.system_prompt},
                {"role": "user", "content": prompt}
            ],
            "temperature": settings.temperature,
            "stream": True
        }

        try:
            session = await self._get_session()
            async with session.post(self.BASE_URL, json=payload, headers=headers) as response:
                if response.status != 200:
                    error = await response.json()
                    raise Exception(f"AI API error: {error.get('message', 'Unknown error')}")

                async for line in response.content:
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith(b'data:'):
                        try:
                            json_str = line[5:].strip().decode('utf-8')
                            if json_str == "[DONE]":
                                break
                            data = json.loads(json_str)
                            if "choices" in data and len(data["choices"]) > 0:
                                delta = data["choices"][0].get("delta", {})
                                content = delta.get("content")
                                if content and isinstance(content, str):
                                    yield content
                        except (json.JSONDecodeError, KeyError, TypeError):
                            continue
        except Exception as e:
            print(f"[AIService] Stream error: {e}")
            yield "Извините, произошла ошибка при генерации ответа."

    async def get_available_models(self) -> List[AIModelInfo]:
        if self._models is not None:
            return self._models

        async with self._models_lock:
            if self._models is not None:
                return self._models

            try:
                session = await self._get_session()
                async with session.get(self.MODELS_URL, headers={"Authorization": f"Bearer {self.api_key}"}) as resp:
                    if resp.status != 200:
                        raise Exception(f"Models fetch failed: {await resp.text()}")
                    data = await resp.json()

                models = [
                    AIModelInfo(
                        id=model["id"],
                        name=model["id"].split("/")[-1].replace("-", " ").title(),
                        max_tokens=model.get("max_tokens", 4096),
                        context_window=model.get("context_window", 8192)
                    )
                    for model in data.get("data", [])
                ]
                self._models = models
                return models
            except Exception as e:
                print(f"[AIService] Failed to fetch models: {e}")
                return [
                    AIModelInfo(
                        id="meta-llama/Llama-3.3-70B-Instruct",
                        name="Llama 3.3 70B",
                        max_tokens=8192,
                        context_window=131072
                    )
                ]

    async def get_embedding(self, text: str) -> List[float]:
        """Использует BAAI/bge-multilingual-gemma2 — единственную доступную модель для эмбеддингов"""
        payload = {
            "model": "BAAI/bge-multilingual-gemma2",
            "input": text
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                self.EMBEDDINGS_URL,
                json=payload,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                }
            ) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    raise Exception(f"Embedding failed [{resp.status}]: {error_text}")
                data = await resp.json()
                return data["data"][0]["embedding"]

    async def summarize(self, text: str) -> str:
        try:
            prompt = (
                "Сделай краткую смысловую выжимку (1-2 предложения). "
                "Сохраняй ключевые факты, имена, темы и эмоции.\n\n" + text[:15000]
            )
            result = []
            async for chunk in self.generate_response(
                user_id=0,
                prompt=prompt,
                settings=AISettings(temperature=0.3)
            ):
                result.append(chunk)
            return "".join(result).strip() or text[:200] + "..."
        except Exception as e:
            print(f"[AIService] Summarize failed: {e}")
            return text[:200] + "..."