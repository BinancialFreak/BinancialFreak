"""Baut aus auftraege/<name>/ (auftrag.json, text.txt, story.json, daten.json) das Video ausgabe/<name>.mp4."""
import asyncio, json, os, subprocess, sys
import edge_tts

# Keine franzoesischen Stimmen (Nutzer, 03.12.2026): remy und vivienne sind nur noch Aliase.
STIMMEN = {"brian": "en-US-BrianMultilingualNeural", "remy": "en-US-BrianMultilingualNeural",
           "ava": "en-US-AvaMultilingualNeural", "vivienne": "en-US-AvaMultilingualNeural",
           "seraphina": "de-DE-SeraphinaMultilingualNeural", "florian": "de-DE-FlorianMultilingualNeural",
           "killian": "de-DE-KillianNeural", "katja": "de-DE-KatjaNeural", "conrad": "de-DE-ConradNeural",
           "amala": "de-DE-AmalaNeural"}

async def sprechen(text, stimme, mp3, rate="+12%"):
    woerter = []
    c = edge_tts.Communicate(text, STIMMEN[stimme], rate=rate, boundary="WordBoundary")
    with open(mp3, "wb") as f:
        async for t in c.stream():
            if t["type"] == "audio":
                f.write(t["data"])
            elif t["type"] == "WordBoundary":
                woerter.append({"t": t["offset"] / 1e7, "d": t["duration"] / 1e7, "w": t["text"]})
    if not woerter or os.path.getsize(mp3) < 20000:
        raise RuntimeError("Stimme unvollstaendig")
    return woerter

def pausen_kuerzen(mp3, woerter, tok, satz=0.38, sonst=0.20):
    """v2: Gegen 'stockende' Stimme – zu lange Pausen zwischen Wörtern (Quellzeit) kürzen, Wortzeiten nachziehen."""
    import numpy as np, wave
    wav = mp3[:-4] + ".wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp3, "-ac", "1", "-ar", "24000", wav], check=True)
    with wave.open(wav) as w:
        sr = w.getframerate(); a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    teile, pos, shift, neu = [], 0, 0.0, []
    for i, x in enumerate(woerter):
        x = dict(x); x["t"] -= shift; neu.append(x)
        if i + 1 < len(woerter):
            ende = woerter[i]["t"] + woerter[i]["d"]
            luecke = woerter[i + 1]["t"] - ende
            roh = tok[i] if len(tok) == len(woerter) else woerter[i]["w"]
            grenze = satz if roh[-1:] in ".?!:" else (0.26 if roh[-1:] in ",;–-" else sonst)
            if luecke > grenze + 0.02:
                cut0 = int((ende + grenze / 2) * sr); cut1 = int((ende + luecke - grenze / 2) * sr)
                teile.append(a[pos:cut0]); pos = cut1; shift += (cut1 - cut0) / sr
    teile.append(a[pos:])
    b = np.concatenate(teile)
    with wave.open(wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(b.astype("<i2").tobytes())
    print(f"Pausen gekürzt: {shift:.1f} s entfernt")
    return wav, neu


def bauen(ordner):
    name = os.path.basename(os.path.normpath(ordner))
    p = lambda d: os.path.join(ordner, d)
    auftrag = json.load(open(p("auftrag.json"), encoding="utf-8"))
    text = open(p("text.txt"), encoding="utf-8").read().strip()
    os.makedirs("ausgabe", exist_ok=True)
    mp3, wj, aus = f"/tmp/{name}.mp3", f"/tmp/{name}.json", f"ausgabe/{name}.mp4"
    for versuch in (1, 2, 3):
        try:
            woerter = asyncio.run(asyncio.wait_for(sprechen(text, auftrag["stimme"], mp3, auftrag.get("rate", "+12%")), 150))
            break
        except Exception as e:
            print("Stimme, Versuch", versuch, repr(e))
            if versuch == 3:
                raise
    if auftrag.get("pausen_kuerzen", auftrag.get("version") != "v1"):
        mp3, woerter = pausen_kuerzen(mp3, woerter, text.split(), satz=auftrag.get("pause_satz", 0.38))
    json.dump({"woerter": woerter}, open(wj, "w", encoding="utf-8"), ensure_ascii=False)
    subprocess.run([sys.executable, "render/binancial.py", "--story", p("story.json"), "--daten", p("daten.json"),
                    "--woerter", wj, "--text", p("text.txt"), "--stimme", mp3,
                    "--speed", str(auftrag.get("speed", 1.25)), "--aus", aus,
                    "--musik", str(auftrag.get("musik", 0.30)), "--sfx", str(auftrag.get("sfx", 0.55))]
                   + (["--ohne-kamera"] if auftrag.get("version") == "v1" else []), check=True)
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
           "format=duration,size:stream=codec_name,width,height", "-of", "json", aus]))
    info["woerter_stimme"], info["woerter_text"] = len(woerter), len(text.split())
    json.dump(info, open(f"ausgabe/{name}.info.json", "w"), indent=2)
    # Wortzeiten sichern (für Qualitätskontrolle und spätere Szenenanalyse) und QC ausführen
    json.dump({"woerter": woerter}, open(f"ausgabe/{name}.woerter.json", "w", encoding="utf-8"), ensure_ascii=False)
    try:
        subprocess.run([sys.executable, "render/qualitaet.py", ordner, aus, f"ausgabe/{name}.woerter.json"], check=True)
    except Exception as e:
        print("Qualitätskontrolle fehlgeschlagen:", repr(e))

if __name__ == "__main__":
    for o in sys.argv[1:]:
        bauen(o)
