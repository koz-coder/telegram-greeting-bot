import json
import logging
import os
import re
import time
from pathlib import Path
from datetime import datetime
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

MAX_MEDIA_SIZE = 49 * 1024 * 1024
MAX_ALBUM_SIZE = 10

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
# CAPTION CLEANING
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

    caption = re.sub(
        r'\n{3,}',
        '\n\n',
        caption
    )

    return caption.strip()


# ==========================================
# ADVERTISEMENT FILTER
# ==========================================

def is_advertisement(caption, links):

    text = caption.lower().strip()

    # Явная рекламная маркировка
    explicit_patterns = [
        r'(^|\n)\s*реклама\s*($|[:\n])',
        r'(^|\n)\s*рекламный пост',
        r'(^|\n)\s*advertisement\b',
        r'(^|\n)\s#ad\b',
        r'#реклама\b',
        r'#рекламa\b'
    ]

    for pattern in explicit_patterns:

        if re.search(pattern, text):
            logging.info("Advertisement skipped")
            return True

    # Коммерческие признаки вместе со ссылкой
    commercial_words = [
        "купить",
        "заказать",
        "скидка",
        "промокод",
        "доставка",
        "магазин",
        "интернет-магазин",
        "стоимость",
        "цена",
        "акция",
        "покупайте",
        "приобретайте",
        "оптовая продажа"
    ]

    has_commercial_words = any(
        word in text
        for word in commercial_words
    )

    has_external_links = any(
        "t.me/militsya_uzbek" not in link.lower()
        for link in links
    )

    if has_commercial_words and has_external_links:

        logging.info("Commercial publication skipped")

        return True

    return False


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
            "seen": data
        }

    return {
        "seen": data.get("seen", [])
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
# EXTRACT MEDIA FROM ONE MESSAGE
# ==========================================

def extract_message_media(message):

    media = []

    # PHOTOS
    for photo in message.select(
        ".tgme_widget_message_photo"
    ):

        style = photo.get("style", "")

        match = re.search(
            r"background-image:\s*url\(['\"]?(.*?)['\"]?\)",
            style
        )

        if match:

            media.append({
                "type": "photo",
                "url": match.group(1)
            })

    # VIDEO ELEMENTS
    selectors = [
        "video[src]",
        "video source[src]",
        "source[src]",
        ".tgme_widget_message_video_player",
        ".tgme_widget_message_video_wrap"
    ]

    for selector in selectors:

        for element in message.select(selector):

            for attribute in (
                "src",
                "data-src",
                "data-video",
                "data-video-src"
            ):

                value = element.get(attribute)

                if value and value.startswith("http"):

                    media.append({
                        "type": "video",
                        "url": value.replace("&amp;", "&")
                    })

                    break

    # MP4 FALLBACK
    html = str(message)

    patterns = [
        r'https?://[^"\'\s<>]+\.mp4(?:\?[^"\'\s<>]*)?',
        r'https?://[^"\'\s<>]+/video/[^"\'\s<>]+'
    ]

    for pattern in patterns:

        for match in re.findall(
            pattern,
            html,
            re.IGNORECASE
        ):

            media.append({
                "type": "video",
                "url": match.replace("&amp;", "&")
            })

    # Remove duplicate URLs
    unique = []
    used = set()

    for item in media:

        if item["url"] not in used:

            used.add(item["url"])
            unique.append(item)

    return unique


# ==========================================
# EXTRACT POST
# ==========================================

def extract_post(messages):

    post_ids = []
    all_media = []
    captions = []
    links = []

    for message in messages:

        post_id = message.get("data-post")

        if post_id:
            post_ids.append(post_id)

        text_element = message.select_one(
            ".tgme_widget_message_text"
        )

        if text_element:

            caption = text_element.get_text(
                "\n",
                strip=True
            )

            if caption:
                captions.append(caption)

            for anchor in text_element.select("a[href]"):

                links.append(
                    anchor.get("href", "")
                )

        all_media.extend(
            extract_message_media(message)
        )

    if not post_ids:
        return None

    # Remove duplicate media
    unique_media = []
    used_urls = set()

    for item in all_media:

        if item["url"] not in used_urls:

            used_urls.add(item["url"])
            unique_media.append(item)

    caption = max(
        captions,
        key=len,
        default=""
    )

    caption = clean_caption(caption)

    if is_advertisement(caption, links):
        return None

    return {
        "id": "|".join(sorted(post_ids)),
        "post_ids": post_ids,
        "caption": caption,
        "media": unique_media
    }


# ==========================================
# GET POSTS
# ==========================================

def get_posts():

    logging.info("Opening channel")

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
    processed = set()

    for wrap in soup.select(
        ".tgme_widget_message_wrap"
    ):

        grouped = wrap.find_parent(
            class_="tgme_widget_message_grouped_wrap"
        )

        if grouped:

            group_key = id(grouped)

            if group_key in processed:
                continue

            processed.add(group_key)

            messages = grouped.select(
                ".tgme_widget_message"
            )

        else:

            message = wrap.select_one(
                ".tgme_widget_message"
            )

            messages = [message] if message else []

        if not messages:
            continue

        post = extract_post(messages)

        if post and post["media"]:

            posts.append(post)

    logging.info(
        "Media publications found: %s",
        len(posts)
    )

    return posts


# ==========================================
# POST ORDER
# ==========================================

def post_number(post):

    numbers = []

    for post_id in post["post_ids"]:

        try:
            numbers.append(
                int(post_id.split("/")[-1])
            )

        except (ValueError, IndexError):
            pass

    return min(numbers) if numbers else 0


# ==========================================
# DOWNLOAD MEDIA
# ==========================================

def download_media(item, index):

    path = None

    try:

        response = session.get(
            item["url"],
            stream=True,
            timeout=(20, 90)
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type",
            ""
        ).lower()

        media_type = item["type"]

        if media_type == "video":

            if (
                "video" not in content_type
                and ".mp4" not in item["url"].lower()
            ):
                return None

            extension = ".mp4"

        else:

            if (
                "image" not in content_type
                and not any(
                    ext in item["url"].lower()
                    for ext in (
                        ".jpg",
                        ".jpeg",
                        ".png",
                        ".webp"
                    )
                )
            ):
                return None

            extension = ".jpg"

        content_length = int(
            response.headers.get(
                "Content-Length",
                0
            )
        )

        if content_length > MAX_MEDIA_SIZE:
            return None

        path = Path(
            f"/tmp/channel_media_{index}{extension}"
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

                    path.unlink(missing_ok=True)

                    return None

                file.write(chunk)

        if downloaded == 0:

            path.unlink(missing_ok=True)

            return None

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
# SEND SINGLE MEDIA
# ==========================================

def send_single(path, item, caption):

    method = (
        "sendVideo"
        if item["type"] == "video"
        else "sendPhoto"
    )

    field = item["type"]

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
                "Telegram send error: %s",
                result
            )

            return False

        return True

    except Exception as error:

        logging.error(
            "Single media error: %s",
            error
        )

        return False


# ==========================================
# SEND ALBUM
# ==========================================

def send_album(files, media_items, caption):

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/sendMediaGroup"
    )

    opened_files = []

    try:

        media_json = []
        upload_files = {}

        for index, (path, item) in enumerate(
            zip(files, media_items)
        ):

            file_key = f"file{index}"

            media_object = {
                "type": item["type"],
                "media": f"attach://{file_key}"
            }

            if index == 0 and caption:

                media_object["caption"] = caption[:1024]

            media_json.append(media_object)

            file_handle = open(path, "rb")

            opened_files.append(file_handle)

            upload_files[file_key] = (
                path.name,
                file_handle
            )

        response = requests.post(
            url,
            data={
                "chat_id": GROUP_CHAT_ID,
                "media": json.dumps(media_json)
            },
            files=upload_files,
            timeout=240
        )

        result = response.json()

        if not result.get("ok"):

            logging.error(
                "Album send error: %s",
                result
            )

            return False

        return True

    except Exception as error:

        logging.error(
            "Album error: %s",
            error
        )

        return False

    finally:

        for file_handle in opened_files:
            file_handle.close()


