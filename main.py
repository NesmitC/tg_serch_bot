# main.py
import os
import logging
import httpx
from aiogram import Bot, Dispatcher, Router
from aiogram.filters import Command
from aiogram.types import Message
from aiogram.utils.markdown import hlink
from aiogram import F
from dotenv import load_dotenv
from gigachat_client import GigaChatClient

# Конфигурация
load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TGSTAT_API_KEY = os.getenv("TGSTAT_API_KEY")

# Валидация конфигурации
if not all([BOT_TOKEN, TGSTAT_API_KEY]):
    missing = []
    if not BOT_TOKEN: missing.append("TELEGRAM_BOT_TOKEN")
    if not TGSTAT_API_KEY: missing.append("TGSTAT_API_KEY")
    raise Exception(f"Missing required env variables: {', '.join(missing)}")

# Инициализация
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
router = Router()
gigachat = GigaChatClient()

@router.message(Command("start"))
async def cmd_start(message: Message):
    """Обработчик команды /start"""
    await message.answer(
        "🔍 Привет! Я помогу найти и проанализировать свежие новости из Telegram.\n\n"
        "Просто напиши тему для поиска - например:\n"
        "• новости спорта\n" 
        "• технологии ИИ\n"
        "• события в культуре"
    )

async def search_tgstat(query: str):
    """Поиск публикаций в Telegram через TGStat"""
    url = "https://api.tgstat.ru/posts/search"
    params = {
        "token": TGSTAT_API_KEY,
        "q": query,
        "extended": 1,
        "limit": 10,  # Уменьшил для скорости
        "peerType": "channel"
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, params=params)
        data = resp.json()
        
        if data.get("status") != "ok":
            raise Exception(f"TGStat: {data.get('error', {}).get('message', 'API error')}")
            
        return data.get("response", {}).get("items", [])

async def summarize_with_gigachat(posts):
    """Анализ публикаций через GigaChat"""
    # Фильтрация и подготовка текстов
    texts = [
        p.get("text", "").strip()[:400]  # Уменьшил лимит
        for p in posts 
        if len(p.get("text", "").strip()) > 50 
        and not any(word in p.get("text", "").lower() for word in ["реклама", "sponsor", "promo"])
    ][:8]  # Ограничиваем количество постов

    if len(texts) < 2:  # Уменьшил минимальное количество
        return "❌ Недостаточно контента для анализа."

    # Подготовка промпта
    posts_text = "\n\n---\n\n".join(texts)
    messages = [{
        "role": "user", 
        "content": f"Создай краткий дайджест (2-3 предложения) на основе этих публикаций:\n\n{posts_text}"
    }]

    result = await gigachat.chat_completion(messages, temperature=0.3, max_tokens=250)
    return result["choices"][0]["message"]["content"].strip()

@router.message(F.text & ~F.text.startswith('/'))
async def handle_query(message: Message):
    """Обработчик текстовых запросов"""
    query = message.text.strip()
    
    if len(query) < 3:
        await message.answer("📝 Уточни запрос (минимум 3 символа)")
        return

    try:
        # Поиск публикаций
        search_msg = await message.answer("🔍 Ищу публикации...")
        posts = await search_tgstat(query)

        if not posts:
            await search_msg.edit_text("❌ По вашему запросу ничего не найдено.")
            return

        # Анализ
        await search_msg.edit_text("🧠 Анализирую найденное...")
        digest = await summarize_with_gigachat(posts)

        # Формирование ответа с источниками
        sources = [
            hlink(p.get("channel", {}).get("title", "Источник"), p["postUrl"])
            for p in posts[:3] 
            if p.get("postUrl")
        ]
        
        response = digest
        if sources:
            response += "\n\n📚 Источники: " + " | ".join(sources)

        await search_msg.edit_text(response, parse_mode="HTML", disable_web_page_preview=True)

    except Exception as e:
        logging.error(f"Error processing request: {e}")
        error_msg = f"❌ Ошибка: {str(e)}"
        try:
            await message.answer(error_msg)
        except:
            await message.answer("❌ Произошла ошибка при обработке запроса")

# Запуск бота
if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    logging.info("🚀 Bot starting...")
    try:
        dp.include_router(router)
        dp.run_polling(bot)
    except KeyboardInterrupt:
        logging.info("⏹️ Bot stopped")