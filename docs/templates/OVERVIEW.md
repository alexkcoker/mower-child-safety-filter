# Stop before the child arrives: a predictive safety gateway for robot mowers

*All results are from simulation. Not certified, not proven safe, not for use on a real mower.*

**Problem.** A robotic mower keeps cutting while a child runs onto the lawn. A child can outrun a mower, and the blade keeps spinning for about a second or more after it is cut. A stop that starts when the child is "close" can be too late. In 2024 the UK recalled Honda Miimo mowers because their obstacle sensor could stick and fail to detect people.

**Who it protects.** Children, and anyone else, in a garden where a consumer robot mower is working. It also helps owners and manufacturers who need a single, auditable place where every movement is checked.

**Solution.**

* **One gateway is the only path to the mower.** Every drive, blade and remote command is validated (expiry, replay and range checks; values are never silently corrected) and authorized (signed sources). Only then is it checked by a **predictive control barrier function**, logged and executed. Stop commands bypass everything and run first. A separate watchdog cuts the blade if the gateway stops responding.
* **The filter asks one question every 50 ms:** "If I start stopping now, can any motion the child is capable of reach me before I am stopped *and* the blade has spun down?" If the safety margin H would go negative, it uses the closest safe command. If there is none, it cuts the blade, brakes and **locks**.
* **Only a person at the mower can release it**, and only after the blade is stopped and nobody has been detected for 10 s. There is no automatic restart.

**Headline result (simulation, same seeds for every controller).**

| Child runs at the mower | Harm |
|---|---|
| No filter | {{ R("main","runs_at|none") }} |
| Fixed stop at 5 m | {{ R("main","runs_at|fixed5") }} |
| Fixed stop at 8 m | {{ R("main","runs_at|fixed8") }} |
| Ordinary (non-predictive) CBF | {{ R("main","runs_at|cbf_plain") }} |
| **Predictive CBF** | **{{ R("main","runs_at|pcbf") }}** |

* **Sudden dart:** predictive CBF harm {{ R("main","dart|pcbf") }}.
* **A well-chosen fixed stop does almost as well at the defaults** (8 m above). **When conditions move away from the defaults,** a fixed stop distance breaks first. With a child at 4.5 m/s, the 8 m stop gives {{ P("ofat","child_speed|4.5|fixed8") }} harm against {{ P("ofat","child_speed|4.5|pcbf") }} for the predictive CBF.
* **Gateway attacks:** {{ TESTS("fuzz_commands") }} malformed or forged commands in the tests; {{ TESTS("fuzz_accepted") }} were accepted, and none started movement or the blade.

**What it does not solve (reported, not hidden).**

* **Child first seen 3-6 m away:** {{ R("main","appears|pcbf") }} harm. Most of these trials are physically unavoidable for any controller.
* **Sensor stuck but reporting healthy:** {{ R("day4","Child never detected, sensor reports healthy|pcbf","hit") }} harm with one sensor, {{ R("day4","Child never detected, sensor reports healthy|pcbf2","hit") }} with a second, different sensor.
* **Child passing 2.5-8 m away:** the mower stops unnecessarily {{ P("main","passes|pcbf","unneeded") }} of the time.

**The biggest levers are physical.** Blade stop time dominates harm: at 2 s instead of the assumed 1.5 s, predictive-CBF harm is {{ P("ofat","blade_stop_s|2.0|pcbf") }}; at 3 s, {{ P("ofat","blade_stop_s|3.0|pcbf") }}. Unneeded stops need both a faster blade brake and better handling of children who leave sensor range: together they cut stops for a passing child from {{ P("improve","Passes safely|0.5|exit_off","stopped") }} to {{ P("improve","Passes safely|0.5|exit_on","stopped") }} in simulation.
