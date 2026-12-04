"""Headless auto-pilot: the same steps as the add-on's Auto-pilot button
(snapshot -> decide -> hold -> apply_moves), run through the API. Logs to stdout."""
import os, sys, time, threading
R = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, R + '/src/top/libs'); sys.path.insert(0, R + '/src/wifi')
import custom_gui as g, intelligent_wifi as W
assert W.LOSS is not None, W.LOSS_ERROR
class Log:
    def log(self, msg, level='info'):
        print(time.strftime('%H:%M:%S'), msg, flush=True)
sim = g.connect(os.environ['SIM_ID'], os.environ['SIM_KEY'], timeout_s=60)
addon, brain = Log(), W.Brain(enabled=False)
period, until = float(os.environ.get('EVERY', 3)), time.time() + float(sys.argv[1])
print(time.strftime('%H:%M:%S'), 'headless auto-pilot on, every %g s' % period, flush=True)
while time.time() < until:
    t = time.time()
    try:
        aps, stas = W.snapshot(sim)
        moves, how = W.decide(sim, addon, brain, aps, stas)
        moves, held = W.hold(moves, stas)
        if held: addon.log('waiting: ' + W._held_text(held))
        if moves:
            addon.log('[%s] %d move(s)' % (how, len(moves)))
            W.apply_moves(sim, addon, moves)
    except Exception as e:
        addon.log('error: %s' % e)
    time.sleep(max(0.0, period - (time.time() - t)))
print(time.strftime('%H:%M:%S'), 'headless auto-pilot off', flush=True)
