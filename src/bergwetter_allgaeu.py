#!/usr/bin/env python3
"""
Powder-Radar Allgäu & Kleinwalsertal  (v2, live)
=================================================
Holt Bergwetter (MET Norway, Reserve: Open-Meteo), Lawinenlage je Gebiet
(EAWS-Bulletins Bayern/Vorarlberg/Tirol) und Lift-/Pistenstatus (OK-Bergbahnen),
berechnet einen Powder-Index pro Tag und filtert Skitouren nach der Lawinenstufe
ihres Gebiets. Ausgabe: powder_radar.html + data.json.

  pip install requests
  python bergwetter_allgaeu.py                  # live
  python bergwetter_allgaeu.py --prev data.json # Neuschnee der Vortage aus letztem Lauf übernehmen
  python bergwetter_allgaeu.py --snapshot data.json  # nur rendern

Der Index ist eine Faustregel. Maßgeblich ist der offizielle Lawinenlagebericht.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

DANGER = {1: "gering", 2: "mäßig", 3: "erheblich", 4: "groß", 5: "sehr groß"}
WEEKDAY = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
LVL_COLOR = {1: "#ccff66", 2: "#ffff00", 3: "#ff9900", 4: "#ff0000", 5: "#c00000"}

TOURS = [  # region = EAWS-Mikroregion, max_level = höchste Stufe, bei der die Tour sinnvoll ist
    dict(name="Pistentour Söllereck", area="Oberstdorf", region="DE-BY-12", hm=400, max_level=5,
         terrain="Präparierte Piste", note="Sicherste Option bei hoher Gefahr. Pistentouren-Regeln und Abendsperren beachten."),
    dict(name="Schwarzwasserhütte (1620 m)", area="Kleinwalsertal", region="AT-08-02", hm=500, max_level=4,
         terrain="Flacher Talzustieg ab Auenhütte", note="Talroute; Hangfüße und Einzugsgebiete steiler Flanken meiden."),
    dict(name="Riedberger Horn (1787 m)", area="Grasgehren", region="DE-BY-11", hm=350, max_level=3,
         terrain="Breite, mäßig steile Rücken", note="Einsteiger-Klassiker; Gipfelhang erst nach Setzung."),
    dict(name="Ofterschwanger & Sigiswanger Horn", area="Hörner", region="DE-BY-11", hm=800, max_level=3,
         terrain="Gerundete Kuppen, viel Wald", note="Gutes Powder-Gelände kurz nach Schneefall, windgeschützt."),
    dict(name="Bolsterlanger Horn / Weiherkopf", area="Hörner", region="DE-BY-11", hm=700, max_level=3,
         terrain="Grasberge (Flysch)", note="Auf Gras gleitet Schnee: Gleitschneerisse meiden."),
    dict(name="Besler (1679 m)", area="Obermaiselstein", region="DE-BY-11", hm=650, max_level=2,
         terrain="Steiler Gipfelaufbau", note="Kurz, aber der Gipfelhang ist steil."),
    dict(name="Hochgrat – Rindalphorn", area="Nagelfluhkette", region="DE-BY-11", hm=900, max_level=2,
         terrain="Nordhänge, teils >35°", note="Top-Pulver in den Nordflanken, braucht stabile Lage."),
    dict(name="Hoher Ifen über Gottesacker", area="Kleinwalsertal", region="AT-08-02", hm=1000, max_level=2,
         terrain="Karstplateau, Steilstufe", note="Bei Nebel Orientierung schwierig (Karstlöcher)."),
    dict(name="Großer Widderstein (2533 m)", area="Baad", region="AT-08-02", hm=1300, max_level=2,
         terrain="Hochalpin, steile Rinne", note="Für Erfahrene; meist erst im Hochwinter/Frühjahr."),
    dict(name="Großer Daumen via Koblat", area="Nebelhorn", region="DE-BY-12", hm=500, max_level=2,
         terrain="Querungen steiler Hänge", note="Mit Liftunterstützung, nur bei stabiler Lage."),
]
SOURCES = [
    ("MET Norway Locationforecast", "https://api.met.no/weatherapi/locationforecast/2.0/documentation"),
    ("Lawinenwarndienst Bayern", "https://lawinenwarndienst.bayern.de"),
    ("Lawinenwarndienst Vorarlberg", "https://warndienste.cnv.at/dibos/lawine/"),
    ("Euregio Lawinenreport", "https://lawinen.report"),
    ("OK-Bergbahnen Anlagen- & Pistenstatus", "https://www.ok-bergbahnen.com/info-service/anlagen-pistenstatus/"),
]


# ---------------------------------------------------------------- Sammeln
def build_live(prev: dict | None) -> dict:
    import sources as S
    warn: list[str] = []
    now = dt.datetime.now(S.TZ)
    today = now.date().isoformat()
    weather, wx_used = S.fetch_weather(warn)
    if "Hoher Ifen" not in weather:
        sys.exit("Keine Wetterdaten – Abbruch.")
    aval = S.fetch_avalanche(warn)
    try:
        lifts, lift_stand = S.fetch_lifts(), f"Live, {now:%d.%m. %H:%M}"
    except Exception as e:  # noqa: BLE001
        lifts = (prev or {}).get("resorts", [])
        lift_stand = f"Statusseite nicht lesbar, letzter Stand: {(prev or {}).get('lift_stand', 'unbekannt')}"
        warn.append(f"Liftstatus nicht abrufbar ({str(e)[:80]}).")

    # Neuschnee der zwei Vortage aus dem letzten Lauf (MET liefert keine Vergangenheit)
    hist = {d["date"]: d for d in (prev or {}).get("history", [])}
    for d in (prev or {}).get("days", []):
        if d["date"] < today:
            hist[d["date"]] = dict(date=d["date"], snow_cm=d.get("snow_cm"))
    history = [hist[k] for k in sorted(hist) if k < today][-3:]

    days = [d for d in weather["Hoher Ifen"] if d["date"] >= today][:6]
    open_l = sum(len(r["open"]) for r in lifts)
    total_l = sum(len(r["open"]) + len(r["closed"]) for r in lifts) or 1
    for d in days:
        d["lifts_factor"] = round(min(1, open_l / total_l * 2), 2) if d["date"] == today else 1.0
    return dict(
        generated=f"{now:%d.%m.%Y %H:%M}", mode="live", wx_src=f"Quelle: {wx_used}. Neuschnee aus Niederschlag × Temperatur abgeleitet, Sonne aus Bewölkung geschätzt, Wind als Modellmittel (Böen am Grat deutlich stärker).",
        days=days, history=history, spots={k: v[:7] for k, v in weather.items()},
        regions=aval, resorts=lifts, lift_stand=lift_stand, warnings=warn, sources=SOURCES,
    )


# ---------------------------------------------------------------- Auswerten
def powder_scores(days, history):
    seq = history[-2:] + days
    off = len(seq) - len(days)
    out = []
    for i, d in enumerate(days):
        j = i + off
        fresh = sum(x.get("snow_cm") or 0 for x in seq[max(0, j - 2):j]) + 0.5 * (d.get("snow_cm") or 0)
        wind = d.get("wind_kmh") or 0
        tmax = d.get("tmax") if d.get("tmax") is not None else 0
        score = round(min(40, fresh * 0.8) + min(20, (d.get("sun_h") or 0) * 2.6)
                      + (15 if wind <= 20 else max(0, 15 - (wind - 20) * 0.4))
                      + (15 if tmax <= -4 else max(0, 15 - (tmax + 4) * 3))
                      + 10 * d.get("lifts_factor", 1.0))
        if (d.get("snow_cm") or 0) >= 15 and (d.get("sun_h") or 0) < 2:
            kind = "Nachschub-Tag"
        else:
            kind = "Powder-Tag" if score >= 70 else "Gut" if score >= 50 else "Mäßig"
        out.append(dict(d, fresh48=round(fresh), score=score, kind=kind))
    return out


def tour_advice(regions, days):
    # Prognose-Aufschlag: kommt in 48 h viel Schnee, steigt die Gefahr meist um eine Stufe
    surge = sum((d.get("snow_cm") or 0) for d in days[:2]) >= 30
    res = []
    for t in TOURS:
        lv = (regions.get(t["region"]) or {}).get("level")
        eff = min(5, lv + (1 if surge and lv and lv < 4 else 0)) if lv else None
        ok = eff is not None and eff <= t["max_level"]
        res.append(dict(t, cur=lv, eff=eff, ok=ok,
                        when="passt" if ok else ("Bericht fehlt" if lv is None else "nicht jetzt")))
    return sorted(res, key=lambda t: (not t["ok"], -t["max_level"])), surge


def insights(days, regions, resorts, surge):
    out = []
    best = max((d for d in days if d["kind"] != "Nachschub-Tag"), key=lambda d: d["score"], default=None)
    if best:
        out.append(f"Bestes Fenster: {fmt_day(best['date'])} mit Index {best['score']} – {best['fresh48']} cm Neuschnee aus "
                   f"den 48 h davor, ca. {best['sun_h']} h Sonne, {best['tmax']} °C am Gipfel.")
    storm = [fmt_day(d["date"]) for d in days if d["kind"] == "Nachschub-Tag"]
    if storm:
        out.append(f"Nachschub-Tage ({', '.join(storm)}): schlechte Sicht, nach Ende des Schneefalls sind Sprengungen "
                   "und spätere Öffnungen der oberen Bahnen wahrscheinlich.")
    rain = [f"{fmt_day(d['date'])} bis ~{d['snowline']} m" for d in days[:4] if d.get("snowline") and d["snowline"] >= 1200]
    if rain:
        out.append("Regen in tieferen Lagen (" + "; ".join(rain) + "): darunter liegt eine Kruste, Pulver eher weiter oben.")
    hi = [r for r in regions.values() if r.get("level")]
    if hi:
        top = max(hi, key=lambda r: r["level"])
        out.append(f"Höchste Lawinenstufe in der Region: {top['level']} ({DANGER[top['level']]}) – {top['name']}.")
    if surge:
        out.append("In den nächsten 48 h fallen ≥ 30 cm: Für die Tourenauswahl wird die Lawinenstufe vorsorglich um 1 erhöht, "
                   "bis der neue Bericht (ca. 17 Uhr) da ist.")
    opened = [r["name"] for r in resorts if r.get("open")]
    if opened:
        out.append("Heute mit Betrieb: " + ", ".join(opened) + ".")
    return out


# ---------------------------------------------------------------- HTML
def E(s):
    return html.escape(str(s if s is not None else "–"))


def fmt_day(iso):
    d = dt.date.fromisoformat(iso)
    return f"{WEEKDAY[d.weekday()]} {d.day:02d}.{d.month:02d}."


def chip(level, text=None):
    return f"<span class='chip' style='--c:{LVL_COLOR.get(level, '#bbb')}'>{E(text if text is not None else level or '?')}</span>"


def render(data):
    days = powder_scores(data["days"], data.get("history", []))
    regions = data.get("regions", {})
    tours, surge = tour_advice(regions, days)
    best = max((d for d in days if d["kind"] != "Nachschub-Tag"), key=lambda d: d["score"], default=None)
    maxscore = max([d["score"] for d in days] + [1])
    notes = data.get("insights") or insights(days, regions, data.get("resorts", []), surge)

    day_cards = "".join(f"""