# ==========================================
# SEND PUBLICATION
# ==========================================

def send_publication(post):

    media = post["media"]

    caption = post["caption"]

    downloaded = []
    downloaded_items = []

    try:

        for index, item in enumerate(media):

            path = download_media(
                item,
                index
            )

            if not path:

                logging.error(
                    "Media download failed: %s",
                    post["id"]
                )

                return False

            downloaded.append(path)
            downloaded_items.append(item)

        if len(downloaded) == 1:

            return send_single(
                downloaded[0],
                downloaded_items[0],
                caption
            )

        # Telegram allows 2-10 files per album.
        # Larger publications are split into albums.

        first_chunk = True

        for start in range(
            0,
            len(downloaded),
            MAX_ALBUM_SIZE
        ):

            chunk_files = downloaded[
                start:start + MAX_ALBUM_SIZE
            ]

            chunk_items = downloaded_items[
                start:start + MAX_ALBUM_SIZE
            ]

            chunk_caption = (
                caption if first_chunk else ""
            )

            if len(chunk_files) == 1:

                success = send_single(
                    chunk_files[0],
                    chunk_items[0],
                    chunk_caption
                )

            else:

                success = send_album(
                    chunk_files,
                    chunk_items,
                    chunk_caption
                )

            if not success:
                return False

            first_chunk = False

            time.sleep(1)

        return True

    finally:

        for path in downloaded:
            path.unlink(missing_ok=True)


# ==========================================
# MAIN PROCESS
# ==========================================

def main():

    if not BOT_TOKEN or not GROUP_CHAT_ID:

        raise RuntimeError(
            "BOT_TOKEN or GROUP_CHAT_ID is missing"
        )

    posts = get_posts()

    posts.sort(
        key=post_number
    )

    state = load_state()

    # First launch: save existing posts.
    # Do not send the old channel archive.

    if state is None:

        state = {
            "seen": [
                post_id
                for post in posts
                for post_id in post["post_ids"]
            ]
        }

        save_state(state)

        logging.info(
            "Initial state created"
        )

        return

    seen = set(state["seen"])

    for post in posts:

        # Handle partially processed albums:
        # only send media belonging to unseen messages.

        new_ids = [
            post_id
            for post_id in post["post_ids"]
            if post_id not in seen
        ]

        if not new_ids:
            continue

        if len(new_ids) != len(post["post_ids"]):

            # Avoid duplicating media already sent.
            # A partially seen album is handled separately.
            logging.info(
                "Partially processed album: %s",
                post["id"]
            )

        logging.info(
            "Processing publication: %s",
            post["id"]
        )

        success = send_publication(post)

        if success:

            for post_id in post["post_ids"]:
                seen.add(post_id)

            state["seen"] = sorted(seen)

            save_state(state)

            logging.info(
                "Publication sent: %s",
                post["id"]
            )

        else:

            # Stop here to preserve publication order.
            logging.error(
                "Sending failed. Remaining queue postponed."
            )

            break

        time.sleep(2)

    save_state(state)


if __name__ == "__main__":
    main()
