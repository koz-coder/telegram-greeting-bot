import json
import random
import argparse
import logging

from pathlib import Path
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont, ImageFilter


# =====================================================
# НАСТРОЙКИ
# =====================================================

BASE_DIR = Path(__file__).resolve().parent

BIRTHDAYS_FILE = BASE_DIR / "birthdays.json"
CACHE_DIR = BASE_DIR / "birthday_cache"
SENT_FILE = BASE_DIR / "birthday_sent.json"

TZ = ZoneInfo("Asia/Tashkent")

WIDTH = 2160
HEIGHT = 2700
SCALE = 2

logging.basicConfig(level=logging.INFO)


# =====================================================
# ДИЗАЙНЫ
# =====================================================

DESIGNS = [
    {
        "top": (13, 22, 38),
        "bottom": (25, 39, 59),
        "accent": (198, 169, 119),
        "text": (245, 243, 237)
    },
    {
        "top": (18, 25, 35),
        "bottom": (34, 43, 54),
        "accent": (184, 190, 190),
        "text": (246, 246, 242)
    },
    {
        "top": (24, 22, 31),
        "bottom": (48, 38, 48),
        "accent": (205, 174, 145),
        "text": (248, 242, 237)
    },
    {
        "top": (13, 29, 35),
        "bottom": (24, 48, 53),
        "accent": (174, 190, 171),
        "text": (243, 246, 239)
    }
]


# =====================================================
# ТЕКСТЫ ПОЗДРАВЛЕНИЙ
# =====================================================

SON_MESSAGES = [
    "Сынок, с днём рождения! Желаю тебе крепкого здоровья, уверенности в себе и сил для достижения всех целей. Пусть рядом будут верные люди, а в доме всегда царят мир и благополучие. Береги себя, родной!",

    "Мой дорогой сын, пусть каждый год приносит тебе мудрость, опыт и новые возможности. Желаю достойной жизни, крепкой семьи, душевного спокойствия и успехов во всех начинаниях. Никогда не теряй доброту своего сердца.",

    "Сынок, желаю тебе здоровья, счастья и достатка. Пусть любые трудности делают тебя сильнее, а каждый новый день открывает хорошие перспективы. Цени родных, уважай близких и всегда верь в свои силы.",

    "С днём рождения, родной! Пусть твоя дорога будет светлой, решения — мудрыми, а рядом всегда будут те, кто искренне желает тебе добра. Желаю тебе семейного тепла и много счастливых лет.",

    "Мой сынок, желаю тебе никогда не терять веру в себя. Пусть труд приносит достойные результаты, мечты становятся реальностью, а сердце всегда остаётся спокойным. Будь здоров и счастлив!",

    "Родной мой, поздравляю тебя с днём рождения! Желаю крепкого здоровья, терпения, сил и благополучия. Пусть в твоей семье всегда будут любовь, уважение и взаимопонимание.",

    "Сынок, пусть в жизни будет больше поводов для радости, хороших новостей и добрых встреч. Желаю тебе уверенно идти вперёд, не забывая о семье и тех, кто тебя любит.",

    "Дорогой сын, желаю тебе долгих лет жизни, крепкого здоровья и спокойствия в душе. Пусть Всевышний оберегает тебя, помогает в добрых делах и хранит твою семью.",

    "Сынок, пусть каждый прожитый год делает тебя мудрее и сильнее. Желаю тебе достатка, уважения окружающих, настоящей дружбы и счастья в семейной жизни.",

    "Мой родной, с днём рождения! Желаю, чтобы в твоём доме всегда звучал смех, дети радовали своими успехами, а близкие были здоровы. Береги себя и цени каждый день."
]


