import json
import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

# --------------------------------------------------
# НАСТРОЙКИ
# --------------------------------------------------

CHANNEL = "militsya_uzbek"
CHANNEL_URL = f"https://t.me/s/{CHANNEL}"

BOT_TOKEN = os.getenv("BOT_TOKEN")
GROUP_CHAT_ID = os.getenv("GROUP_CHAT_ID")

SEEN_FILE = Path("channel_seen.json")
MAX_VIDEO_SIZE = 49 * 1024 * 1024  # Ограничение около 49 МБ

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


# --------------------------------------------------
# СОСТОЯНИЕ: УЖЕ ОБРАБОТАННЫЕ ПУБЛИКАЦИИ
# --------------------------------------------------

def load_seen():
    if not SEEN_FILE.exists():
        return None

    try:
        data = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        return set(data)
    except Exception as error:
        logging.error("Ошибка чтения истории: %s", error)
        return set()


def save_seen(seen):
    SEEN_FILE.write_text(
        json.dumps(sorted(seen), ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


# --------------------------------------------------
# ПОЛУЧЕНИЕ ПУБЛИКАЦИЙ
# --------------------------------------------------

def get_posts():
    logging.info("Открываем канал: %s", CHANNEL_URL)

    response = session.get(CHANNEL_URL, timeout=30)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    posts = []

    for wrap in soup.select(".tgme_widget_message_wrap"):
        message = wrap.select_one(".tgme_widget_message")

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

        video_url = find_video_url(message)

        posts.append({
            "id": post_id,
            "caption": caption,
            "video_url": video_url
        })

    logging.info("Найдено публикаций: %s", len(posts))

    return posts


# --------------------------------------------------
# ПОИСК ССЫЛКИ НА ВИДЕО
# --------------------------------------------------

def find_video_url(message):
    # Сначала ищем стандартные HTML video/source
    selectors = [
        "video[src]",
        "video source[src]",
        "source[src]",
        "video[data-src]",
        "video[data-video]"
    ]

    for selector in selectors:
        element = message.select_one(selector)

        if element:
            for attribute in ("src", "data-src", "data-video"):
                value = element.get(attribute)

                if value and value.startswith("http"):
                    return value

    # Проверяем атрибуты элементов видеоплеера
    for element in message.select(
        ".tgme_widget_message_video_player, "
        ".tgme_widget_message_video_wrap"
    ):
        for attribute in ("data-video", "data-src", "src"):
            value = element.get(attribute)

            if value and value.startswith("http"):
                return value

    # Последняя попытка: ищем прямые ссылки на видео в HTML
    html = str(message)

    patterns = [
        r'https?://[^"\']+\.mp4(?:\?[^"\']*)?',
        r'https?://[^"\']+telegram-cdn[^"\']+',
    ]

    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)

        if match:
            return match.group(0).replace("&amp;", "&")

    return None


# --------------------------------------------------
# СКАЧИВАНИЕ ВИДЕО
# --------------------------------------------------

def download_video(url):
    logging.info("Пробуем скачать видео")

    try:
        response = session.get(
            url,
            stream=True,
            timeout=(20, 60)
        )
        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        content_length = int(
            response.headers.get("Content-Length", 0)
        )

        if content_length > MAX_VIDEO_SIZE:
            logging.warning("Видео слишком большое: %s байт", content_length)
            return None

        if "video" not in content_type and ".mp4" not in url.lower():
            logging.warning(
                "Получен неожиданный тип файла: %s",
                content_type
            )
            return None

        filename = Path("/tmp/channel_video.mp4")
        downloaded = 0

        with open(filename, "wb") as file:
            for chunk in response.iter_content(chunk_size=1024 * 256):
                if not chunk:
                    continue

                downloaded += len(chunk)

                if downloaded > MAX_VIDEO_SIZE:
                    logging.warning("Видео превысило лимит размера")
                    return None

                file.write(chunk)

        if downloaded == 0:
            logging.warning("Скачанный файл пустой")
            return None

        logging.info("Видео скачано: %s байт", downloaded)

        return filename

    except Exception as error:
        logging.error("Ошибка скачивания видео: %s", error)
        return None


# --------------------------------------------------
# ОТПРАВКА В TELEGRAM
# --------------------------------------------------

def send_video(video_path, caption):
    if not BOT_TOKEN or not GROUP_CHAT_ID:
        logging.error("Не заданы BOT_TOKEN или GROUP_CHAT_ID")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendVideo"

    caption = caption.strip()

    try:
        with open(video_path, "rb") as video:
            response = requests.post(
                url,
                data={
                    "chat_id": GROUP_CHAT_ID,
                    "caption": caption[:1024],
                    "supports_streaming": "true"
                },
                files={
                    "video": (
                        "channel_video.mp4",
                        video,
                        "video/mp4"
                    )
                },
                timeout=180
            )

        result = response.json()

        if not result.get("ok"):
            logging.error("Telegram API: %s", result)
            return False

        # Если подпись длиннее лимита sendVideo,
        # отправляем оставшуюся часть отдельным сообщением.
        if len(caption) > 1024:
            send_message(caption[1024:])

        logging.info("Видео успешно отправлено в группу")
        return True

    except Exception as error:
        logging.error("Ошибка отправки видео: %s", error)
        return False


def send_message(text):
    if not text:
        return

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    try:
        requests.post(
            url,
            json={
                "chat_id": GROUP_CHAT_ID,
                "text": text
            },
            timeout=30
        ).raise_for_status()

    except Exception as error:
        logging.error("Ошибка отправки текста: %s", error)


# --------------------------------------------------
# ОСНОВНАЯ ЛОГИКА
# --------------------------------------------------

def main():
    if not BOT_TOKEN or not GROUP_CHAT_ID:
        logging.error("Не настроены секреты Telegram")
        return

    try:
        posts = get_posts()
    except Exception as error:
        logging.error("Не удалось получить канал: %s", error)
        return

    seen = load_seen()

    # При первом запуске запоминаем текущие публикации,
    # чтобы не отправлять старые видео целой пачкой.
    if seen is None:
        seen = {post["id"] for post in posts}
        save_seen(seen)
        logging.info(
            "Первый запуск: сохранены текущие публикации. "
            "Ожидаем новые видео."
        )
        return

    new_posts = [
        post for post in posts
        if post["id"] not in seen
    ]

    # Обрабатываем от старых новых публикаций к свежим
    new_posts.sort(
        key=lambda post: int(post["id"].split("/")[-1])
    )

    logging.info("Новых публикаций: %s", len(new_posts))

    for post in new_posts:
        post_id = post["id"]
        video_url = post["video_url"]

        if not video_url:
            logging.info(
                "Публикация %s: прямая ссылка на видео не найдена",
                post_id
            )
            continue

        video_path = download_video(video_url)

        if not video_path:
            continue

        success = send_video(
            video_path,
            post["caption"]
        )

        try:
            video_path.unlink(missing_ok=True)
        except Exception:
            pass

        if success:
            seen.add(post_id)
            save_seen(seen)

        time.sleep(2)

    logging.info("Проверка завершена")


if __name__ == "__main__":
    main()
