import asyncio, json, os
import edge_tts

TEXT = "Das ist ein kurzer Test der Stimme. Zweiundvierzig Prozent, und weiter geht es."
STIMMEN = ["en-US-BrianMultilingualNeural", "fr-FR-RemyMultilingualNeural",
           "en-US-AvaMultilingualNeural", "fr-FR-VivienneMultilingualNeural"]

async def eine(stimme):
    pfad = f"test/ergebnis/{stimme}.mp3"
    woerter = 0
    try:
        c = edge_tts.Communicate(TEXT, stimme, rate="+12%", boundary="WordBoundary")
        with open(pfad, "wb") as f:
            async for t in c.stream():
                if t["type"] == "audio":
                    f.write(t["data"])
                elif t["type"] == "WordBoundary":
                    woerter += 1
        groesse = os.path.getsize(pfad)
        return {"stimme": stimme, "ok": groesse > 5000 and woerter > 0, "bytes": groesse, "woerter": woerter}
    except Exception as e:
        return {"stimme": stimme, "ok": False, "fehler": repr(e)[:300]}

async def main():
    os.makedirs("test/ergebnis", exist_ok=True)
    r = [await eine(s) for s in STIMMEN]
    with open("test/ergebnis/ergebnis.json", "w") as f:
        json.dump({"edge_tts": edge_tts.__version__, "stimmen": r}, f, indent=2)
    print(r)

asyncio.run(main())
