"""One entry point for training, experiments, and interactive simulation.
Run: python run.py
"""
import argparse
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)

# Some browser uploads flatten the project into a single directory.
# Restore only known files. Existing package files and results take priority.
PROJECT_FILES = {
    "g31sim": (
        "__init__.py",
        "config.py",
        "control.py",
        "experiments.py",
        "features.py",
        "group_live.py",
        "live.py",
        "model.py",
        "pedestrians.py",
        "plots.py",
        "sensitivity.py",
        "traffic.py",
        "validate_sind.py",
    ),
    "outputs": (
        "fig1_primary_metric.png",
        "fig2_secondary_metrics.png",
        "fig3_robustness.png",
        "fig4_prediction_error_by_type.png",
        "fig5_by_pedestrian_type.png",
        "model_metrics.json",
        "paired_bootstrap_exploratory.csv",
        "pedestrian_dataset.csv.gz",
        "results_main_by_type.csv",
        "results_main_per_session.csv",
        "results_main_summary.csv",
        "results_robustness_per_session.csv",
        "results_robustness_summary.csv",
        "rf_model.joblib",
    ),
}


def restore_project_layout():
    for folder, names in PROJECT_FILES.items():
        directory = ROOT / folder
        for name in names:
            source = ROOT / name
            destination = directory / name
            if destination.exists() or not source.is_file():
                continue
            directory.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=directory) as staging:
                staged = Path(staging) / name
                shutil.copyfile(source, staged)
                if not destination.exists():
                    staged.replace(destination)

    required = ("model.py", "group_live.py", "control.py", "config.py",
                "traffic.py", "features.py", "pedestrians.py")
    missing = [name for name in required if not (ROOT / "g31sim" / name).is_file()]
    if missing:
        raise SystemExit("Missing project files: " + ", ".join(missing))


restore_project_layout()

from g31sim.model import OUT, load_model, train
from g31sim.group_live import GroupCrossing
MODEL = None
WORLD = None
JOB = None
JOB_NAME = None
LOCK = threading.RLock()
JOBS = {'train': 'g31sim.model',
    'experiments': 'g31sim.experiments',
    'sensitivity': 'g31sim.sensitivity',
    'validate': 'g31sim.validate_sind'}

def model():
    global MODEL
    if MODEL is None:
        MODEL = load_model()
        MODEL.n_jobs = 1
    return MODEL

def result_files():
    return [p.name for p in sorted(OUT.iterdir()) if p.suffix in ('.csv', '.json', '.png', '.gz', '.joblib')]

def status():
    p = OUT / 'pipeline.log'
    return {'job': JOB_NAME,
        'running': JOB is not None and JOB.poll() is None,
        'exit': JOB.poll() if JOB else None,
        'log': p.read_text(errors='replace')[-5000:] if p.exists() else '',
        'files': result_files()}

