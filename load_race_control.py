import psycopg

from load_races import DB_CONNECTION, get_data


def save_race_control():
    """races tablosundaki her yarışın yarış kontrol mesajlarını kaydet."""
    with psycopg.connect(DB_CONNECTION) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT session_key FROM public.races ORDER BY date_start"
            )
            session_keys = [row[0] for row in cursor.fetchall()]

    for session_key in session_keys:
        messages = get_data("race_control", session_key=session_key)

        with psycopg.connect(DB_CONNECTION) as connection:
            with connection.cursor() as cursor:
                cursor.executemany("""
                    INSERT INTO public.race_control (
                        session_key, message_at, lap_number, category,
                        flag, scope, driver_number, message
                    )
                    VALUES (
                        %(session_key)s, %(date)s::timestamptz, %(lap_number)s,
                        %(category)s, %(flag)s, %(scope)s,
                        %(driver_number)s, %(message)s
                    )
                    ON CONFLICT (session_key, message_at, message) DO NOTHING
                """, messages)

        print(f"Yarış {session_key}: {len(messages)} mesaj", flush=True)


if __name__ == "__main__":
    save_race_control()
