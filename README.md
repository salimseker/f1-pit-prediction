# F1 Pit Stop Prediction with PostgreSQL

CMP307 Database Management Systems · Final project

The project predicts: **Will this Formula 1 driver make a pit stop within the next 3 laps?**

Race data comes from the [OpenF1 API](https://openf1.org) and is stored in PostgreSQL. A logistic regression model reads its training data directly from the database. Its predictions are then written back to the database, so data flows both ways between the database and the model. A Streamlit dashboard shows the results and logs new predictions.

![System architecture](docs/architecture.png)

The diagram source is [docs/architecture.svg](docs/architecture.svg).

## Results (test season 2025)

| Precision | Recall | F1 | Average precision |
|---|---|---|---|
| 0.221 | 0.547 | 0.315 | 0.254 |

The model is trained on 2023–2024 and tested on 2025. The decision threshold of 0.15 was chosen on the 2024 validation season.

## Database

| Table | Content |
|---|---|
| `races` | One row per race (season, circuit, total laps) |
| `race_drivers` | Drivers in each race |
| `laps` | Lap times |
| `pit_stops` | Pit stops |
| `stints` | Tyre compound and tyre age per stint |
| `race_control` | Flag and safety car messages |
| `model_runs` | One row per training run, with its test metrics |
| `predictions` | The pit probability for every test lap of a run |
| `prediction_log` | Predictions requested from the dashboard |

The tables are linked by composite foreign keys: `races → race_drivers → laps / pit_stops / stints`. A chain of views (`laps_with_pit_label → … → pit_features`) builds the label and the model inputs in SQL.

Index timing measurements are in [docs/indeks-sure-olcumu.md](docs/indeks-sure-olcumu.md).

## Setup

Requirements: PostgreSQL 17 and Python 3.13. Tested on macOS with Homebrew PostgreSQL.

1. Create the database and the schema:

   ```bash
   createdb -h localhost f1_pit
   psql -h localhost -d f1_pit -v ON_ERROR_STOP=1 -f schema.sql
   ```

2. Install the Python packages:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Optional: set the connection string. The default is `host=localhost dbname=f1_pit`, using your operating-system user.

   ```bash
   export F1_PIT_DB="host=localhost dbname=f1_pit user=postgres"
   ```

4. Load the data in this order, because the foreign keys need parent rows first. Loading takes about 14 minutes, since the API is called slowly on purpose.

   ```bash
   python load_race_info.py      # races, race_drivers
   python load_races.py          # laps, pit_stops, stints
   python load_race_control.py   # race_control
   ```

5. Fill in the race length, which the API does not provide. Without this step `laps_remaining` is empty and training stops with an error.

   ```bash
   psql -h localhost -d f1_pit -c "
   UPDATE public.races AS r
   SET total_laps = (SELECT MAX(l.lap_number) FROM public.laps AS l
                     WHERE l.session_key = r.session_key);"
   ```

6. Train the model. This writes `model_runs` and `predictions`, and saves `models/pit_model.joblib`.

   ```bash
   python train_model.py
   ```

7. Start the dashboard:

   ```bash
   streamlit run app.py --server.address localhost
   ```

## Files

| File | Purpose |
|---|---|
| `schema.sql` | All tables, the index and the views |
| `load_race_info.py` | Loads races and drivers |
| `load_races.py` | Loads laps, pit stops and stints |
| `load_race_control.py` | Loads race control messages |
| `train_model.py` | Trains the model, tests it and writes the results to the database |
| `compare_features.py` | Compares input sets and gradient boosting; only reads from the database |
| `app.py` | Streamlit dashboard |
