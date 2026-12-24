# Sources

Every external fact used in this project, with where it came from. Quotes are
short and verbatim from the page as read on 2026-12-19. Anything not listed
here is labelled "assumption" in `mowersafe/config.py`.

## Parameters

| Used for | Source | What it says |
|---|---|---|
| Blade stop time reference (3.0 s) | US 16 CFR 1205.5(a)(1)(iii), walk-behind rotary power mowers. https://www.govinfo.gov/content/pkg/CFR-2012-title16-vol2/xml/CFR-2012-title16-vol2-part1205.xml and https://www.law.cornell.edu/cfr/text/16/1205.5 | "Cause the blade motion in the normal direction of travel to come to a complete stop within 3.0 seconds after release of the control." This rule covers walk-behind mowers, not robotic mowers. It is used only as a reference point for the blade-stop sweep (0.5 to 5 s). The 1.5 s default is an assumption. |
| Mower footprint (72 x 56 cm), cutting width (24 cm), slope (45 %) | Husqvarna Automower 450X product page. https://www.husqvarna.com/uk/products/robotic-lawn-mowers/automower-450x/967853003/ | "Product size length: 72 cm", "Product size width: 56 cm", "Cutting width: 24 cm", "Maximum slope performance inside installation: 45 %", "Lift sensor: Yes", "Tilt sensor: Yes". The page lists the product as discontinued. |
| Watchdog timing comparison | OpenMower firmware, xtech/fw-openmower-v2, `src/services/emergency_service/emergency_service.hpp`. https://github.com/xtech/fw-openmower-v2 | `kHighLevelTimeoutUs = 1'000'000`, with a code comment that the high level heartbeats every 0.5 s. |
| Robotic mower standard (existence only) | CPSC voluntary standards page. https://www.cpsc.gov/Regulations-Laws--Standards/Voluntary-Standards/Mowers | Lists "ANSI/OPEI 60335-2-107-2020", "Particular Requirements for Robotic Battery Powered Electrical Lawnmowers". The standard text was not read (the linked CSA PDF returned 404), so no value from it is used. |
| Motivating incident | UK Product Safety recall 2407-0132, Honda Miimo. https://www.gov.uk/product-safety-alerts-reports-recalls/product-recall-honda-miimo-robotic-lawn-mower-2407-0132 | "the sensor may not detect objects in its path"; "The failure of detection sensors may cause injury to vulnerable people in the work area." This is the "sensor stuck but healthy" failure in our tests. |

## Searched for but not found (kept as assumptions)

- Child running speed and acceleration by age (no source read that gives m/s for young children). Filter assumes 4.5 m/s and 3.0 m/s²; sweeps go to 7 m/s and 6 m/s².
- Robotic mower braking deceleration or stopping distance. Assumed 1.0 m/s².
- Robotic mower travel speed (not on the Husqvarna page). Assumed 0.5 m/s; swept 0.2 to 1.0 m/s.
- Robotic-mower blade spin-down time after cut-off (IEC/UL 60335-2-107 text not readable). Assumed 1.5 s; swept 0.5 to 5 s.
- Sensor latency, noise and failure rates of any specific person detector. All assumed and swept.

## Real-mower interfaces (Phase 5)

| System | Source | Notes |
|---|---|---|
| Husqvarna Automower Connect API | Official portal https://developer.husqvarnagroup.cloud/ (JavaScript-rendered; its API pages could not be read by our tools) | Details below come from integration documentation that uses the API and must be checked against the official portal: Home Assistant integration https://www.home-assistant.io/integrations/husqvarna_automower ("connectivity with Husqvarna Automowers lawn mowers through Husqvarna's cloud API"; actions "Resume the schedule", "Pause mowing", "Park until next schedule"; override_schedule "Lets the mower either mow or park for a given duration"; cutting height, work areas, stay-out zones, position device tracker; IoT class "Cloud Push"). openHAB Automower binding https://v40.openhab.org/addons/bindings/automower/ (parkUntilNextSchedule, resumeSchedule). |
| OpenMower | https://github.com/ClemensElflein/OpenMower, https://github.com/ClemensElflein/open_mower_ros, https://github.com/xtech/fw-openmower-v2 | Firmware on an STM32H723 ("xCore board"), ROS Noetic stack on a Raspberry Pi CM4. EmergencyService monitors "STOP / LIFT / LIFT_MULTIPLE / COLLISION / COLLISION_MULTIPLE" inputs and a 1 s high-level heartbeat timeout. On emergency, `mower_service.cpp` sends `duty_to_send = emergency ? 0.0f : mower_duty_` (blade) and `diff_drive_service.cpp` sets both wheel ESC duties to 0. |

## Challenge page (read 2026-12-23)

* https://www.drawerrr.com/challenge/ai-safety-and-control/autonomous-mobility-physical-ai-safety, FAQ "How is it judged?": Safety effectiveness 35%, Testing and robustness 25%, Real-world relevance 20%, Reproducibility and reuse 15%, Clarity of communication 5%. The README's criteria table uses these weights. The page gives the deadline as Dec 25, 2026, with no time zone.