<article class="day{' best' if best and d['date'] == best['date'] else ''}" id="tag-{E(d['date'])}">
  <header><b>{E(fmt_day(d['date']))}</b><span class="kind k-{E(d['kind'].split('-')[0].lower())}">{E(d['kind'])}</span></header>
  <div class="meter"><i style="height:{round(d['score'] / maxscore * 100)}%"></i><em>{E(d['score'])}</em></div>
  <dl><dt>Neuschnee</dt><dd>{E(d.get('snow_cm'))} cm</dd><dt>48 h frisch</dt><dd>{E(d['fresh48'])} cm</dd>
  <dt>Sonne Berg</dt><dd>{E(d.get('sun_h'))} h</dd><dt>Wind Gipfel</dt><dd>{E(d.get('wind_dir'))} {E(d.get('wind_kmh'))} km/h</dd>
  <dt>Temp. Berg</dt><dd>{E(d.get('tmin'))} / {E(d.get('tmax'))} °C</dd><dt>Schneefallgr.</dt><dd>{E(d.get('snowline'))} m</dd></dl>
  {f"<p>{E(d['text'])}</p>" if d.get('text') else ''}
</article>""" for d in days)

    lvl_boxes = "".join(
        f"<div class='lvl' style='--c:{LVL_COLOR.get(r.get('level'), '#bbb')}'><b>{E(r.get('level') or '?')}</b>"
        f"<span><strong>{E(r['name'])}</strong><br>{E(r['area'])}</span></div>" for r in regions.values())

    reg_cards = "".join(f"""
