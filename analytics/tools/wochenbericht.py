"""Wöchentlicher Performance-Bericht (sonntags).

Aufruf: python analytics/tools/wochenbericht.py [JJJJ-MM-TT]   (Sonntag der Berichtswoche, Standard: heute)
Erzeugt analytics/weekly_reports/<datum>.png (Grafiken) und <datum>.md (Tabellen, Kennzahlen).
Die Sitzung ergänzt danach im .md die Abschnitte 'Experimente', 'Maßnahmen', 'Externes Benchmarking', 'Technik'.
Nur vorhandene Daten; fehlende Werte erscheinen als 'n. v.'.
"""
import json, os, sys, statistics as st
from datetime import datetime, timedelta, timezone
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = lambda *a: os.path.join(ROOT, *a)


def best_mess(v):
    """24h-Messung, sonst 12h, sonst 6h, sonst historisch."""
    ls = v.get("letzter_stand")
    if ls and ls["aufrufe"] >= 50 and ls["alter_h"] >= 20:
        return "aktuell", ls   # aktueller vidIQ-Stand (tägliche Steuerung)
    for mk in (24, 12, 6, "historisch"):
        for m in v["messungen"]:
            if m.get("marke") == mk and not m.get("ausgefallen"):
                return mk, m
    # sonst der zuletzt erfasste Wochenstand
    for m in reversed(v["messungen"]):
        if str(m.get("marke")).startswith("woche_") and not m.get("ausgefallen"):
            return "Stand", m
    return None, None


def woche(vids, ende):
    start = ende - timedelta(days=7)
    return [v for v in vids if start <= datetime.fromisoformat(v["veroeffentlicht_utc"]) < ende]


def kz(vs):
    rows = [(v, *best_mess(v)) for v in vs]
    rows = [r for r in rows if r[2]]
    org = [r for r in rows if "bezahlt_vermutet" not in r[0].get("flags", [])]
    s = lambda k, rr: sum((r[2].get(k) or 0) for r in rr)
    a = s("aufrufe", org)
    return {"videos": len(vs), "gemessen": len(rows), "aufrufe_org": a,
            "aufrufe_bezahlt_vermutet": s("aufrufe", [r for r in rows if r not in org]),
            "likes": s("likes", org), "kommentare": s("kommentare", org), "shares": s("shares", org),
            "likes_pro_100": round(s("likes", org) / a * 100, 2) if a else None,
            "engagement_pct": round((s("likes", org) + s("kommentare", org) + s("shares", org)) / a * 100, 2) if a else None,
            "qi_avg": round(st.mean([v["qualitaetsindex"] for v in vs if v.get("qualitaetsindex") is not None]), 1)
                      if any(v.get("qualitaetsindex") is not None for v in vs) else None,
            "rows": org}


