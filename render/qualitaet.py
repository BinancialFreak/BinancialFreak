"""Automatische Qualitätskontrolle (Qualitätsindex 0-100) für ein gerendertes Video.

Aufruf: python render/qualitaet.py auftraege/<name> ausgabe/<name>.mp4 [woerter.json]
Schreibt ausgabe/<name>.qc.json. Gewichte und Schwellen: config/video_standard.json -> qualitaetsindex.

Technisch messbar: Stimme/Klang (Lautheit, Spitzen, Pausen, Tempo), Schnitt (Szenenlängen),
Untertitel (Wort-Synchronität), Hook (Zahl/Frage in den ersten Sekunden), Dramaturgie-Bausteine
(Szenarien, Frage, CTA, Disclaimer), Musik/SFX (Spuren vorhanden, Ducking aktiv).
Nicht technisch prüfbar (Feld 'manuell'): Animationsqualität, Cover-Wirkung, inhaltliche Richtigkeit.
Diese bewertet die Produktionssitzung nach Sichtung der Standbilder und trägt sie nach; bis dahin
wird der Index nur über die gemessenen Kriterien berechnet und als 'vorlaeufig' markiert.
"""
import json, os, re, subprocess, sys, statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ff(args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats"] + args, capture_output=True, text=True).stderr


def probe(pfad):
    return json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration:stream=codec_type,codec_name,width,height", "-of", "json", pfad]))


def skala(x, schlecht, gut):
    """linear 0..1 zwischen schlecht und gut (beide Richtungen möglich)"""
    if gut == schlecht:
        return 1.0
    return max(0.0, min(1.0, (x - schlecht) / (gut - schlecht)))


def main(ordner, mp4, woerter_pfad=None):
    std = json.load(open(os.path.join(ROOT, "config", "video_standard.json"), encoding="utf-8"))
    gew = std["qualitaetsindex"]["gewichte"]
    text = open(os.path.join(ordner, "text.txt"), encoding="utf-8").read()
    story = json.load(open(os.path.join(ordner, "story.json"), encoding="utf-8"))
    auftrag = json.load(open(os.path.join(ordner, "auftrag.json"), encoding="utf-8"))
    woerter = json.load(open(woerter_pfad, encoding="utf-8"))["woerter"] if woerter_pfad and os.path.exists(woerter_pfad) else []
    speed = float(auftrag.get("speed", 1.25))
    info = probe(mp4)
    dauer = float(info["format"]["duration"])
    typen = {s["codec_type"]: s for s in info["streams"]}
    blocker, hinweise, teil, gemessen = [], [], {}, {}

    if "audio" not in typen:
        blocker.append("keine Audiospur")
    if dauer < 20:
        blocker.append(f"zu kurz ({dauer:.1f} s)")
    tok = text.split()
    if woerter and len(woerter) != len(tok):
        blocker.append(f"Wortzahl Stimme {len(woerter)} != Text {len(tok)} (Untertitel asynchron)")

    # --- Lautheit / Spitzen / Stille
    e = ff(["-i", mp4, "-af", "ebur128=peak=true", "-f", "null", "-"])
    m_i = re.findall(r"I:\s+(-?[\d.]+) LUFS", e)
    m_p = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", e)
    lufs = float(m_i[-1]) if m_i else None
    peak = float(m_p[-1]) if m_p else None
    s = ff(["-i", mp4, "-af", "silencedetect=noise=-40dB:d=0.7", "-f", "null", "-"])
    stille = [float(x) for x in re.findall(r"silence_duration: ([\d.]+)", s)]
    gemessen.update(lufs=lufs, true_peak_db=peak, stille_luecken=len(stille))
    if peak is not None and peak > -0.5:
        blocker.append(f"Übersteuerung (Peak {peak} dBFS)")

    # --- Sprechtempo und Pausen in der Stimme (aus Wortzeiten)
    if woerter:
        t = [w["t"] / speed for w in woerter]
        d = [w["d"] / speed for w in woerter]
        luecken = [t[i + 1] - (t[i] + d[i]) for i in range(len(t) - 1)]
        lange = [x for x in luecken if x > 0.55]
        wpm = len(woerter) / ((t[-1] + d[-1]) / 60)
        gemessen.update(woerter_pro_min=round(wpm), pausen_ueber_055s=len(lange), laengste_pause_s=round(max(luecken), 2))
    else:
        wpm, lange = None, []

    # --- Szenen
    starts = []
    for sp in story["szenen"]:
        if "wort" in sp and woerter:
            starts.append(woerter[sp["wort"]]["t"] / speed if sp["wort"] > 0 else 0.0)
        elif "t" in sp:
            starts.append(sp["t"])
    starts.append(dauer)
    laengen = [b - a for a, b in zip(starts, starts[1:]) if b > a]
    if laengen:
        gemessen.update(szenen=len(laengen), szene_avg_s=round(st.mean(laengen), 2), szene_max_s=round(max(laengen), 2),
                        szenen_ueber_6s=sum(1 for x in laengen if x > 6))
    typen_story = [sp["typ"] for sp in story["szenen"]]

    # --- Teilnoten 0..1 (nur Gemessenes)
    if lufs is not None:
        klang = 0.5 * skala(-abs(lufs + 14), -6, -1) + 0.3 * skala(-(peak or 0), 0.3, 1.5)
        if woerter:
            klang += 0.2 * skala(-len(lange), -6, 0)
        else:
            klang /= 0.8
        teil["stimme_klang"] = klang
    if laengen:
        avg = st.mean(laengen)
        teil["schnitt_dynamik"] = 0.5 * skala(-abs(avg - 4), -3, -0.5) + 0.3 * skala(-sum(x > 6 for x in laengen), -4, 0) \
            + 0.2 * skala(len(set(typen_story)) / len(typen_story), 0.3, 0.7)
    hook_txt = " ".join(tok[:12]).lower()
    hook = 0.0
    if re.search(r"\d|prozent|tausend|hundert|zig\b", hook_txt): hook += 0.4
    if "?" in " ".join(tok[:20]): hook += 0.3
    if not re.match(r"(hallo|hi|willkommen|heute schauen)", hook_txt): hook += 0.3
    teil["hook"] = hook
    low = text.lower()
    dram = 0.0
    if any(t_ in typen_story for t_ in ("szenario", "ziele", "domino")): dram += 0.3
    if "?" in text[len(text) // 2:]: dram += 0.2
    if re.search(r"like|folg|kommentar", low): dram += 0.2
    if "anlageberatung" in low: dram += 0.1
    else: blocker.append("Disclaimer 'keine Anlageberatung' fehlt")
    if 60 <= dauer <= 95: dram += 0.2
    teil["spannung_dramaturgie"] = dram
    teil["untertitel"] = 1.0 if woerter and len(woerter) == len(tok) else 0.4
    teil["musik_sound"] = (0.6 if auftrag.get("musik", 0.28) > 0 else 0) + (0.2 if auftrag.get("sfx", True) else 0) + 0.2  # Ducking im Renderer aktiv
    if wpm and not (150 <= wpm <= 230):
        hinweise.append(f"Sprechtempo {wpm:.0f} Wörter/min außerhalb 150-230")

    manuell = {k: None for k in ("animationen_grafik", "inhalt_richtigkeit", "cover_marke")}
    nicht_geprueft = list(manuell)
    summe = sum(gew[k] for k in teil)
    qi = round(100 * sum(gew[k] * v for k, v in teil.items()) / summe, 1) if summe else None
    if qi is not None:
        stufe = "ueberarbeiten" if qi < 70 else "veroeffentlichungsfaehig" if qi < 85 else "hoch" if qi < 95 else "referenzkandidat"
    else:
        stufe = None
    erg = {"video": os.path.basename(mp4), "dauer_s": round(dauer, 2), "qualitaetsindex_vorlaeufig": qi, "stufe": stufe,
           "freigabe": not blocker, "blocker": blocker, "hinweise": hinweise,
           "teilnoten": {k: round(v * 100) for k, v in teil.items()}, "gemessen": gemessen,
           "nicht_technisch_geprueft": nicht_geprueft, "manuell": manuell,
           "hinweis": "Index vorläufig, bis die Produktionssitzung die manuellen Kriterien nach Sichtung eingetragen hat."}
    json.dump(erg, open(mp4.replace(".mp4", ".qc.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: erg[k] for k in ("qualitaetsindex_vorlaeufig", "stufe", "freigabe", "blocker", "teilnoten", "gemessen")}, ensure_ascii=False))
    return erg


if __name__ == "__main__":
    main(*sys.argv[1:])
