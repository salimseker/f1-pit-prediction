import os
import time

import psycopg
import requests


# İlk denemede False kalsın. Üç sezonu yüklemek için True yap.
LOAD_ALL_SEASONS = True

BASE_URL = "https://api.openf1.org/v1"
# Başka bilgisayarda çalıştırırken F1_PIT_DB ortam değişkeniyle değiştirilebilir.
DB_CONNECTION = os.environ.get("F1_PIT_DB", "host=localhost dbname=f1_pit")


def get_data(endpoint, **filters):
    """OpenF1'den verilen filtrelerle veri al."""
    time.sleep(2.1)

    response = requests.get(
        f"{BASE_URL}/{endpoint}",
        params=filters,
        timeout=60,
    )
    if response.status_code == 404 and endpoint in ("laps", "pit", "stints"):
        if response.json().get("detail") == "No results found.":
            return []
    response.raise_for_status()
    return response.json()


def save_race(session_key):
    """Bir yarışın turlarını, pit girişlerini ve lastik kayıtlarını kaydet."""
    print(f"Yarış yükleniyor: {session_key}", flush=True)

    laps = get_data("laps", session_key=session_key)
    pits = get_data("pit", session_key=session_key)
    stints = get_data("stints", session_key=session_key)

    datasets = {"tur": laps, "pit": pits, "lastik": stints}
    missing = [name for name, rows in datasets.items() if not rows]

    if missing:
        print(f"Yarış {session_key} atlandı. Eksik veri: {', '.join(missing)}")
        return

    # Üç tabloya ait işlemler yarış başına tek transaction içinde tamamlanır.
    with psycopg.connect(DB_CONNECTION) as connection:
        with connection.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO public.laps (
                    session_key, driver_number, lap_number, lap_duration
                )
                VALUES (
                    %(session_key)s, %(driver_number)s,
                    %(lap_number)s, %(lap_duration)s
                )
                ON CONFLICT DO NOTHING
            """, laps)

            cursor.executemany("""
                INSERT INTO public.pit_stops (
                    session_key, driver_number, lap_number, pit_at
                )
                VALUES (
                    %(session_key)s, %(driver_number)s,
                    %(lap_number)s, %(date)s::timestamptz
                )
                ON CONFLICT DO NOTHING
            """, pits)

            cursor.executemany("""
                INSERT INTO public.stints (
                    session_key, driver_number, stint_number, lap_start,
                    lap_end, compound, tyre_age_at_start
                )
                VALUES (
                    %(session_key)s, %(driver_number)s, %(stint_number)s,
                    %(lap_start)s, %(lap_end)s, %(compound)s, %(tyre_age_at_start)s
                )
                ON CONFLICT DO NOTHING
            """, stints)

    print(
        f"Yarış {session_key} tamamlandı. İşlenen kayıtlar: "
        f"{len(laps)} tur, {len(pits)} pit, {len(stints)} lastik kullanım aralığı.",
        flush=True,
    )


def load_seasons():
    """2023, 2024 ve 2025 sezonlarının ana yarışlarını yükle."""
    for year in (2023, 2024, 2025):
        races = get_data("sessions", year=year, session_name="Race")
        if not races:
            raise ValueError(f"{year} için yarış listesi boş geldi.")

        for race in sorted(races, key=lambda item: item["date_start"]):
            if race.get("is_cancelled"):
                continue

            print(f"\n{year} · {race['country_name']} · {race['location']}")
            save_race(race["session_key"])


if __name__ == "__main__":
    if LOAD_ALL_SEASONS:
        load_seasons()
    else:
        save_race(9480)  # 2024 Suudi Arabistan GP