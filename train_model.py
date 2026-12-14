import pandas as pd
from pathlib import Path
import joblib
import psycopg
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score, classification_report, confusion_matrix,
    f1_score, precision_score, recall_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from load_races import DB_CONNECTION


# 1. SQL'de hazırladığımız eğitim verisini PostgreSQL'den oku.
sql = """
    SELECT session_key, sezon, compound, tyre_age, laps_remaining,
           pits_done, pit_wave, pace_delta, pit_next_3
    FROM public.pit_features
    WHERE veri_kumesi = 'egitim'
"""

with psycopg.connect(DB_CONNECTION) as connection: # PostgreSQL bağlantısını açar, connection bizim verdiğimiz bir isim
    with connection.cursor() as cursor: # bu bağlantı üzerinden sorgu gönderecek ve sorgu okuyacak bir araç hazırla bunun adı cursor olsun
        cursor.execute(sql) #Sorgunun çalıştığı satır budur
        columns = [column.name for column in cursor.description] # sonuçtaki her sütunun adını alır
        data = pd.DataFrame(cursor.fetchall(), columns=columns) # dönen bütün satırları alır ve 'data' adlı tabloya koyar

print("Veritabanından okunan eğitim verisi:")
print(data.groupby("sezon").agg(
    yaris=("session_key", "nunique"),
    tur=("pit_next_3", "size"),
    pozitif_tur=("pit_next_3", "sum"),
))

# 2. İlk denemede 2023'ten öğren, 2024 üzerinde kendini kontrol et.
features = ["compound", "tyre_age", "laps_remaining", "pits_done", "pit_wave", "pace_delta"]
target = "pit_next_3"

train = data.loc[data["sezon"] == 2023]
validation = data.loc[data["sezon"] == 2024]

# 3. Sayısal sütunları benzer ölçeğe getir.
# SOFT, MEDIUM, HARD gibi lastik türlerini ayrı 0/1 sütunlarına çevir.
preprocess = ColumnTransformer([
    ("sayisal", StandardScaler(),
     ["tyre_age", "laps_remaining", "pits_done", "pit_wave", "pace_delta"]),
    ("kategorik", OneHotEncoder(handle_unknown="ignore"), ["compound"]),
])

model = Pipeline([
    ("hazirlik", preprocess),
    ("tahmin", LogisticRegression(max_iter=1000)),
])

# 4. Modeli eğit ve 2024 turları için pit olasılıklarını hesapla.
model.fit(train[features], train[target])
probabilities = model.predict_proba(validation[features])[:, 1]

# İlk denemede olasılık %50 veya üzerindeyse "pit var" de.
karar_esigi = 0.15
predictions = (probabilities >= karar_esigi).astype(int)

# 5. Tahminleri 2024'te gerçekte olanlarla karşılaştır.
actual = validation[target]
print("\n2024 doğrulama sonuçları:")
print(classification_report(
    actual, predictions,
    labels=[0, 1],
    target_names=["Pit yok", "Pit var"],
    digits=3,
    zero_division=0,
))

# 6. Aynı 2024 olasılıklarını farklı uyarı eşiklerinde karşılaştır.
esikler = [0.50, 0.40, 0.30, 0.25, 0.20, 0.15, 0.10, 0.05]
sonuclar = []

for esik in esikler:
    tahmin = (probabilities >= esik).astype(int)

    tn, fp, fn, tp = confusion_matrix(
        actual, tahmin, labels=[0, 1]
    ).ravel()

    uyari_sayisi = tp + fp
    pozitif_tur_sayisi = tp + fn

    precision = tp / uyari_sayisi if uyari_sayisi else 0.0
    recall = tp / pozitif_tur_sayisi if pozitif_tur_sayisi else 0.0

    sonuclar.append({
        "esik_%": round(esik * 100),
        "dogru_uyari": tp,
        "yanlis_alarm": fp,
        "kacirilan_tur": fn,
        "precision_%": round(precision * 100, 1),
        "recall_%": round(recall * 100, 1),
    })

# 7. Son modeli 2023 ve 2024'ün tamamıyla eğit.
# data, dosyanın başında 'egitim' kümesinden okuduğumuz iki sezonu içeriyor.
final_train = data.loc[data["sezon"].isin([2023, 2024])]
model.fit(final_train[features], final_train[target])

# 8. 2025 test verisini PostgreSQL'den oku.
test_sql = """
            SELECT session_key, driver_number, lap_number, compound, tyre_age,
           laps_remaining, pits_done, pit_wave, pace_delta, pit_next_3
    FROM public.pit_features
    WHERE veri_kumesi = 'test' AND sezon = 2025
"""

