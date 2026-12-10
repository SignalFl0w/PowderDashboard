# PowderDashboard – Allgäu & Kleinwalsertal

Ein Lage-Dashboard für Skifahrer und Skitourengeher in Oberstdorf, im Kleinwalsertal und an den Allgäuer Hörnern. GitHub Actions baut es jede Stunde neu, GitHub Pages zeigt es an.

**Inhalt der Seite**

- **Powder-Index pro Tag (0–100):** setzt sich aus Neuschnee der letzten 48 h, Sonne, Wind, Kälte und geöffneten Bahnen zusammen. Der beste Tag wird hervorgehoben.
- **Bergwetter am Hohen Ifen (2230 m):** Neuschnee, Schneefallgrenze, Wind und Temperatur für die nächsten 6 Tage.
- **Lawinenlage nach Gebiet:** Allgäuer Hauptkamm, Allgäuer Alpen West (Kleinwalsertal), Allgäuer Vorberge und Allgäuer Alpen Ost (Tirol), jeweils mit Gefahrenstufe, Lawinenproblemen und Hangrichtungen.
- **Lift- und Pistenstatus:** alle 7 Bergbahnen der OK-Bergbahnen.
- **Skitouren:** jede Tour wird gegen die Lawinenstufe ihres Gebiets geprüft. Kündigt die Prognose in den nächsten 48 h mindestens 30 cm Neuschnee an, wird vorsorglich eine Stufe höher gerechnet.

> Der Index ist eine Faustregel und kein Lawinenurteil. Vor jeder Tour gilt der offizielle Lawinenlagebericht, der gegen 17 Uhr erscheint.

## Datenquellen

| Was | Quelle |
|---|---|
| Wetter, Neuschnee | [MET Norway Locationforecast](https://api.met.no/weatherapi/locationforecast/2.0/documentation), Reserve: [Open-Meteo](https://open-meteo.com) |
| Lawinen | EAWS-Bulletins im CAAMLv6-Format über `static.avalanche.report` (LWD Bayern, Vorarlberg, Tirol) |
| Lifte, Pisten | [OK-Bergbahnen Anlagen- & Pistenstatus](https://www.ok-bergbahnen.com/info-service/anlagen-pistenstatus/) |

Den Neuschnee rechnet das Programm aus Niederschlag und Temperatur am Gipfel aus, die Sonnenstunden schätzt es aus der Bewölkung. Den Liftstatus liest es aus dem HTML der Statusseite. Wird die Seite umgebaut, behält das Dashboard den letzten Stand und zeigt einen Hinweis.

## Einrichtung

1. **Pages einschalten:** unter *Settings → Pages → Build and deployment* bei *Source* „Deploy from a branch“ wählen, als Branch `main` und als Ordner `/docs` einstellen.
2. **Actions erlauben:** unter *Settings → Actions → General → Workflow permissions* „Read and write permissions“ aktivieren.
3. **Ersten Lauf starten:** unter *Actions → Powder-Radar aktualisieren → Run workflow*.

Danach ist die Seite unter `https://signalfl0w.github.io/PowderDashboard/` erreichbar. Sie wird täglich zwischen 6 und 22 Uhr (MEZ) stündlich zur Minute 18 aktualisiert.

## Lokal ausführen

```bash
pip install -r requirements.txt
python src/bergwetter_allgaeu.py --prev docs/data.json   # öffnet powder_radar.html im Browser
```

## Anpassen

- **Gipfelpunkte:** `SPOTS` in `src/sources.py`
- **Lawinengebiete:** `AVA_REGIONS` in `src/sources.py` (IDs der EAWS-Mikroregionen)
- **Touren und Stufengrenzen:** `TOURS` in `src/bergwetter_allgaeu.py`
- **Gewichtung des Index:** `powder_scores()` in `src/bergwetter_allgaeu.py`
