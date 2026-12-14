# AI-assisted code (Claude, Anthropic) - see AI_DISCLOSURE.md
"""Robot-ready task schedule export for RotaShift (advisory output; a human approves before any actuation).

Turns the top-ranked rotation plan into a machine-readable, provenance-labelled schedule that any ground robot,
UAV or IoT controller can consume through a small adapter. No vendor-specific commands are generated.
Units: depth in mm, volume in litres (1 mm over 1 m2 = 1 L), nutrients in kg nutrient/ha, dates ISO-8601.
"""
import calendar, datetime as dt, json, math
from agronomy import water_drought, nutrient_recommendation

SCHEMA_VERSION = "rotashift-tasks/1.0"
SLOT_ORDER = ["rabi", "kharif1", "kharif2"]
NUTRIENTS = ["N", "P", "K", "S", "Mg", "Zn", "B", "Mo", "Organic_t_ha"]

def _eom(y, m): return dt.date(y, m, calendar.monthrange(y, m)[1])

def slot_window(slot, year):
    """Season windows used by the scoring model: rabi Nov-Feb, kharif-1 Mar-Jun, kharif-2 Jul-Oct (rabi starts in `year`)."""
    return {"rabi": (dt.date(year, 11, 1), _eom(year + 1, 2)), "kharif1": (dt.date(year + 1, 3, 1), _eom(year + 1, 6)),
            "kharif2": (dt.date(year + 1, 7, 1), _eom(year + 1, 10))}[slot]

def _irrigation_events(start, end, need_mm, area_m2, interval_days, max_event_mm):
    if need_mm <= 0: return []
    days = (end - start).days + 1; n = min(max(1, days // interval_days), math.ceil(need_mm / max_event_mm)); depth = need_mm / n
    return [{"type": "irrigation", "date": (start + dt.timedelta(days=int((k + 0.5) * days / n))).isoformat(), "depth_mm": round(depth, 3),
             "volume_l": round(depth * area_m2, 3), "exceeds_max_event_mm": depth > max_event_mm, "autonomy": "robot_capable_after_approval"} for k in range(n)]

def _imaging_passes(start, end, interval_days, cloud_gap_months):
    out, d = [], start
    while d <= end:
        gap = d.month in cloud_gap_months
        out.append({"type": "imaging_pass", "date": d.isoformat(), "platform": "ground_robot_or_uav", "purpose": "vegetation and soil-surface imaging",
                    "reason": "optical satellite composites unavailable in these months in the study data" if gap else "routine monitoring",
                    "priority": "high" if gap else "normal", "autonomy": "robot_capable_after_approval"})
        d += dt.timedelta(days=interval_days)
    return out

def build_schedule(daily, crops, barc, plan, *, site_id, year, climate_source, synthetic, soil_class="Medium", area_m2=100.0, irrigation_mm=0.0,
                   dT=0.0, rain_factor=1.0, event_interval_days=7, max_event_mm=25.0, imaging_interval_days=7, cloud_gap_months=(6, 7, 8)):
    w = water_drought(daily, crops, plan, irrigation_mm, dT, rain_factor); nut = nutrient_recommendation(plan, barc, soil_class)
    doc = {"schema": SCHEMA_VERSION, "advisory_only": True, "human_approval_required": True, "dry_run": True, "not_for_field_use": bool(synthetic),
           "provenance": {"site_id": site_id, "climate_source": climate_source, "synthetic_inputs": bool(synthetic), "soil_fertility_class": soil_class,
                          "scenario": {"warming_c": dT, "rainfall_factor": rain_factor}, "plan": list(plan)},
           "actuation_profile": {"plot_area_m2": area_m2, "event_interval_days": event_interval_days, "max_event_mm": max_event_mm}, "seasons": []}
    for i, (slot, crop) in enumerate(zip(SLOT_ORDER, plan)):
        s, e = slot_window(slot, year); need = float(w.irrigation_needed_mm.iloc[i]); n = nut.iloc[i]
        tasks = [{"type": "season_window", "crop": crop, "earliest": s.isoformat(), "latest": e.isoformat(), "autonomy": "human_decision"}]
        tasks += _irrigation_events(s, e, need, area_m2, event_interval_days, max_event_mm)
        tasks.append({"type": "nutrient_reference", "unit": "kg nutrient/ha", "values": {k: str(n[k]) for k in NUTRIENTS}, "yield_goal": str(n["yield_goal"]),
                      "source": "BARC FRG-2024 (reference range, not a prescription)", "autonomy": "advisory_only"})
        tasks.append({"type": "calibration_check", "date": s.isoformat(), "purpose": "check in-situ sensors before use as ground truth", "autonomy": "human_decision"})
        tasks += _imaging_passes(s, e, imaging_interval_days, set(cloud_gap_months))
        doc["seasons"].append({"slot": slot, "crop": crop, "window": {"start": s.isoformat(), "end": e.isoformat()}, "irrigation_need_mm": round(need, 3),
                               "drought_rating": str(w.drought_risk.iloc[i]), "tasks": tasks})
    return doc

def validate_schedule(doc):
    """Return a list of problems (empty list = valid)."""
    p = []
    if doc.get("schema") != SCHEMA_VERSION: p.append("wrong schema version")
    if not (doc.get("advisory_only") and doc.get("human_approval_required") and doc.get("dry_run")): p.append("safety flags must default to True")
    if doc.get("provenance", {}).get("synthetic_inputs") and not doc.get("not_for_field_use"): p.append("synthetic inputs must set not_for_field_use")
    area = doc["actuation_profile"]["plot_area_m2"]
    for s in doc["seasons"]:
        a, b = s["window"]["start"], s["window"]["end"]; depth = 0.0
        for t in s["tasks"]:
            if "date" in t and not (a <= t["date"] <= b): p.append(f"{s['slot']}: {t['type']} outside season window")
            if t["type"] == "irrigation":
                depth += t["depth_mm"]
                if t["depth_mm"] < 0 or abs(t["volume_l"] - t["depth_mm"] * area) > 0.01: p.append(f"{s['slot']}: irrigation volume inconsistent")
            if t["type"] == "nutrient_reference" and t["autonomy"] != "advisory_only": p.append(f"{s['slot']}: nutrient task must be advisory_only")
        if abs(depth - s["irrigation_need_mm"]) > 0.01: p.append(f"{s['slot']}: event depths do not sum to irrigation need")
    return p

def to_messages(doc, prefix="rotashift/tasks"):
    """Generic publish/subscribe messages (MQTT-style) for robot-capable tasks only; advisory and human-decision tasks are not published."""
    site = doc["provenance"]["site_id"]
    return [{"topic": f"{prefix}/{site}/{s['slot']}/{t['type']}", "qos": 1, "retain": False, "payload": {**t, "dry_run": doc["dry_run"], "not_for_field_use": doc["not_for_field_use"]}}
            for s in doc["seasons"] for t in s["tasks"] if t["autonomy"] == "robot_capable_after_approval"]

def dump(doc, path):
    with open(path, "w", encoding="utf-8") as f: json.dump(doc, f, indent=2, ensure_ascii=False)
