"""Datenquellen für das Powder-Radar: MET Norway (Wetter), EAWS (Lawinen), OK-Bergbahnen (Lifte)."""
from __future__ import annotations

import datetime as dt
import html
import re
from collections import defaultdict
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("Europe/Berlin")
UA = {"User-Agent": "PowderDashboard/2.0 github.com/SignalFl0w/PowderDashboard"}

SPOTS = [  # Name, Breite, Länge, Höhe (m)
    ("Hoher Ifen", 47.354, 10.100, 2230),
    ("Nebelhorn", 47.421, 10.342, 2224),
    ("Fellhorn", 47.350, 10.238, 1967),
    ("Riedberger Horn", 47.468, 10.150, 1787),
]

# EAWS-Mikroregionen (IDs am 10.12.2026 gegen die Bulletins geprüft)
AVA_REGIONS = {
    "DE-BY-12": ("Allgäuer Hauptkamm", "Oberstdorf, Nebelhorn, Fellhorn", "DE-BY"),
    "AT-08-02": ("Allgäuer Alpen West", "Kleinwalsertal, Ifen, Widderstein", "AT-08"),
    "DE-BY-11": ("Allgäuer Vorberge", "Hörner, Nagelfluhkette, Hochgrat", "DE-BY"),
    "AT-07-01": ("Allgäuer Alpen Ost (Tirol)", "Tannheimer Seite, Lechtal-Rand", "AT-07"),
}
EAWS = "https://static.avalanche.report/eaws_bulletins/{d}/{d}-{src}.json"
LEVELS = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "very_high": 5}
PROBLEMS = {"new_snow": "Neuschnee", "wind_slab": "Triebschnee", "persistent_weak_layers": "Altschnee",
            "wet_snow": "Nassschnee", "gliding_snow": "Gleitschnee", "cornices": "Wechten",
            "favourable_situation": "Günstige Situation", "no_distinct_avalanche_problem": "kein ausgeprägtes Problem"}
ASPECT_DE = {"E": "O", "NE": "NO", "SE": "SO"}
TENDENCY = {"increasing": "steigend", "steady": "gleichbleibend", "decreasing": "abnehmend"}

LIFT_URL = "https://www.ok-bergbahnen.com/info-service/anlagen-pistenstatus/"
BAHNEN = {  # Bergbahn-Block auf der Statusseite -> Anzeigename
    "Fellhornbahn": "Fellhorn", "Kanzelwandbahn": "Kanzelwand", "Nebelhornbahn": "Nebelhorn",
    "Söllereckbahn": "Söllereck", "Ifenbahn": "Ifen", "Heubergbahn": "Heuberg",
    "Walmendingerhornbahn": "Walmendingerhorn",
}
STATUS = ("geöffnet", "geschlossen", "in Vorbereitung", "außer Betrieb")


def _get(url, **kw):
    r = requests.get(url, headers=UA, timeout=25, **kw)
    r.raise_for_status()
    return r


