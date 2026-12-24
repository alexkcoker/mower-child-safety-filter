# Demo voiceover script (about 70 s)

The overview video (`docs/media/overview.mp4`) has burned-in captions. This script is for an optional spoken track. Timings are approximate, and the numbers are the ones shown in the video.

| Time | Picture | Voiceover |
|---|---|---|
| 0:00-0:04 | Title card | "Stopping a robot mower before a child reaches it. Everything you'll see is a simulation." |
| 0:04-0:10 | "Why stopping distance is not enough" | "A child can outrun a mower, and a blade keeps spinning after it is cut. So the question isn't 'is the child close?' It's 'if I start stopping now, could the child still reach me before the blade has stopped?'" |
| 0:10-0:32 | Three mowers side by side, same child, half speed | "Same child, same random seed, three controllers. Left: no filter, it keeps mowing. Middle: a fixed five-metre stop. It does stop, but the blade is still spinning when the child arrives. Right: the predictive filter. The blue line below is its safety margin. When the margin would drop below zero, it stops, early enough that the blade is at rest before the child gets there." |
| 0:32-0:37 | "What happened" card | "The difference is when the stop begins, not how hard it brakes." |
| 0:37-0:42 | "Part 2: the handoff" | "After a stop, the mower locks. Only a person can release it, and there is no automatic restart." |
| 0:42-0:58 | Gateway view with state and alert | "The alert says why it stopped and what is needed. A person presses release while the child is still there: denied. The child walks away. Release needs ten seconds with nobody detected and the blade at rest. Then a three-second countdown, and mowing resumes. The alert is for information; the automatic stop is what protects the child." |
| 0:58-1:07 | Results card | "Across {{ N("main","runs_at|pcbf") }} simulated runs of a child running at the mower: no filter harmed every time, a fixed five-metre stop {{ P("main","runs_at|fixed5") }}, a fixed eight-metre stop {{ P("main","runs_at|fixed8") }}, the predictive filter {{ P("main","runs_at|pcbf") }}. The eight-metre stop is tuned for these defaults; a slightly faster child defeats it. A child who first appears three to six metres away is mostly unavoidable for any controller. A tighter version of the filter stops far less often for children who are only passing: {{ P("nuis","grid|passes|pcbf|1.5|all","unneeded") }} of passes stopped before, {{ P("nuis","grid|passes|pcbf_tight|1.5|all","unneeded") }} now." |
| 1:07-1:14 | "Known failure" card | "And if the sensor never sees the child but says it's fine, one sensor cannot help. A second, different sensor reduces that, but doesn't remove it. This is a simulation, not a certified product." |
