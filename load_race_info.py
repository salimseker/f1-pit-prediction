import psycopg

from load_races import DB_CONNECTION, get_data

SEASONS = (2023, 2024, 2025)


def save_races(year):
    """Bir sezonun iptal edilmemiş ana yarışlarını races tablosuna kaydet."""
    races = get_data("sessions", year=year, session_name="Race")
    races = [race for race in races if not race.get("is_cancelled")]

    with psycopg.connect(DB_CONNECTION) as connection:
        with connection.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO public.races (
                    session_key, meeting_key, year, country_name,
                    location, circuit_short_name, date_start
                )
                VALUES (
                    %(session_key)s, %(meeting_key)s, %(year)s, %(country_name)s,
                    %(location)s, %(circuit_short_name)s, %(date_start)s::timestamptz
                )
                ON CONFLICT (session_key) DO NOTHING
            """, races)

    print(f"{year}: {len(races)} yarış işlendi.")


def save_race_drivers():
    """races tablosundaki her yarışın pilot listesini race_drivers tablosuna kaydet."""
    with psycopg.connect(DB_CONNECTION) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT session_key FROM public.races ORDER BY date_start"
            )
            session_keys = [row[0] for row in cursor.fetchall()]

    for session_key in session_keys:
        drivers = get_data("drivers", session_key=session_key)

        with psycopg.connect(DB_CONNECTION) as connection:
            with connection.cursor() as cursor:
                cursor.executemany("""
                    INSERT INTO public.race_drivers (
                        session_key, driver_number, name_acronym,
                        full_name, team_name
                    )
                    VALUES (
                        %(session_key)s, %(driver_number)s, %(name_acronym)s,
                        %(full_name)s, %(team_name)s
                    )
                    ON CONFLICT (session_key, driver_number) DO NOTHING
                """, drivers)

        print(f"Yarış {session_key}: {len(drivers)} pilot", flush=True)


if __name__ == "__main__":
    # races tablosu 3.1'de dolduruldu; tekrar çalışması zarar vermez.
    for year in SEASONS:
        save_races(year)

    save_race_drivers()