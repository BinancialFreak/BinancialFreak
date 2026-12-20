# Binancial Times – Kurzfassung für jede Sitzung (zuerst lesen)
Stand: 20.12.2026 · wird von Auswertung (bei neuen Erkenntnissen) und Wochenbericht (sonntags) aktualisiert. Max. ~60 Zeilen.

## Ziel
50 €/Woche bis Anfang Januar 2027. Aktuell 0 €. Follower 38 (17.12.). 30-Tage-Aufrufe (20.11.–18.12.) ca. 44.300, organisch ca. 18.900 (Nvidia 04.12. vermutlich bezahlt).
Creator Rewards: 10.000 Follower, 100.000 Aufrufe/30 Tage, Videos > 60 s. Über TikTok-Programme bis Januar praktisch nicht erreichbar.
Keine Boosts/Kosten ohne Zustimmung. Krypto-Werbung in Branded Content ist bei TikTok verboten.

## Standard (Details: config/video_standard.json, v3)
70–90 s · 175–205 Wörter · 16–20 Szenen · Stimme NUR Brian oder Ava, 1,1x · Renderer v3 · Qualitätsindex < 70 = nicht posten.

## Aktive Experimente (analytics/experiments.json)
E1 Format 70–90 s · E2 Renderer v2 (beide noch nicht entscheidbar) · E3 Zahlen- vs. Frage-Hook (ab 14.12.; hook_typ protokollieren) · E4 Kommentar- vs. Like-CTA (ab 21.12.; cta_typ protokollieren). Stand 20.12.: alle nicht entscheidbar (nur Wochenstand-Messungen).

## Erkenntnisse (Beleg / Vermutung getrennt)
- BELEG: Woche 07.–13.12.: 14 gemessene Videos, 4.699 organische Aufrufe, Median 292,5 (Vorwoche 318,5), Likes je 100 2,17 (1,46). Messalter unterschiedlich.
- BELEG: Bestes Video der Woche Solana 09.12. (742, 35 Likes); Pi Network 10.12. (720). Schwächstes: Gesamtmarkt 11.12. (66).
- BELEG: Längere Videos brachten diese Woche nicht mehr Median-Aufrufe als die kurzen der Vorwoche.
- VERMUTUNG: Zahlen-Hooks bekommen mehr Likes als Frage-Hooks (3 vs. 2 Videos).
- VERMUTUNG: Videos im Abstand weniger Minuten bremsen sich (11.12.); über die Woche kein klarer Effekt.
- BELEG: Nvidia 04.12. (25.467) vermutlich bezahlt → nie organischer Benchmark.
- BELEG: Historisch meiste organische Aufrufe XRP 14.11. (1.424); höchste Like-Rate Solana 22.11. (6,8 je 100).
- VERMUTUNG: Kommentare entstehen vor allem bei klaren Entweder-oder-Fragen.

- BELEG: Woche 14.–20.12.: 8 gemessene Videos, 2.211 organische Aufrufe, Median 284,5, Likes je 100 1,63, 0 Kommentare, Ø QI 87,8. Deutlich weniger Videos als Vorwoche (19).
- BELEG: Metricool zeigt keine Videos nach 18.12.; 6/12/24-h-Marken fehlen für alle 25 Videos → Experimente unentscheidbar.
- FREMDDATEN (Metricool-Studie, alle Branchen): Kommentar-CTA +14 %, Like-CTA −60 %; Peak 18–21 Uhr. Nicht auf Krypto übertragbar belegt.
- VERMUTUNG: 50 €/Woche über TikTok-Programme bis Januar nicht erreichbar (Follower 38 von 10.000).

## Regeln für den Betrieb
Höchstens 2 Videos/Tag mit ≥ 3 h Abstand (Vorschlag 13.12.). Jedes Video in production_log.json eintragen.

## Datenlage
Metricool: Aufrufe, Likes, Kommentare, Shares, Länge, Follower (lückenhaft); Analytik hinkt teils > 24 h hinterher. Nicht verfügbar: Wiedergabedauer, Speicherungen, Follower je Video, 3-s-Absprung, Einnahmen.
Die geplante Auswertungs-Aufgabe konnte am 09./10./12.12. nicht pushen (Repo nicht freigegeben).
