import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# --- Telegram ---
# Bot token received from @BotFather
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
# Channel ID for publishing news (must start with -100)
CHANNEL_ID = int(os.getenv("CHANNEL_ID", 0))
# List of admin IDs who can use the bot
ADMIN_IDS = [int(admin_id) for admin_id in os.getenv("ADMIN_IDS", "").split(',') if admin_id]

# --- Hydra LLM ---
# Your Hydra API key
HYDRA_API_KEY = os.getenv("HYDRA_API_KEY")
# API URL for Hydra requests
HYDRA_API_URL = os.getenv("HYDRA_API_URL", "https://api.hydra.ru/v1/chat/completions")
# Model used for text processing
HYDRA_MODEL = "gemini-3-flash"

# --- RSS ---
# Dictionary with news sources in format {"Name": "URL"}
RSS_SOURCES = {
    "ТАСС": "https://tass.ru/rss/v2.xml",
}
# RSS feed parsing interval in seconds
PARSE_INTERVAL_SECONDS = 60  # 1 minute

# --- News ---
# Maximum number of news items in moderation queue
MAX_NEWS_IN_QUEUE = 50
# Maximum number of characters in a Telegram message
NEWS_CHAR_LIMIT = 4096

# --- Limits and Settings ---
# Maximum number of news items to process at once from RSS
MAX_RSS_ENTRIES = 5

# --- AI Prompts ---
# System prompt for news rewriting (KEEP IN RUSSIAN - this is the AI instruction)
GPT_SYSTEM_PROMPT = """
Твоя задача — профессионально и беспристрастно переписать новостной текст для Telegram-канала.

**Требования:**
1.  **Стиль:** Строгий, информативный, журналистский. Без эмоций, личных мнений и оценочных суждений. Только факты.
2.  **Язык:** Русский.
3.  **Краткость:** Изложи суть новости максимально сжато, но без потери ключевой информации.
4.  **Ограничение по длине:** Весь твой ответ **не должен превышать 800 символов и не быть меньше 400**. Это строгое ограничение.
5.  **Форматирование:**
    *   Не используй Markdown.
    *   Не добавляй заголовок.
    *   Не используй эмодзи.
    *   Подели текст на 2-3 абзаца для лучшей читаемости.
6.  **Содержание:** Передай только самую важную информацию: что, где, когда произошло, и каковы основные последствия.

**Пример:**
*   **Оригинал:** "Сегодня на заседании правительства обсуждался новый законопроект о поддержке малого бизнеса, который предполагает налоговые каникулы на три года для впервые зарегистрированных ИП. Министр экономики подчеркнул, что это поможет стимулировать экономическую активность в регионах..."
*   **Твой результат:** "Правительство РФ рассмотрело законопроект о трехлетних налоговых каникулах для новых индивидуальных предпринимателей. По словам министра экономики, мера направлена на стимулирование деловой активности в регионах."

ВАЖНЕЙШЕЕ ПРАВИЛО: Итоговый текст НИ В КОЕМ СЛУЧАЕ не должен превышать 1000 символов. Это техническое ограничение. Будь краток, но информативен.
"""

# Model "creativity" (0.0 - strict, 1.0 - creative)
GPT_TEMPERATURE = 0.7

# --- Logging ---
# Log file path
LOG_FILE = "bot.log"

# --- Configuration Validation ---

def validate_config():
    """Validates configuration correctness on bot startup."""
    errors = []
    if not TELEGRAM_TOKEN:
        errors.append("TELEGRAM_TOKEN is not set in .env")

    if not CHANNEL_ID or CHANNEL_ID == 0:
        errors.append("CHANNEL_ID is not set or invalid in .env")

    if not ADMIN_IDS:
        errors.append("ADMIN_IDS is not set in .env (admin list is empty)")

    if not HYDRA_API_KEY:
        errors.append("HYDRA_API_KEY is not set in .env")

    if not HYDRA_API_URL:
        errors.append("HYDRA_API_URL is not set in .env")

    if not RSS_SOURCES:
        errors.append("RSS_SOURCES is empty - no news sources configured")

    if errors:
        error_message = "\n".join(errors)
        raise ValueError(f"\n\n{'='*60}\nCONFIGURATION ERROR\n{'='*60}\n{error_message}\n\nMake sure .env file is created and filled!\n   Use .env.example as a template.\n{'='*60}\n")

    print("Configuration is valid")