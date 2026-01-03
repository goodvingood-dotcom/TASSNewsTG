# Telegram News Moderator Bot

A Telegram bot for automating the process of collecting, processing, and publishing news to a Telegram channel. The bot parses RSS feeds, processes news texts using a language model (LLM), and provides administrators with a convenient interface for moderation and publication.

## Features

- **News Collection**: Automatic parsing of RSS feeds from multiple sources
- **Text Processing**: Each news item is processed through LLM (Hydra AI) for rewriting and condensing in a specified style
- **Admin Interface**: Administrators can view, approve, reject, and edit news directly in Telegram
- **Channel Publishing**: Approved news items are automatically published to a specified Telegram channel
- **Background Operation**: RSS feed parsing happens in the background with a configurable interval
- **Logging**: All key actions and errors are logged to a file
- **Image Support**: Automatically extracts and publishes images with news articles

## Technology Stack

- **Python 3.12+**
- **aiogram 3.3.0** - Telegram Bot framework
- **Hydra AI** - LLM API for text processing (using gemini-3-flash model)
- **feedparser** - RSS feed parsing
- **trafilatura** - Web content extraction
- **httpx** - Async HTTP client

## Installation and Setup

### 1. Clone Repository
```bash
git clone <your-repository-url>
cd TASSNewsTG
```

### 2. Create Virtual Environment
```bash
python -m venv venv
source venv/bin/activate  # For Linux/macOS
# venv\Scripts\activate    # For Windows
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

**IMPORTANT:** You must create a `.env` file in the project root directory. Use `.env.example` as a template:

```bash
cp .env.example .env
```

Then edit the `.env` file with your actual credentials:

```env
# Get your bot token from @BotFather on Telegram
TELEGRAM_TOKEN=your_bot_token_here

# Channel ID where news will be published
# Make your channel public temporarily, use @username_to_id_bot to get the ID
# Don't forget to add -100 prefix (e.g., -1001234567890)
CHANNEL_ID=-1001234567890

# Comma-separated list of admin user IDs
# Get your user ID from @username_to_id_bot
ADMIN_IDS=123456789,987654321

# Hydra AI API Configuration
# Get your API key from https://dashboard.hydraai.ru/
HYDRA_API_KEY=your_hydra_api_key_here
HYDRA_API_URL=https://api.hydraai.ru/v1/chat/completions
```

#### How to Get Required IDs:

**TELEGRAM_TOKEN:**
1. Message [@BotFather](https://t.me/BotFather) on Telegram
2. Send `/newbot` command
3. Follow instructions to create your bot
4. Copy the token provided

**CHANNEL_ID:**
1. Create a Telegram channel
2. Make it public temporarily
3. Add your bot as an administrator with "Post Messages" permission
4. Forward any message from the channel to [@username_to_id_bot](https://t.me/username_to_id_bot)
5. The bot will return the channel ID
6. Add `-100` prefix to the ID (e.g., if ID is `123456789`, use `-100123456789`)

**ADMIN_IDS:**
1. Send any message to [@username_to_id_bot](https://t.me/username_to_id_bot)
2. The bot will return your user ID
3. For multiple admins, separate IDs with commas

**HYDRA_API_KEY:**
1. Register at [HydraAI Dashboard](https://dashboard.hydraai.ru/)
2. Navigate to API Keys section
3. Create a new API key
4. Copy the key to your `.env` file

### 5. Run the Bot
```bash
python news_bot.py
```

## Bot Commands (for Administrators)

- `/start` - Show welcome message and command list
- `/news` - Start moderation. Bot will send the first news item from the queue
- `/stats` - Show statistics (pending, approved, rejected news)

## Moderation Interface

Each news item includes buttons:
- `✅ Одобрить и опубликовать` (Approve and Publish) - Process through LLM and publish to channel immediately
- `❌ Отклонить` (Reject) - Reject the news item (won't be published)
- `✍️ Редактировать` (Edit) - Manually edit news text before publication

## Adding New RSS Sources

To add new news sources, edit the `RSS_SOURCES` dictionary in [config.py](config.py):

```python
RSS_SOURCES = {
    "ТАСС": "https://tass.ru/rss/v2.xml",
    "РИА Новости": "https://ria.ru/export/rss2/index.xml",
    "Your New Source": "https://example.com/rss.xml"
}
```

## Configuration

All configuration is done in [config.py](config.py):

- `PARSE_INTERVAL_SECONDS` - RSS parsing interval (default: 60 seconds)
- `MAX_RSS_ENTRIES` - Maximum news items to fetch per source (default: 5)
- `NEWS_CHAR_LIMIT` - Maximum message length (default: 4096)
- `HYDRA_MODEL` - LLM model to use (default: "gemini-3-flash")
- `GPT_TEMPERATURE` - Model creativity (0.0-1.0, default: 0.7)

## Deployment on Server (Ubuntu/Debian with systemd)

1. Copy project files to your VPS
2. Install all dependencies
3. Create a systemd service file:
```bash
sudo nano /etc/systemd/system/news_bot.service
```

4. Add the following configuration (replace paths with yours):
```ini
[Unit]
Description=Telegram News Moderator Bot
After=network.target

[Service]
User=your_user
Group=your_group
WorkingDirectory=/home/your_user/TASSNewsTG
ExecStart=/home/your_user/TASSNewsTG/venv/bin/python news_bot.py
Restart=always

[Install]
WantedBy=multi-user.target
```

5. Enable and start the service:
```bash
sudo systemctl daemon-reload
sudo systemctl enable news_bot.service
sudo systemctl start news_bot.service
```

6. Check service status:
```bash
sudo systemctl status news_bot.service
```

## Logging

The bot logs all operations to `bot.log` file in the project root directory. The log includes:
- RSS parsing results
- LLM processing details
- Publication status
- Errors and warnings
- Memory usage

## Project Structure

```
TASSNewsTG/
├── news_bot.py          # Main bot application
├── config.py            # Configuration file
├── requirements.txt     # Python dependencies
├── .env.example         # Environment variables template
├── .env                 # Your actual credentials (DO NOT COMMIT)
├── .gitignore          # Git ignore rules
├── README.md           # This file
├── LICENSE             # Project license
└── news_data.json      # News storage (auto-created)
```

## Security Notes

⚠️ **IMPORTANT:**
- Never commit your `.env` file to version control
- The `.gitignore` file is configured to exclude sensitive files
- Keep your API keys and tokens secure
- Regularly rotate your API keys

## Troubleshooting

**Bot doesn't start:**
- Check that all environment variables in `.env` are set correctly
- Verify your TELEGRAM_TOKEN is valid
- Ensure Python 3.12+ is installed

**News not publishing:**
- Verify bot is added as admin to the channel
- Check CHANNEL_ID format (must include -100 prefix)
- Review `bot.log` for detailed error messages

**LLM processing errors:**
- Verify HYDRA_API_KEY is valid
- Check your Hydra AI account balance
- Ensure internet connection is stable

## Contributing

This is a portfolio project. Feel free to fork and customize for your needs.

## License

See [LICENSE](LICENSE) file for details.

## Author

Created as a portfolio project demonstrating:
- Telegram Bot API integration
- LLM API integration
- RSS feed parsing
- Asynchronous Python programming
- Clean code architecture
- Professional deployment practices

---

**Note:** This bot is designed for Russian news sources and outputs content in Russian. The codebase is in English for international developer accessibility.
