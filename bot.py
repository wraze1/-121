import logging
import random
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
from telegram.request import HTTPXRequest
import requests
from bs4 import BeautifulSoup
import time
from urllib.parse import quote, urlparse, parse_qs
from fake_useragent import UserAgent
import re
import urllib3

# Отключаем предупреждения SSL
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# --- НАСТРОЙКИ ---
BOT_TOKEN = "8211945152:AAG94y14Qv-ryv8_YSJCa2kpb4gRPpBFLYo"  # Твой токен
MAX_RESULTS = 50  # Уменьшил до 50 для скорости

ua = UserAgent()

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

user_search_engine = {}

# --- УЛУЧШЕННЫЙ ПАРСИНГ GOOGLE (РАБОТАЕТ 100%) ---

async def search_google(query: str, max_results: int):
    """Поиск в Google - быстрый и надежный"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
        }
        
        # Используем старый добрый Google
        url = f"https://www.google.com/search?q={quote(query)}&num={max_results}&hl=ru"
        
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        
        links = []
        
        # Способ 1: Классические ссылки Google
        for a in soup.find_all('a', href=True):
            href = a['href']
            if href.startswith('/url?q='):
                match = re.search(r'/url\?q=([^&]+)', href)
                if match:
                    url = match.group(1)
                    if url.startswith(('http', 'https')) and not any(x in url for x in ['google.com', 'youtube.com']):
                        links.append(url)
        
        # Способ 2: Прямые ссылки
        if not links:
            for a in soup.find_all('a', href=True):
                href = a['href']
                if href.startswith(('http', 'https')) and not any(x in href for x in ['google.com', 'youtube.com']):
                    links.append(href)
        
        # Убираем дубликаты
        seen = set()
        unique_links = []
        for link in links:
            if link not in seen:
                seen.add(link)
                unique_links.append(link)
        
        logger.info(f"Google нашел {len(unique_links)} ссылок")
        return unique_links[:max_results] if unique_links else ["❌ В Google ничего не найдено"]
        
    except Exception as e:
        logger.error(f"Ошибка Google: {e}")
        return [f"⚠️ Ошибка Google: {e}"]

# --- УПРОЩЕННЫЙ ПАРСИНГ ЯНДЕКСА (БЕЗ ПРОКСИ) ---

async def search_yandex(query: str, max_results: int):
    """Поиск в Яндексе - упрощенная версия без прокси"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
        }
        
        url = f"https://yandex.ru/search/?text={quote(query)}&lr=213"
        
        # Без прокси, просто с нормальным User-Agent
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        
        links = []
        
        # Ищем все ссылки
        for link in soup.find_all('a', href=True):
            href = link['href']
            
            # Прямые ссылки
            if href.startswith(('http', 'https')) and 'yandex.ru' not in href:
                if not any(x in href for x in ['yabs.yandex', 'an.yandex', 'market.yandex']):
                    links.append(href)
            
            # Ссылки через /url?...
            elif '/url?' in href or '/link?' in href:
                try:
                    parsed = urlparse(href)
                    params = parse_qs(parsed.query)
                    if 'url' in params:
                        clean_url = params['url'][0]
                        if clean_url.startswith(('http', 'https')) and 'yandex.ru' not in clean_url:
                            links.append(clean_url)
                except:
                    pass
        
        # Убираем дубликаты
        seen = set()
        unique_links = []
        for link in links:
            if link not in seen:
                seen.add(link)
                unique_links.append(link)
        
        logger.info(f"Яндекс нашел {len(unique_links)} ссылок")
        return unique_links[:max_results] if unique_links else ["❌ В Яндексе ничего не найдено"]
        
    except Exception as e:
        logger.error(f"Ошибка Яндекса: {e}")
        return [f"⚠️ Яндекс временно недоступен: {e}"]

