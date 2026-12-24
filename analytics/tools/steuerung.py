"""Steuerung: verbindet Auswertung und Produktion (täglich vor dem ersten Video, Wochenanpassung sonntags).

Aufruf: python analytics/tools/steuerung.py <vidiq_posts.json> [--follower N] [--anpassen] [--zeiten metricool_besttimes.json]
 vidiq_posts.json = Antwort von vidiq_tiktok_my_post_analytics (Feld posts, mit history).
Schreibt: analytics/video_performance.json (Messung 'reif' = erster Stand ab 20 h, dazu letzter_stand),
          analytics/follower.json, config/content_plan.json (Plan, Themenwertung, Zeitwertung, Vorbilder).
Regeln:
- Index je Video: 100 = Median der bis zu 12 vorherigen organischen Videos. 45 % Aufrufe, 40 % Likes, 15 % Kommentare+Shares.
- Themenwertung: neuere Videos zählen mehr (Halbwertszeit 21 Tage), kleine Stichproben werden zu 100 gezogen (2 Schein-Videos).
- Zeitwertung: eigene Ergebnisse nach Abzug des Themeneffekts (4 Schein-Videos), kombiniert mit Metricool-Aktivität.
- Der Wochenplan ändert sich nur mit --anpassen: höchstens 2 Themen je Woche, nur wenn der Ersatz >= 10 Punkte besser ist.
- Follower gibt es nur für das Konto, nicht je Video. Fehlende Werte werden nie als 0 gewertet.
"""
import argparse, glob, json, os, re, statistics as st
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = lambda *a: os.path.join(ROOT, *a)
TZ = ZoneInfo("Europe/Berlin")
TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
# (Muster, Thema, Bereich) – Reihenfolge zählt, spezielle Werte vor Sammelbegriffen
THEMEN = [(r"solana|^sol_", "Solana", "krypto"), (r"hyperliquid|_hype_", "Hyperliquid", "krypto"), (r"algorand|algo_", "Algorand", "krypto"),
          (r"\bpi network|^pi_", "Pi Network", "krypto"), (r"ethena|_ena_", "Ethena", "krypto"), (r"\bxrp", "XRP", "krypto"),
          (r"\bnear\b|^near_", "NEAR", "krypto"), (r"cardano", "Cardano", "krypto"), (r"ethereum|ehtereum|^eth_", "Ethereum", "krypto"),
          (r"ki.aktien im check", "KI-Überblick", "ki_tech"), (r"micron|mu_", "Micron", "ki_tech"), (r"nvidia|^nvda", "Nvidia", "ki_tech"),
          (r"spacex|tesla", "SpaceX/Tesla", "ki_tech"), (r"anthropic|^ant_", "Anthropic", "ki_tech"), (r"oracle|^orcl", "Oracle", "ki_tech"),
          (r"broadcom", "Broadcom", "ki_tech"), (r"adobe", "Adobe", "ki_tech"), (r"ionq", "IonQ", "ki_tech"), (r"_amd_|^amd|\bamd\b", "AMD", "ki_tech"),
          (r"\bnike|^nke", "Nike", "aktie"), (r"\bdax\b|^dax", "DAX", "aktie"), (r"dow jones|^dow", "Dow Jones", "aktie"),
          (r"gta ?6|take.?two", "Take-Two", "aktie"), (r"rheinmetall", "Rheinmetall", "aktie"),
          (r"krypto (plus|minus)|kryptomarkt|crypto crash|^markt_", "Krypto-Gesamtmarkt", "krypto"), (r"bitcoin|^btc", "Bitcoin", "krypto")]
FEST_KRYPTO = ["Solana", "XRP", "Bitcoin", "Ethereum", "Hyperliquid", "Algorand"]
MAX_JE_WOCHE = {"Solana": 3}


def lade(p, d=None):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else d


