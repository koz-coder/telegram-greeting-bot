import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

# -------------------- SETTINGS --------------------

CHANNEL = "militsya_uzbek"
CHANNEL_URL = f"https://t.me/s/{CHANNEL}"
BOT_TOKEN = os.getenv("BOT_TOKEN")
GROUP_CHAT_ID = os.getenv("GROUP_CHAT_ID")

STATE_FILE = Path("channel_seen.json")
TZ = ZoneInfo("Asia/Tashkent")

MAX_MEDIA_SIZE = 49 * 1024 * 1024
MAX_ALBUM_SIZE = 10
TIMEOUT = (20, 90)
MIN_SEND_INTERVAL = timedelta(hours=1)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
session = requests.Session()
session.headers.update(HEADERS)

# Safe retries for GET requests (channel page and media downloads).
# POST requests to Telegram are handled separately to avoid duplicate sends
# when a network timeout happens after Telegram has accepted a message.
get_retries = Retry(
    total=3,
    connect=3,
    read=3,
    status=3,
    backoff_factor=2,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=frozenset(["GET"]),
    respect_retry_after_header=True,
)
adapter = HTTPAdapter(max_retries=get_retries)
session.mount("https://", adapter)
session.mount("http://", adapter)


# -------------------- CAPTIONS / AD FILTER --------------------

def clean_caption(caption):
    caption = caption or ""

    cleaned_lines = []

    for line in caption.splitlines():
        if re.search(
            r"(?:https?://)?(?:www\.)?t\.me/militsya_uzbek",
            line,
            flags=re.IGNORECASE,
        ):
            continue

        if re.fullmatch(r"\s*👉\s*", line):
            continue

        cleaned_lines.append(line)

    caption = "\n".join(cleaned_lines)
    caption = re.sub(r"@militsya_uzbek", "", caption, flags=re.IGNORECASE)
    caption = re.sub(r"\n[ \t]*\n[ \t]*\n+", "\n\n", caption)

    return caption.strip()


def is_advertisement(caption, links):
    text = (caption or "").lower().strip()

    explicit = [
        r"(^|\n)\s*реклама\s*($|[:\n])",
        r"(^|\n)\s*рекламный пост\b",
        r"(^|\n)\s*advertisement\b",
        r"(^|\n)\s*sponsored\b",
        r"(^|\n)\s*#ad\b",
        r"#реклама\b",
        r"#рекламa\b",
    ]
    if any(re.search(pattern, text) for pattern in explicit):
        return True

    commercial = [
        "купить", "заказать", "скидка", "промокод", "доставка",
        "интернет-магазин", "стоимость", "цена", "акция",
        "покупайте", "приобретайте", "оптовая продажа",
        "открыть сайт", "подробнее на сайте",
    ]
    has_commercial = any(word in text for word in commercial)
    has_external_link = any(
        link and "t.me/militsya_uzbek" not in link.lower()
        for link in links
    )
    return has_commercial and has_external_link


# -------------------- STATE --------------------

def load_state():
    if not STATE_FILE.exists():
        return None

    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        logging.warning("State file unreadable; using an empty state.")
        return {"seen": [], "last_sent_at": None}

    # Backward compatibility with the older list-only state format.
    if isinstance(data, list):
        return {"seen": [str(value) for value in data], "last_sent_at": None}
    if isinstance(data, dict):
        return {
            "seen": [str(value) for value in data.get("seen", [])],
            "last_sent_at": data.get("last_sent_at"),
        }
    return {"seen": [], "last_sent_at": None}


