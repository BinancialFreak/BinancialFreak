"""Performance-Index und internes Benchmarking für Binancial Times.

Aufruf:  python analytics/tools/benchmark.py            -> schreibt analytics/benchmarks.json
Regeln (config/optimization_rules.json -> performance_index):
- Vergleich nur bei gleicher Messmarke (6/12/24 h bzw. 'historisch').
- Vergleichsgruppe = Median der bis zu 10 vorherigen vergleichbaren, organischen Videos (= 100 Punkte).
- Fehlende Kennzahlen zählen nicht als 0: Gewichte werden auf vorhandene Kennzahlen umverteilt
  und die Abdeckung ausgewiesen (< 60 % => 'eingeschraenkt').
- Glättung gegen Median 0 und kleine Zahlen: Verhältnis = (x + e) / (median + e), gedeckelt auf 0..3.
- Bezahlt vermutete Videos und Videos < 50 Aufrufe fließen nicht in Vergleichsgruppen/Bestenlisten ein.
"""
import json, os, statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = lambda *a: os.path.join(ROOT, *a)

GEWICHTE = {"aufrufe": 20, "bindung": 25, "follower_rate": 20, "like_rate": 10,
            "kommentar_rate": 10, "share_rate": 10, "speicher_rate": 5}
EPS = {"aufrufe": 10, "bindung": 0.02, "follower_rate": 0.5, "like_rate": 0.2,
       "kommentar_rate": 0.5, "share_rate": 0.5, "speicher_rate": 0.5}


def kennzahlen(v, m):
    a = m.get("aufrufe") or 0
    k = {"aufrufe": a}
    def rate(feld, je):
        x = m.get(feld)
        return None if x is None or a <= 0 else x / a * je
    k["like_rate"] = rate("likes", 100)
    k["kommentar_rate"] = rate("kommentare", 1000)
    k["share_rate"] = rate("shares", 1000)
    k["speicher_rate"] = rate("speicherungen", 1000)
    k["follower_rate"] = rate("neue_follower", 1000)   # nur wenn je Video zuordenbar
    if m.get("wiedergabe_avg_s") is not None and v.get("laenge_s"):
        k["bindung"] = m["wiedergabe_avg_s"] / v["laenge_s"]
    elif m.get("anteil_vollstaendig") is not None:
        k["bindung"] = m["anteil_vollstaendig"]
    else:
        k["bindung"] = None
    inter = sum((m.get(x) or 0) for x in ("likes", "kommentare", "shares", "speicherungen"))
    k["engagement_rate"] = inter / a * 100 if a else None
    k["aufrufe_pro_h"] = a / m["alter_h"] if m.get("alter_h") else None
    return k


def organisch(v):
    return not ({"bezahlt_vermutet", "zu_wenig_aufrufe"} & set(v.get("flags", [])))


def messung(v, marke):
    for m in v.get("messungen", []):
        if str(m.get("marke")) == str(marke):
            return m
    return None


def index(k, gruppe):
    teile, gew_sum, fehlend = 0.0, 0.0, []
    for name, g in GEWICHTE.items():
        werte = [x[name] for x in gruppe if x.get(name) is not None]
        if k.get(name) is None or len(werte) < 3:
            fehlend.append(name)
            continue
        med = st.median(werte)
        r = min(3.0, max(0.0, (k[name] + EPS[name]) / (med + EPS[name])))
        teile += g * r
        gew_sum += g
    if gew_sum == 0:
        return None, 0, fehlend
    return round(100 * teile / gew_sum, 1), round(gew_sum), fehlend


