# gigachat_client.py
import os
import uuid
import httpx
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
CHAT_COMPLETIONS_URL = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"

class GigaChatClient:
    def __init__(self):
        # Используем GIGACHAT_KEY вместо GIGACHAT_AUTHORIZATION_KEY
        self.authorization_key = os.getenv("GIGACHAT_KEY")
        self.scope = "GIGACHAT_API_PERS"  # Фиксируем для физ лиц
        self.token = None
        self.token_expires_at = None
        self.verify_ssl = False

        if not self.authorization_key:
            raise ValueError("GIGACHAT_KEY not found in .env")

        self.http_client = httpx.AsyncClient(
            timeout=30.0,
            verify=self.verify_ssl
        )
        logger.info("GigaChat client initialized")

    async def _get_new_token(self):
        """Получение нового токена доступа"""
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json',
            'RqUID': str(uuid.uuid4()),
            'Authorization': f'Basic {self.authorization_key}'
        }
        payload = {'scope': self.scope}

        try:
            response = await self.http_client.post(OAUTH_URL, headers=headers, data=payload)
            response.raise_for_status()
            token_data = response.json()

            self.token = token_data['access_token']
            # Используем expires_at из ответа или вычисляем
            if 'expires_at' in token_data:
                self.token_expires_at = datetime.fromtimestamp(token_data['expires_at'] / 1000)
            else:
                self.token_expires_at = datetime.now() + timedelta(seconds=1700)  # 28 минут
            
            logger.info("✓ New GigaChat token received")
            return self.token

        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error getting token: {e.response.text}")
            raise Exception(f"GigaChat auth failed: {e.response.json().get('message', 'Unknown error')}")
        except Exception as e:
            logger.error(f"Failed to get GigaChat token: {e}")
            raise

    async def get_access_token(self):
        """Получение валидного токена (с кэшированием)"""
        if not self.token or datetime.now() >= self.token_expires_at:
            await self._get_new_token()
        return self.token

    async def chat_completion(self, messages, temperature=0.3, max_tokens=500):
        """Запрос к GigaChat API"""
        access_token = await self.get_access_token()
        
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "model": "GigaChat",
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }

        try:
            response = await self.http_client.post(CHAT_COMPLETIONS_URL, headers=headers, json=payload)
            response.raise_for_status()
            return response.json()

        except httpx.HTTPStatusError as e:
            error_msg = e.response.json().get('message', 'Unknown API error')
            logger.error(f"GigaChat API error: {error_msg}")
            raise Exception(f"GigaChat: {error_msg}")
        except Exception as e:
            logger.error(f"GigaChat request failed: {e}")
            raise

    async def close(self):
        await self.http_client.aclose()