class Handler(BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass

    def send_data(self, data, kind='application/json; charset=utf-8', code=200, attachment=None):
        if isinstance(data, dict) or isinstance(data, list):
            data = json.dumps(data, allow_nan=False).encode()
        elif isinstance(data, str):
            data = data.encode()
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        if attachment:
            self.send_header('Content-Disposition', f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        try:
            p = urlparse(self.path)
            q = parse_qs(p.query)
            if p.path == '/':
                return self.send_data((ROOT / 'dashboard.html').read_bytes(), 'text/html; charset=utf-8')
            if p.path == '/api/status':
                return self.send_data(status())
            if p.path == '/api/results':
                f = OUT / 'results_main_summary.csv'
                m = OUT / 'model_metrics.json'
                rows = list(csv.DictReader(f.open())) if f.exists() else []
                met = json.loads(m.read_text()) if m.exists() else {}

                def clean(x):
                    if isinstance(x, float) and (not __import__('math').isfinite(x)):
                        return None
                    if isinstance(x, dict):
                        return {k: clean(v) for k, v in x.items()}
                    if isinstance(x, list):
                        return [clean(v) for v in x]
                    return x
                return self.send_data(clean({'rows': rows, 'metrics': met, 'files': result_files()}))
            if p.path == '/api/download':
                name = q.get('name', [''])[0]
                if name not in result_files():
                    return self.send_data({'error': 'File not found'}, code=404)
                return self.send_data((OUT / name).read_bytes(), 'application/octet-stream', attachment=name)
            if p.path == '/api/figure':
                name = q.get('name', [''])[0]
                if name not in result_files() or not name.endswith('.png'):
                    return self.send_data({'error': 'File not found'}, code=404)
                return self.send_data((OUT / name).read_bytes(), 'image/png')
            if p.path == '/api/session':
                with LOCK:
                    if WORLD is None:
                        return self.send_data({'error': 'Start a trial first'}, code=400)
                    return self.send_data(WORLD.snapshot())
            if p.path == '/api/trace':
                with LOCK:
                    if WORLD is None or WORLD.actual is None:
                        return self.send_data({'error': 'Complete crossing first'}, code=400)
                    import io
                    b = io.StringIO()
                    rows = WORLD.export_trace()
                    w = csv.DictWriter(b, fieldnames=list(rows[0]))
                    w.writeheader()
                    w.writerows(rows)
                    return self.send_data(b.getvalue(), 'text/csv; charset=utf-8', attachment='live_crossing.csv')
            return self.send_data({'error': 'Not found'}, code=404)
        except Exception as e:
            return self.send_data({'error': str(e)}, code=500)

    def do_POST(self):
        global WORLD, MODEL, JOB, JOB_NAME
        try:
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))) or b'{}')
            with LOCK:
                if self.path == '/api/start':
                    if JOB and JOB.poll() is None and (JOB_NAME == 'train'):
                        raise ValueError('Training in progress')
                    WORLD = GroupCrossing(model(), **body)
                    return self.send_data(WORLD.snapshot())
                if self.path == '/api/step':
                    if WORLD is None:
                        raise ValueError('Start a trial first')
                    state = WORLD.advance(body.get('target'), body.get('targets'), body.get('action'))
                    return self.send_data(state)
                if self.path == '/api/stop':
                    WORLD = None
                    return self.send_data({'ok': True})
                if self.path == '/api/job':
                    if JOB and JOB.poll() is None:
                        raise ValueError('A pipeline job is already running')
                    name = body['name']
                    mod = JOBS[name]
                    args = []
                    if name == 'validate':
                        data = Path(body.get('data', '')).expanduser()
                        if not body.get('data') or not data.is_dir():
                            raise ValueError('Provide the actual SinD Data folder')
                        args = ['--data', str(data.resolve())]
                    if body.get('quick') and name in ('train', 'experiments'):
                        args += ['--quick']
                    if name == 'train':
                        if WORLD is not None and (not WORLD.done):
                            raise ValueError('End the current trial before retraining')
                        MODEL = None
                    OUT.mkdir(exist_ok=True)
                    with (OUT / 'pipeline.log').open('w') as log:
                        JOB = subprocess.Popen([sys.executable,
                            '-u',
                            '-m',
                            mod,
                            *args], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
                    JOB_NAME = name
                    return self.send_data(status())
                return self.send_data({'error': 'Not found'}, code=404)
        except Exception as e:
            return self.send_data({'error': str(e)}, code=400)

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--no-browser', action='store_true')
    p.add_argument('--quick', action='store_true')
    a = p.parse_args()
    OUT.mkdir(exist_ok=True)
    if not (OUT / 'rf_model.joblib').exists():
        train(quick=a.quick)
    srv = ThreadingHTTPServer(('127.0.0.1', a.port), Handler)
    url = f'http://127.0.0.1:{a.port}'
    print('SafeFlow AI:', url, flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
if __name__ == '__main__':
    main()