def schreibe(p, x):
    json.dump(x, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def thema(text, name=""):
    text = (text or "").lower()
    for q in ((name or "").lower(), text.split("#")[0], text):
        for m, t, b in THEMEN:
            if q and re.search(m, q):
                return t, b
    return "Sonstiges", "sonst"


def finde_name(dauer, t, pub, infos):
    best = None
    for n, d in infos.items():
        if not -0.3 <= d - dauer < 1.3 or thema("", n)[0] != t:
            continue
        x = re.search(r"(?:2026|2027)(\d\d)(\d\d)$", n)
        paare = [(x[1], x[2])] if x else [(a, b) for z in re.findall(r"_(\d{4})", n) for a, b in ((z[:2], z[2:]), (z[2:], z[:2]))]
        for mo, ta in paare:
            try:
                ab = abs((datetime(pub.year, int(mo), int(ta), tzinfo=TZ).date() - pub.date()).days)
            except ValueError:
                continue
            if ab <= 2 and (best is None or ab < best[0]):
                best = (ab, n)
    return best[1] if best else None


def merkmale(name):
    o = P("auftraege", name)
    if not os.path.exists(os.path.join(o, "text.txt")):
        return None
    txt = open(os.path.join(o, "text.txt"), encoding="utf-8").read()
    s = lade(os.path.join(o, "story.json"), {})
    sz = s.get("szenen", []) if isinstance(s, dict) else s
    w = txt.split()
    saetze = [x for x in re.split(r"[.!?:]\s+", txt) if x.strip()]
    inf = lade(P("ausgabe", name + ".info.json"), {})
    wps = len(w) / float(inf["format"]["duration"]) if inf else 2.4
    chart = [x.get("wort", 0) for x in sz if x.get("typ") in ("line", "chartmarken")]
    return {"woerter": len(w), "woerter_je_satz": round(len(w) / max(1, len(saetze)), 1),
            "lange_zahlwoerter": sum(1 for x in w if len(x) >= 24 and re.search("hundert|tausend", x)),
            "hook": saetze[0].strip()[:160] if saetze else None, "hook_ist_frage": "?" in txt[:120],
            "bezug_letztes_video": bool(re.search(r"letzte[nms]? video|meine marke|mein boden|sagte ich|mein ziel", txt.lower())),
            "erster_chart_s": round(min(chart) / wps, 1) if chart else None, "szenenfolge": [x.get("typ") for x in sz]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("posts"); ap.add_argument("--follower", type=int); ap.add_argument("--anpassen", action="store_true"); ap.add_argument("--zeiten")
    a = ap.parse_args()
    roh = json.load(open(a.posts, encoding="utf-8"))
    jetzt = datetime.fromisoformat(roh["asOf"].replace("Z", "+00:00")) if roh.get("asOf") else datetime.now(timezone.utc)
    db = lade(P("analytics", "video_performance.json"))
    log = {p["name"]: p for p in lade(P("analytics", "production_log.json"), {"produktionen": []})["produktionen"]}
    infos = {os.path.basename(f)[:-10]: float(lade(f)["format"]["duration"]) for f in glob.glob(P("ausgabe", "*.info.json"))}
    idx = {v["video_id"]: v for v in db["videos"]}

    # 1) Messwerte übernehmen
    for p in roh["posts"]:
        pub = datetime.fromtimestamp(p["create_time"], timezone.utc)
        v = idx.get(p["id"])
        if not v:
            v = {"video_id": p["id"], "thema": (p.get("title") or "")[:60], "veroeffentlicht_utc": pub.isoformat(), "laenge_s": p["duration"],
                 "quelle": "vidiq", "flags": [], "messungen": [], "erkenntnisse": [], "reichweite": {"organisch": "unbekannt", "bezahlt": "nein_bekannt"}}
            db["videos"].append(v); idx[p["id"]] = v
        v["caption"] = (p.get("video_description") or p.get("title") or "")[:300]
        alter = (jetzt - pub).total_seconds() / 3600
        v["letzter_stand"] = {"gemessen": jetzt.isoformat(timespec="minutes"), "alter_h": round(alter, 1), "aufrufe": p["view_count"], "likes": p["like_count"],
                              "kommentare": p["comment_count"], "shares": p["share_count"]}
        if not any(m.get("marke") == "reif" for m in v["messungen"]):
            st_ = sorted([(datetime.fromisoformat(h["recordedAt"].replace("Z", "+00:00")), h) for h in p.get("history", [])], key=lambda x: x[0])
            for z, h in st_:
                al = (z - pub).total_seconds() / 3600
                if al >= 20:
                    v["messungen"].append({"marke": "reif", "gemessen": z.isoformat(timespec="minutes"), "alter_h": round(al, 1), "aufrufe": h["views"],
                                           "likes": h["likes"], "kommentare": h["comments"], "shares": h["shares"], "quelle": "vidiq"})
                    break
    vids = sorted(db["videos"], key=lambda v: v["veroeffentlicht_utc"])

    # 2) Index je Video
    gruppe = []
    for v in vids:
        pub = datetime.fromisoformat(v["veroeffentlicht_utc"]).astimezone(TZ)
        t, b = thema(v.get("caption") or v.get("thema"), v.get("name", ""))
        if not v.get("name"):
            n = finde_name(v.get("laenge_s") or 0, t, pub, infos)
            if n:
                v["name"] = n
        if v.get("name") in log:
            for k in ("stimme", "hook_typ", "cta_typ", "cover_typ", "szenen", "szenen_laenge_avg_s", "qualitaetsindex", "titel", "vorbild"):
                if k in log[v["name"]]:
                    v.setdefault(k, log[v["name"]][k])
        if v.get("name") and "merkmale" not in v:
            m = merkmale(v["name"])
            if m:
                v["merkmale"] = m
        v["thema_gruppe"], v["bereich"] = t, b
        s = v.get("letzter_stand") or next((m for m in reversed(v["messungen"]) if not m.get("ausgefallen")), None)
        v.pop("steuer_index", None)
        if not s or (s.get("alter_h") or 999) < 20 or s["aufrufe"] < 50 or "bezahlt_vermutet" in v.get("flags", []) or s["aufrufe"] > 10000:
            continue
        g = gruppe[-12:]
        if len(g) >= 5:
            r = lambda x, k, e: min(3.0, (x + e) / (st.median(k) + e))
            v["steuer_index"] = round(100 * (.45 * r(s["aufrufe"], [x["aufrufe"] for x in g], 10) + .40 * r(s["likes"], [x["likes"] for x in g], 1)
                                             + .15 * r(s["kommentare"] + s["shares"], [x["kommentare"] + x["shares"] for x in g], 1)), 1)
        v["ziel_500_15"] = s["aufrufe"] >= 500 and s["likes"] >= 15
        v["wert"] = {k: s[k] for k in ("aufrufe", "likes", "kommentare", "shares")}
        gruppe.append(s)
    bew = [v for v in vids if v.get("steuer_index") is not None and (jetzt - datetime.fromisoformat(v["veroeffentlicht_utc"])).days <= 35]
    alt = lambda v: (jetzt - datetime.fromisoformat(v["veroeffentlicht_utc"])).total_seconds() / 86400
    gew = lambda v: .5 ** (alt(v) / 21)

    def wertung(xs, k=2.0):
        g = sum(gew(v) for v in xs)
        return round((sum(gew(v) * v["steuer_index"] for v in xs) + 100 * k) / (g + k), 1)

    T = defaultdict(list)
    for v in bew:
        T[v["thema_gruppe"]].append(v)
    themen = {}
    for t, xs in T.items():
        l3 = xs[-3:]
        w = wertung(xs)
        themen[t] = {"bereich": xs[-1]["bereich"], "wertung": w, "videos_35_tage": len(xs), "median_aufrufe": st.median(x["wert"]["aufrufe"] for x in xs),
                     "median_likes": st.median(x["wert"]["likes"] for x in xs), "kommentare": sum(x["wert"]["kommentare"] for x in xs),
                     "letzte_indizes": [x["steuer_index"] for x in l3],
                     "urteil": "testen" if len(xs) < 2 else "ausbauen" if w >= 110 else "reduzieren" if w < 95 else "halten",
                     "vorbild": max(xs, key=lambda x: (bool(x.get("merkmale")), x["steuer_index"])).get("name")}
    themen = dict(sorted(themen.items(), key=lambda x: -x[1]["wertung"]))
    akt = [v for v in bew if v["bereich"] == "krypto" and v["thema_gruppe"] not in FEST_KRYPTO + ["Krypto-Gesamtmarkt", "Sonstiges"]]
    aktuell = wertung(akt) if akt else 100.0

    # 3) Uhrzeiten
    plan = lade(P("config", "content_plan.json"), {})
    if a.zeiten:
        plan["metricool_aktivitaet"] = {TAGE[d["dayOfWeek"] - 1]: {str(h["hourOfDay"]): h["value"] for h in d["bestTimesByHour"]} for d in lade(a.zeiten)["data"]}
    Z = defaultdict(list)
    for v in bew:
        d = datetime.fromisoformat(v["veroeffentlicht_utc"]).astimezone(TZ)
        Z[(d + timedelta(minutes=10)).hour].append((gew(v), 100 * v["steuer_index"] / themen[v["thema_gruppe"]]["wertung"]))
    eigen = {h: {"wertung": round((sum(g * x for g, x in xs) + 400) / (sum(g for g, _ in xs) + 4), 1), "videos": len(xs)} for h, xs in sorted(Z.items())}
    ma = plan.get("metricool_aktivitaet", {})

    def stunde(tag, fenster, gesperrt, jetzig=None):
        mx = max(ma.get(tag, {"0": 1}).values())
        def f(h):
            return (ma.get(tag, {}).get(str(h), mx * .6) / mx) ** .5 * eigen.get(h, {"wertung": 100})["wertung"]
        ok = [h for h in fenster if all(abs(h - x) >= 2 for x in gesperrt)]
        b = max(ok or fenster, key=f)
        return jetzig if jetzig in ok and f(b) < 1.05 * f(jetzig) else b   # nur bei klarem Vorteil wechseln

    # 4) Vorbilder und Merkmale
    mit = sorted([v for v in bew if v.get("name") and v.get("merkmale")], key=lambda v: -v["steuer_index"])
    kurz = lambda v: {"name": v["name"], "thema": v["thema_gruppe"], "datum": v["veroeffentlicht_utc"][:10], "index": v["steuer_index"], **v["wert"],
                      "qualitaetsindex": v.get("qualitaetsindex"), **{k: x for k, x in v["merkmale"].items()}}
    n3 = max(3, len(mit) // 4)
    def mittel(xs, k):
        w = [float(x["merkmale"][k]) for x in xs if x["merkmale"].get(k) is not None]
        return round(sum(w) / len(w), 2) if w else None
    ks = ("woerter_je_satz", "lange_zahlwoerter", "hook_ist_frage", "bezug_letztes_video", "erster_chart_s", "woerter")
    vergleich = {k: {"beste": mittel(mit[:n3], k), "schwaechste": mittel(mit[-n3:], k)} for k in ks} if len(mit) >= 6 else {}
    qi = [(v["qualitaetsindex"], v["steuer_index"]) for v in bew if v.get("qualitaetsindex")]
    korr = round(st.correlation([x for x, _ in qi], [y for _, y in qi]), 2) if len(qi) >= 5 else None

    # 5) Wochenplan
    aend = []
    wp = plan.get("wochenplan")
    if wp and a.anpassen:
        def w_(t):
            return aktuell if t == "TAGESAKTUELL" else themen.get(t, {"wertung": 100})["wertung"]
        n_ = lambda t: sum(s.get("thema") == t for d in wp.values() for s in d)
        slots = [(d, s) for d in TAGE for s in wp[d] if s["slot"].startswith("krypto") and s.get("aktiv", True) and s["thema"] != "TAGESAKTUELL"]
        for d, s in sorted(slots, key=lambda x: w_(x[1]["thema"])):
            if len(aend) >= 2:
                break
            i = TAGE.index(d)
            nah = {x.get("thema") for j in (-1, 0, 1) for x in wp[TAGE[(i + j) % 7]]}
            kand = [t for t in FEST_KRYPTO if len(T.get(t, [])) >= 2 and n_(t) < MAX_JE_WOCHE.get(t, 2) and t not in nah] + ["TAGESAKTUELL"]
            neu = max(kand, key=w_)
            if len(T.get(s["thema"], [])) >= 2 and w_(neu) >= w_(s["thema"]) + 10:
                aend.append(f"{d} {s['uhrzeit']}: {s['thema']} ({w_(s['thema'])}) → {neu} ({w_(neu)})")
                s["thema"] = neu
        # Häufigkeit: Tage mit >= 4 Videos gegen Tage mit <= 3 (letzte 21 Tage), höchstens ein Platz je Woche, 2 bis 4 Videos je Tag
        je_tag = defaultdict(list)
        for v in bew:
            if alt(v) <= 21:
                je_tag[v["veroeffentlicht_utc"][:10]].append(v["steuer_index"])
        viel, wenig = [st.mean(x) for x in je_tag.values() if len(x) >= 4], [st.mean(x) for x in je_tag.values() if len(x) <= 3]
        if len(viel) >= 4 and len(wenig) >= 4:
            q = st.median(viel) / st.median(wenig)
            B = {b: wertung([v for v in bew if v["bereich"] == b]) for b in ("krypto", "ki_tech", "aktie")}
            bs = lambda s: B["krypto" if s["slot"].startswith("krypto") else s["slot"]]
            akt_n = lambda d: sum(s.get("aktiv", True) for s in wp[d])
            if q < .85:
                k = [(bs(s), d, s) for d in TAGE for s in wp[d] if s.get("aktiv", True) and akt_n(d) >= 3 and s.get("thema") != "Solana"]
                if k:
                    _, d, s = min(k, key=lambda x: (x[0], -akt_n(x[1])))
                    s["aktiv"] = False
                    aend.append(f"{d} {s['slot']} pausiert (viele Videos am Tag laufen schlechter, Verhältnis {q:.2f})")
            elif q >= 1.1:
                k = [(bs(s), d, s) for d in TAGE for s in wp[d] if not s.get("aktiv", True) and akt_n(d) < 4 and not s.get("gesperrt")]
                if k:
                    _, d, s = max(k, key=lambda x: x[0])
                    s["aktiv"] = True
                    aend.append(f"{d} {s['slot']} wieder aktiv (mehr Videos am Tag laufen nicht schlechter, Verhältnis {q:.2f})")
        for d in TAGE:
            belegt = []
            for s in sorted([x for x in wp[d] if x.get("aktiv", True)], key=lambda x: x["fenster"][0]):
                h = stunde(d, range(s["fenster"][0], s["fenster"][1] + 1), belegt, int(s["uhrzeit"][:2]))
                belegt.append(h)
                neu = f"{h:02d}:00"
                if neu != s["uhrzeit"]:
                    aend.append(f"{d} {s['slot']}: {s['uhrzeit']} → {neu}")
                    s["uhrzeit"] = neu
        plan["letzte_anpassung"] = jetzt.date().isoformat()
        plan.setdefault("aenderungen", []).append({"datum": jetzt.date().isoformat(), "was": aend or ["keine Änderung nötig"]})
        plan["aenderungen"] = plan["aenderungen"][-20:]
    tn = defaultdict(int)
    for v in vids:
        tn[v["veroeffentlicht_utc"][:10]] += 1
    H = defaultdict(list)
    for v in bew:
        H[tn[v["veroeffentlicht_utc"][:10]]].append(v["steuer_index"])
    plan.update({"stand": jetzt.isoformat(timespec="minutes"), "themen": themen, "tagesaktuell_wertung": {"wertung": aktuell, "videos": len(akt)},
                 "zeiten_eigene": eigen, "haeufigkeit": {str(k): {"median_index": round(st.median(x), 1), "videos": len(x)} for k, x in sorted(H.items())},
                 "auswahl": {b: {"bevorzugt": [t for t, x in themen.items() if x["bereich"] == b and x["wertung"] >= 102][:4],
                               "nur_mit_starkem_anlass": [t for t, x in themen.items() if x["bereich"] == b and x["urteil"] == "reduzieren"]} for b in ("krypto", "ki_tech", "aktie")},
                 "vorbilder": [kurz(v) for v in mit[:4]], "schwach": [{"name": v["name"], "index": v["steuer_index"]} for v in mit[-4:]],
                 "merkmale_vergleich": vergleich, "korrelation_qualitaetsindex_erfolg": korr})
    if a.follower is not None:
        f = lade(P("analytics", "follower.json"), [])
        if not f or f[-1]["datum"] != jetzt.date().isoformat():
            f.append({"datum": jetzt.date().isoformat(), "follower": a.follower})
        schreibe(P("analytics", "follower.json"), f)
        plan["follower"] = f[-2:]
    schreibe(P("analytics", "video_performance.json"), db)
    schreibe(P("config", "content_plan.json"), plan)
    neu = [v for v in bew if alt(v) < 2.2]
    print(json.dumps({"neu_reif": [{"name": v.get("name"), "thema": v["thema_gruppe"], "index": v["steuer_index"], **v["wert"]} for v in neu],
                      "themen": {t: [x["wertung"], x["videos_35_tage"], x["urteil"], x["vorbild"]] for t, x in themen.items()}, "tagesaktuell": aktuell, "zeiten": eigen,
                      "haeufigkeit": plan["haeufigkeit"], "vorbilder": [(v["name"], v["steuer_index"], v["wert"]) for v in mit[:6]], "schwach": plan["schwach"], "merkmale": vergleich,
                      "qi_korrelation": [korr, len(qi)], "aenderungen": aend, "zugeordnet": [len(mit), len(bew)]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