<div class="reg"><h3>{chip(r.get('level'))}{E(r['name'])}</h3><small>{E(r['area'])} · gültig {E(fmt_day(r['valid']) if r.get('valid') else '–')}{' · Tendenz ' + E(r['tendency']) if r.get('tendency') else ''}</small>
<ul>{''.join(f'<li>{E(x)}</li>' for x in r.get('ratings', []))}
{''.join(f"<li><b>{E(p['type'])}</b>: {E(', '.join(p['aspects']))} {E(p['elev'])}</li>" for p in r.get('problems', []))}
{f"<li>{E(r['error'])}</li>" if r.get('error') else ''}</ul></div>""" for r in regions.values())

    resorts = "".join(f"""
<tr><td><b>{E(r['name'])}</b><small>{E(r.get('status', ''))}{' · ' + E(r['km']) if r.get('km') else ''}</small></td>
<td class="num">{len(r['open'])}/{len(r['open']) + len(r['closed'])}</td>
<td class="num">{E(r.get('pistes_open', '–'))}/{E(r.get('pistes_total', '–'))}</td>
<td>{E(', '.join(r['open']) or '–')}</td><td class="muted">{E(', '.join(r['closed']) or '–')}</td>
<td>{E(r.get('note', ''))}</td></tr>""" for r in data.get("resorts", []))

    tour_rows = "".join(f"""