def parse_utc_datetime(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        logging.warning("Could not parse last_sent_at timestamp: %r", value)
        return None


def save_state(state):
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temp.replace(STATE_FILE)


def post_number(post_id):
    try:
        return int(str(post_id).rsplit("/", 1)[-1])
    except (ValueError, IndexError):
        return 0


# -------------------- MEDIA EXTRACTION --------------------

def message_post_id(message):
    value = message.get("data-post")
    if value:
        return value

    date_link = message.select_one(".tgme_widget_message_date")
    if date_link and date_link.get("href"):
        match = re.search(r"/(\d+)$", date_link["href"])
        if match:
            return f"{CHANNEL}/{match.group(1)}"
    return None


def extract_message_media(message):
    found = []

    # Telegram photos are commonly represented as CSS background images.
    for photo in message.select(".tgme_widget_message_photo"):
        style = photo.get("style", "")
        match = re.search(
            r"background-image:\s*url\(['\"]?(.*?)['\"]?\)",
            style,
            flags=re.IGNORECASE,
        )
        if match:
            found.append({"type": "photo", "url": match.group(1)})

    selectors = [
        "video[src]",
        "video source[src]",
        "source[src]",
        ".tgme_widget_message_video_player",
        ".tgme_widget_message_video_wrap",
    ]
    for selector in selectors:
        for element in message.select(selector):
            for attr in ("src", "data-src", "data-video", "data-video-src"):
                value = element.get(attr)
                if value and value.startswith("http"):
                    found.append({
                        "type": "video",
                        "url": value.replace("&amp;", "&"),
                    })
                    break

    # Fallback for direct media URLs embedded in the HTML.
    html = str(message)
    patterns = [
        r'https?://[^"\'\s<>]+\.mp4(?:\?[^"\'\s<>]*)?',
        r'https?://[^"\'\s<>]+/video/[^"\'\s<>]+',
    ]
    for pattern in patterns:
        for value in re.findall(pattern, html, flags=re.IGNORECASE):
            found.append({
                "type": "video",
                "url": value.replace("&amp;", "&"),
            })

    unique = []
    used = set()
    for item in found:
        if item["url"] not in used:
            used.add(item["url"])
            unique.append(item)
    return unique


def extract_publication(messages):
    post_ids = []
    media = []
    captions = []
    links = []

    for message in messages:
        pid = message_post_id(message)
        if not pid:
            continue
        post_ids.append(pid)

        text_element = message.select_one(".tgme_widget_message_text")
        if text_element:
            text = text_element.get_text("\n", strip=True)
            if text:
                captions.append(text)
            links.extend(
                anchor.get("href", "")
                for anchor in text_element.select("a[href]")
            )

        # Keep each media item tied to its own Telegram message ID.
        for item in extract_message_media(message):
            media.append({
                "post_id": pid,
                "type": item["type"],
                "url": item["url"],
            })

    if not post_ids or not media:
        return None

    unique_media = []
    used_urls = set()
    for item in media:
        if item["url"] not in used_urls:
            used_urls.add(item["url"])
            unique_media.append(item)

    caption = clean_caption(max(captions, key=len, default=""))
    if is_advertisement(caption, links):
        logging.info("Advertisement skipped.")
        return None

    return {
        "id": "|".join(sorted(post_ids, key=post_number)),
        "post_ids": post_ids,
        "caption": caption,
        "media": unique_media,
    }


# -------------------- READ CHANNEL / GROUP ALBUMS --------------------

def get_posts():
    logging.info("Checking public channel.")
    response = session.get(CHANNEL_URL, timeout=TIMEOUT)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    publications = []
    grouped_message_ids = set()

    # Process each grouped media publication once.
    for group in soup.select(".tgme_widget_message_grouped_wrap"):
        messages = group.select(".tgme_widget_message")
        if not messages:
            continue

        grouped_message_ids.update(
            pid for pid in (message_post_id(m) for m in messages) if pid
        )
        publication = extract_publication(messages)
        if publication:
            publications.append(publication)

    # Then process standalone posts.
    for message in soup.select(".tgme_widget_message"):
        pid = message_post_id(message)
        if not pid or pid in grouped_message_ids:
            continue

        publication = extract_publication([message])
        if publication:
            publications.append(publication)

    publications.sort(
        key=lambda p: min((post_number(pid) for pid in p["post_ids"]), default=0)
    )
    logging.info("Media publications found: %s", len(publications))
    return publications


# -------------------- DOWNLOAD MEDIA --------------------

def download_media(item, index):
    path = None
    try:
        response = session.get(
            item["url"],
            stream=True,
            timeout=TIMEOUT,
        )
        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "").lower()
        if item["type"] == "video":
            if "video" not in content_type and ".mp4" not in item["url"].lower():
                logging.warning("Downloaded URL is not recognized as video.")
                return None
            extension = ".mp4"
        else:
            if "image" not in content_type and not any(
                ext in item["url"].lower()
                for ext in (".jpg", ".jpeg", ".png", ".webp")
            ):
                logging.warning("Downloaded URL is not recognized as image.")
                return None
            extension = ".jpg"

        length = int(response.headers.get("Content-Length", "0") or 0)
        if length > MAX_MEDIA_SIZE:
            logging.warning("Media exceeds 49 MB upload limit.")
            return None

        path = Path(f"/tmp/channel_{os.getpid()}_{index}{extension}")
        total = 0
        with path.open("wb") as output:
            for chunk in response.iter_content(chunk_size=256 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_MEDIA_SIZE:
                    path.unlink(missing_ok=True)
                    logging.warning("Media exceeded 49 MB while downloading.")
                    return None
                output.write(chunk)

        if total == 0:
            path.unlink(missing_ok=True)
            return None
        return path

    except Exception as error:
        logging.error("Download failed: %s", error)
        if path:
            path.unlink(missing_ok=True)
        return None


# -------------------- TELEGRAM SENDERS --------------------

def telegram_send(method, data, files, timeout=180):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"

    # Retry only explicit Telegram 429 responses. Retrying an ambiguous
    # timeout/5xx could duplicate a message if Telegram accepted it already.
    for attempt in range(3):
        try:
            response = requests.post(url, data=data, files=files, timeout=timeout)
        except requests.RequestException as error:
            logging.error(
                "Telegram request failed (%s). Not retrying automatically "
                "because delivery status may be unknown: %s",
                method,
                error,
            )
            return False

        try:
            result = response.json()
        except ValueError:
            logging.error("Telegram returned an invalid response (HTTP %s).", response.status_code)
            return False

        if result.get("ok"):
            return True

        if response.status_code == 429 and attempt < 2:
            retry_after = result.get("parameters", {}).get("retry_after", 5)
            wait_seconds = max(1, min(int(retry_after), 60))
            logging.warning(
                "Telegram rate limit reached; retrying %s in %s seconds.",
                method,
                wait_seconds,
            )
            time.sleep(wait_seconds)
            continue

        logging.error("Telegram API error (HTTP %s): %s", response.status_code, result)
        return False

    return False


def send_single(path, item, caption):
    method = "sendVideo" if item["type"] == "video" else "sendPhoto"
    field = "video" if item["type"] == "video" else "photo"

    with path.open("rb") as handle:
        return telegram_send(
            method,
            {
                "chat_id": GROUP_CHAT_ID,
                "caption": caption[:1024],
                "supports_streaming": "true",
            },
            {field: (path.name, handle)},
        )


def send_album(chunk, caption):
    if not 2 <= len(chunk) <= MAX_ALBUM_SIZE:
        return False

    handles = []
    files = {}
    media = []

    try:
        for index, (path, item) in enumerate(chunk):
            key = f"media{index}"
            entry = {
                "type": item["type"],
                "media": f"attach://{key}",
            }
            if index == 0 and caption:
                entry["caption"] = caption[:1024]
            media.append(entry)

            handle = path.open("rb")
            handles.append(handle)
            files[key] = (path.name, handle)

        return telegram_send(
            "sendMediaGroup",
            {
                "chat_id": GROUP_CHAT_ID,
                "media": json.dumps(media, ensure_ascii=False),
            },
            files,
            timeout=240,
        )
    except Exception as error:
        logging.error("Album send failed: %s", error)
        return False
    finally:
        for handle in handles:
            handle.close()


# -------------------- SEND ONE PUBLICATION --------------------

def send_publication(publication, seen_ids):
    # Do not resend already forwarded members of a partially seen album.
    items = [
        item for item in publication["media"]
        if item["post_id"] not in seen_ids
    ]
    if not items:
        return True

    downloaded = []
    try:
        for index, item in enumerate(items):
            path = download_media(item, index)
            if not path:
                logging.error(
                    "Could not download all media for publication %s; retry later.",
                    publication["id"],
                )
                return False
            downloaded.append(path)

        if len(downloaded) == 1:
            return send_single(downloaded[0], items[0], publication["caption"])

        # Telegram media groups accept 2-10 files. Split larger groups
        # into consecutive albums, attaching the caption only to the first.
        for start in range(0, len(downloaded), MAX_ALBUM_SIZE):
            chunk = list(zip(
                downloaded[start:start + MAX_ALBUM_SIZE],
                items[start:start + MAX_ALBUM_SIZE],
            ))
            chunk_caption = publication["caption"] if start == 0 else ""

            if len(chunk) == 1:
                ok = send_single(chunk[0][0], chunk[0][1], chunk_caption)
            else:
                ok = send_album(chunk, chunk_caption)

            if not ok:
                return False
            time.sleep(1)

        return True
    finally:
        for path in downloaded:
            path.unlink(missing_ok=True)


# -------------------- MAIN --------------------

def main():
    if not BOT_TOKEN or not GROUP_CHAT_ID:
        raise RuntimeError("BOT_TOKEN or GROUP_CHAT_ID is missing.")

    publications = get_posts()
    state = load_state()

    # On first installation, save the current channel history as baseline.
    # This prevents a flood of old posts into the family chat.
    if state is None:
        baseline = sorted(
            {
                pid
                for publication in publications
                for pid in publication["post_ids"]
            },
            key=post_number,
        )
        save_state({"seen": baseline})
        logging.info("Initial history saved; no old posts sent.")
        return

    seen = set(state.get("seen", []))
    now = datetime.now(timezone.utc)
    last_sent_at = parse_utc_datetime(state.get("last_sent_at"))

    # Multiple scheduled attempts per hour improve resilience when GitHub
    # delays one run, while this persisted timestamp enforces one send/hour.
    if last_sent_at:
        next_allowed_at = last_sent_at + MIN_SEND_INTERVAL
        if now < next_allowed_at:
            remaining = int((next_allowed_at - now).total_seconds())
            logging.info(
                "Hourly limit active. Last send: %s; next send allowed: %s "
                "(about %s minutes remaining).",
                last_sent_at.isoformat(),
                next_allowed_at.isoformat(),
                max(1, (remaining + 59) // 60),
            )
            return

    pending_count = sum(
        1 for publication in publications
        if any(pid not in seen for pid in publication["post_ids"])
    )
    logging.info("Unsent publications waiting: %s", pending_count)
    if last_sent_at:
        logging.info("Last successful send: %s", last_sent_at.isoformat())
    else:
        logging.info("No previous successful send timestamp found.")

    # Send only the oldest unseen publication per eligible run.
    # Remaining publications stay unseen and will be sent on later attempts.
    for publication in publications:
        unseen_ids = [
            pid for pid in publication["post_ids"]
            if pid not in seen
        ]
        if not unseen_ids:
            continue

        success = send_publication(publication, seen)
        if not success:
            logging.error(
                "Publication %s remains queued; stopping this run.",
                publication["id"],
            )
            return

        sent_ids = {
            item["post_id"]
            for item in publication["media"]
            if item["post_id"] in unseen_ids
        }

        seen.update(sent_ids)
        state["seen"] = sorted(seen, key=post_number)
        state["last_sent_at"] = datetime.now(timezone.utc).isoformat()
        save_state(state)

        logging.info(
            "Forwarded one publication successfully: %s",
            publication["id"],
        )
        logging.info(
            "Next publication will not be sent before %s.",
            (parse_utc_datetime(state["last_sent_at"]) + MIN_SEND_INTERVAL).isoformat(),
        )
        return

    # Intentionally no Telegram message when there is nothing new.
    logging.info("No new media publications.")


if __name__ == "__main__":
    main()