with psycopg.connect(DB_CONNECTION) as connection:
    with connection.cursor() as cursor:
        cursor.execute(test_sql)
        test_columns = [column.name for column in cursor.description]
        test = pd.DataFrame(cursor.fetchall(), columns=test_columns)

print("\nSon eğitim ve test verisi")
print(f"Eğitim (2023–2024): {final_train['session_key'].nunique()} yarış, "
      f"{len(final_train)} pilot-tur")
print(f"Test (2025): {test['session_key'].nunique()} yarış, "
      f"{len(test)} pilot-tur")

# 9. Her 2025 turu için pit olasılığını ve uyarı kararını hesapla.
test_probabilities = model.predict_proba(test[features])[:, 1]
test_predictions = (test_probabilities >= karar_esigi).astype(int)

# 10. Tahminleri 2025'in gerçek etiketleriyle karşılaştır.
test_actual = test[target]

print(f"\n2025 test sonuçları (karar eşiği %{karar_esigi * 100:.0f})")
print(classification_report(
    test_actual,
    test_predictions,
    labels=[0, 1],
    target_names=["Pit yok", "Pit var"],
    digits=3,
    zero_division=0,
))

tn, fp, fn, tp = confusion_matrix(
    test_actual, test_predictions, labels=[0, 1]
).ravel()

print(f"Doğru pit uyarısı: {tp}")
print(f"Yanlış pit uyarısı: {fp}")
print(f"Kaçırılan pit etiketli tur: {fn}")
print(f"Doğru 'pit yok' tahmini: {tn}")
print(f"2025'te pit etiketli turların oranı: {test_actual.mean():.3f}")
print(f"2025 ortalama kesinlik (AP): "
      f"{average_precision_score(test_actual, test_probabilities):.3f}")

tablo = pd.DataFrame(sonuclar)

# İlk satır %50 eşiği. Her eşiğin bu başlangıca göre farkını göster.
tablo["ek_dogru_uyari"] = tablo["dogru_uyari"] - tablo.loc[0, "dogru_uyari"]
tablo["ek_yanlis_alarm"] = tablo["yanlis_alarm"] - tablo.loc[0, "yanlis_alarm"]

print("\n2024 doğrulama verisinde eşik karşılaştırması")
print(tablo.to_string(index=False))

tn, fp, fn, tp = confusion_matrix(actual, predictions, labels=[0, 1]).ravel()
print(f"Doğru pit uyarısı: {tp}")
print(f"Yanlış pit uyarısı: {fp}")
print(f"Kaçırılan pit etiketli tur: {fn}")
print(f"Doğru 'pit yok' tahmini: {tn}")

print(f"\n2024'te pit etiketli turların oranı: {actual.mean():.3f}")
print(f"Modelin ortalama kesinliği (AP): {average_precision_score(actual, probabilities):.3f}")

# 11. Model çıktısını veritabanına geri yaz.
with psycopg.connect(DB_CONNECTION) as connection:
    with connection.cursor() as cursor:
        # Bu çalıştırmanın bilgilerini kaydet ve verilen run_id'yi al.
        cursor.execute("""
            INSERT INTO public.model_runs (
                model_name, features, train_seasons, test_season, threshold,
                test_precision, test_recall, test_f1, test_ap
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING run_id
        """, (
            "logistic_regression",
            ", ".join(features),
            "2023-2024",
            2025,
            karar_esigi,
            float(precision_score(test_actual, test_predictions)),
            float(recall_score(test_actual, test_predictions)),
            float(f1_score(test_actual, test_predictions)),
            float(average_precision_score(test_actual, test_probabilities)),
        ))
        run_id = cursor.fetchone()[0]

        # Her 2025 turu için bir tahmin satırı hazırla.
        rows = [
            (run_id, int(session), int(driver), int(lap), float(prob), int(warning))
            for session, driver, lap, prob, warning in zip(
                test["session_key"], test["driver_number"], test["lap_number"],
                test_probabilities, test_predictions,
            )
        ]

        cursor.executemany("""
            INSERT INTO public.predictions (
                run_id, session_key, driver_number, lap_number,
                pit_probability, pit_warning
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """, rows)

print(f"\nVeritabanına yazıldı: run_id={run_id}, {len(rows)} tahmin")

# 12. Modeli demo ekranı (app.py) için dosyaya kaydet.
MODEL_DIR = Path(__file__).parent / "models"
MODEL_DIR.mkdir(exist_ok=True)
joblib.dump(
    {
        "model": model,
        "run_id": run_id,
        "features": features,
        "threshold": karar_esigi,
    },
    MODEL_DIR / "pit_model.joblib",
)
print(f"Model kaydedildi: models/pit_model.joblib (run_id={run_id})")