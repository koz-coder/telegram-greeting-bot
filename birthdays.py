import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent

BIRTHDAYS_FILE = BASE_DIR / "birthdays.json"

TZ = ZoneInfo("Asia/Tashkent")


def get_tashkent_date():
    """Возвращает текущую дату по времени Ташкента."""
    return datetime.now(TZ).date()


def load_birthdays():
    """Загружает семейный календарь."""
    with open(BIRTHDAYS_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def calculate_age(birth_date, current_date=None):
    """Точно рассчитывает возраст человека."""
    birthday = datetime.strptime(
        birth_date, "%Y-%m-%d"
    ).date()

    today = current_date or get_tashkent_date()

    age = today.year - birthday.year

    if (today.month, today.day) < (
        birthday.month, birthday.day
    ):
        age -= 1

    return age


def get_today_birthdays(current_date=None):
    """Находит именинников сегодняшнего дня по времени Ташкента."""
    today = current_date or get_tashkent_date()

    birthdays = load_birthdays()
    result = []

    for person in birthdays:
        birthday = datetime.strptime(
            person["birth_date"], "%Y-%m-%d"
        ).date()

        if (
            birthday.month == today.month
            and birthday.day == today.day
        ):
            person_data = person.copy()

            person_data["age"] = calculate_age(
                person["birth_date"], today
            )

            result.append(person_data)

    return result


def main():
    today = get_tashkent_date()

    print("=" * 40)
    print("СЕМЕЙНЫЙ КАЛЕНДАРЬ ДНЕЙ РОЖДЕНИЯ")
    print("=" * 40)

    print(f"Сегодня в Ташкенте: {today.strftime('%d.%m.%Y')}")

    birthdays = get_today_birthdays(today)

    if not birthdays:
        print("Сегодня именинников нет.")
        return

    for person in birthdays:
        print()
        print(f"🎂 Именинник: {person['name']}")
        print(f"Возраст: {person['age']}")
        print(f"Обращение: {person['address']}")
        print(f"Родство: {person['relation']}")

    print()
    print("Проверка завершена.")
