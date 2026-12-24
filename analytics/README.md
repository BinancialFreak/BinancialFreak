# Analytics – zentrale Projektdatenbank
- `SUMMARY.md` – Kurzfassung, jede Sitzung liest nur diese Datei + config/video_standard.json.
- `video_performance.json` – je Video Metadaten + Messpunkte 6/12/24 h (nur anhängen, nie überschreiben).
- `benchmarks.json` – erzeugt von `tools/benchmark.py` (Performance-Index, Bestenlisten).
- `experiments.json` – PDCA-Experimente. `production_log.json` – je produziertem Video ein Eintrag.
- `weekly_reports/` – Wochenberichte (`tools/wochenbericht.py`).
- `tools/erfassen.py` – zentrale 6/12/24-h-Erfassung aus Metricool-Zeilen. `tools/qi_final.py` – endgültiger Qualitätsindex.
Keine Zugangsdaten, keine Zuschauerdaten (Repo ist öffentlich).
- `tools/steuerung.py` – tägliche Messung aus vidIQ, Themen-/Zeitwertung, Vorbilder, Wochenplan (`config/content_plan.json`).
