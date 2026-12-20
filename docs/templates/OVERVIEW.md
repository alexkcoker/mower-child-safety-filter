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
| **Predictive CBF, tight reach (new)** | **{{ R("tight","main|runs_at|pcbf_tight") }}** |

* **Sudden dart:** predictive CBF harm {{ R("main","dart|pcbf") }}.
* **A well-chosen fixed stop does almost as well at the defaults** (8 m above). **When conditions move away from the defaults,** a fixed stop distance breaks first. With a child at 4.5 m/s, the 8 m stop gives {{ P("ofat","child_speed|4.5|fixed8") }} harm against {{ P("ofat","child_speed|4.5|pcbf") }} for the predictive CBF.
* **Gateway attacks:** {{ TESTS("fuzz_commands") }} malformed or forged commands in the tests; {{ TESTS("fuzz_accepted") }} were accepted, and none started movement or the blade.

**What it does not solve (reported, not hidden).**

* **Child first seen 3-6 m away:** {{ R("main","appears|pcbf") }} harm. Most of these trials are physically unavoidable for any controller.
* **Sensor stuck but reporting healthy:** {{ R("day4","Child never detected, sensor reports healthy|pcbf","hit") }} harm with one sensor, {{ R("day4","Child never detected, sensor reports healthy|pcbf2","hit") }} with a second, different sensor.
* **Child passing nearby:** the original filter stopped for {{ P("main","passes|pcbf","unneeded") }} of children passing 2.5-8 m away. The tighter variant (RESULTS §9) fixes two causes: a flaw in the decay condition and a bug in the exit rule. In a grid of children passing 3-12 m away, stops for children who were never in danger fall from {{ P("nuis","grid|passes|pcbf|1.5|all","unneeded") }} to {{ P("nuis","grid|passes|pcbf_tight|1.5|all","unneeded") }} with the 1.5 s blade, and from {{ P("nuis","grid|passes|pcbf|0.5|all","unneeded") }} to {{ P("nuis","grid|passes|pcbf_tight|0.5|all","unneeded") }} with a 0.5 s blade, with no harm in either filter's run-at, dart or pass-then-turn tests. With the 1.5 s blade, children passing 5-7 m away still stop it: the 0.15 s latency and the guaranteed velocity error leave no room. The price: in the randomized test with broken assumptions, the new filter harmed in {{ S["tight"]["combined_paired"]["newly_harmed"] }} trials where the original did not (and {{ S["tight"]["combined_paired"]["newly_safe"] }} the other way round). The original filter's extra caution was also a margin against wrong assumptions.

**The biggest levers are physical.** Blade stop time dominates both harm and unneeded stops. At 2 s instead of the assumed 1.5 s, predictive-CBF harm is {{ P("ofat","blade_stop_s|2.0|pcbf") }}; at 3 s, {{ P("ofat","blade_stop_s|3.0|pcbf") }}. A 0.5 s blade brake is what makes near-zero unneeded stops possible.
