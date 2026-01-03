import asyncio
import json
import logging
import datetime
from datetime import UTC
import uuid
from pathlib import Path
import psutil
import os
import requests
from urllib3.exceptions import InsecureRequestWarning

# Suppress insecure request warnings since we're forced to use them
requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

import feedparser
import httpx
from aiogram import Bot, Dispatcher, types, F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

import config

# --- SECTION 1: IMPORTS AND INITIALIZATION ---

# === LOGGING SETUP ===
import sys
import trafilatura
from trafilatura.metadata import extract_metadata

# Create custom formatter for colored console output
class ColoredFormatter(logging.Formatter):
    """Adds colors to console logs"""

    COLORS = {
        'DEBUG': '\033[36m',      # Cyan
        'INFO': '\033[32m',       # Green
        'WARNING': '\033[33m',    # Yellow
        'ERROR': '\033[31m',      # Red
        'CRITICAL': '\033[35m',   # Magenta
    }
    RESET = '\033[0m'

    def format(self, record):
        log_color = self.COLORS.get(record.levelname, self.RESET)
        record.levelname = f"{log_color}{record.levelname}{self.RESET}"
        return super().format(record)

# File formatter (without colors)
file_formatter = logging.Formatter(
    "%(asctime)s | %(levelname)-8s | %(funcName)s:%(lineno)d | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

# Console formatter (with colors)
console_formatter = ColoredFormatter(
    "%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S"
)

# Logger
logger = logging.getLogger()
logger.setLevel(logging.DEBUG)  # Capture ALL logs (including DEBUG)

# File handler
file_handler = logging.FileHandler(config.LOG_FILE, encoding='utf-8')
file_handler.setLevel(logging.DEBUG)
file_handler.setFormatter(file_formatter)
logger.addHandler(file_handler)

# Console handler
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setLevel(logging.INFO)  # Only INFO and above to console
console_handler.setFormatter(console_formatter)
logger.addHandler(console_handler)

logging.info("Logging initialized")

class ImageExtractor:
    @staticmethod
    def extract(url: str) -> tuple[str | None, str | None]:
        """
        Extracts main text and main image URL from a page.
        Uses trafilatura for reliability.
        """
        try:
            # Download and parse the page
            downloaded = trafilatura.fetch_url(url)
            if not downloaded:
                logging.warning(f"Trafilatura could not download content from {url}")
                return None, None

            # Extract main text
            text = trafilatura.extract(downloaded, include_comments=False, include_tables=False)

            # Extract metadata including image URL
            metadata = extract_metadata(downloaded)
            image_url = metadata.image if metadata else None

            if text:
                # Clean text from extra line breaks
                text = '\n'.join(line.strip() for line in text.split('\n') if line.strip())

            logging.info(f"Trafilatura extracted text ({len(text) if text else 0} chars) and image ({'YES' if image_url else 'NO'})")
            return text, image_url

        except Exception as e:
            logging.error(f"Error in ImageExtractor when processing {url}: {e}")
            return None, None

# Initialize bot and dispatcher
bot = Bot(token=config.TELEGRAM_TOKEN)
dp = Dispatcher()

# Path to data file
NEWS_DATA_FILE = Path(__file__).parent / "news_data.json"


# --- SECTION 2: STATES (FSM) ---

class NewsStates(StatesGroup):
    viewing_news = State()
    editing_news = State()
    waiting_for_edited_text = State()


# --- SECTION 3: NewsManager CLASS ---

class NewsManager:
    """Manages news storage in JSON file."""

    def __init__(self, filepath: Path):
        self.filepath = filepath
        self._ensure_file_exists()

    def _ensure_file_exists(self):
        """Ensures that JSON file exists and contains a list."""
        if not self.filepath.exists():
            with open(self.filepath, 'w', encoding='utf-8') as f:
                json.dump([], f)

    def _read_data(self) -> list:
        """Reads all news from file."""
        with open(self.filepath, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return []

    def _write_data(self, data: list):
        """Writes all news to file."""
        with open(self.filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def add_news(self, source: str, title: str, url: str, original_text: str, image_url: str = None) -> dict | None:
        """Adds new news to queue if it doesn't exist yet."""
        data = self._read_data()

        # Check for duplicate by URL
        if any(news['url'] == url for news in data):
            logging.info(f"News with URL {url} already exists. Skipping.")
            return None

        new_news = {
            "id": str(uuid.uuid4()),
            "source": source,
            "title": title,
            "url": url,
            "original_text": original_text,
            "processed_text": None,
            "status": "pending",
            "created_at": datetime.datetime.now(UTC).isoformat(),
            "edited_by_admin": False,
            "published_at": None,
            "image_url": image_url,
        }
        data.insert(0, new_news)  # Add to beginning of list
        self._write_data(data)
        logging.info(f"News '{title}' from {source} added to queue.")
        return new_news

    def get_pending_news(self) -> list:
        """Returns list of news with 'pending' status."""
        data = self._read_data()
        return [news for news in data if news['status'] == 'pending']

    def _find_news(self, news_id: str) -> (list, dict | None):
        """Finds news by ID and returns entire list and the news item itself."""
        data = self._read_data()
        for news in data:
            if news['id'] == news_id:
                return data, news
        return data, None

    def approve_and_update_news(self, news_id: str, processed_text: str):
        """Atomically updates news text and approves it."""
        data, news = self._find_news(news_id)
        if news:
            news['processed_text'] = processed_text
            news['status'] = 'approved'
            news['published_at'] = datetime.datetime.now(UTC).isoformat()
            self._write_data(data)
            logging.info(f"News {news_id} updated and approved.")

    def reject_news(self, news_id: str):
        """Rejects news."""
        data, news = self._find_news(news_id)
        if news:
            news['status'] = 'rejected'
            self._write_data(data)
            logging.info(f"News {news_id} rejected.")

    def update_news_text(self, news_id: str, new_text: str):
        """Updates news text after admin edit."""
        data, news = self._find_news(news_id)
        if news:
            news['processed_text'] = new_text
            news['edited_by_admin'] = True
            self._write_data(data)
            logging.info(f"News {news_id} edited by administrator.")

    def get_stats(self) -> dict:
        """Returns statistics by news statuses."""
        data = self._read_data()
        stats = {
            "pending": 0,
            "approved": 0,
            "rejected": 0,
        }
        for news in data:
            status = news.get("status")
            if status in stats:
                stats[status] += 1
        return stats

# Initialize news manager
news_manager = NewsManager(NEWS_DATA_FILE)


# --- SECTION 4: LLMProcessor CLASS ---

class LLMProcessor:
    """Processes news text through Hydra language model API."""

    def __init__(self, api_key: str, api_url: str, model: str, system_prompt: str, temperature: float):
        self.api_key = api_key
        self.api_url = api_url
        self.model = model
        self.system_prompt = system_prompt
        self.temperature = temperature
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

    async def process_news(self, text: str) -> str:
        """Sends text to Hydra API and returns processed result."""

        # === LOGGING: Processing start ===
        logging.info(f"Starting text processing through LLM (model: {self.model})")
        logging.info(f"Original text ({len(text)} chars): {text[:100]}...")

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": text}
            ],
            "temperature": self.temperature,
            "max_tokens": config.NEWS_CHAR_LIMIT // 2
        }

        # === LOGGING: Request configuration ===
        logging.debug(f"Sending request to API: {self.api_url}")
        logging.debug(f"Using model: {self.model}")
        logging.debug(f"Temperature: {self.temperature}")

        try:
            async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
                response = await client.post(self.api_url, headers=self.headers, json=payload)

                # === LOGGING: API response ===
                logging.info(f"API response received. Status: {response.status_code}")

                response.raise_for_status()

                data = response.json()
                processed_text = data["choices"][0]["message"]["content"]

                # === LOGGING: Successful processing ===
                logging.info(f"LLM successfully processed text")
                logging.info(f"Result ({len(processed_text)} chars): {processed_text[:100]}...")
                logging.info(f"Compression: {len(text)} → {len(processed_text)} chars ({round(len(processed_text)/len(text)*100, 1)}%)")

                # Trim to Telegram limit just in case
                return processed_text[:config.NEWS_CHAR_LIMIT]

        except httpx.RequestError as e:
            logging.error(f"HYDRA API REQUEST ERROR: {type(e).__name__}")
            logging.error(f"URL: {self.api_url}")
            logging.error(f"Error details: {str(e)}")
            logging.error(f"Check:")
            logging.error(f"   - HYDRA_API_URL correctness in .env")
            logging.error(f"   - HYDRA_API_KEY correctness in .env")
            logging.error(f"   - API availability (internet connection)")

        except (KeyError, IndexError) as e:
            logging.error(f"HYDRA API RESPONSE PARSING ERROR: {type(e).__name__}")
            logging.error(f"Details: {str(e)}")
            logging.error(f"Full API response: {response.text if 'response' in locals() else 'No response'}")
            logging.error(f"Check:")
            logging.error(f"   - Model '{self.model}' exists in Hydra API")
            logging.error(f"   - API response format is compatible with code")

        except Exception as e:
            logging.error(f"UNEXPECTED ERROR WHEN PROCESSING THROUGH LLM: {type(e).__name__}")
            logging.error(f"Details: {str(e)}")

        # === LOGGING: Fallback ===
        logging.warning(f"Returning original text as fallback (processing error)")
        return text[:config.NEWS_CHAR_LIMIT]

# Initialize LLM processor
# KEEP THIS PROMPT IN RUSSIAN - it's an AI instruction for processing Russian news
system_prompt = (
    "Ты — профессиональный редактор новостей, работающий в ведущем информационном агентстве. "
    "Твоя задача — взять сырой текст и превратить его в безупречный, готовый к публикации материал для Telegram-канала. "
    "Стиль: нейтральный, информационный, безэмоциональный, как у ТАСС или РИА Новости. "
    "Структура: первый абзац — главная суть, далее — детали и контекст. "
    "ЗАПРЕЩЕНО: использовать любые оценочные суждения, личное мнение, призывы к действию или неуместные эмодзи. "
    "КЛЮЧЕВОЕ ТРЕБОВАНИЕ: Итоговый текст должен быть логически завершенным и содержать не менее 400 и не болнее 800 символов. "
    "Это строгое техническое ограничение. Текст не должен обрываться на полуслове. "
    "Всегда проверяй, что последнее предложение закончено."
)

llm_processor = LLMProcessor(
    api_key=config.HYDRA_API_KEY,
    api_url=config.HYDRA_API_URL,
    model=config.HYDRA_MODEL,
    system_prompt=system_prompt,
    temperature=config.GPT_TEMPERATURE
)


# --- SECTION 5: NewsParser CLASS ---


class NewsParser:
    """Parses RSS sources, adds news to database and initiates their processing."""

    def __init__(self, sources: dict, news_mgr: NewsManager, llm_proc: LLMProcessor):
        self.sources = sources
        self.news_manager = news_mgr
        self.llm_processor = llm_proc


    async def _process_single_news_item(self, news_item: dict):
        """Asynchronously processes single news item through LLM and updates record."""
        if news_item:
            original_text = news_item.get("original_text", "")
            processed_text = await self.llm_processor.process_news(original_text)
            self.news_manager.update_processed_text(news_item["id"], processed_text)

    async def parse_rss_sources(self):
        """Asynchronously parses all RSS sources."""

        logging.info("=" * 80)
        logging.info("RSS SOURCES PARSING CYCLE START")
        logging.info("=" * 80)

        # Remove 'tasks' - no longer collecting LLM tasks
        total_entries = 0
        added_count = 0
        skipped_count = 0

        for source_name, source_url in self.sources.items():
            try:
                logging.info(f"Parsing source: {source_name} ({source_url})")

                # feedparser is not async, run it in executor
                loop = asyncio.get_running_loop()
                feed = await loop.run_in_executor(None, feedparser.parse, source_url)

                if feed.bozo:
                    raise Exception(f"Feed parsing error: {feed.bozo_exception}")

                logging.info(f"Successfully connected to {source_name}")
                logging.info(f"Found entries in feed: {len(feed.entries)}")

                total_entries += len(feed.entries)

                # Take last 5 news items
                for idx, entry in enumerate(feed.entries[:config.MAX_RSS_ENTRIES], 1):
                    title = entry.get("title", "No title")
                    url = entry.get("link", "")
                    summary = entry.get("summary", "").strip()

                    # === IMAGE EXTRACTION FROM RSS ===
                    image_url = None

                    # Method 1: enclosures (RSS standard)
                    if hasattr(entry, 'enclosures') and entry.enclosures:
                        for enclosure in entry.enclosures:
                            if enclosure.type.startswith('image/'):
                                image_url = enclosure.href
                                logging.debug(f"     Image found (enclosure): {image_url[:60]}...")
                                break

                    # Method 2: media_content (RSS extension)
                    if not image_url and hasattr(entry, 'media_content') and entry.media_content:
                        for media in entry.media_content:
                            if media.get('type', '').startswith('image/') or media.get('medium') == 'image':
                                image_url = media.get('url')
                                logging.debug(f"     Image found (media_content): {image_url[:60]}...")
                                break

                    # Method 3: links with rel='enclosure'
                    if not image_url and hasattr(entry, 'links') and entry.links:
                        for link in entry.links:
                            if link.get('rel') == 'enclosure' and link.get('type', '').startswith('image/'):
                                image_url = link.get('href')
                                logging.debug(f"     Image found (links): {image_url[:60]}...")
                                break

                    # Method 4: image tag in summary (HTML parsing)
                    if not image_url and '<img' in summary:
                        import re
                        img_match = re.search(r'src=["\']([^"\']+)["\']', summary)
                        if img_match:
                            image_url = img_match.group(1)
                            logging.debug(f"     Image found (html img): {image_url[:60]}...")

                    if not image_url:
                        logging.debug(f"     Image NOT found for '{title}'")
                    # === END EXTRACTION ===

                    logging.debug(f"  [{idx}/5] Processing: '{title}'")

                    if not url:
                        logging.warning(f"  Skipped news WITHOUT URL: '{title}'")
                        skipped_count += 1
                        continue

                    if not summary:
                        logging.warning(f"  Skipped news WITHOUT TEXT: '{title}' (URL: {url})")
                        skipped_count += 1
                        continue

                    # Try to get full text AND image from page
                    full_text, page_image_url = ImageExtractor.extract(url)
                    # If failed - use RSS
                    if not full_text:
                        full_text = summary
                        logging.info(f"Using brief text from RSS: '{title}'")

                    # PRIORITY: page image first, then RSS image
                    if page_image_url:
                        image_url = page_image_url
                        logging.debug(f"Using image from page: {image_url[:60]}...")
                    elif image_url:
                        logging.debug(f"Using image from RSS: {image_url[:60]}...")
                    else:
                        logging.debug(f"Image not found for '{title}'")

                    new_news_item = news_manager.add_news(
                        source=source_name,
                        title=title,
                        url=url,
                        original_text=full_text,
                        image_url=image_url
                    )

                    # Add to queue without LLM processing if it's a new item
                    if new_news_item:
                        logging.info(f" NEW news added: '{title}' (ID: {new_news_item['id'][:8]}...)")
                        logging.info(f"     Status: AWAITING APPROVAL (processed_text = None until publication)")
                        added_count += 1
                        # NO LLM processing! Processing will happen when "Approve" is clicked
                    else:
                        logging.debug(f" News already exists in DB: '{title}'")
                        skipped_count += 1

            except Exception as e:
                logging.error(f"Error processing source '{source_name}': {type(e).__name__}")
                logging.error(f"Details: {str(e)}")
                logging.error(f"Source URL: {source_url}")

        # === LOGGING: LLM processing deferred ===
        logging.info(f"LLM processing DEFERRED until admin approval")
        logging.info(f"Admin will see news with RAW text for preview")

        # === LOGGING: Parsing summary ===
        logging.info("=" * 80)
        logging.info(f"PARSING COMPLETED")
        logging.info(f"Statistics:")
        logging.info(f"   • Total entries in sources: {total_entries}")
        logging.info(f"   • New news added: {added_count}")
        logging.info(f"   • Skipped (duplicates/empty): {skipped_count}")
        logging.info(f"   • In queue for admin approval: {added_count}")
        logging.info(f"   LLM processing will occur when clicking 'Approve'")

        # Memory usage logging
        process = psutil.Process(os.getpid())
        memory_info = process.memory_info()
        logging.info(f"Memory usage: {memory_info.rss / 1024 / 1024:.2f} MB")

        logging.info("=" * 80)



# --- SECTION 6: TELEGRAM HANDLERS ---

# Filter to check if user is administrator
class AdminFilter:
    def __call__(self, message: Message) -> bool:
        return message.from_user.id in config.ADMIN_IDS

# --- Helper functions ---

def get_news_keyboard(news_id: str) -> InlineKeyboardMarkup:
    """Creates keyboard for approving/rejecting news."""
    # KEEP BUTTON TEXT IN RUSSIAN - user-facing
    buttons = [
        [InlineKeyboardButton(text="✅ Одобрить и опубликовать", callback_data=f"approve:{news_id}")],
        [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{news_id}")],
        [InlineKeyboardButton(text="✍️ Редактировать", callback_data=f"edit:{news_id}")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

async def get_news_message_content(news_item: dict) -> tuple[str, InlineKeyboardMarkup]:
    """Formats text and buttons for news message."""

    # Show ORIGINAL text (not processed)
    # processed_text will appear only AFTER approval and LLM processing
    display_text = news_item.get('original_text') or 'Текст недоступен'

    # If there's an image, add info about it
    image_info = ""
    if news_item.get('image_url'):
        image_info = "\n📸 К новости прикреплено изображение\n"

    # KEEP MESSAGE TEXT IN RUSSIAN - user-facing
    text = (
        f"📰 Источник: {news_item['source']}\n"
        f"Заголовок: {news_item['title']}\n\n"
        f"{display_text}"
        f"{image_info}\n"
        f"🔗 Оригинал"
    )
    keyboard = get_news_keyboard(news_item['id'])
    return text, keyboard


async def show_next_news(message: Message, state: FSMContext):
    """Displays next news in queue."""
    pending_news = news_manager.get_pending_news()
    if not pending_news:
        # KEEP MESSAGE IN RUSSIAN - user-facing
        await message.answer("⏳ Новостей в очереди на модерацию нет.")
        await state.clear()
        return

    current_news = pending_news[0]

    # === LOGGING ===
    logging.info(f"SHOWING NEWS TO ADMIN FOR APPROVAL")
    logging.info(f"   Title: {current_news['title']}")
    logging.info(f"   Status: RAW TEXT (not processed by LLM)")
    logging.info(f"   Original text ({len(current_news.get('original_text', ''))} chars)")
    logging.info(f"   Image: {'YES' if current_news.get('image_url') else 'NO'}")
    logging.info(f"   On 'Approve' click → LLM processing → channel publication")
    # === END LOGGING ===

    text, keyboard = await get_news_message_content(current_news)

    await message.answer(text, reply_markup=keyboard, parse_mode="Markdown", disable_web_page_preview=True)
    await state.set_state(NewsStates.viewing_news)
    await state.update_data(current_news_id=current_news['id'], message_id=message.message_id)


# --- Command handlers ---

@dp.message(Command("start"), AdminFilter())
async def handle_start(message: Message):
    # KEEP MESSAGE IN RUSSIAN - user-facing
    await message.answer(
        "👋 Привет! Я бот для модерации новостей.\n\n"
        "Доступные команды:\n"
        "/news - начать просмотр новостей на модерации\n"
        "/stats - показать статистику"
    )

@dp.message(Command("news"), AdminFilter())
async def handle_news(message: Message, state: FSMContext):
    # KEEP MESSAGE IN RUSSIAN - user-facing
    await message.answer("Загружаю новости из очереди...")
    await show_next_news(message, state)

@dp.message(Command("stats"), AdminFilter())
async def handle_stats(message: Message):
    stats = news_manager.get_stats()
    # KEEP MESSAGE IN RUSSIAN - user-facing
    await message.answer(
        f"📊 **Статистика новостей:**\n\n"
        f"⏳ В ожидании: {stats['pending']}\n"
        f"✅ Одобрено: {stats['approved']}\n"
        f"❌ Отклонено: {stats['rejected']}"
    )

# --- Callback handlers ---

@dp.callback_query(F.data.startswith("approve:"), AdminFilter())
async def handle_approve_callback(callback: CallbackQuery, state: FSMContext):
    """Handler for 'Approve' button. Processes text through LLM and publishes."""

    news_id = callback.data.split(":")[1]

    # === STEP 1: UPDATE MESSAGE IN ADMIN CHAT ===
    try:
        # KEEP MESSAGE IN RUSSIAN - user-facing
        await callback.message.edit_text(
            f"⏳ *Новость (ID: {news_id[:8]}...) обрабатывается и публикуется...*",
            parse_mode='Markdown'
        )
    except Exception as e:
        logging.warning(f"Failed to update message in admin chat: {e}")

    logging.info(f"Administrator @{callback.from_user.username} clicked Approve")
    logging.info(f"   NEWS_ID: {news_id[:8]}...")

    # Use internal method to get access to mutable dictionary
    data, news_item = news_manager._find_news(news_id)

    if not news_item:
        logging.error(f"News not found in DB (ID: {news_id})")
        # KEEP MESSAGE IN RUSSIAN - user-facing
        await callback.answer("❌ Новость не найдена!", show_alert=True)
        return

    try:
        # === STEP 1: Process text through LLM ===
        original_text = news_item.get("original_text", "")

        logging.info(f"LLM PROCESSING START")
        logging.info(f"   Title: {news_item['title']}")
        logging.info(f"   Original text ({len(original_text)} chars): {original_text[:60]}...")

        # Send text to LLM
        processed_text = await llm_processor.process_news(original_text)

        logging.info(f"LLM PROCESSING COMPLETED")
        logging.info(f"   Processed text ({len(processed_text)} chars): {processed_text[:60]}...")

        # === PUBLISH TO CHANNEL ===
        try:
            # Check text length
            if len(processed_text) > 1024:
                # Send two messages: first photo, then text
                if news_item.get('image_url'):
                    # Send photo without caption
                    await bot.send_photo(
                        chat_id=config.CHANNEL_ID,
                        photo=news_item['image_url']
                    )
                    logging.info(f"    Photo sent successfully (without caption)")

                    # Send text in separate message
                    # Split text into 4096 character chunks if needed
                    max_text_length = 4096
                    text_parts = [processed_text[i:i+max_text_length] for i in range(0, len(processed_text), max_text_length)]

                    for i, part in enumerate(text_parts):
                        await bot.send_message(
                            chat_id=config.CHANNEL_ID,
                            text=part,
                            disable_web_page_preview=True
                        )
                        logging.info(f"    Text part {i+1} sent ({len(part)} chars)")
                else:
                    # If no photo, just send text in parts
                    max_text_length = 4096
                    text_parts = [processed_text[i:i+max_text_length] for i in range(0, len(processed_text), max_text_length)]

                    for i, part in enumerate(text_parts):
                        await bot.send_message(
                            chat_id=config.CHANNEL_ID,
                            text=part,
                            disable_web_page_preview=True
                        )
                        logging.info(f"    Text part {i+1} sent ({len(part)} chars)")
            else:
                # Existing logic for text <= 1024 characters
                # Try to send with photo
                if news_item.get('image_url'):
                    caption_text = processed_text
                    # "Safety" trim in case LLM didn't comply
                    if len(caption_text) > 1024:
                        logging.warning(f"LLM generated too long text ({len(caption_text)} chars). Force trimming.")
                        # Carefully trim to not break words
                        safe_text = caption_text[:1020]
                        last_space = safe_text.rfind(' ')
                        if last_space != -1:
                            caption_text = safe_text[:last_space] + "..."
                        else:
                            caption_text = safe_text + "..."

                    await bot.send_photo(
                        chat_id=config.CHANNEL_ID,
                        photo=news_item['image_url'],
                        caption=caption_text
                    )
                    logging.info(f"    Photo sent successfully")
                else:
                    # Send only text if no photo
                    # Apply same "safety" trim
                    text_to_send = processed_text
                    if len(text_to_send) > 4096:  # Telegram message text limit
                        logging.warning(f"LLM generated too long text ({len(text_to_send)} chars). Force trimming.")
                        safe_text = text_to_send[:4092]
                        last_space = safe_text.rfind(' ')
                        if last_space != -1:
                            text_to_send = safe_text[:last_space] + "..."
                        else:
                            text_to_send = safe_text + "..."

                    await bot.send_message(
                        chat_id=config.CHANNEL_ID,
                        text=text_to_send,
                        disable_web_page_preview=True
                    )

            logging.info(f"NEWS SUCCESSFULLY PUBLISHED")

        except TelegramAPIError as e:
            logging.warning(f"   Photo sending error: {e}")
            logging.info(f"   Sending ONLY TEXT (without photo)")
            try:
                await bot.send_message(
                    chat_id=config.CHANNEL_ID,
                    text=processed_text,
                    disable_web_page_preview=True
                )
                logging.info(f"NEWS SUCCESSFULLY PUBLISHED (text only)")
            except TelegramAPIError as text_e:
                logging.error(f"   Failed to send even text: {text_e}")

        # === STEP 3: Completion ===
        news_manager.approve_and_update_news(news_id, processed_text)
        logging.info(f"NEWS SUCCESSFULLY PUBLISHED")
        logging.info(f"   Title: {news_item['title']}")
        logging.info(f"   Original URL: {news_item['url']}")

        # === STEP 4: Notify administrator ===
        try:
            # KEEP MESSAGE IN RUSSIAN - user-facing
            await callback.answer("✅ Новость успешно обработана и опубликована!", show_alert=True)
        except Exception as callback_err:
            logging.warning(f"Callback expired (news already published): {callback_err}")

        # Delete old message with buttons
        try:
            await callback.message.delete()
            logging.info("Processed news message deleted from admin chat.")
        except Exception as e:
            logging.warning(f"Failed to delete message: {e}")

        # Show next news
        try:
            await show_next_news(callback.message, state)
        except Exception as e:
            logging.warning(f"Failed to show next news: {e}")

    except Exception as e:
        logging.critical(f"CRITICAL ERROR during publication")
        logging.critical(f"   NEWS_ID: {news_id[:8]}...")
        logging.critical(f"   Error type: {type(e).__name__}")
        logging.critical(f"   Details: {str(e)}")
        logging.critical(f"   News: {news_item['title']}")

        # KEEP MESSAGE IN RUSSIAN - user-facing
        await callback.answer(f"❌ Ошибка: {str(e)}", show_alert=True)

@dp.callback_query(F.data.startswith("reject:"), AdminFilter())
async def handle_reject_callback(callback: CallbackQuery, state: FSMContext):
    news_id = callback.data.split(":")[1]
    news_manager.reject_news(news_id)
    # KEEP MESSAGE IN RUSSIAN - user-facing
    await callback.answer("❌ Новость отклонена.", show_alert=True)
    await callback.message.delete()
    await show_next_news(callback.message, state)

@dp.callback_query(F.data == "next_news", AdminFilter())
async def handle_next_news_callback(callback: CallbackQuery, state: FSMContext):
    await callback.message.delete()
    await show_next_news(callback.message, state)

@dp.callback_query(F.data.startswith("edit:"), AdminFilter())
async def handle_edit_callback(callback: CallbackQuery, state: FSMContext):
    news_id = callback.data.split(":")[1]
    await state.update_data(editing_news_id=news_id)
    await state.set_state(NewsStates.waiting_for_edited_text)
    # KEEP MESSAGE IN RUSSIAN - user-facing
    await callback.message.answer(
        f"✏️ Отправьте новый текст для этой новости (макс. {config.NEWS_CHAR_LIMIT} символов)."
    )
    await callback.answer()

# --- Text handler in editing state ---

@dp.message(StateFilter(NewsStates.waiting_for_edited_text), F.text, AdminFilter())
async def handle_edited_text(message: Message, state: FSMContext):
    new_text = message.text
    if len(new_text) > config.NEWS_CHAR_LIMIT:
        # KEEP MESSAGE IN RUSSIAN - user-facing
        await message.answer(
            f"❌ Текст слишком длинный! Максимум {config.NEWS_CHAR_LIMIT} символов. Попробуйте снова."
        )
        return

    user_data = await state.get_data()
    news_id = user_data.get("editing_news_id")

    if not news_id:
        # KEEP MESSAGE IN RUSSIAN - user-facing
        await message.answer("Не удалось найти ID редактируемой новости. Начните заново с /news.")
        await state.clear()
        return

    news_manager.update_news_text(news_id, new_text)
    # KEEP MESSAGES IN RUSSIAN - user-facing
    await message.answer("✅ Текст обновлен!")

    # Reset state and return to review
    await state.clear()
    await message.answer("Возвращаемся к модерации...")
    await show_next_news(message, state)


# --- SECTION 7: BACKGROUND TASK ---

async def background_parse_task():
    """Infinite background task for periodic RSS parsing."""
    # Create NewsParser instance inside background task
    news_parser = NewsParser(
        sources=config.RSS_SOURCES,
        news_mgr=news_manager,
        llm_proc=llm_processor
    )

    while True:
        try:
            await news_parser.parse_rss_sources()
        except Exception as e:
            logging.error(f"Critical error in background parsing task: {e}")

        logging.info(f"Next parsing in {config.PARSE_INTERVAL_SECONDS} seconds.")
        await asyncio.sleep(config.PARSE_INTERVAL_SECONDS)


# --- SECTION 8: BOT STARTUP ---

async def main():
    """Main function: sets up and runs the bot."""

    # Validate configuration before startup
    try:
        config.validate_config()
    except ValueError as e:
        logging.critical(str(e))
        sys.exit(1)

    # === LOGGING: Initialization ===
    logging.info("=" * 80)
    logging.info("BOT INITIALIZATION")
    logging.info("=" * 80)
    logging.info(f"Configuration:")
    logging.info(f"   • TELEGRAM_TOKEN: {'***' + config.TELEGRAM_TOKEN[-10:] if config.TELEGRAM_TOKEN else 'NOT SET'}")
    logging.info(f"   • CHANNEL_ID: {config.CHANNEL_ID}")
    logging.info(f"   • ADMIN_IDS: {config.ADMIN_IDS}")
    logging.info(f"   • HYDRA_API_URL: {config.HYDRA_API_URL}")
    logging.info(f"   • HYDRA_MODEL: {config.HYDRA_MODEL}")
    logging.info(f"   • PARSE_INTERVAL: {config.PARSE_INTERVAL_SECONDS} sec")
    logging.info(f"   • RSS_SOURCES: {list(config.RSS_SOURCES.keys())}")
    logging.info("=" * 80)

    # Set up bot menu commands
    # KEEP COMMAND DESCRIPTIONS IN RUSSIAN - user-facing
    bot_commands = [
        types.BotCommand(command="/start", description="Начало работы"),
        types.BotCommand(command="/news", description="Модерация новостей"),
        types.BotCommand(command="/stats", description="Статистика")
    ]

    await bot.set_my_commands(bot_commands)
    logging.info("Bot commands set")

    # Create and start background task
    asyncio.create_task(background_parse_task())
    logging.info("Background parsing task started")

    logging.info("=" * 80)
    logging.info("BOT READY")
    logging.info("=" * 80)

    # Start polling
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    except Exception as e:
        logging.critical(f"CRITICAL ERROR IN MAIN LOOP: {e}", exc_info=True)
    finally:
        await dp.storage.close()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Bot stopped.")