<tr class="{'ok' if t['ok'] else 'no'}"><td><b>{E(t['name'])}</b><small>{E(t['area'])} · ca. {E(t['hm'])} Hm</small></td>
<td>{E(t['terrain'])}</td><td>{chip(t['cur'])}{E(regions.get(t['region'], {}).get('name', ''))}</td>
<td>{chip(1 if t['max_level'] >= 5 else t['max_level'], 'alle' if t['max_level'] >= 5 else '≤' + str(t['max_level']))}<b>{E(t['when'])}</b></td>
<td>{E(t['note'])}</td></tr>""" for t in tours)

    headline = f"Bester Powder-Tag: {fmt_day(best['date'])}" if best else "Kein klares Powder-Fenster"
    lead = (f"{best['fresh48']} cm frisch, Index {best['score']}/100. " if best else "") + \
        "Lawinenstufen, Lifte und Touren unten – alles automatisch aus den offiziellen Quellen."
    fields = dict(
        generated=E(data["generated"]), mode=E("automatisch aktualisiert" if data.get("mode") == "live" else data.get("mode", "")),
        headline=E(headline), lead=E(data.get("lead") or lead), lvl_boxes=lvl_boxes, wx_src=E(data.get("wx_src", "")),
        day_cards=day_cards, regions=reg_cards, resorts=resorts, lift_stand=E(data.get("lift_stand", "")),
        tour_rows=tour_rows, notes="".join(f"<li>{E(n)}</li>" for n in notes),
        warns=("<ul class='warn'>" + "".join(f"<li>{E(w)}</li>" for w in data.get("warnings", [])) + "</ul>") if data.get("warnings") else "",
        srcs="".join(f"<li><a href='{E(u)}'>{E(n)}</a></li>" for n, u in data.get("sources", [])),
    )
    out = TEMPLATE
    for k, v in fields.items():
        out = out.replace("{" + k + "}", str(v))
    return out


TEMPLATE = """<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Powder-Radar Allgäu & Kleinwalsertal</title>
<meta name="claude:search" content="Lagebericht für Skifahrer und Skitourengeher in Oberstdorf, Kleinwalsertal und den Allgäuer Hörnern. Zeigt Neuschnee, Bergwetter, Lawinengefahr, geöffnete Lifte, einen Powder-Index pro Tag und Skitouren passend zur Lawinenstufe. Aufgebaut wie eine Anschlagtafel an der Talstation.">
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;800&family=Inter:wght@400;600&display=swap" rel="stylesheet">
<style>
/* VOICE: nüchterne Lagetafel der Bergbahn, klar wie ein Lawinenbericht
   IDEA: Anschlagtafel an der Talstation – Tagesstreifen mit Powder-Pegel
   PICTURE: Tagesleiste mit großen Pegeln, bester Tag hervorgehoben
   COLOUR: Schneeweiß, Gletscherblau als Fläche, EAWS-Stufenfarben als Signal
   TYPE/LAYOUT: Barlow Condensed (Bergbahn-Schilder) + Inter; volle Bänder, Tabellen stapeln mobil */