DAUGHTER_MESSAGES = [
    "Доченька, с днём рождения! Желаю тебе крепкого здоровья, настоящего счастья и душевного тепла. Пусть рядом всегда будут любящие люди, а все твои добрые мечты находят дорогу к исполнению.",

    "Моя дорогая доченька, пусть судьба будет к тебе добра. Желаю семейного благополучия, любви, спокойствия и много счастливых моментов. Береги себя, родная!",

    "Родная моя, желаю тебе здоровья, женского счастья и уверенности в завтрашнем дне. Пусть твой дом будет наполнен любовью, улыбками и взаимопониманием.",

    "Доченька, пусть каждый новый день приносит тебе радость, приятные встречи и хорошие новости. Оставайся такой же доброй, искренней и заботливой. Будь счастлива!",

    "Моя любимая доченька, желаю тебе долгих и счастливых лет, крепкого здоровья и душевного спокойствия. Пусть близкие всегда окружают тебя заботой, а жизнь радует приятными событиями.",

    "С днём рождения, родная! Пусть в твоей жизни будет больше света, любви и добрых людей. Желаю, чтобы все трудности оставались позади, а впереди ждали только хорошие перемены.",

    "Доченька, желаю тебе благополучия, здоровья и исполнения желаний. Пусть твоя семья будет крепкой, дети здоровыми, а сердце всегда наполнено теплом.",

    "Моя родная, никогда не забывай, как ты дорога своей семье. Желаю тебе радости, терпения, мудрости и много счастливых лет. Пусть Всевышний хранит тебя."
]


MOTHER_MESSAGES = [
    "Любимая, с днём рождения! Желаю тебе крепкого здоровья, спокойствия и долгих счастливых лет. Спасибо за твою заботу, терпение и любовь к нашей семье. Пусть дети всегда радуют тебя, а каждый день приносит тепло и радость.",

    "Моя дорогая, пусть Всевышний дарует тебе здоровье, силы и душевный покой. Желаю, чтобы рядом всегда были любящие дети, чтобы в доме царили уют и благополучие. Береги себя, родная.",

    "Любимая, поздравляю тебя! Желаю тебе много светлых дней, хорошего настроения и крепкого здоровья. Пусть все переживания сменяются радостью, а близкие окружают тебя заботой и вниманием.",

    "Родная моя, ты — сердце нашей семьи. Желаю тебе долгих лет жизни, спокойствия в душе и благополучия. Пусть дети будут здоровы и счастливы, а дом всегда наполнен добром.",

    "Моя любимая, желаю тебе здоровья, терпения и душевного тепла. Пусть каждый новый день приносит хорошие новости, улыбки детей и уверенность в том, что рядом есть родные люди.",

    "С днём рождения, родная! Пусть в твоей жизни будет больше спокойных дней, приятных событий и искренней радости. Спасибо тебе за всё, что ты делаешь для нашей семьи.",

    "Любимая, желаю тебе крепкого здоровья и долгих лет. Пусть Всевышний оберегает тебя, дарит силы и наполняет сердце спокойствием. Будь счастлива, родная.",

    "Моя дорогая жена, пусть дети всегда будут твоей радостью и гордостью. Желаю тебе благополучия, заботы близких, домашнего уюта и много счастливых мгновений."
]


# =====================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# =====================================================

def load_font(size, bold=False):

    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",

        "C:/Windows/Fonts/arialbd.ttf"
        if bold else
        "C:/Windows/Fonts/arial.ttf"
    ]

    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue

    return ImageFont.load_default()


def load_birthdays():

    with open(BIRTHDAYS_FILE, encoding="utf-8") as file:
        return json.load(file)


def calculate_age(birth_date, target_date):

    birthday = datetime.strptime(
        birth_date, "%Y-%m-%d"
    ).date()

    age = target_date.year - birthday.year

    if (target_date.month, target_date.day) < (
        birthday.month, birthday.day
    ):
        age -= 1

    return age



def age_suffix(age):
    last_two = age % 100
    last = age % 10

    if 11 <= last_two <= 14:
        return "лет"
    if last == 1:
        return "год"
    if 2 <= last <= 4:
        return "года"
    return "лет"

