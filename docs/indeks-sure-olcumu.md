# İndeks ve süre ölçümü (rapor için)

Ölçüm tarihi: 11 Aralık 2026 · PostgreSQL 17, yerel kurulum (macOS, tek makine)
Sorgu: `SELECT * FROM public.pit_features;` (70.592 satır, 5 görünümlük zincir)
Yöntem: `EXPLAIN ANALYZE`, her senaryo 3–5 kez çalıştırıldı, ortanca (median) alındı.

| # | Senaryo | Execution Time | Not |
|---|---|---:|---|
| 1 | Şu anki yapı (yalnızca PK indeksleri) | 442 ms | |
| 2 | İndeksler kapalı (`enable_indexscan/bitmapscan/indexonlyscan = off`) | 19.563 ms | PK indeksleri ~44 kat hızlandırıyor |
| 3 | + `pit_stops (session_key, lap_number)` indeksi | 401 ms | %9 daha hızlı; indeks kalıcı olarak eklendi |
| 4 | Materialized view'den okuma | 3,6 ms | Oluşturma 538 ms, 8,7 MB yer; deneyden sonra silindi |

## Yorum

- **En büyük etki PK seçiminden geliyor.** `pit_stops` PK'sı `(session_key, driver_number, lap_number, pit_at)` sırasıyla tanımlı. Etiket (`pit_next_3`) ve `pits_done` alt sorguları tam bu sırayla arama yaptığı için PostgreSQL her tur için tabloyu taramak yerine indeksten okuyor.
- **Ek indeks**, `pit_wave` sorusu (`session_key` + `lap_number`) için. PK'da araya `driver_number` girdiği için bu soruya tam uymuyordu.
- **Materialized view** okumayı ~110 kat hızlandırıyor, ama veri değişince `REFRESH MATERIALIZED VIEW` gerekiyor ve ek disk alanı kullanıyor. Veri seti küçük (18 MB) ve 0,4 saniye eğitim için yeterli olduğu için kullanılmadı. Veri büyürse ya da demo ekranı sık sorgu atarsa ilk tercih bu olur.