:root{color-scheme:light dark;--bg:light-dark(#fff,#0c1620);--ink:light-dark(#0d1b26,#eef4f8);--blue:light-dark(#145da0,#3d8fd6);--mist:light-dark(#eaf3fb,#132433);--muted:light-dark(#5b6b78,#9fb2c1);--line:light-dark(#d5e2ec,#223647)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif;overflow-x:clip}
h1,h2,.kind,.meter em,.lvl b{font-family:"Barlow Condensed",sans-serif}
h2{font-size:32px;line-height:1.05;margin:0 0 14px}
.band{padding:clamp(28px,4vw,56px) max(5vw,16px)}.wrap{max-width:1240px;margin:auto}
a{color:var(--blue)}small{display:block;color:var(--muted);font-size:13px}.muted{color:var(--muted)}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}th,td{text-align:left;vertical-align:top;padding:10px 8px;border-bottom:1px solid var(--line)}th{font-size:13px;color:var(--muted);font-weight:600}.num{text-align:right;white-space:nowrap}
.chip{display:inline-grid;place-items:center;min-width:28px;height:28px;padding:0 6px;border-radius:6px;background:var(--c);color:#111;font-weight:700;margin-right:8px}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}
@media(max-width:600px){table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px}.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:8em;text-align:start}.stack td::before{content:attr(data-l);float:inline-start;width:7.5em;margin-inline-start:-8em;white-space:normal;color:var(--muted)}.stack td:empty{display:none}
</style>
<script>new MutationObserver(()=>{for(const c of document.querySelectorAll('.stack td:not([data-l])')){let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}).observe(document,{childList:true,subtree:true})</script>
</head><body>

<style>
.top{background:var(--blue);color:#fff}
.top h1{font-size:clamp(36px,6vw,64px);line-height:1;margin:6px 0 12px;text-wrap:balance}
.top p{max-width:68ch;margin:0;font-size:17px}.top small{color:#d6e8f8}
.lvls{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:10px;margin-top:22px}
.lvl{display:flex;gap:12px;align-items:center;background:rgba(0,0,0,.22);padding:10px 14px;border-radius:10px}
.lvl b{font-size:40px;line-height:1;background:var(--c);color:#111;border-radius:8px;padding:2px 12px}
.lvl span{font-size:14px;line-height:1.3}
.days{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:12px}
.day{border:1px solid var(--line);border-radius:12px;padding:14px;background:var(--bg)}
.day.best{border:3px solid var(--blue);box-shadow:0 8px 24px rgba(20,93,160,.18)}
.day header{display:flex;justify-content:space-between;align-items:center;gap:6px}
.kind{font-size:15px;padding:2px 8px;border-radius:5px;background:var(--mist)}
.k-powder{background:var(--blue);color:#fff}.k-nachschub{background:#6b7c8a;color:#fff}
.meter{position:relative;height:120px;margin:12px 0;background:var(--mist);border-radius:8px;overflow:hidden}
.meter i{position:absolute;inset:auto 0 0 0;background:linear-gradient(#7fb8ea,var(--blue))}
.meter em{position:absolute;top:6px;left:10px;font-style:normal;font-size:34px;font-weight:800}
.day dl{display:grid;grid-template-columns:auto 1fr;gap:2px 8px;margin:0;font-size:14px}
.day dt{color:var(--muted)}.day dd{margin:0;text-align:right;white-space:nowrap}
.day p{font-size:14px;margin:10px 0 0;color:var(--muted)}
</style>
<section class="band top"><div class="wrap">
  <small>Powder-Radar Allgäu & Kleinwalsertal · Stand {generated} · {mode}</small>
  <h1>{headline}</h1>
  <p>{lead}</p>
  <div class="lvls">{lvl_boxes}</div>
</div></section>

<section class="band" id="prognose"><div class="wrap">
  <h2>Tagesprognose & Powder-Index – Hoher Ifen, 2230 m</h2><p class="muted" style="font-size:14px;margin-top:-6px">{wx_src}</p>
  <div class="days">{day_cards}</div>
  <p class="muted" style="font-size:14px">Powder-Index 0–100: Neuschnee der letzten 48 h (40) + Sonne (20) + wenig Wind (15) + Kälte (15) + Bergbahnen (10). „Nachschub-Tag“ = es schneit kräftig, schlechte Sicht, Sprengungen wahrscheinlich.</p>
</div></section>

<section class="band" id="einschaetzung" style="background:var(--mist)"><div class="wrap">
  <h2>Einschätzung</h2><ul>{notes}</ul>{warns}
</div></section>

<section class="band" id="lifte"><div class="wrap">
  <h2>Lifte & Pisten (OK-Bergbahnen)</h2><p class="muted" style="font-size:14px;margin-top:-6px">{lift_stand}</p>
  <div class="scroll"><table class="stack"><thead><tr><th>Bergbahn</th><th class="num">Lifte</th><th class="num">Pisten</th><th>Geöffnet</th><th>Geschlossen</th><th>Hinweis</th></tr></thead><tbody>{resorts}</tbody></table></div>
</div></section>

<section class="band" id="lawine" style="background:var(--mist)"><div class="wrap">
  <h2>Lawinenlage nach Gebiet</h2><div class="regs">{regions}</div><style>.regs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:12px}.reg{background:var(--bg);border-radius:12px;padding:14px;border:1px solid var(--line)}.reg h3{margin:0 0 4px;font-size:18px}.reg ul{margin:8px 0 0;padding-left:18px;font-size:14px}</style>
  <p class="muted" style="font-size:14px">Offizielle Berichte erscheinen täglich gegen 17 Uhr für den Folgetag. Sie sind maßgeblich, nicht dieser Index.</p>
</div></section>

<section class="band" id="touren"><div class="wrap">
  <h2>Skitouren nach Lawinenlage</h2>
  <style>.ok td:first-child b{color:var(--blue)} .no{opacity:.6}</style>
  <div class="scroll"><table class="stack"><thead><tr><th>Tour</th><th>Gelände</th><th>Aktuell im Gebiet</th><th>Sinnvoll bis</th><th>Hinweis</th></tr></thead><tbody>{tour_rows}</tbody></table></div>
  <p class="muted" style="font-size:14px">Die Grenzwerte sind eine konservative Faustregel. Immer mit LVS, Schaufel und Sonde gehen, Lagebericht und Gelände vor Ort neu beurteilen.</p>
</div></section>

<section class="band" style="border-top:1px solid var(--line)"><div class="wrap">
  <h2>Quellen</h2><ul>{srcs}</ul>
</div></section>
</body></html>"""



def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--snapshot", help="Gespeicherte data.json nur rendern")
    ap.add_argument("--prev", help="data.json des letzten Laufs (für Neuschnee der Vortage und Lift-Fallback)")
    ap.add_argument("--out", default="powder_radar.html")
    ap.add_argument("--json", default="data.json")
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()
    if a.snapshot:
        data = json.loads(Path(a.snapshot).read_text("utf-8"))
    else:
        prev = None
        if a.prev and Path(a.prev).exists():
            try:
                prev = json.loads(Path(a.prev).read_text("utf-8"))
            except Exception:  # noqa: BLE001
                prev = None
        data = build_live(prev)
        Path(a.json).write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    Path(a.out).write_text(render(data), "utf-8")
    print(f"Geschrieben: {Path(a.out).resolve()}")
    for w in data.get("warnings", []):
        print("Hinweis:", w)
    if not a.no_open:
        webbrowser.open(Path(a.out).resolve().as_uri())


if __name__ == "__main__":
    main()
