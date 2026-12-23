#!/usr/bin/env python3
"""DRILL bookkeeping — with a live track on both blocks, does play-history
double? (Both engines report their own on-air events to the same DB.)"""

import sys, os, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import measure as M

T = "select count(*) from cc_playout_history;"
L = "select count(*) from cc_listener_count;"
S = "select count(*) from cc_service_register;"
before = (int(M.psql(T) or 0), int(M.psql(L) or 0), int(M.psql(S) or 0))
print("before  history/listeners/services:", before)
pa, pb = M.push_harbor(18101), M.push_harbor(18103)
time.sleep(75)
M.stop_push()
after = (int(M.psql(T) or 0), int(M.psql(L) or 0), int(M.psql(S) or 0))
d = tuple(a - b0 for a, b0 in zip(after, before))
print("after   history/listeners/services:", after)
print("deltas: history +{}  listener-samples +{}  service-rows +{}".format(*d))
print("NOTE: listener samples are polled independently by EACH block's stats")
print("      thread -> doubling here means every downstream listener report")
print("      (UI widget, directory pings) is multiplied by block count.")
print(
    "NOTE: harbor/live-source sessions may not create history rows at all"
    " (history tracks scheduled items) - the decisive measurement lands"
    " with seed.py scheduled items; this run is the pre-baseline."
)