# ---------------------------------------------------------------- Wetter
def _dir(deg):
    return "" if deg is None else ["N", "NO", "O", "SO", "S", "SW", "W", "NW"][int((deg + 22.5) % 360 // 45)]


def weather_met(name, lat, lon, alt) -> list[dict]:
    """MET Norway Locationforecast, auf Tageswerte (Ortszeit) verdichtet.
    Neuschnee = Niederschlag (mm) x 1 cm/mm bei <= 0 °C, anteilig bis +1,5 °C."""
    js = _get("https://api.met.no/weatherapi/locationforecast/2.0/complete",
              params=dict(lat=lat, lon=lon, altitude=alt)).json()
    ts = js["properties"]["timeseries"]
    days = defaultdict(lambda: dict(snow=0.0, precip=0.0, t=[], wind=[], dirs=[], sun=0.0))
    for k, e in enumerate(ts):
        t = dt.datetime.fromisoformat(e["time"].replace("Z", "+00:00")).astimezone(TZ)
        nxt = dt.datetime.fromisoformat(ts[k + 1]["time"].replace("Z", "+00:00")) if k + 1 < len(ts) else None
        step = 1 if "next_1_hours" in e["data"] and (nxt is None or (nxt - t).total_seconds() <= 3600) else 6
        det = e["data"]["instant"]["details"]
        blk = e["data"].get("next_1_hours" if step == 1 else "next_6_hours")
        if not blk:
            continue
        mm = blk["details"].get("precipitation_amount", 0) or 0
        temp = det["air_temperature"]
        frac = 1 if temp <= 0 else max(0.0, 1 - temp / 1.5)
        d = days[t.date().isoformat()]
        d["precip"] += mm
        d["snow"] += mm * frac
        d["t"].append(temp)
        d["wind"].append(det["wind_speed"] * 3.6)
        d["dirs"].append(det["wind_from_direction"])
        for h in range(step):  # Sonnenstunden grob aus Bewölkung, 8–16 Uhr
            if 8 <= (t.hour + h) % 24 < 16:
                cl = max(det.get("cloud_area_fraction_medium", 0), det.get("cloud_area_fraction_high", 0) * 0.6,
                         det.get("cloud_area_fraction_low", 0) * 0.5) if "cloud_area_fraction_medium" in det \
                    else det["cloud_area_fraction"]
                d["sun"] += max(0, 1 - cl / 85)  # Tiefe Wolken liegen oft unter dem Gipfel
    out = []
    for date in sorted(days):
        d = days[date]
        if len(d["t"]) < 3:
            continue
        tmax = max(d["t"])
        freezing = round(alt + tmax * 155, -1)
        dirs = d["dirs"]
        out.append(dict(
            date=date, snow_cm=round(d["snow"]), precip_mm=round(d["precip"], 1),
            tmin=round(min(d["t"])), tmax=round(tmax), wind_kmh=round(max(d["wind"])),
            wind_dir=_dir(sorted(dirs)[len(dirs) // 2]), sun_h=round(min(d["sun"], 8.5), 1),
            snowline=int(max(400, min(3000, freezing - 300)) // 100 * 100) if d["precip"] > 1 else None,
        ))
    return out


def weather_openmeteo(name, lat, lon, alt) -> list[dict]:
    js = _get("https://api.open-meteo.com/v1/forecast", params=dict(
        latitude=lat, longitude=lon, elevation=alt, timezone="Europe/Berlin", forecast_days=7,
        daily="snowfall_sum,precipitation_sum,temperature_2m_max,temperature_2m_min,"
              "wind_speed_10m_max,wind_direction_10m_dominant,sunshine_duration")).json()
    if js.get("error"):
        raise RuntimeError(js.get("reason"))
    d = js["daily"]
    return [dict(date=t, snow_cm=round(d["snowfall_sum"][i] or 0), precip_mm=d["precipitation_sum"][i],
                 tmin=round(d["temperature_2m_min"][i]), tmax=round(d["temperature_2m_max"][i]),
                 wind_kmh=round(d["wind_speed_10m_max"][i] or 0), wind_dir=_dir(d["wind_direction_10m_dominant"][i]),
                 sun_h=round((d["sunshine_duration"][i] or 0) / 3600, 1), snowline=None)
            for i, t in enumerate(d["time"])]


def fetch_weather(warnings: list) -> tuple[dict, str]:
    out, used = {}, set()
    for spot in SPOTS:
        for fn, label in ((weather_met, "MET Norway"), (weather_openmeteo, "Open-Meteo")):
            try:
                out[spot[0]] = fn(*spot)
                used.add(label)
                break
            except Exception as e:  # noqa: BLE001
                warnings.append(f"{label} für {spot[0]} nicht abrufbar ({str(e)[:80]}).")
    return out, " + ".join(sorted(used)) or "keine"


# ---------------------------------------------------------------- Lawinen
def _elev(b):
    if not b:
        return ""
    v = b.get("lowerBound") or b.get("upperBound")
    v = "Waldgrenze" if v == "treeline" else f"{v} m"
    return f"oberhalb {v}" if b.get("lowerBound") else f"unterhalb {v}"


def fetch_avalanche(warnings: list) -> dict:
    """Neuestes verfügbares Bulletin (morgen ab ca. 17 Uhr, sonst heute) je Warndienst."""
    today = dt.datetime.now(TZ).date()
    cache, res = {}, {}
    for rid, (name, area, src) in AVA_REGIONS.items():
        for date in (today + dt.timedelta(days=1), today):
            key = (src, date)
            if key not in cache:
                try:
                    cache[key] = _get(EAWS.format(d=date.isoformat(), src=src)).json()["bulletins"]
                except Exception:  # noqa: BLE001
                    cache[key] = None
            bl = cache[key]
            b = next((b for b in bl or [] if any(r["regionID"] == rid for r in b["regions"])), None)
            if b:
                ratings = [(LEVELS.get(r["mainValue"], 0), _elev(r.get("elevation"))) for r in b.get("dangerRatings", [])]
                hi = max(ratings)[0] if ratings else None
                lo = min(ratings)[0] if ratings else None
                probs = []
                for p in b.get("avalancheProblems", []):
                    asp = [ASPECT_DE.get(a, a) for a in p.get("aspects", [])]
                    probs.append(dict(type=PROBLEMS.get(p["problemType"], p["problemType"]),
                                      aspects=asp if len(asp) < 8 else ["alle"], elev=_elev(p.get("elevation"))))
                tend = (b.get("tendency") or [{}])[0].get("tendencyType")
                res[rid] = dict(name=name, area=area, level=hi, low=lo, valid=date.isoformat(),
                                ratings=[f"Stufe {lv} {el}".strip() for lv, el in ratings],
                                problems=probs, tendency=TENDENCY.get(tend, ""))
                break
        else:
            res[rid] = dict(name=name, area=area, level=None, error="kein Bulletin gefunden")
            warnings.append(f"Lawinenbericht {name} nicht abrufbar.")
    return res


# ---------------------------------------------------------------- Lifte
def fetch_lifts() -> list[dict]:
    txt = _get(LIFT_URL).text
    txt = html.unescape(re.sub(r"<[^>]+>", "\n", re.sub(r"(?s)<(script|style)\b.*?</\1>", "", txt)))
    L = [l.strip() for l in txt.splitlines() if l.strip()]
    out = []
    for i, line in enumerate(L[:-1]):
        if line not in BAHNEN or L[i + 1] not in STATUS:
            continue
        try:
            j = next(k for k in range(i + 2, min(i + 30, len(L))) if L[k] == "Lifte:")
        except StopIteration:
            continue
        p = next((k for k in range(j, min(j + 80, len(L))) if L[k] == "Pisten:"), None)
        e = next((k for k in range(p or j, min((p or j) + 200, len(L))) if L[k].endswith(":") and L[k] != "Pisten:"), None)
        km = next((L[k - 1] for k in range(i, j) if L[k] == "Geöffnete Pisten" and "km" in L[k - 1]), None)
        km = km or next((L[k + 1] for k in range(i, j) if L[k] == "Geöffnete Pisten" and k + 1 < j), None)
        note = next((L[k] for k in range(j - 1, i, -1) if len(L[k]) > 40), "")
        lifts = [(L[k - 1], L[k]) for k in range(j + 2, p or j) if L[k] in STATUS]
        pistes = [(L[k - 1], L[k]) for k in range(p + 1, e or p) if L[k] in STATUS] if p else []
        out.append(dict(
            name=BAHNEN[line], status=L[i + 1], km=km, note=note[:220],
            open=[n for n, s in lifts if s == "geöffnet"], closed=[n for n, s in lifts if s != "geöffnet"],
            pistes_open=sum(s == "geöffnet" for _, s in pistes), pistes_total=len(pistes),
        ))
    if not out:
        raise RuntimeError("Statusseite enthielt keine erkennbaren Bergbahnen")
    return out