def main(datum=None):
    ende = (datetime.fromisoformat(datum) if datum else datetime.now(timezone.utc)).replace(hour=23, minute=59, tzinfo=timezone.utc)
    db = json.load(open(P("analytics", "video_performance.json"), encoding="utf-8"))
    vids = sorted(db["videos"], key=lambda v: v["veroeffentlicht_utc"])
    w, vw = kz(woche(vids, ende)), kz(woche(vids, ende - timedelta(days=7)))
    tag = ende.strftime("%Y-%m-%d")

    # Grafiken: Wochenverlauf der letzten 6 Wochen + Videos dieser Woche
    wochen = [ende - timedelta(days=7 * i) for i in range(5, -1, -1)]
    stats = [kz(woche(vids, e)) for e in wochen]
    lab = [(e - timedelta(days=6)).strftime("%d.%m.") for e in wochen]
    fig, ax = plt.subplots(2, 2, figsize=(10, 7.5))
    ax[0][0].bar(lab, [s["aufrufe_org"] for s in stats], color="#19d3f3"); ax[0][0].set_title("Organische Aufrufe je Woche")
    ax[0][1].plot(lab, [s["likes_pro_100"] or 0 for s in stats], marker="o", color="#2de58a"); ax[0][1].set_title("Likes je 100 Aufrufe")
    ax[1][0].plot(lab, [s["engagement_pct"] or 0 for s in stats], marker="o", color="#f7931a"); ax[1][0].set_title("Engagement-Rate %")
    tv = w["rows"]
    ax[1][1].barh([r[0]["thema"][:22] for r in tv] or ["–"], [r[2]["aufrufe"] for r in tv] or [0], color="#c13bff")
    ax[1][1].set_title("Videos der Woche (Aufrufe)")
    for a in ax.flat:
        a.tick_params(labelsize=8); a.grid(alpha=.25)
    fig.suptitle(f"Binancial Times – Woche bis {ende.strftime('%d.%m.%Y')}", fontweight="bold")
    fig.tight_layout()
    os.makedirs(P("analytics", "weekly_reports"), exist_ok=True)
    fig.savefig(P("analytics", "weekly_reports", f"{tag}.png"), dpi=110)

    def d(a, b):
        return "n. v." if a is None or b in (None, 0) else f"{(a - b) / b * 100:+.0f} %"
    top = sorted(tv, key=lambda r: r[2]["aufrufe"], reverse=True)
    zeile = lambda r: f"| {r[0]['thema'][:28]} | {str(r[1]) + " h" if isinstance(r[1], int) else ("Endstand" if r[1] == "historisch" else "Wochenstand")} | {r[2]['aufrufe']} | {round(r[2]['likes'] / r[2]['aufrufe'] * 100, 2) if r[2]['aufrufe'] else 'n. v.'} | {r[2]['kommentare']} | {r[0].get('qualitaetsindex') or 'n. v.'} |"
    md = [f"# Wochenbericht {ende.strftime('%d.%m.%Y')}", "", f"![Grafiken]({tag}.png)", "",
          "| Kennzahl | Woche | Vorwoche | Veränderung |", "|---|---|---|---|"]
    for k, n in (("videos", "Videos"), ("aufrufe_org", "Organische Aufrufe"), ("aufrufe_bezahlt_vermutet", "Aufrufe bezahlt (vermutet)"),
                 ("likes", "Likes"), ("kommentare", "Kommentare"), ("shares", "Shares"), ("likes_pro_100", "Likes je 100"),
                 ("engagement_pct", "Engagement %"), ("qi_avg", "Ø Qualitätsindex")):
        md.append(f"| {n} | {w[k] if w[k] is not None else 'n. v.'} | {vw[k] if vw[k] is not None else 'n. v.'} | {d(w[k], vw[k])} |")
    md += ["", "Nicht verfügbar: Speicherungen, Follower je Video, 3-Sekunden-Absprung, Zuschauerbindung im Verlauf, Einnahmen.",
           "", "## Top 3", "| Video | Marke | Aufrufe | Likes/100 | Kommentare | QI |", "|---|---|---|---|---|---|"] + [zeile(r) for r in top[:3]]
    md += ["", "## Schwächste 3", "| Video | Marke | Aufrufe | Likes/100 | Kommentare | QI |", "|---|---|---|---|---|---|"] + [zeile(r) for r in top[-3:][::-1]]
    md += ["", "## Experimente", "(von der Sitzung ergänzt)", "", "## Maßnahmen nächste Woche", "(von der Sitzung ergänzt)",
           "", "## Externes Benchmarking", "(von der Sitzung ergänzt)", "", "## Einnahmen und Ziel 50 €/Woche", "(von der Sitzung ergänzt)",
           "", "## Technik und Ressourcen", "(von der Sitzung ergänzt)"]
    open(P("analytics", "weekly_reports", f"{tag}.md"), "w", encoding="utf-8").write("\n".join(md))
    print(P("analytics", "weekly_reports", f"{tag}.md"))


if __name__ == "__main__":
    main(*sys.argv[1:])
