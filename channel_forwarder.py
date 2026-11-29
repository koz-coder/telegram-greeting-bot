import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

# ==========================================
# SETTINGS
# ==========================================

CHANNEL = "militsya_uzbek"
CHANNEL_URL = f"https://t.me/s/{CHANNEL}"

BOT_TOKEN = os.getenv("BOT_TOKEN")
GROUP_CHAT_ID = os.getenv("GROUP_CHAT_ID")

STATE_FILE = Path("channel_seen.json")
TZ = ZoneInfo("Asia/Tashkent")

MAX_DAILY_POSTS = 2
MAX_MEDIA_SIZE = 49 * 1024 * 1024

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    )
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)


# ==========================================
# STATE
# ==========================================

def load_state():
    if not STATE_FILE.exists():
        return None

    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))

        # Совместимость со старой версией:
        # раньше файл содержал обычный список ID.
        if isinstance(data, list):
            return {
                "seen": data,
                "daily": {}
            }

        return {
            "seen": data.get("seen", []),
            "daily": data.get("daily", {})
        }

    except Exception as error:
        logging.error("State loading error: %s", error)

        # Не сбрасываем историю при ошибке чтения.
        raise


def save_state(state):
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


# ==========================================
# MEDIA URL EXTRACTION
# ==========================================

def extract_media(message):

    # PHOTO
    photo_url = None

    photo = message.select_one(
        ".tgme_widget_message_photo"
    )

    if photo:
        style = photo.get("style", "")

        match = re.search(
            r"background-image:\s*url\(['\"]?(.*?)['\"]?\)",
            style
        )

        if match:
            photo_url = match.group(1)

    if not photo_url:
        image = message.select_one(
            ".tgme_widget_message_photo img"
        )

        if image:
            photo_url = image.get("src")

    # VIDEO
    video_url = None

    video_selectors = [
        ".tgme_widget_message_video_player",
        ".tgme_widget_message_video_wrap",
        "video",
        "video source"
    ]

    for selector in video_selectors:
        element = message.select_one(selector)

        if not element:
            continue

        for attribute in [
            "src",
            "data-src",
            "data-video",
            "data-video-src"
        ]:
            value = element.get(attribute)

            if value and value.startswith("http"):
                video_url = value
                break

        if video_url:
            break

    # Ищем прямую ссылку MP4 в HTML.
    if not video_url:
        html = str(message)

        patterns = [
            r'https?://[^"\'\s<>]+\.mp4(?:\?[^"\'\s<>]*)?',
            r'https?://[^"\'\s<>]+/video/[^"\'\s<>]+'
        ]

        for pattern in patterns:
            match = re.search(
                pattern,
                html,
                re.IGNORECASE
            )

            if match:
                video_url = unquote(
                    match.group(0).replace("&amp;", "&")
                )
                break

    if video_url:
        return "video", video_url

    if photo_url:
        return "photo", photo_url

    return None, None


# ==========================================
# GET CHANNEL POSTS
# ==========================================