def get_message(person, year):

    seed = f"{person['name']}-{year}"

    rng = random.Random(seed)

    if person["relation"] == "mother":
        messages = MOTHER_MESSAGES

    elif person["relation"] == "daughter":
        messages = DAUGHTER_MESSAGES

    else:
        messages = SON_MESSAGES

    return rng.choice(messages)


# =====================================================
# СОЗДАНИЕ ФОНА
# =====================================================

def create_background(person, year):
    """Создаёт фон в нативном разрешении 4K с мягким светом и золотой отделкой."""
    rng = random.Random(f"{person['name']}-{year}-premium")
    design = rng.choice(DESIGNS)

    image = Image.new("RGB", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(image)

    # Глубокий вертикальный градиент.
    for y in range(HEIGHT):
        t = y / max(HEIGHT - 1, 1)
        eased = t * t * (3 - 2 * t)
        color = tuple(
            int(design["top"][i] * (1 - eased) + design["bottom"][i] * eased)
            for i in range(3)
        )
        draw.line((0, y, WIDTH, y), fill=color)

    # Большое мягкое свечение за центральной композицией.
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse(
        (260, 300, 1900, 2150),
        fill=(*design["accent"], 34)
    )
    glow = glow.filter(ImageFilter.GaussianBlur(300))
    image = Image.alpha_composite(image.convert("RGBA"), glow)

    # Едва заметная фактура и затемнение по краям.
    texture = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    texture_draw = ImageDraw.Draw(texture)
    for y in range(0, HEIGHT, 12):
        texture_draw.line((0, y, WIDTH, y), fill=(255, 255, 255, 2), width=1)
    texture = texture.filter(ImageFilter.GaussianBlur(1.2))
    image = Image.alpha_composite(image, texture)

    draw = ImageDraw.Draw(image)
    accent = design["accent"]

    # Двойная тонкая рамка.
    draw.rounded_rectangle(
        (64, 64, WIDTH - 64, HEIGHT - 64),
        radius=46,
        outline=(*accent, 190),
        width=3
    )
    draw.rounded_rectangle(
        (86, 86, WIDTH - 86, HEIGHT - 86),
        radius=38,
        outline=(*accent, 65),
        width=2
    )

    # Деликатные угловые акценты.
    for x, y, sx, sy in [
        (125, 125, 1, 1),
        (WIDTH - 125, 125, -1, 1),
        (125, HEIGHT - 125, 1, -1),
        (WIDTH - 125, HEIGHT - 125, -1, -1),
    ]:
        draw.line((x, y, x + 105 * sx, y), fill=(*accent, 150), width=3)
        draw.line((x, y, x, y + 105 * sy), fill=(*accent, 150), width=3)

    return image, design


# =====================================================
# РИСУЕМ ТЕКСТ
# =====================================================

def centered_text(draw, text, y, font, color):

    bbox = draw.textbbox(
        (0, 0),
        text,
        font=font
    )

    width = bbox[2] - bbox[0]

    x = (WIDTH - width) // 2

    draw.text(
        (x, y),
        text,
        font=font,
        fill=color
    )


def wrap_text(draw, text, font, max_width):

    words = text.split()

    lines = []
    current = ""

    for word in words:

        test = f"{current} {word}".strip()

        if draw.textlength(test, font=font) <= max_width:
            current = test

        else:
            if current:
                lines.append(current)

            current = word

    if current:
        lines.append(current)

    return lines


# =====================================================
# СОЗДАЁМ ОТКРЫТКУ
# =====================================================

def get_card_wish(person):

    relation = person.get("relation", "son")

    if relation == "mother":
        return (
            "Пусть рядом всегда будут любовь близких, "
            "душевный покой и поводы для улыбки."
        )

    if relation == "daughter":
        return (
            "Пусть в жизни будет больше счастливых дней, "
            "любви и тепла. Береги себя, родная."
        )

    return (
        "Желаю здоровья, внутренней силы и уверенности "
        "в каждом шаге. Береги себя и своих близких."
    )


def create_card(person, target_date, output_path):
    """Рисует персональную открытку 2160×2700 px без последующего увеличения."""
    image, design = create_background(person, target_date.year)
    draw = ImageDraw.Draw(image)
    accent = design["accent"]
    main_text = design["text"]

    # Заголовок и декоративный разделитель.
    centered_text(draw, "С ДНЁМ РОЖДЕНИЯ", 300, load_font(58, True), accent)
    draw.line((650, 450, 1510, 450), fill=(*accent, 190), width=3)
    draw.ellipse((1070, 438, 1090, 458), fill=accent)

    # Имя — главный визуальный акцент.
    name = person["name"]
    name_font = load_font(150, True)
    while draw.textlength(name, font=name_font) > 1850 and name_font.size > 90:
        name_font = load_font(name_font.size - 4, True)
    centered_text(draw, name, 860, name_font, main_text)

    # Возраст в отдельной изящной плашке.
    age = calculate_age(person["birth_date"], target_date)
    age_text = f"{age} {age_suffix(age)}"
    badge_box = (790, 1120, 1370, 1285)
    draw.rounded_rectangle(
        badge_box,
        radius=82,
        outline=(*accent, 205),
        width=3
    )
    age_font = load_font(72, True)
    bbox = draw.textbbox((0, 0), age_text, font=age_font)
    age_w = bbox[2] - bbox[0]
    age_h = bbox[3] - bbox[1]
    draw.text(
        ((WIDTH - age_w) // 2, 1155 - bbox[1]),
        age_text,
        font=age_font,
        fill=accent
    )

    # Короткое персональное пожелание в широкой текстовой зоне.
    wish = get_card_wish(person)
    wish_font = load_font(58)
    lines = wrap_text(draw, wish, wish_font, 1580)
    line_height = 94
    start_y = 1580 - ((len(lines) - 1) * line_height) // 2
    for index, line in enumerate(lines):
        centered_text(
            draw, line, start_y + index * line_height,
            wish_font, main_text
        )

    # Подпись и финальный разделитель.
    draw.line((760, 2220, 1400, 2220), fill=(*accent, 115), width=2)
    centered_text(draw, "С любовью, папа", 2290, load_font(58), accent)

    # PNG — без потерь качества; Telegram получит исходное изображение.
    image.convert("RGB").save(output_path, format="PNG", optimize=True)


# =====================================================
# ПОДГОТОВКА ПОЗДРАВЛЕНИЯ
# =====================================================

def prepare_person(person, target_date, force=False):

    CACHE_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    filename = f"{person['name']}_{target_date.year}"

    image_path = CACHE_DIR / f"{filename}.png"
    text_path = CACHE_DIR / f"{filename}.json"

    if image_path.exists() and text_path.exists() and not force:
        logging.info("Уже подготовлено: %s", person["name"])
        return

    age = calculate_age(
        person["birth_date"],
        target_date
    )

    message = get_message(
        person,
        target_date.year
    )

    create_card(
        person,
        target_date,
        image_path
    )

    data = {
        "name": person["name"],
        "age": age,
        "date": target_date.isoformat(),
        "message": message
    }

    with open(text_path, "w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2
        )

    logging.info(
        "Подготовлено: %s, возраст %s",
        person["name"],
        age
    )


# =====================================================
# ПРЕДПРОСМОТР
# =====================================================

def preview(name):

    today = datetime.now(TZ).date()

    people = load_birthdays()

    person = next(
        (
            p for p in people
            if p["name"].lower() == name.lower()
        ),
        None
    )

    if not person:
        raise ValueError("Человек не найден.")

    birthday = datetime.strptime(
        person["birth_date"],
        "%Y-%m-%d"
    ).date()

    target_date = date(
        today.year,
        birthday.month,
        birthday.day
    )

    if target_date < today:
        target_date = date(
            today.year + 1,
            birthday.month,
            birthday.day
        )

    prepare_person(
        person,
        target_date,
        force=True
    )

    print("Предпросмотр создан.")
    print("Имя:", person["name"])
    print(
        "Возраст:",
        calculate_age(person["birth_date"], target_date)
    )


# =====================================================
# ПОДГОТОВКА ЗАВТРАШНИХ ИМЕНИННИКОВ
# =====================================================

def prepare_tomorrow():

    tomorrow = (
        datetime.now(TZ).date()
        + timedelta(days=1)
    )

    for person in load_birthdays():

        birthday = datetime.strptime(
            person["birth_date"],
            "%Y-%m-%d"
        ).date()

        if (
            birthday.month == tomorrow.month
            and birthday.day == tomorrow.day
        ):
            prepare_person(
                person,
                tomorrow
            )


# =====================================================
# ОТПРАВКА В TELEGRAM
# =====================================================

def load_sent_birthdays():
    """Загружает список уже отправленных поздравлений."""
    if not SENT_FILE.exists():
        return {}

    try:
        with open(SENT_FILE, encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        logging.exception("Не удалось прочитать журнал отправок.")
        raise


def save_sent_birthdays(data):
    """Сохраняет журнал отправок атомарной заменой файла."""
    temporary_file = SENT_FILE.with_suffix(".tmp")

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)

    temporary_file.replace(SENT_FILE)


def send_today():

    import os
    import requests

    token = os.getenv("BOT_TOKEN")
    chat_id = os.getenv("GROUP_CHAT_ID")

    if not token or not chat_id:
        raise RuntimeError("Не заданы Telegram Secrets.")

    today = datetime.now(TZ).date()
    sent = load_sent_birthdays()
    sent_today = sent.setdefault(today.isoformat(), [])

    for person in load_birthdays():

        birthday = datetime.strptime(
            person["birth_date"],
            "%Y-%m-%d"
        ).date()

        if (
            birthday.month != today.month
            or birthday.day != today.day
        ):
            continue

        name = person["name"]

        # Защита от повторной отправки при повторном запуске workflow.
        if name in sent_today:
            logging.info("Уже отправлено сегодня: %s", name)
            continue

        filename = f"{name}_{today.year}"

        image_path = CACHE_DIR / f"{filename}.png"
        text_path = CACHE_DIR / f"{filename}.json"

        if not image_path.exists() or not text_path.exists():
            raise FileNotFoundError(
                f"Нет подготовленной открытки: {filename}. "
                "Проверь предварительный запуск подготовки."
            )

        with open(text_path, encoding="utf-8") as file:
            data = json.load(file)

        caption = (
            f"🎂 С днём рождения, {name}!\n\n"
            f"{data['message']}"
        )

        with open(image_path, "rb") as photo:
            response = requests.post(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                data={
                    "chat_id": chat_id,
                    "caption": caption
                },
                files={
                    "photo": photo
                },
                timeout=60
            )

        response.raise_for_status()
        result = response.json()

        if not result.get("ok"):
            raise RuntimeError(
                f"Telegram не подтвердил отправку для {name}: {result}"
            )

        # Записываем только после подтверждённой отправки.
        sent_today.append(name)
        save_sent_birthdays(sent)

        logging.info("Отправлено поздравление: %s", name)


# =====================================================
# ЗАПУСК
# =====================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "action",
        choices=["preview", "prepare", "send"]
    )

    parser.add_argument(
        "--name",
        default=None
    )

    args = parser.parse_args()

    if args.action == "preview":

        if not args.name:
            raise ValueError("Укажи имя через --name")

        preview(args.name)

    elif args.action == "prepare":

        prepare_tomorrow()

    elif args.action == "send":

        send_today()


if __name__ == "__main__":
    main()
