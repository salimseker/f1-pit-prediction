"""Farklı girdi kümelerini ve bir alternatif algoritmayı karşılaştırır.

Veritabanından yalnızca okur, hiçbir tabloya yazmaz. Rapordaki Tablo 9'un kaynağıdır.
Çalıştırma: .venv/bin/python compare_features.py
"""
import pandas as pd
import psycopg
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from load_races import DB_CONNECTION

THRESHOLD = 0.15
TARGET = "pit_next_3"
TYRE = ["tyre_age"]
FINAL = ["tyre_age", "laps_remaining", "pits_done", "pit_wave", "pace_delta"]

# sc_deployed: o turda güvenlik aracı (veya sanal güvenlik aracı) ilan edildi mi?
SQL = """
    SELECT f.*, (EXISTS (
        SELECT 1 FROM public.race_control AS rc
        WHERE rc.session_key = f.session_key
          AND rc.lap_number = f.lap_number
          AND (rc.message ILIKE '%SAFETY CAR DEPLOYED%'
               OR rc.message ILIKE '%VSC DEPLOYED%')
    ))::int AS sc_deployed
    FROM public.pit_features AS f
"""

# (ad, sayısal girdiler, kategorik girdiler, algoritma)
EXPERIMENTS = [
    ("Lastik türü + lastik yaşı", TYRE, ["compound"], "logistic"),
    ("+ laps_remaining", FINAL[:2], ["compound"], "logistic"),
    ("+ pits_done", FINAL[:3], ["compound"], "logistic"),
    ("+ pit_wave", FINAL[:4], ["compound"], "logistic"),
    ("+ pace_delta (son model)", FINAL, ["compound"], "logistic"),
    ("Son model + circuit", FINAL, ["compound", "circuit"], "logistic"),
    ("Son model + sc_deployed", FINAL + ["sc_deployed"], ["compound"], "logistic"),
    ("Aynı girdiler, gradient boosting", FINAL, ["compound"], "boosting"),
]


def read_features():
    with psycopg.connect(DB_CONNECTION) as connection:
        cursor = connection.execute(SQL)
        columns = [column.name for column in cursor.description]
        data = pd.DataFrame(cursor.fetchall(), columns=columns)
    numeric = FINAL + ["sc_deployed"]
    return data.astype({name: float for name in numeric})


def build_model(numeric, categorical, algorithm):
    estimator = (HistGradientBoostingClassifier(random_state=42)
                 if algorithm == "boosting" else LogisticRegression(max_iter=1000))
    preprocess = ColumnTransformer([
        ("sayisal", StandardScaler(), numeric),
        ("kategorik", OneHotEncoder(handle_unknown="ignore", sparse_output=False),
         categorical),
    ])
    return Pipeline([("hazirlik", preprocess), ("tahmin", estimator)])


def score(train, test, numeric, categorical, algorithm):
    features = numeric + categorical
    model = build_model(numeric, categorical, algorithm)
    model.fit(train[features], train[TARGET])
    probabilities = model.predict_proba(test[features])[:, 1]
    return (f1_score(test[TARGET], probabilities >= THRESHOLD),
            average_precision_score(test[TARGET], probabilities))


def main():
    data = read_features()
    season = {year: data[data["sezon"] == year] for year in (2023, 2024, 2025)}
    both = data[data["sezon"].isin([2023, 2024])]

    rows = []
    for name, *setup in EXPERIMENTS:
        validation = score(season[2023], season[2024], *setup)
        test = score(both, season[2025], *setup)
        rows.append([name, *validation, *test])

    table = pd.DataFrame(rows, columns=["deneme", "2024_F1", "2024_AP",
                                        "2025_F1", "2025_AP"])
    print(table.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
