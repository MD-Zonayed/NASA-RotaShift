# AI-assisted code (Claude, Anthropic) - see AI_DISCLOSURE.md
"""Run from the repo root:  python tests/test_robot_tasks.py   (or: pytest)"""
import sys; sys.path.insert(0, "src")
import copy, pandas as pd
from nasa_power import sample_daily
from scoring import clim_by_slot, rank_plans
from robot_tasks import build_schedule, validate_schedule, to_messages
rd = lambda f: pd.read_csv(f"data/{f}.csv", comment="#"); W = dict(water=5, soil=5, income=5, resilience=5)

def _doc(**kw):
    c, b, d = rd("crops"), rd("barc_frg"), sample_daily(2026)
    plan = rank_plans(c, clim_by_slot(d), 6.7, 0, W).plan[0].split(" > ")
    return build_schedule(d, c, b, plan, site_id="test_site", year=2026, climate_source="SYNTHETIC test climatology", synthetic=True, **kw)

def test_valid_and_safe_defaults():
    doc = _doc(); assert validate_schedule(doc) == []; assert doc["advisory_only"] and doc["human_approval_required"] and doc["dry_run"] and doc["not_for_field_use"]

def test_water_is_conserved_and_scales_with_area():
    a, b = _doc(area_m2=100.0), _doc(area_m2=200.0)
    for sa, sb in zip(a["seasons"], b["seasons"]):
        va = sum(t["volume_l"] for t in sa["tasks"] if t["type"] == "irrigation"); vb = sum(t["volume_l"] for t in sb["tasks"] if t["type"] == "irrigation")
        assert abs(vb - 2 * va) < 0.05; assert abs(va - sa["irrigation_need_mm"] * 100.0) < 0.05

def test_events_respect_max_depth_when_possible():
    doc = _doc(max_event_mm=25.0)
    assert all(t["depth_mm"] <= 25.0 + 1e-9 for s in doc["seasons"] for t in s["tasks"] if t["type"] == "irrigation" and not t["exceeds_max_event_mm"])

def test_nutrients_are_advisory_only_and_not_published():
    doc = _doc(); assert all(t["autonomy"] == "advisory_only" for s in doc["seasons"] for t in s["tasks"] if t["type"] == "nutrient_reference")
    assert not any(m["topic"].endswith("nutrient_reference") or m["topic"].endswith("season_window") for m in to_messages(doc))

def test_cloud_gap_months_get_high_priority_imaging():
    doc = _doc(); passes = [t for s in doc["seasons"] for t in s["tasks"] if t["type"] == "imaging_pass"]
    assert any(t["priority"] == "high" and t["date"][5:7] in ("06", "07", "08") for t in passes); assert all(t["priority"] == "normal" for t in passes if t["date"][5:7] not in ("06", "07", "08"))

def test_validator_catches_tampering():
    doc = _doc(); bad = copy.deepcopy(doc); bad["not_for_field_use"] = False; assert validate_schedule(bad)
    bad = copy.deepcopy(doc); bad["dry_run"] = False; assert validate_schedule(bad)
    bad = copy.deepcopy(doc)
    for t in bad["seasons"][0]["tasks"]:
        if t["type"] == "nutrient_reference": t["autonomy"] = "robot_capable_after_approval"
    assert validate_schedule(bad)

if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"): v(); print("ok", k)
