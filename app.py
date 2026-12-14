"""F1 pit tahmini demo ekranı.

Çalıştırma:
    .venv/bin/streamlit run app.py

Veritabanıyla iki yönlü çalışır:
    - OKUR:  races, race_drivers, predictions, pit_features, pit_stops, model_runs
    - YAZAR: prediction_log ("Tahmin et" butonu)
"""
from pathlib import Path

import altair as alt
import joblib
import pandas as pd
import psycopg
import streamlit as st

from load_races import DB_CONNECTION

MODEL_PATH = Path(__file__).parent / "models" / "pit_model.joblib"
RECENT_LOG_COUNT = 5


# ---------------------------------------------------------------------
# Veritabanı yardımcıları
# ---------------------------------------------------------------------

def read_sql(sql, params=()):
    """SELECT çalıştır ve sonucu pandas tablosu olarak döndür."""
    with psycopg.connect(DB_CONNECTION) as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            columns = [column.name for column in cursor.description]
            return pd.DataFrame(cursor.fetchall(), columns=columns)


def write_prediction_log(run_id, session_key, driver_number, lap_number,
                         probability, warning):
    """Canlı tahmini prediction_log tablosuna yaz, verilen numarayı döndür."""
    with psycopg.connect(DB_CONNECTION) as connection:
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.prediction_log (
                    run_id, session_key, driver_number, lap_number,
                    pit_probability, pit_warning
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING log_id
            """, (run_id, session_key, driver_number, lap_number,
                  probability, warning))
            return cursor.fetchone()[0]


# ---------------------------------------------------------------------
# Veri okuma (aynı seçim için sonuçlar önbellekte tutulur)
# ---------------------------------------------------------------------

@st.cache_resource
def load_model_bundle():
    """train_model.py'nin kaydettiği modeli ve ayarlarını yükle."""
    return joblib.load(MODEL_PATH)


@st.cache_data
def load_run(run_id):
    return read_sql("SELECT * FROM public.model_runs WHERE run_id = %s",
                    (run_id,))


@st.cache_data
def load_races(run_id):
    return read_sql("""
        SELECT r.session_key, r.country_name, r.location, r.date_start
        FROM public.races AS r
        WHERE EXISTS (
            SELECT 1 FROM public.predictions AS p
            WHERE p.run_id = %s AND p.session_key = r.session_key
        )
        ORDER BY r.date_start
    """, (run_id,))


@st.cache_data
def load_drivers(run_id, session_key):
    return read_sql("""
        SELECT d.driver_number, d.name_acronym, d.full_name, d.team_name
        FROM public.race_drivers AS d
        WHERE d.session_key = %s
          AND EXISTS (
              SELECT 1 FROM public.predictions AS p
              WHERE p.run_id = %s
                AND p.session_key = d.session_key
                AND p.driver_number = d.driver_number
          )
        ORDER BY d.name_acronym
    """, (session_key, run_id))


@st.cache_data
def load_lap_predictions(run_id, session_key, driver_number):
    return read_sql("""
        SELECT pr.lap_number, pr.pit_probability, pr.pit_warning,
               f.pit_next_3, f.compound, f.tyre_age
        FROM public.predictions AS pr
        JOIN public.pit_features AS f
            USING (session_key, driver_number, lap_number)
        WHERE pr.run_id = %s AND pr.session_key = %s AND pr.driver_number = %s
        ORDER BY pr.lap_number
    """, (run_id, session_key, driver_number))


@st.cache_data
def load_pit_laps(session_key, driver_number):
    return read_sql("""
        SELECT lap_number
        FROM public.pit_stops
        WHERE session_key = %s AND driver_number = %s
        ORDER BY lap_number
    """, (session_key, driver_number))


def load_lap_features(session_key, driver_number, lap_number):
    return read_sql("""
        SELECT *
        FROM public.pit_features
        WHERE session_key = %s AND driver_number = %s AND lap_number = %s
    """, (session_key, driver_number, lap_number))


def load_recent_logs():
    return read_sql("""
        SELECT l.log_id, l.requested_at, r.country_name AS yaris,
               d.name_acronym AS pilot, l.lap_number AS tur,
               ROUND(l.pit_probability::numeric * 100, 1) AS olasilik_yuzde,
               l.pit_warning AS uyari
        FROM public.prediction_log AS l
        JOIN public.races AS r USING (session_key)
        JOIN public.race_drivers AS d USING (session_key, driver_number)
        ORDER BY l.log_id DESC
        LIMIT %s
    """, (RECENT_LOG_COUNT,))


# ---------------------------------------------------------------------
# Ekran parçaları
# ---------------------------------------------------------------------

def show_run_summary(run):
    st.caption(
        f"Model: {run['model_name']} · çalıştırma #{run['run_id']} · "
        f"eğitim {run['train_seasons']}, test {run['test_season']} · "
        f"uyarı eşiği %{run['threshold'] * 100:.0f}"
    )
    columns = st.columns(4)
    columns[0].metric("Precision (isabet)", f"%{run['test_precision'] * 100:.1f}")
    columns[1].metric("Recall (yakalama)", f"%{run['test_recall'] * 100:.1f}")
    columns[2].metric("F1", f"{run['test_f1']:.3f}")
    columns[3].metric("AP", f"{run['test_ap']:.3f}")


def probability_chart(laps, pit_laps, threshold):
    base = alt.Chart(laps).encode(
        x=alt.X("lap_number:Q", title="Tur"),
    )
    line = base.mark_line(point=True).encode(
        y=alt.Y("pit_probability:Q", title="Pit olasılığı",
                axis=alt.Axis(format="%")),
        tooltip=[
            alt.Tooltip("lap_number:Q", title="Tur"),
            alt.Tooltip("pit_probability:Q", title="Olasılık", format=".1%"),
            alt.Tooltip("compound:N", title="Lastik"),
            alt.Tooltip("tyre_age:Q", title="Lastik yaşı"),
        ],
    )
    threshold_rule = alt.Chart(pd.DataFrame({"y": [threshold]})).mark_rule(
        strokeDash=[6, 4], color="#9a5b00",
    ).encode(y="y:Q")
    pit_rules = alt.Chart(pit_laps).mark_rule(color="#d8232a", size=2).encode(
        x="lap_number:Q",
        tooltip=[alt.Tooltip("lap_number:Q", title="Gerçek pit turu")],
    )
    return (line + threshold_rule + pit_rules).properties(height=320)


def show_live_prediction(bundle, session_key, driver_number, laps):
    st.subheader("Canlı tahmin")
    st.write("Bir tur seç. Uygulama o turun girdilerini veritabanından okur, "
             "modelle tahmin yapar ve sonucu **prediction_log** tablosuna yazar.")

    lap_number = st.select_slider(
        "Tur", options=laps["lap_number"].tolist(),
        value=int(laps["lap_number"].iloc[len(laps) // 3]),
    )
    if not st.button("Tahmin et ve veritabanına kaydet", type="primary"):
        return

    features = load_lap_features(session_key, driver_number, lap_number)
    if features.empty:
        st.error("Bu tur için girdi bulunamadı (temizlik adımında elenmiş olabilir).")
        return

    probability = float(bundle["model"].predict_proba(
        features[bundle["features"]])[:, 1][0])
    warning = int(probability >= bundle["threshold"])
    log_id = write_prediction_log(bundle["run_id"], session_key, driver_number,
                                  lap_number, probability, warning)

    message = (f"Tur {lap_number}: önümüzdeki 3 turda pit olasılığı "
               f"**%{probability * 100:.1f}**")
    if warning:
        st.warning(message + " → PIT UYARISI")
    else:
        st.success(message + " → uyarı yok")
    st.caption(f"prediction_log tablosuna kaydedildi (log_id = {log_id}). "
               f"Gerçekte: {'pit vardı' if features['pit_next_3'].iloc[0] else 'pit yoktu'}.")

    with st.expander("Modelin gördüğü girdiler (pit_features'tan okundu)"):
        st.dataframe(features[bundle["features"]], hide_index=True)


def show_recent_logs():
    st.subheader("Son kaydedilen tahminler (prediction_log'dan okundu)")
    logs = load_recent_logs()
    if logs.empty:
        st.info("Henüz canlı tahmin yok. Yukarıdan bir tur seçip butona bas.")
        return
    st.dataframe(logs, hide_index=True, width="stretch")


# ---------------------------------------------------------------------
# Sayfa
# ---------------------------------------------------------------------

def main():
    st.set_page_config(page_title="F1 Pit Tahmini", layout="wide")
    st.title("F1 Pit Tahmini")
    st.write("Soru: **Bu pilot önümüzdeki 3 tur içinde pite girer mi?**")

    if not MODEL_PATH.exists():
        st.error("Model dosyası yok. Önce `.venv/bin/python train_model.py` çalıştır.")
        return

    bundle = load_model_bundle()
    run = load_run(bundle["run_id"]).iloc[0]
    show_run_summary(run)

    races = load_races(bundle["run_id"])
    race_labels = {
        row.session_key: f"{row.date_start:%d.%m.%Y} · {row.country_name} ({row.location})"
        for row in races.itertuples()
    }
    session_key = st.sidebar.selectbox(
        "2025 yarışı", options=list(race_labels), format_func=race_labels.get,
    )

    drivers = load_drivers(bundle["run_id"], session_key)
    driver_labels = {
        row.driver_number: f"{row.name_acronym} · {row.full_name} ({row.team_name})"
        for row in drivers.itertuples()
    }
    driver_number = st.sidebar.selectbox(
        "Pilot", options=list(driver_labels), format_func=driver_labels.get,
    )

    laps = load_lap_predictions(bundle["run_id"], session_key, driver_number)
    pit_laps = load_pit_laps(session_key, driver_number)

    st.subheader(driver_labels[driver_number])
    st.altair_chart(probability_chart(laps, pit_laps, bundle["threshold"]),
                    width="stretch")
    st.caption("Mavi çizgi: modelin pit olasılığı · turuncu kesikli: uyarı eşiği · "
               "kırmızı dikey: gerçek pit turu. Kaynak: predictions + pit_stops tabloları.")

    show_live_prediction(bundle, session_key, driver_number, laps)
    show_recent_logs()


main()
