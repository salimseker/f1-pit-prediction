-- =====================================================================
-- F1 Pit Tahmini · f1_pit veritabanı şeması
-- CMP307 Database Management Systems · Final projesi
--
-- Bu dosya boş bir veritabanında bütün tabloları ve görünümleri kurar.
-- Kurulum:
--   createdb -h localhost f1_pit
--   psql -h localhost -d f1_pit -v ON_ERROR_STOP=1 -f schema.sql
--
-- Sonra veriyi şu sırayla yükle (FK'lar ebeveyn satırı önce ister):
--   1. load_race_info.py     → races, race_drivers
--   2. load_races.py         → laps, pit_stops, stints
--   3. load_race_control.py  → race_control
--   4. train_model.py        → model_runs, predictions
--
-- Dosya tekrar çalıştırılabilir: IF NOT EXISTS ve CREATE OR REPLACE
-- mevcut nesneleri bozmaz.
-- =====================================================================


-- ---------------------------------------------------------------------
-- 1. TABLOLAR (ebeveynden çocuğa doğru)
-- ---------------------------------------------------------------------

-- Bir satır = bir yarış. Ağacın kökü.
CREATE TABLE IF NOT EXISTS public.races (
    session_key        INTEGER     PRIMARY KEY,
    meeting_key        INTEGER     NOT NULL,
    year               INTEGER     NOT NULL,
    country_name       TEXT        NOT NULL,
    location           TEXT        NOT NULL,
    circuit_short_name TEXT        NOT NULL,
    date_start         TIMESTAMPTZ NOT NULL,
    total_laps         INTEGER      -- en büyük tur numarasından hesaplanır
);

-- Bir satır = bir pilotun bir yarışa katılımı.
CREATE TABLE IF NOT EXISTS public.race_drivers (
    session_key   INTEGER NOT NULL,
    driver_number INTEGER NOT NULL,
    name_acronym  TEXT    NOT NULL,
    full_name     TEXT    NOT NULL,
    team_name     TEXT,
    PRIMARY KEY (session_key, driver_number),
    CONSTRAINT race_drivers_session_key_fkey
        FOREIGN KEY (session_key) REFERENCES public.races (session_key)
);

-- Bir satır = bir pilotun bir yarıştaki bir turu.
CREATE TABLE IF NOT EXISTS public.laps (
    session_key   INTEGER NOT NULL,
    driver_number INTEGER NOT NULL,
    lap_number    INTEGER NOT NULL,
    lap_duration  DOUBLE PRECISION,   -- saniye; kaynakta eksik olabilir
    PRIMARY KEY (session_key, driver_number, lap_number),
    CONSTRAINT laps_race_driver_fk
        FOREIGN KEY (session_key, driver_number)
        REFERENCES public.race_drivers (session_key, driver_number)
);

-- Bir satır = bir pit girişi.
CREATE TABLE IF NOT EXISTS public.pit_stops (
    session_key   INTEGER     NOT NULL,
    driver_number INTEGER     NOT NULL,
    lap_number    INTEGER     NOT NULL,
    pit_at        TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (session_key, driver_number, lap_number, pit_at),
    CONSTRAINT pit_stops_race_driver_fk
        FOREIGN KEY (session_key, driver_number)
        REFERENCES public.race_drivers (session_key, driver_number)
);

-- Bir satır = bir lastik setiyle geçirilen tur aralığı.
CREATE TABLE IF NOT EXISTS public.stints (
    session_key       INTEGER NOT NULL,
    driver_number     INTEGER NOT NULL,
    stint_number      INTEGER NOT NULL,
    lap_start         INTEGER,
    lap_end           INTEGER,
    compound          TEXT,      -- SOFT, MEDIUM, HARD, INTERMEDIATE, WET
    tyre_age_at_start INTEGER,   -- set takıldığında kaç turluktu
    PRIMARY KEY (session_key, driver_number, stint_number),
    CONSTRAINT stints_race_driver_fk
        FOREIGN KEY (session_key, driver_number)
        REFERENCES public.race_drivers (session_key, driver_number)
);

-- Bir satır = yarış direktörünün bir mesajı (bayrak, güvenlik aracı...).
CREATE TABLE IF NOT EXISTS public.race_control (
    message_id    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_key   INTEGER     NOT NULL,
    message_at    TIMESTAMPTZ NOT NULL,
    lap_number    INTEGER,
    category      TEXT        NOT NULL,
    flag          TEXT,
    scope         TEXT,
    driver_number INTEGER,
    message       TEXT        NOT NULL,
    CONSTRAINT race_control_session_key_message_at_message_key
        UNIQUE (session_key, message_at, message),
    CONSTRAINT race_control_session_key_fkey
        FOREIGN KEY (session_key) REFERENCES public.races (session_key)
);


-- Bir satır = modelin bir çalıştırılışı (ayarlar ve 2025 test sonuçları).
-- train_model.py her çalıştığında bir satır ekler.
CREATE TABLE IF NOT EXISTS public.model_runs (
    run_id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    model_name     TEXT             NOT NULL,
    features       TEXT             NOT NULL,
    train_seasons  TEXT             NOT NULL,
    test_season    INTEGER          NOT NULL,
    threshold      DOUBLE PRECISION NOT NULL,
    test_precision DOUBLE PRECISION,
    test_recall    DOUBLE PRECISION,
    test_f1        DOUBLE PRECISION,
    test_ap        DOUBLE PRECISION,
    created_at     TIMESTAMPTZ      NOT NULL DEFAULT now()
);

-- Bir satır = bir çalıştırmada bir tur için yapılan tahmin.
-- Gerçek sonuç (pit_next_3) burada tutulmaz; pit_features ile JOIN edilir.
CREATE TABLE IF NOT EXISTS public.predictions (
    run_id          INTEGER          NOT NULL,
    session_key     INTEGER          NOT NULL,
    driver_number   INTEGER          NOT NULL,
    lap_number      INTEGER          NOT NULL,
    pit_probability DOUBLE PRECISION NOT NULL
        CHECK (pit_probability BETWEEN 0 AND 1),
    pit_warning     INTEGER          NOT NULL
        CHECK (pit_warning IN (0, 1)),
    PRIMARY KEY (run_id, session_key, driver_number, lap_number),
    CONSTRAINT predictions_run_fk
        FOREIGN KEY (run_id) REFERENCES public.model_runs (run_id)
        ON DELETE CASCADE,
    CONSTRAINT predictions_lap_fk
        FOREIGN KEY (session_key, driver_number, lap_number)
        REFERENCES public.laps (session_key, driver_number, lap_number)
);


-- Bir satır = demo ekranında kullanıcının istediği bir canlı tahmin.
-- app.py "Tahmin et" butonuyla bu tabloya yazar.
CREATE TABLE IF NOT EXISTS public.prediction_log (
    log_id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id          INTEGER          NOT NULL,
    session_key     INTEGER          NOT NULL,
    driver_number   INTEGER          NOT NULL,
    lap_number      INTEGER          NOT NULL,
    pit_probability DOUBLE PRECISION NOT NULL
        CHECK (pit_probability BETWEEN 0 AND 1),
    pit_warning     INTEGER          NOT NULL
        CHECK (pit_warning IN (0, 1)),
    requested_at    TIMESTAMPTZ      NOT NULL DEFAULT now(),
    CONSTRAINT prediction_log_run_fk
        FOREIGN KEY (run_id) REFERENCES public.model_runs (run_id)
        ON DELETE CASCADE,
    CONSTRAINT prediction_log_lap_fk
        FOREIGN KEY (session_key, driver_number, lap_number)
        REFERENCES public.laps (session_key, driver_number, lap_number)
);

-- Ek indeks: pit_features içindeki pit_wave "bu yarışta bu turda kaç pit?"
-- diye sorar (session_key + lap_number). PK'da araya driver_number girdiği
-- için bu soruya tam uymaz. Ölçüm: pit_features 442 ms → 401 ms.
-- (PK indeksleri olmadan aynı sorgu 19,6 sn sürüyor.)
CREATE INDEX IF NOT EXISTS pit_stops_session_lap_idx
    ON public.pit_stops (session_key, lap_number);


-- ---------------------------------------------------------------------
-- 2. GÖRÜNÜMLER (her biri bir öncekinin üstüne kurulur)
-- ---------------------------------------------------------------------

-- Etiket: bu turdan sonraki 3 tur içinde pit var mı? (1 / 0)
CREATE OR REPLACE VIEW public.laps_with_pit_label AS
SELECT
    l.session_key,
    l.driver_number,
    l.lap_number,
    l.lap_duration,
    CASE WHEN EXISTS (
        SELECT 1
        FROM public.pit_stops AS p
        WHERE p.session_key = l.session_key
          AND p.driver_number = l.driver_number
          AND p.lap_number BETWEEN l.lap_number + 1 AND l.lap_number + 3
    ) THEN 1 ELSE 0 END AS pit_next_3
FROM public.laps AS l;

-- Lastik bilgisi: tur, kullanılan lastik setinin aralığına düşer.
CREATE OR REPLACE VIEW public.pit_training_data AS
SELECT
    l.session_key,
    l.driver_number,
    l.lap_number,
    l.lap_duration,
    s.compound,
    s.tyre_age_at_start + (l.lap_number - s.lap_start + 1) AS tyre_age,
    l.pit_next_3
FROM public.laps_with_pit_label AS l
LEFT JOIN public.stints AS s
    ON s.session_key = l.session_key
   AND s.driver_number = l.driver_number
   AND l.lap_number BETWEEN s.lap_start AND s.lap_end;

-- Temizlik: çift eşleşen turlar ve lastik bilgisi eksik olanlar elenir.
CREATE OR REPLACE VIEW public.pit_training_clean AS
WITH counted_laps AS (
    SELECT
        t.*,
        COUNT(*) OVER (
            PARTITION BY session_key, driver_number, lap_number
        ) AS match_count
    FROM public.pit_training_data AS t
)
SELECT
    session_key,
    driver_number,
    lap_number,
    lap_duration,
    compound,
    tyre_age,
    pit_next_3
FROM counted_laps
WHERE match_count = 1
  AND compound IS NOT NULL
  AND compound <> 'UNKNOWN'
  AND tyre_age IS NOT NULL;

-- Ayrım: 2023–2024 eğitim, 2025 test. Kalan tur ve pist eklenir.
CREATE OR REPLACE VIEW public.pit_training_split AS
SELECT
    t.session_key,
    t.driver_number,
    t.lap_number,
    t.lap_duration,
    t.compound,
    t.tyre_age,
    t.pit_next_3,
    r.year AS sezon,
    CASE
        WHEN r.year IN (2023, 2024) THEN 'egitim'
        WHEN r.year = 2025 THEN 'test'
        ELSE 'kontrol'
    END AS veri_kumesi,
    r.total_laps - t.lap_number AS laps_remaining,
    r.circuit_short_name AS circuit
FROM public.pit_training_clean AS t
LEFT JOIN public.races AS r
    ON r.session_key = t.session_key;

-- Model girdileri: önceki pit sayısı, pit dalgası, tempo düşüşü.
-- train_model.py bu görünümden okur.
CREATE OR REPLACE VIEW public.pit_features AS
WITH lap_pace AS (
    SELECT
        session_key,
        driver_number,
        lap_number,
        lap_duration - AVG(lap_duration) OVER (
            PARTITION BY session_key, driver_number
            ORDER BY lap_number
            ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING
        ) AS pace_delta,
        COUNT(lap_duration) OVER (
            PARTITION BY session_key, driver_number
            ORDER BY lap_number
            ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING
        ) AS onceki_tur_sayisi
    FROM public.laps
)
SELECT
    t.*,
    (
        SELECT COUNT(*)
        FROM public.pit_stops AS p
        WHERE p.session_key = t.session_key
          AND p.driver_number = t.driver_number
          AND p.lap_number <= t.lap_number
    ) AS pits_done,
    (
        SELECT COUNT(*)
        FROM public.pit_stops AS p
        WHERE p.session_key = t.session_key
          AND p.lap_number = t.lap_number
    ) AS pit_wave,
    CASE
        WHEN lp.onceki_tur_sayisi >= 3 AND lp.pace_delta IS NOT NULL
        THEN LEAST(GREATEST(lp.pace_delta, -5), 10)
        ELSE 0
    END AS pace_delta
FROM public.pit_training_split AS t
LEFT JOIN lap_pace AS lp
    ON lp.session_key = t.session_key
   AND lp.driver_number = t.driver_number
   AND lp.lap_number = t.lap_number;