def main():
    db = json.load(open(P("analytics", "video_performance.json"), encoding="utf-8"))
    vids = sorted(db["videos"], key=lambda v: v["veroeffentlicht_utc"])
    out = {"stand": None, "regeln": __doc__.strip().splitlines()[3:], "marken": {}}
    for marke in ("6", "12", "24", "historisch"):
        rows = []
        for v in vids:
            m = messung(v, marke)
            if m and not m.get("ausgefallen"):
                rows.append((v, m, kennzahlen(v, m)))
        if not rows:
            continue
        ergebnisse, hist = [], []
        for v, m, k in rows:
            gruppe = [x for x in hist][-10:]
            pi, abdeckung, fehlend = index(k, gruppe) if len(gruppe) >= 3 else (None, 0, list(GEWICHTE))
            e = {"video_id": v["video_id"], "thema": v["thema"], "datum": v["veroeffentlicht_utc"][:10],
                 "laenge_s": v.get("laenge_s"), "organisch": organisch(v), "flags": v.get("flags", []),
                 "performance_index": pi, "gewichts_abdeckung_pct": abdeckung, "fehlende_kennzahlen": fehlend,
                 "eingeschraenkt": pi is None or abdeckung < 60 or marke == "historisch",
                 "kennzahlen": {a: (round(b, 3) if isinstance(b, float) else b) for a, b in k.items()},
                 "qualitaetsindex": v.get("qualitaetsindex")}
            ergebnisse.append(e)
            if organisch(v):
                hist.append(k)
        org = [e for e in ergebnisse if e["organisch"]]
        def best(key, n=1):
            xs = [e for e in org if e["kennzahlen"].get(key) is not None]
            xs.sort(key=lambda e: e["kennzahlen"][key], reverse=True)
            return [{"video_id": e["video_id"], "thema": e["thema"], "datum": e["datum"], "wert": round(e["kennzahlen"][key], 2)} for e in xs[:n]]
        mit_pi = sorted([e for e in org if e["performance_index"] is not None], key=lambda e: e["performance_index"], reverse=True)
        letzte10 = [e["kennzahlen"]["aufrufe"] for e in org][-10:]
        letzte30 = [e["kennzahlen"]["aufrufe"] for e in org][-30:]
        mq = [e for e in org if e.get("qualitaetsindex") is not None]
        out["marken"][marke] = {
            "anzahl_videos": len(ergebnisse), "anzahl_organisch": len(org),
            "median_aufrufe_letzte10": st.median(letzte10) if letzte10 else None,
            "median_aufrufe_letzte30": st.median(letzte30) if letzte30 else None,
            "median_like_rate_letzte10": round(st.median(lr), 2) if (lr := [e["kennzahlen"]["like_rate"] for e in org[-10:] if e["kennzahlen"]["like_rate"] is not None]) else None,
            "kategorien": {
                "bestes_gesamtvideo": [{"video_id": e["video_id"], "thema": e["thema"], "datum": e["datum"], "wert": e["performance_index"]} for e in mit_pi[:3]],
                "meiste_organische_aufrufe": best("aufrufe", 3),
                "hoechste_like_rate": best("like_rate", 3),
                "hoechste_kommentar_rate": best("kommentar_rate", 3),
                "hoechste_share_rate": best("share_rate", 3),
                "hoechste_follower_konversion": best("follower_rate", 3) or "nicht verfügbar (keine Follower je Video)",
                "hoechste_zuschauerbindung": best("bindung", 3) or "nicht verfügbar (Metricool liefert keine Wiedergabedauer)",
                "erfolgreichster_hook": "noch nicht messbar (keine 3-Sekunden-Absprungrate verfügbar)",
                "hoechste_produktionsqualitaet": sorted([{"video_id": e["video_id"], "thema": e["thema"], "wert": e["qualitaetsindex"]} for e in mq], key=lambda x: -x["wert"])[:3] or "noch keine bewerteten Videos",
            },
            "videos": ergebnisse,
        }
    from datetime import datetime, timezone
    out["stand"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    json.dump(out, open(P("analytics", "benchmarks.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for marke, d in out["marken"].items():
        k = d["kategorien"]
        print(f"[{marke}] Videos {d['anzahl_videos']} (organisch {d['anzahl_organisch']}), Median Aufrufe L10 {d['median_aufrufe_letzte10']}, Like-Rate L10 {d['median_like_rate_letzte10']}")
        print("  bestes Gesamtvideo:", k["bestes_gesamtvideo"][:1], "| meiste Aufrufe:", k["meiste_organische_aufrufe"][:1], "| Like-Rate:", k["hoechste_like_rate"][:1])


if __name__ == "__main__":
    main()
