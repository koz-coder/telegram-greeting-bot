import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path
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

# GitHub automatically provides this variable
MANUAL_CHECK = os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"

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
# CLEAN CAPTION
# ==========================================

def clean_caption(caption):

    caption = re.sub(
        r'https?://t\.me/militsya_uzbek/?',
        '',
        caption,
        flags=re.IGNORECASE
    )

    caption = re.sub(
        r't\.me/militsya_uzbek/?',
        '',
        caption,
        flags=re.IGNORECASE
    )

    caption = re.sub(
        r'@militsya_uzbek',
        '',
        caption,
        flags=re.IGNORECASE
    )

    caption = re.sub(
        r'(?m)^\s*👉\s*$',
        '',
        caption
    )

    caption = re.sub(r'\n{3,}', '\n\n', caption)

    return caption.strip()


# ==========================================
# STATE
# ==========================================

def load_state():

    if not STATE_FILE.exists():
        return None

    data = json.loads(
        STATE_FILE.read_text(encoding="utf-8")
    )

    if isinstance(data, list):
        return {
            "seen": data,
            "daily": {}
        }

    return {
        "seen": data.get("seen", []),
        "daily": data.get("daily", {})
    }


def save_state(state):

    STATE_FILE.write_text(
        json.dumps(
            state,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )


# ==========================================
# MEDIA EXTRACTION
# ==========================================

def extract_media(message):

    # PHOTO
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
            return "photo", match.group(1)

    image = message.select_one(
        ".tgme_widget_message_photo img"
    )

    if image:

        src = image.get("src")

        if src:
            return "photo", src

    # VIDEO
    selectors = [
        "video[src]",
        "video source[src]",
        "source[src]",
        ".tgme_widget_message_video_player",
        ".tgme_widget_message_video_wrap"
    ]

    for selector in selectors:

        element = message.select_one(selector)

        if not element:
            continue

        for attribute in (
            "src",
            "data-src",
            "data-video",
            "data-video-src"
        ):

            value = element.get(attribute)

            if value and value.startswith("http"):
                return "video", value

    # MP4 fallback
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

            return (
                "video",
                match.group(0).replace("&amp;", "&")
            )

    return None, None


# ==========================================
# GET POSTS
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
# POST SORTING
# ==========================================

def post_number(post):

    try:
        return int(post["id"].split("/")[-1])
    except (ValueError, IndexError):
        return 0


def media_posts(posts):

    result = [
        post for post in posts
        if (
            post["media_type"] in ("video", "photo")
            and post["media_url"]
        )
    ]

    return sorted(
        result,
        key=post_number,
        reverse=True
    )


# ==========================================
# DOWNLOAD MEDIA
# ==========================================

def download_media(url, media_type):

    path = None

    try:

        response = session.get(
            url,
            stream=True,
            timeout=(20, 90)
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type",
            ""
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

        else:

            if (
                "image" not in content_type
                and not any(
                    ext in url.lower()
                    for ext in (
                        ".jpg",
                        ".jpeg",
                        ".png",
                        ".webp"
                    )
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

        path = Path(
            "/tmp/channel_media" + extension
        )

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
            "Downloaded media: %s bytes",
            downloaded
        )

        return path

    except Exception as error:

        logging.error(
            "Download error: %s",
            error
        )

        if path:
            path.unlink(missing_ok=True)

        return None


# ==========================================
# SEND TEXT
# ==========================================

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

            logging.error(
                "Text sending failed: %s",
                result
            )

            return False

        return True

    except Exception as error:

        logging.error(
            "Text sending error: %s",
            error
        )

        return False


# ==========================================
# SEND MEDIA
# ==========================================

def send_media(path, media_type, caption):

    caption = clean_caption(caption)

    method = (
        "sendVideo"
        if media_type == "video"
        else "sendPhoto"
    )

    field = (
        "video"
        if media_type == "video"
        else "photo"
    )

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/{method}"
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

        if len(caption) > 1024:

            if not send_text(caption[1024:]):
                logging.error("Remaining caption was not sent")

        logging.info(
            "Successfully sent %s",
            media_type
        )

        return True

    except Exception as error:

        logging.error(
            "Sending error: %s",
            error
        )

        return False


# ==========================================
# MANUAL CHECK
# ==========================================

def manual_check(posts):

    logging.info("Manual check mode")

    available = media_posts(posts)

    if not available:

        message = (
            "🔎 Проверка Telegram-канала завершена.\n\n"
            "Новых публикаций с фото или видео "
            "не найдено."
        )

        send_text(message)

        logging.info("No media publications found")

        return

    # Send the newest media publication,
    # even if it was sent previously.

    post = available[0]

    logging.info(
        "Manual test selected: %s",
        post["id"]
    )

    path = download_media(
        post["media_url"],
        post["media_type"]
    )

    if not path:

        send_text(
            "⚠️ Публикация найдена, но скачать "
            "фото или видео не удалось."
        )

        return

    try:

        success = send_media(
            path,
            post["media_type"],
            post["caption"]
        )

    finally:

        path.unlink(missing_ok=True)

    if success:

        send_text(
            "✅ Проверка завершена. "
            "Медиа из Telegram-канала успешно отправлено."
        )

    else:

        send_text(
            "⚠️ Публикация найдена, но отправить "
            "её в группу не удалось."
        )


# ==========================================
# SCHEDULED MODE
# ==========================================

def scheduled_check(posts):

    state = load_state()

    # First scheduled run:
    # remember existing posts and do not send old media.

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

    available = media_posts(posts)

    new_media = [
        post for post in available
        if post["id"] not in seen
    ]

    logging.info(
        "New media publications: %s",
        len(new_media)
    )

    remaining = MAX_DAILY_POSTS - len(sent_today)

    if remaining <= 0:

        logging.info("Daily limit reached")

        save_state(state)

        return

    for post in new_media[:remaining]:

        post_id = post["id"]

        logging.info(
            "Processing %s: %s",
            post["media_type"],
            post_id
        )

        path = download_media(
            post["media_url"],
            post["media_type"]
        )

        if not path:
            continue

        try:

            success = send_media(
                path,
                post["media_type"],
                post["caption"]
            )

        finally:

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


# ==========================================
# MAIN
# ==========================================

def main():

    if not BOT_TOKEN or not GROUP_CHAT_ID:

        raise RuntimeError(
            "BOT_TOKEN or GROUP_CHAT_ID is missing"
        )

    posts = get_posts()

    if MANUAL_CHECK:

        manual_check(posts)

    else:

        scheduled_check(posts)


if __name__ == "__main__":
    main()
