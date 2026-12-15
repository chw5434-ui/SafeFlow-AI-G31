"""Interactive browser simulation. Uses the SAME Python feature and control code as experiments."""
import numpy as np
from . import config as C
from .features import FeatureTracker, FEATURES
from .control import FixedTimeController, RuleBasedController, AIController, make_timer
from .pedestrians import generate_session
from .traffic import VehicleQueue, initial_queue, classify

L = C.CROSSWALK_LENGTH_M
DT = C.DT

class LiveCrossing:
    def __init__(self, model, mode='auto', traffic='low', ped_type='adult', seed=7, selected='ai', scenario='normal'):
        if mode not in ('auto','manual') or traffic not in ('low','high') or selected not in ('fixed','rule','ai'):
            raise ValueError('Invalid settings')
        if ped_type not in C.PEDESTRIAN_TYPES or scenario not in ('normal','stops','slow'):
            raise ValueError('Invalid pedestrian or scenario')
        self.mode, self.traffic, self.ped_type, self.selected = mode, traffic, ped_type, selected
        self.rng = np.random.default_rng(seed)
        self.queue = VehicleQueue(traffic, self.rng)
        self.controllers = [FixedTimeController(), RuleBasedController(), AIController(model)]
        self.timers = {c.name: make_timer(c, traffic) for c in self.controllers}
        self.pred = {c.name: None for c in self.controllers}
        self.override = {c.name: False for c in self.controllers}
        self.override_count = {c.name: 0 for c in self.controllers}
        self.override_steps = {c.name: 0 for c in self.controllers}
        self.actual = None
        self.log = []
        self.trace = []
        self.approach = []
        self.phase = 'approach'
        self.phase_ticks = 0
        self.tick = 0
        self.cross_tick = 0
        self.x, self.v = -3.0, 0.0
        self.tracker = None
        self.last_features = None
        self.session = None
        if mode == 'auto':
            kw = {'forced_stops':2,'irregularity':2.0} if scenario=='stops' else {'speed_override':0.35} if scenario=='slow' else {}
            self.session = generate_session(0, self.rng, ped_type=ped_type, **kw)
            if self.session.x[-1] < L:
                raise ValueError("Generated crossing did not finish. Start a new trial.")
            self.x = -float(np.sum(self.session.approach_v)*DT)
        self.queue0 = None
        self.done = False

    def _phase(self, phase):
        self.phase, self.phase_ticks = phase, 0

    def _manual_move(self, target, limit):
        # Forward-only geometry matches the training trajectories; max 3 m/s.
        target = min(limit, max(self.x, float(target)))
        nxt = min(target, self.x + 3.0 * DT)
        self.v = max(0.0, (nxt-self.x)/DT)
        self.x = nxt

    def _begin_walk(self):
        # Each demo trial is an independent traffic scenario. Seed queue at WALK
        # so High always has >=20 and Low <20, just as in batch experiments.
        self.queue.queue = initial_queue(self.traffic, self.rng)
        self.queue0 = self.queue.queue
        self.traffic = classify(self.queue0)
        self.timers = {c.name: make_timer(c, self.traffic) for c in self.controllers}
        self.tracker = FeatureTracker(np.array(self.approach[-30:]), L)
        self.x = 0.0
        self.v = self.approach[-1] if self.approach else 0.0
        self.cross_tick = 0
        self._phase('walk')
        self._observe()

    def _observe(self):
        t = self.cross_tick*DT
        self.last_features = self.tracker.step(self.v, self.x, t)
        if self.cross_tick % 10 == 0:
            f = np.array([[self.last_features[k] for k in FEATURES]])
            for c in self.controllers:
                p = float(c.predict_batch(f)[0]) if c.adaptive else None
                self.pred[c.name] = p
                timer = self.timers[c.name]
                if self.cross_tick == 0:
                    timer.start(p if p is not None else 0.0)
                else:
                    timer.update(t,p)
            self.log.append({'t':round(t,2),'position':round(self.x,3), 'speed':round(self.v,3),
                             **{k:self.pred[k] for k in self.pred},
                             **{k+'_left':self.timers[k].remaining(t) for k in self.pred},
                             **{k+'_deadline':self.timers[k].end for k in self.pred}})
        self.trace.append({'t':round(t,2),'position':round(self.x,4),'speed':round(self.v,4), **self.last_features})

    def advance(self, target=None):
        if self.done: return self.snapshot()
        if target is None: target = self.x
        self.tick += 1; self.phase_ticks += 1
        if self.phase == 'approach':
            if self.mode == 'auto':
                i = self.phase_ticks-1
                self.v = float(self.session.approach_v[i]); self.x = min(0.0,self.x+self.v*DT)
            else: self._manual_move(target,0.0)
            self.approach.append(self.v)
            if self.phase_ticks >= 30 and (self.mode=='auto' or self.x >= -1e-7):
                self.x=0.0; self.v=0.0; self._phase('yellow')
        elif self.phase == 'yellow' and self.phase_ticks >= round(C.YELLOW_S/DT): self._phase('all_red_in')
        elif self.phase == 'all_red_in' and self.phase_ticks >= round(C.ALL_RED_S/DT): self._begin_walk()
        elif self.phase in ('walk','clearance'):
            self.cross_tick += 1
            t = self.cross_tick*DT
            if self.actual is None:
                if self.mode=='auto':
                    i=min(self.cross_tick,self.session.n_steps-1)
                    self.x=float(self.session.x[i]); self.v=float(self.session.v[i])
                else: self._manual_move(target,L)
                if self.x >= L-1e-7:
                    self.x=L; self.actual=round(t,4); self.v=0.0
                else: self._observe()
            # Safety override evaluated every 0.1 s, AFTER any scheduled update.
            for k,tm in self.timers.items():
                on=self.actual is None and t+1e-8>=tm.end
                if on:
                    self.override_steps[k]+=1
                    if not self.override[k]: self.override_count[k]+=1
                self.override[k]=on
            if self.actual is not None:
                # keep animating until all 3 shadow systems have released; selected
                # controller drives the physical lights, if connected.
                if t >= max(self.release_at(k) for k in self.timers)+C.ALL_RED_S-1e-8:
                    self._phase('done'); self.done=True
        # Drive only selected system; vehicles are illustrative for that system.
        self.queue.step(DT,self.code(self.selected)=='G')
        return self.snapshot()

    def release_at(self,k):
        if self.actual is None: return None
        return max(self.actual,self.timers[k].end)

    def code(self,k):
        if self.phase=='approach': return 'G'
        if self.phase=='yellow': return 'Y'
        if self.phase=='all_red_in': return 'R'
        if self.phase=='done': return 'G'
        if self.actual is None: return 'W'
        t=self.cross_tick*DT; end=self.release_at(k)
        if t+1e-8<end: return 'W'
        if t+1e-8<end+C.ALL_RED_S: return 'R'
        return 'G'

    def snapshot(self):
        t=self.cross_tick*DT
        systems={}
        for k,tm in self.timers.items():
            r={'code':self.code(k),'prediction':self.pred[k], 'initial':tm.initial,
               'deadline':tm.end,'left':tm.remaining(t) if tm.end is not None else None,
               'extensions':tm.extensions,'override':self.override[k], 'override_count':self.override_count[k],
               'override_s':round(self.override_steps[k]*DT,2)}
            if self.actual is not None:
                r.update(insufficient=tm.initial<self.actual, unnecessary=max(tm.end-self.actual,0.0),
                         mae=(float(np.mean([abs(row[k]-(self.actual-row['t'])) for row in self.log])) if k!='fixed' else None))
            systems[k]=r
        return {'phase':self.phase,'time':round(self.tick*DT,2),'elapsed':round(t,2), 'x':round(self.x,4),
                'speed':round(self.v,3),'traffic':self.traffic,'queue':self.queue.queue,'queue0':self.queue0,
                'passed':self.queue.passed,'mode':self.mode,'ped_type':self.ped_type,'selected':self.selected,
                'actual':self.actual,'done':self.done,'systems':systems,'last_features':self.last_features,
                'history':self.log[-180:]}
