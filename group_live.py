"""V2 interactive group crossing; existing V1 model/batch experiments stay unchanged.
The learned model is single-person, forward-only. Reverse/long stops are out-of-distribution.
A separate occupancy interlock, not AI, prevents green while any pedestrian is inside.
"""
import math
import numpy as np
from . import config as C
from .features import FeatureTracker, FEATURES
from .control import FixedTimeController, RuleBasedController, AIController, make_timer
from .pedestrians import generate_session
from .traffic import VehicleQueue, initial_queue, classify
L, DT = (C.CROSSWALK_LENGTH_M, C.DT)
TYPES = list(C.PEDESTRIAN_TYPES)

class GroupCrossing:

    def __init__(self, model, mode='auto', traffic='low', ped_type='adult', seed=7, selected='ai', scenario='normal', count=1, directions='same', reverse_m=2, stop_seconds=30, mix=False):
        if mode not in ('auto',
            'manual') or traffic not in ('low',
            'high') or selected not in ('fixed',
            'rule',
            'ai'):
            raise ValueError('Invalid mode, traffic or controller')
        if ped_type not in TYPES or scenario not in ('normal',
            'stops',
            'slow',
            'reverse',
            'long_stop',
            'combined') or directions not in ('same',
            'opposite',
            'mixed'):
            raise ValueError('Invalid scenario')
        count = int(count)
        reverse_m = float(reverse_m)
        stop_seconds = float(stop_seconds)
        if not 1 <= count <= 10 or not 0.5 <= reverse_m <= 3.5 or (not 5 <= stop_seconds <= 120):
            raise ValueError('Count 1–10, reverse 0.5–3.5 m, stop 5–120 s')
        self.mode, self.traffic, self.ped_type, self.selected = (mode, traffic, ped_type, selected)
        self.scenario, self.reverse_m, self.stop_seconds = (scenario, reverse_m, stop_seconds)
        self.rng = np.random.default_rng(seed)
        self.queue = VehicleQueue(traffic, self.rng)
        self.controllers = [FixedTimeController(), RuleBasedController(), AIController(model)]
        self.timers = {c.name: make_timer(c, traffic) for c in self.controllers}
        self.pred = {c.name: None for c in self.controllers}
        self.override = {k: False for k in self.timers}
        self.override_count = {k: 0 for k in self.timers}
        self.override_steps = {k: 0 for k in self.timers}
        self.actual = None
        self.done = False
        self.phase = 'approach'
        self.phase_ticks = 0
        self.tick = 0
        self.cross_tick = 0
        self.queue0 = None
        self.log = []
        self.trace = []
        self.last_features = None
        self.people = []
        for i in range(count):
            typ = TYPES[i % len(TYPES)] if mix else ped_type
            direction = -1 if directions == 'opposite' or (directions == 'mixed' and i % 2) else 1
            kw = {'forced_stops': 2,
                'irregularity': 2.0} if scenario == 'stops' else {'speed_override': 0.35} if scenario == 'slow' else {}
            session = generate_session(i, self.rng, ped_type=typ, **kw) if mode == 'auto' else None
            if session is not None and session.x[-1] < L:
                raise ValueError('Generated path did not finish. Try another seed.')
            self.people.append(dict(id=i + 1,
                type=typ,
                direction=direction,
                progress=-float(np.sum(session.approach_v) * DT) if session is not None else -3.0,
                speed=0.0,
                approach=[],
                tracker=None,
                session=session,
                path_i=0,
                entered=False,
                finish=None,
                exit=None,
                reversed=False,
                stopped=False,
                reverse_left=0.0,
                stop_left=0.0,
                hold=False,
                still_steps=0,
                features=None,
                predictions={},
                error_rows=[]))

    def _phase(self, p):
        self.phase = p
        self.phase_ticks = 0

    def _move(self, p, target, lo, hi):
        target = float(target)
        if not math.isfinite(target):
            raise ValueError('Invalid target')
        target = min(hi, max(lo, target))
        delta = max(-3 * DT, min(3 * DT, target - p['progress']))
        p['progress'] += delta
        p['speed'] = delta / DT

    def _start(self):
        self.queue.queue = initial_queue(self.traffic, self.rng)
        self.queue0 = self.queue.queue
        self.traffic = classify(self.queue0)
        self.timers = {c.name: make_timer(c, self.traffic) for c in self.controllers}
        for p in self.people:
            p['progress'] = 0.0
            p['speed'] = max(0.0, p['approach'][-1] if p['approach'] else 0.0)
            p['tracker'] = FeatureTracker(np.array(p['approach'][-30:]), L)
        self._phase('walk')
        self._observe()

    def _auto_move(self, p):
        # Scripted reversal and long stops apply to the first pedestrian only.
        stress = p['id'] == 1
        if stress and self.scenario in ('reverse', 'combined') and (not p['reversed']) and (p['progress'] >= 4):
            p['reversed'] = True
            p['reverse_left'] = self.reverse_m
        if p['hold']:
            p['speed'] = 0.0
            return
        if p['reverse_left'] > 1e-08:
            step = min(p['reverse_left'], DT)
            self._move(p, p['progress'] - step, 0, L)
            p['reverse_left'] -= step
            return
        if stress and self.scenario in ('long_stop', 'combined') and (not p['stopped']) and (p['progress'] >= 5):
            p['stopped'] = True
            p['stop_left'] = self.stop_seconds
        if p['hold'] or p['stop_left'] > 1e-08:
            p['speed'] = 0.0
            p['stop_left'] = max(0.0, p['stop_left'] - DT) if not p['hold'] else p['stop_left']
            return
        s = p['session']
        i = p['path_i']
        j = min(i + 1, s.n_steps - 1)
        delta = max(0.0, float(s.x[j] - s.x[i]))
        p['path_i'] = j
        if i == j:
            delta = max(0.3, float(s.desired_speed)) * DT
        self._move(p, p['progress'] + delta, 0, L)

    def _observe(self):
        # The forward-only model sees reverse motion as zero forward speed.
        t = self.cross_tick * DT
        decision = self.cross_tick % 10 == 0
        active = [p for p in self.people if p['finish'] is None]
        for p in active:
            f = p['tracker'].step(max(0.0, p['speed']), p['progress'], t)
            p['features'] = f
            self.trace.append(dict(pedestrian_id=p['id'],
                ped_type=p['type'],
                direction=p['direction'],
                t=round(t, 2),
                position=round(p['progress'] if p['direction'] == 1 else L - p['progress'], 4),
                progress=round(p['progress'], 4),
                signed_speed=round(p['speed'], 4),
                **f))
        self.last_features = active[0]['features'] if active else self.last_features
        if decision and active:
            X = np.array([[p['features'][k] for k in FEATURES] for p in active])
            results = {c.name: c.predict_batch(X) for c in self.controllers if c.adaptive}
            for i, p in enumerate(active):
                p['predictions'] = {k: float(vals[i]) for k, vals in results.items()}
            for c in self.controllers:
                k = c.name
                val = max((float(v) for v in results[k])) if c.adaptive else None
                self.pred[k] = val
                tm = self.timers[k]
                if self.cross_tick == 0:
                    tm.start(val if val is not None else 0.0)
                else:
                    tm.update(t, val)
            self.log.append(dict(t=round(t, 2),
                position=active[0]['progress'],
                speed=active[0]['speed'],
                active_ids=[p['id'] for p in active],
                **self.pred,
                **{k + '_left': tm.remaining(t) for k, tm in self.timers.items()},
                **{k + '_deadline': tm.end for k, tm in self.timers.items()}))
            for p in active:
                p['error_rows'].append((t, dict(p['predictions'])))

    def advance(self, target=None, targets=None, action=None):
        if self.done:
            return self.snapshot()
        targets = dict(targets or {})
        if target is not None:
            targets.setdefault('1', target)
        if action and self.phase == 'walk' and (self.actual is None) and (self.mode == 'auto'):
            p = next((p for p in self.people if p['id'] == int(action.get('id',
                0)) and p['finish'] is None), None)
            if p:
                if action.get('kind') == 'hold':
                    p['hold'] = True
                elif action.get('kind') == 'resume':
                    p['hold'] = False
                    p['stop_left'] = 0.0
                elif action.get('kind') == 'reverse':
                    p['reverse_left'] = min(self.reverse_m, max(0.0, p['progress'] - 0.2))
                    p['hold'] = False
                    p['stop_left'] = 0.0
        self.tick += 1
        self.phase_ticks += 1
        if self.phase == 'approach':
            for p in self.people:
                if self.mode == 'auto':
                    i = min(self.phase_ticks - 1, len(p['session'].approach_v) - 1)
                    p['speed'] = float(p['session'].approach_v[i])
                    p['progress'] = min(0.0, p['progress'] + p['speed'] * DT)
                else:
                    self._move(p, targets.get(str(p['id']), p['progress']), -3, 0)
                p['approach'].append(max(0.0, p['speed']))
            if self.phase_ticks >= 30 and (self.mode == 'auto' or all((p['progress'] >= -1e-07 for p in self.people))):
                for p in self.people:
                    p['progress'] = 0.0
                    p['speed'] = 0.0
                self._phase('yellow')
        elif self.phase == 'yellow' and self.phase_ticks >= round(C.YELLOW_S / DT):
            self._phase('all_red_in')
        elif self.phase == 'all_red_in' and self.phase_ticks >= round(C.ALL_RED_S / DT):
            self._start()
        elif self.phase == 'walk':
            self.cross_tick += 1
            t = self.cross_tick * DT
            if self.actual is None:
                for p in self.people:
                    if p['finish'] is not None:
                        continue
                    if self.mode == 'auto':
                        self._auto_move(p)
                    else:
                        self._move(p, targets.get(str(p['id']), p['progress']), 0, L)
                    p['still_steps'] = p['still_steps'] + 1 if abs(p['speed']) < 0.1 else 0
                    if p['progress'] > 0.15:
                        p['entered'] = True
                    if p['progress'] >= L - 1e-07 or (p['entered'] and p['progress'] <= 1e-07 and (p['speed'] < 0)):
                        p['finish'] = round(t, 4)
                        p['exit'] = 'destination' if p['progress'] >= L - 1e-07 else 'returned'
                        p['speed'] = 0.0
                if all((p['finish'] is not None for p in self.people)):
                    self.actual = round(t, 4)
                else:
                    self._observe()
            for k, tm in self.timers.items():
                on = self.actual is None and t + 1e-08 >= tm.end
                if on:
                    self.override_steps[k] += 1
                    self.override_count[k] += int(not self.override[k])
                self.override[k] = on
            if self.actual is not None and t >= max((self.release_at(k) for k in self.timers)) + C.ALL_RED_S - 1e-08:
                self._phase('done')
                self.done = True
        self.queue.step(DT, self.code(self.selected) == 'G')
        return self.snapshot()

    def release_at(self, k):
        return None if self.actual is None else max(self.actual, self.timers[k].end)

    def code(self, k):
        if self.phase == 'approach':
            return 'G'
        if self.phase == 'yellow':
            return 'Y'
        if self.phase == 'all_red_in':
            return 'R'
        if self.phase == 'done':
            return 'G'
        if self.actual is None:
            return 'W'
        t = self.cross_tick * DT
        end = self.release_at(k)
        return 'W' if t + 1e-08 < end else 'R' if t + 1e-08 < end + C.ALL_RED_S else 'G'

    def export_trace(self):
        finish = {p['id']: p['finish'] for p in self.people}
        exits = {p['id']: p['exit'] for p in self.people}
        predictions = {(p['id'], round(t, 2)): vals for p in self.people for t, vals in p['error_rows']}
        return [{**r,
            'rule_prediction': predictions.get((r['pedestrian_id'], r['t']), {}).get('rule'),
            'ai_prediction': predictions.get((r['pedestrian_id'], r['t']), {}).get('ai'),
            'target_remaining': round(finish[r['pedestrian_id']] - r['t'], 4),
            'exit': exits[r['pedestrian_id']]} for r in self.trace]

    def snapshot(self):
        t = self.cross_tick * DT
        systems = {}
        for k, tm in self.timers.items():
            r = dict(code=self.code(k),
                prediction=self.pred[k],
                initial=tm.initial,
                deadline=tm.end,
                left=tm.remaining(t) if tm.end is not None else None,
                extensions=tm.extensions,
                override=self.override[k],
                override_count=self.override_count[k],
                override_s=round(self.override_steps[k] * DT, 2))
            if self.actual is not None:
                r.update(insufficient=tm.initial < self.actual,
                    unnecessary=max(tm.end - self.actual, 0.0),
                    mae=float(np.mean([abs(row[k] - (self.actual - row['t'])) for row in self.log])) if k != 'fixed' else None)
            systems[k] = r
        people = [dict(id=p['id'],
            type=p['type'],
            direction=p['direction'],
            progress=round(p['progress'], 4),
            x=round(p['progress'] if p['direction'] == 1 else L - p['progress'], 4),
            speed=round(p['speed'], 3),
            stop_s=round(p['still_steps'] * DT, 1),
            finished=p['finish'] is not None,
            finish=p['finish'],
            exit=p['exit'],
            hold=p['hold'],
            predictions=p['predictions']) for p in self.people]
        return dict(phase=self.phase,
            time=round(self.tick * DT, 2),
            elapsed=round(t, 2),
            x=people[0]['x'],
            speed=people[0]['speed'],
            traffic=self.traffic,
            queue=self.queue.queue,
            queue0=self.queue0,
            passed=self.queue.passed,
            mode=self.mode,
            ped_type=self.ped_type,
            selected=self.selected,
            actual=self.actual,
            done=self.done,
            systems=systems,
            last_features=self.last_features,
            history=self.log[-180:],
            people=people,
            active_count=sum((not p['finished'] for p in people)) if self.phase == 'walk' else 0,
            scenario=self.scenario)
