"""Endgültiger Qualitätsindex: python analytics/tools/qi_final.py ausgabe/<name>.qc.json animationen=80 inhalt=90 cover=75
Trägt die manuellen Noten (0-100, nach Sichtung der Standbilder) ein und berechnet den Index über alle 9 Kriterien."""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
gew = json.load(open(os.path.join(ROOT, "config", "video_standard.json"), encoding="utf-8"))["qualitaetsindex"]["gewichte"]
qc = json.load(open(sys.argv[1], encoding="utf-8"))
alias = {"animationen": "animationen_grafik", "inhalt": "inhalt_richtigkeit", "cover": "cover_marke"}
for a in sys.argv[2:]:
    k, v = a.split("=")
    qc["manuell"][alias.get(k, k)] = float(v)
noten = dict(qc["teilnoten"]); noten.update({k: v for k, v in qc["manuell"].items() if v is not None})
s = sum(gew[k] for k in noten)
qc["qualitaetsindex"] = round(sum(gew[k] * noten[k] for k in noten) / s, 1)
qc["nicht_technisch_geprueft"] = [k for k, v in qc["manuell"].items() if v is None]
q = qc["qualitaetsindex"]
qc["stufe"] = "ueberarbeiten" if q < 70 else "veroeffentlichungsfaehig" if q < 85 else "hoch" if q < 95 else "referenzkandidat"
if q < 70:
    qc["freigabe"] = False
json.dump(qc, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps({k: qc[k] for k in ("qualitaetsindex", "stufe", "freigabe", "blocker", "nicht_technisch_geprueft")}, ensure_ascii=False))
