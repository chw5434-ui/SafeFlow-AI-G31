from g31sim.model import load_model
from g31sim.group_live import GroupCrossing
m = load_model()
m.n_jobs = 1

def check(s, prev):
    for k, r in s['systems'].items():
        if r['deadline'] is not None:
            assert r['deadline'] + 1e-09 >= prev.get(k, 0)
            prev[k] = r['deadline']
        if s['phase'] == 'walk' and any((not p['finished'] for p in s['people'])):
            assert r['code'] == 'W'

def auto(scenario, count, directions, stop):
    w = GroupCrossing(m,
        scenario=scenario,
        count=count,
        directions=directions,
        stop_seconds=stop,
        traffic='high',
        mix=True)
    prev = {}
    reverse = False
    stop_seen = 0
    partial = False
    for _ in range(4000):
        s = w.advance()
        check(s, prev)
        reverse |= any((p['speed'] < -0.01 for p in s['people']))
        stop_seen = max(stop_seen, max((p['stop_s'] for p in s['people'])))
        partial |= any((p['finished'] for p in s['people'])) and s['actual'] is None
        if s['done']:
            break
    assert s['done'] and s['queue0'] >= 20
    assert s['actual'] == max((p['finish'] for p in s['people']))
    if scenario in ('reverse', 'combined'):
        assert reverse
    if scenario in ('long_stop', 'combined'):
        assert stop_seen >= stop - 0.1 and s['systems']['fixed']['override_count'] >= 1
    if count > 1:
        assert partial
    assert all((r['target_remaining'] >= 0 for r in w.export_trace()))
    print(scenario,
        count,
        directions,
        'PASS',
        s['actual'],
        's; max stop',
        stop_seen,
        's; reverse',
        reverse,
        flush=True)
for spec in [('normal',
    1,
    'same',
    30), ('reverse',
    1,
    'same',
    30), ('long_stop',
    1,
    'same',
    120), ('combined',
    4,
    'mixed',
    45), ('normal',
    10,
    'mixed',
    30)]:
    auto(*spec)
w = GroupCrossing(m, mode='manual', count=3, directions='mixed', traffic='high')
prev = {}
for _ in range(70):
    s = w.advance(targets={'1': 0, '2': 0, '3': 0})
    check(s, prev)
assert s['phase'] == 'walk'
for _ in range(20):
    s = w.advance(targets={'1': 4, '2': 4, '3': 4})
    check(s, prev)
for _ in range(20):
    s = w.advance(targets={'1': 0, '2': 10, '3': 4})
    check(s, prev)
assert s['people'][0]['exit'] == 'returned'
for _ in range(1300):
    s = w.advance(targets={'2': 10, '3': 4})
    check(s, prev)
assert s['actual'] is None and s['people'][2]['stop_s'] > 120 and (s['systems']['fixed']['override_count'] >= 1)
for _ in range(1500):
    s = w.advance(targets={'3': 10})
    check(s, prev)
    if s['done']:
        break
assert s['done'] and s['people'][1]['exit'] == 'destination' and (s['people'][2]['exit'] == 'destination')
print('manual 3 mixed / return to origin / >120s hold PASS', s['actual'], 's')