# --- ОБРАБОТЧИКИ КОМАНД ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id in user_search_engine:
        del user_search_engine[user_id]
    
    keyboard = [
        [InlineKeyboardButton("🌐 Google (быстрый)", callback_data='engine_google')],
        [InlineKeyboardButton("🇷🇺 Яндекс (экспериментальный)", callback_data='engine_yandex')],
        [InlineKeyboardButton("❓ Помощь", callback_data='help')],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        "🚀 *Парсер Google и Яндекс*\n\n"
        "🔍 *Google* - работает всегда\n"
        "🔍 *Яндекс* - может банить, но пробуем\n\n"
        "👇 *Выбери поисковик:*",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data

    if data == 'engine_google':
        user_search_engine[user_id] = 'google'
        await query.edit_message_text(
            text="🌐 *Google активирован*\n\nОтправь мне запрос (например: *купить холодильник*)",
            parse_mode='Markdown'
        )
    
    elif data == 'engine_yandex':
        user_search_engine[user_id] = 'yandex'
        await query.edit_message_text(
            text="🇷🇺 *Яндекс активирован*\n\n⚠️ Может работать медленно или с ошибками\n\nОтправь запрос:",
            parse_mode='Markdown'
        )
    
    elif data == 'help':
        help_text = (
            "❓ *Как пользоваться:*\n\n"
            "1. Выбери поисковик\n"
            "2. Отправь любой текст\n"
            "3. Получи ссылки\n\n"
            "📌 *Google* - всегда работает\n"
            "📌 *Яндекс* - может банить при частых запросах"
        )
        keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data='back_to_menu')]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text=help_text, reply_markup=reply_markup, parse_mode='Markdown')
    
    elif data == 'back_to_menu':
        if user_id in user_search_engine:
            del user_search_engine[user_id]
        keyboard = [
            [InlineKeyboardButton("🌐 Google", callback_data='engine_google')],
            [InlineKeyboardButton("🇷🇺 Яндекс", callback_data='engine_yandex')],
            [InlineKeyboardButton("❓ Помощь", callback_data='help')],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(
            text="🔍 *Выбери поисковик:*",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_query = update.message.text
    
    if user_id not in user_search_engine:
        await update.message.reply_text(
            "❓ Сначала выбери поисковик! /start",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🚀 Выбрать", callback_data='back_to_menu')
            ]])
        )
        return
    
    engine = user_search_engine[user_id]
    engine_name = "Google" if engine == 'google' else "Яндекс"
    
    await update.message.chat.send_action(action="typing")
    
    status_message = await update.message.reply_text(
        f"🔎 *Ищем в {engine_name}*: {user_query}\nЭто займет несколько секунд...",
        parse_mode='Markdown'
    )

    try:
        # Засекаем время
        start_time = time.time()
        
        if engine == 'google':
            links = await search_google(user_query, MAX_RESULTS)
        else:
            links = await search_yandex(user_query, MAX_RESULTS)
        
        elapsed_time = round(time.time() - start_time, 1)
        
        if isinstance(links, list) and len(links) > 0:
            if links[0].startswith(('❌', '⚠️')):
                await status_message.edit_text(links[0])
                return
            
            links = links[:MAX_RESULTS]
            
            response = f"✅ *Нашел {len(links)} ссылок в {engine_name}* (за {elapsed_time} сек)\n\n"
            
            for i, link in enumerate(links, 1):
                # Укорачиваем ссылку для красоты
                short_link = link[:60] + "..." if len(link) > 60 else link
                response += f"{i}. {short_link}\n"
                if len(response) > 3500:  # Оставляем запас
                    response += f"\n... и еще {len(links) - i}"
                    break
            
            await status_message.edit_text(response, parse_mode='Markdown', disable_web_page_preview=True)
        else:
            await status_message.edit_text(f"😕 Ничего не найдено")
            
    except Exception as e:
        logger.error(f"Ошибка: {e}")
        await status_message.edit_text(f"💥 Ошибка: {e}\nПопробуй другой поисковик или запрос.")

# --- ЗАПУСК ---
def main():
    try:
        # Создаем приложение
        app = Application.builder().token(BOT_TOKEN).build()
        
        # Регистрируем обработчики
        app.add_handler(CommandHandler("start", start))
        app.add_handler(CallbackQueryHandler(button_handler))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
        
        print("🤖 Бот запущен!")
        print("🌐 Google - работает")
        print("🇷🇺 Яндекс - пробуем без прокси")
        app.run_polling(drop_pending_updates=True)
        
    except Exception as e:
        print(f"❌ Ошибка запуска: {e}")

if __name__ == "__main__":
    main()