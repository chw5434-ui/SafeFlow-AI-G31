"""Run: python test_live.py."""
from g31sim.live import LiveCrossing
from g31sim.model import load_model
m = load_model()
m.n_jobs = 1
for mode in ('auto', 'manual'):
    w = LiveCrossing(m, mode=mode, traffic='high', scenario='stops')
    previous = {}
    for i in range(2500):
        target = None if mode == 'auto' else 0 if w.phase == 'approach' else min(10,
            w.x + 0.1) if w.cross_tick < 30 or w.cross_tick > 250 else w.x
        s = w.advance(target)
        for k, r in s['systems'].items():
            if r['deadline'] is not None:
                assert r['deadline'] >= previous.get(k, 0)
                previous[k] = r['deadline']
            if w.phase == 'walk' and w.actual is None:
                assert r['code'] == 'W'
        if s['done']:
            break
    assert s['done'] and s['queue0'] >= 20
    if mode == 'manual':
        assert s['systems']['fixed']['override_count'] >= 1
    print(mode, 'PASS:', s['actual'], 'seconds')
