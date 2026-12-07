"""Zentrale Erfassung der 6/12/24-h-Messpunkte (von der geplanten Aufgabe 'Performance-Auswertung' genutzt).

Aufruf: python analytics/tools/erfassen.py metricool_rows.json [jetzt_utc_iso]
metricool_rows.json = die 'rows' aus Metricool getAnalyticsDataByMetrics mit den Metriken
["TKPO02","TKPO03","TKPO05","TKPO06","TKPO07","TKPO08","TKPO09","TKPO10","TKPO13","TKPO15","TKPO16","TKPO14"].
- Neue Videos werden angelegt (Metadaten aus analytics/production_log.json, Zuordnung über Zeitpunkt ±60 min und Länge ±3 s).
- Für jede Marke 6/12/24 h, die erreicht und noch nicht gemessen ist, wird EIN Messpunkt angehängt (nie überschrieben),
  mit tatsächlichem Alter; Abweichung > 1,5 h => 'verspaetet'. Videos, die beim ersten Sehen älter als 30 h sind, bekommen
  keine nachträglichen Marken (nur 'historisch').
- Ausgabe (stdout, JSON): Liste der neu erfassten Messpunkte mit Vergleichswerten -> Grundlage der Kurzanalyse.
"""
import json, os, sys, statistics as st
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB = os.path.join(ROOT, "analytics", "video_performance.json")
LOG = os.path.join(ROOT, "analytics", "production_log.json")
MARKEN = (6, 12, 24)


def zahl(x):
    try:
        return None if x is None or x == "" else float(x)
    except ValueError:
        return None


def main(rows_pfad, jetzt=None):
    jetzt = datetime.fromisoformat(jetzt) if jetzt else datetime.now(timezone.utc)
    rows = json.load(open(rows_pfad, encoding="utf-8"))
    rows = rows.get("rows", rows) if isinstance(rows, dict) else rows
    db = json.load(open(DB, encoding="utf-8"))
    log = json.load(open(LOG, encoding="utf-8"))["produktionen"] if os.path.exists(LOG) else []
    idx = {v["video_id"]: v for v in db["videos"]}
    neu = []
    for r in rows:
        ts, url, desc, dur, views, likes, com, sh = r[:8]
        full, avg, fy = (r[8:11] + [None] * 3)[:3]
        total = r[11] if len(r) > 11 else None
        vid = url.split("/video/")[1].split("?")[0]
        pub = datetime.strptime(ts, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        alter = (jetzt - pub).total_seconds() / 3600
        v = idx.get(vid)
        if not v:
            v = {"video_id": vid, "thema": (desc or "")[:60], "veroeffentlicht_utc": pub.isoformat(), "laenge_s": int(zahl(dur) or 0),
                 "quelle": "metricool", "flags": [], "messungen": [], "erkenntnisse": [], "erstmals_gesehen_alter_h": round(alter, 1)}
            for p in log:
                try:
                    gp = datetime.fromisoformat(p["geplant_utc"])
                except Exception:
                    continue
                if abs((gp - pub).total_seconds()) <= 3600 and abs((p.get("laenge_s") or 0) - v["laenge_s"]) <= 3:
                    for k in ("name", "thema", "stimme", "sprechtempo", "hook_typ", "szenen", "szenen_laenge_avg_s", "animationen",
                              "musikstil", "cover_typ", "produktionsversion", "qualitaetsindex", "experiment", "titel"):
                        if k in p:
                            v[k] = p[k]
                    break
            v.setdefault("reichweite", {"organisch": "unbekannt", "bezahlt": "nein_bekannt"})
            db["videos"].append(v)
            idx[vid] = v
        gemessen = {str(m["marke"]) for m in v["messungen"]}
        for mk in MARKEN:
            if alter < mk or str(mk) in gemessen:
                continue
            if v.get("erstmals_gesehen_alter_h", 0) > 30 or "erstmals_gesehen_alter_h" not in v:
                continue
            # nur die jüngste fällige Marke erfassen (bei Ausfall: kein Rückwärts-Auffüllen mit falschen Werten)
            if any(alter >= m2 for m2 in MARKEN if m2 > mk):
                v["messungen"].append({"marke": mk, "ausgefallen": True, "grund": "Messpunkt verpasst (Lauf ausgefallen oder Video zu spät erkannt)"})
                continue
            m = {"marke": mk, "gemessen": jetzt.isoformat(timespec="minutes"), "alter_h": round(alter, 2),
                 "verspaetet": alter - mk > 1.5, "aufrufe": int(zahl(views) or 0), "likes": int(zahl(likes) or 0),
                 "kommentare": int(zahl(com) or 0), "shares": int(zahl(sh) or 0), "speicherungen": None,
                 "neue_follower": None, "profilaufrufe": None, "anteil_vollstaendig": zahl(full),
                 "wiedergabe_avg_s": zahl(avg), "gesamt_wiedergabe_s": zahl(total), "for_you_anteil": zahl(fy), "einnahmen": None}
            vor = [x for x in v["messungen"] if not x.get("ausgefallen") and isinstance(x.get("marke"), int)]
            if vor:
                p = vor[-1]
                m["veraenderung_seit_" + str(p["marke"]) + "h_pct"] = {k: (round((m[k] - p[k]) / p[k] * 100, 1) if p.get(k) else None)
                                                                       for k in ("aufrufe", "likes", "kommentare", "shares")}
            m["aufrufe_pro_h"] = round(m["aufrufe"] / alter, 1) if alter else None
            v["messungen"].append(m)
            # Vergleich: Median gleicher Marke der letzten 10 organischen Videos
            gl = [x for y in db["videos"] if y is not v and not ({"bezahlt_vermutet", "zu_wenig_aufrufe"} & set(y.get("flags", [])))
                  for x in y["messungen"] if x.get("marke") == mk and not x.get("ausgefallen")][-10:]
            vgl = {"anzahl": len(gl)}
            if gl:
                vgl["median_aufrufe"] = st.median(x["aufrufe"] for x in gl)
                vgl["median_likes_pro_100"] = round(st.median(x["likes"] / x["aufrufe"] * 100 for x in gl if x["aufrufe"]), 2)
            neu.append({"video_id": vid, "thema": v["thema"], "marke_h": mk, "messung": m, "vergleich_gleiche_marke": vgl,
                        "likes_pro_100": round(m["likes"] / m["aufrufe"] * 100, 2) if m["aufrufe"] else None,
                        "produktion": {k: v.get(k) for k in ("name", "stimme", "hook_typ", "szenen", "qualitaetsindex", "experiment")}})
    json.dump(db, open(DB, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"jetzt": jetzt.isoformat(timespec="minutes"), "neu_erfasst": neu}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
