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
| No filter | 100.0% (95% CI 99.9-100.0%, n = 5000) |
| Fixed stop at 5 m | 83.4% (95% CI 82.3-84.4%, n = 5000) |
| Fixed stop at 8 m | 0.3% (95% CI 0.2-0.5%, n = 5000) |
| Ordinary (non-predictive) CBF | 100.0% (95% CI 99.9-100.0%, n = 5000) |
| **Predictive CBF** | **0.0% (95% CI 0.0-0.1%, n = 5000)** |
| **Predictive CBF, tight reach (new)** | **0.0% (95% CI 0.0-0.1%, n = 5000)** |

* **Sudden dart:** predictive CBF harm 0.0% (95% CI 0.0-0.1%, n = 5000).
* **A well-chosen fixed stop does almost as well at the defaults** (8 m above). **When conditions move away from the defaults,** a fixed stop distance breaks first. With a child at 4.5 m/s, the 8 m stop gives 100.0% harm against 0.0% for the predictive CBF.
* **Gateway attacks:** 20,000 malformed or forged commands in the tests; 0 were accepted, and none started movement or the blade.

**What it does not solve (reported, not hidden).**

* **Child first seen 3-6 m away:** 87.9% (95% CI 86.9-88.7%, n = 5000) harm. Most of these trials are physically unavoidable for any controller.
* **Sensor stuck but reporting healthy:** 100.0% (95% CI 99.9-100.0%, n = 5000) harm with one sensor, 50.8% (95% CI 49.5-52.2%, n = 5000) with a second, different sensor.
* **Child passing nearby:** the original filter stopped for 100.0% of children passing 2.5-8 m away. The tighter variant (RESULTS §9) fixes two causes: a flaw in the decay condition and a bug in the exit rule. In a grid of children passing 3-12 m away, stops for children who were never in danger fall from 49.6% to 28.0% with the 1.5 s blade, and from 60.8% to 0.6% with a 0.5 s blade, with no harm in either filter's run-at, dart or pass-then-turn tests. With the 1.5 s blade, children passing 5-7 m away still stop it: the 0.15 s latency and the guaranteed velocity error leave no room. The price: in the randomized test with broken assumptions, the new filter harmed in 52 trials where the original did not (and 5 the other way round). The original filter's extra caution was also a margin against wrong assumptions.

**The biggest levers are physical.** Blade stop time dominates both harm and unneeded stops. At 2 s instead of the assumed 1.5 s, predictive-CBF harm is 7.4%; at 3 s, 63.6%. A 0.5 s blade brake is what makes near-zero unneeded stops possible.
