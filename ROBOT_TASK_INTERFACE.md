# Robot-ready task interface (advisory output)
`src/robot_tasks.py` turns the top-ranked RotaShift plan into a JSON schedule (`rotashift-tasks/1.0`) for ground robots, UAV mission planners and IoT controllers. A human approves every schedule; nothing here controls hardware.

**Safety defaults:** `advisory_only`, `human_approval_required` and `dry_run` are true; schedules built from synthetic inputs set `not_for_field_use`; nutrient tasks are advisory only and never published; no vendor-specific commands are generated.

**Task types:** `season_window` (human decision), `irrigation` (date, depth_mm, volume_l; robot-capable after approval), `nutrient_reference` (BARC ranges; advisory), `calibration_check` (human decision), `imaging_pass` (ground robot or UAV; high priority in cloud-gap months, default June-August).

**Irrigation events:** n = min(max(1, floor(D/tau)), ceil(I/dmax)); d = I/n; V = d x A (1 mm over 1 m2 = 1 L). tau = 7 days, dmax = 25 mm (configurable actuation limits, not agronomic advice).

**Use:** `build_schedule(...)`, `validate_schedule(doc)`, `to_messages(doc)` (generic publish/subscribe messages), `dump(doc, path)`. Tests: `python tests/test_robot_tasks.py`. Example: `examples/example_task_schedule_SYNTHETIC.json` (synthetic climate, not Bangladesh data).

AI-assisted code (Claude, Anthropic): see AI_DISCLOSURE.md.