def get_posts():

    logging.info("Opening channel: %s", CHANNEL_URL)

    response = session.get(
        CHANNEL_URL,
        timeout=40
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    posts = []

    for wrap in soup.select(
        ".tgme_widget_message_wrap"
    ):

        message = wrap.select_one(
            ".tgme_widget_message"
        )

        if not message:
            continue

        post_id = message.get("data-post")

        if not post_id:
            continue

        text_element = message.select_one(
            ".tgme_widget_message_text"
        )

        caption = (
            text_element.get_text("\n", strip=True)
            if text_element else ""
        )

        media_type, media_url = extract_media(message)

        posts.append({
            "id": post_id,
            "caption": caption,
            "media_type": media_type,
            "media_url": media_url
        })

    logging.info("Posts found: %s", len(posts))

    return posts


# ==========================================
# DOWNLOAD MEDIA
# ==========================================

def download_media(url, media_type):

    try:

        response = session.get(
            url,
            stream=True,
            timeout=(20, 90)
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        extension = (
            ".mp4" if media_type == "video"
            else ".jpg"
        )

        if media_type == "video":
            if (
                "video" not in content_type
                and ".mp4" not in url.lower()
            ):
                logging.error(
                    "Not a video file: %s",
                    content_type
                )
                return None

        elif (
            "image" not in content_type
            and not any(
                ext in url.lower()
                for ext in [".jpg", ".jpeg", ".png", ".webp"]
            )
        ):
            logging.error(
                "Not an image file: %s",
                content_type
            )
            return None

        content_length = int(
            response.headers.get("Content-Length", 0)
        )

        if content_length > MAX_MEDIA_SIZE:
            logging.error("Media exceeds size limit")
            return None

        path = Path("/tmp/channel_media" + extension)

        downloaded = 0

        with open(path, "wb") as file:

            for chunk in response.iter_content(
                chunk_size=256 * 1024
            ):

                if not chunk:
                    continue

                downloaded += len(chunk)

                if downloaded > MAX_MEDIA_SIZE:
                    logging.error("Media too large")
                    path.unlink(missing_ok=True)
                    return None

                file.write(chunk)

        if downloaded == 0:
            path.unlink(missing_ok=True)
            return None

        logging.info(
            "Downloaded %s bytes",
            downloaded
        )

        return path

    except Exception as error:

        logging.error(
            "Download error: %s",
            error
        )

        return None


# ==========================================
# TELEGRAM SENDING
# ==========================================

def send_media(path, media_type, caption):

    if not BOT_TOKEN or not GROUP_CHAT_ID:
        logging.error("Telegram secrets are missing")
        return False

    method = (
        "sendVideo"
        if media_type == "video"
        else "sendPhoto"
    )

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/{method}"
    )

    field = (
        "video"
        if media_type == "video"
        else "photo"
    )

    try:

        with open(path, "rb") as file:

            response = requests.post(
                url,
                data={
                    "chat_id": GROUP_CHAT_ID,
                    "caption": caption[:1024],
                    "supports_streaming": "true"
                },
                files={
                    field: (
                        path.name,
                        file
                    )
                },
                timeout=180
            )

        result = response.json()

        if not result.get("ok"):
            logging.error(
                "Telegram API error: %s",
                result
            )
            return False

        logging.info(
            "Successfully sent %s",
            media_type
        )

        # Отправляем остаток длинной подписи.
        if len(caption) > 1024:
            send_text(caption[1024:])

        return True

    except Exception as error:

        logging.error(
            "Telegram sending error: %s",
            error
        )

        return False


def send_text(text):

    if not text:
        return True

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/sendMessage"
    )

    try:

        response = requests.post(
            url,
            json={
                "chat_id": GROUP_CHAT_ID,
                "text": text
            },
            timeout=30
        )

        result = response.json()

        if not result.get("ok"):
            logging.error("Text sending failed: %s", result)
            return False

        return True

    except Exception as error:

        logging.error("Text error: %s", error)
        return False


# ==========================================
# MAIN
# ==========================================

def main():

    if not BOT_TOKEN or not GROUP_CHAT_ID:
        raise RuntimeError(
            "BOT_TOKEN or GROUP_CHAT_ID is missing"
        )

    posts = get_posts()

    state = load_state()

    # Первый запуск: сохраняем существующие публикации.
    if state is None:

        state = {
            "seen": [
                post["id"]
                for post in posts
            ],
            "daily": {}
        }

        save_state(state)

        logging.info(
            "Initial setup complete. Existing posts ignored."
        )

        return

    today = datetime.now(TZ).date().isoformat()

    daily = state["daily"]

    if today not in daily:
        daily[today] = []

    seen = set(state["seen"])
    sent_today = set(daily[today])

    # Сначала старые, потом новые.
    posts.sort(
        key=lambda post: int(
            post["id"].split("/")[-1]
        )
    )

    new_media = [
        post for post in posts
        if (
            post["id"] not in seen
            and post["media_type"] in ("video", "photo")
        )
    ]

    logging.info(
        "New media publications: %s",
        len(new_media)
    )

    remaining = (
        MAX_DAILY_POSTS - len(sent_today)
    )

    if remaining <= 0:
        logging.info("Daily limit reached")
        save_state(state)
        return

    selected = new_media[:remaining]

    for post in selected:

        post_id = post["id"]

        media_type = post["media_type"]
        media_url = post["media_url"]

        if not media_url:
            continue

        logging.info(
            "Processing %s: %s",
            media_type,
            post_id
        )

        path = download_media(
            media_url,
            media_type
        )

        if not path:
            continue

        success = send_media(
            path,
            media_type,
            post["caption"]
        )

        path.unlink(missing_ok=True)

        if success:

            seen.add(post_id)
            sent_today.add(post_id)

            state["seen"] = sorted(seen)
            state["daily"][today] = sorted(sent_today)

            save_state(state)

            logging.info(
                "Publication sent: %s",
                post_id
            )

        time.sleep(2)

        if len(sent_today) >= MAX_DAILY_POSTS:
            break

    save_state(state)

    logging.info(
        "Finished. Sent today: %s/%s",
        len(sent_today),
        MAX_DAILY_POSTS
    )


if __name__ == "__main__":
    main()
