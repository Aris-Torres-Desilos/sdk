from flask import Flask, render_template, request, redirect, url_for, jsonify
import os
import json
import signal
import subprocess
from typing import Optional
from sdk import generate_docker_commands

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECTS_DIR = os.path.join(APP_DIR, "projects")

app = Flask(__name__)


# -------------------------
# Process helper functions
# -------------------------
PID_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs', 'bg.pid')


def _read_pid() -> Optional[int]:
    try:
        if not os.path.exists(PID_FILE):
            return None
        s = open(PID_FILE, 'r', encoding='utf-8').read().strip()
        if not s:
            return None
        return int(s)
    except Exception:
        return None


def _is_running(pid: int) -> bool:
    try:
        if os.name == 'nt':
            # Use tasklist to check if pid exists (works on Windows)
            completed = subprocess.run(['tasklist', '/FI', f'PID eq {pid}'], capture_output=True, text=True)
            out = completed.stdout + completed.stderr
            # If the pid is present, the output will contain the PID number
            return str(pid) in out
        else:
            # Unix-like: signal 0 to test existence
            os.kill(pid, 0)
            return True
    except Exception:
        return False


def _kill_pid(pid: int) -> bool:
    try:
        if os.name == 'nt':
            # Force terminate on Windows
            completed = subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True, text=True)
            return completed.returncode == 0
        else:
            os.kill(pid, signal.SIGTERM)
            return True
    except Exception:
        return False




def list_projects():
    if not os.path.isdir(PROJECTS_DIR):
        return []
    return [d for d in os.listdir(PROJECTS_DIR) if os.path.isdir(os.path.join(PROJECTS_DIR, d))]


def read_state(project_name: str):
    path = os.path.join(PROJECTS_DIR, project_name, "state.json")
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def list_cfgs(project_name: str):
    cfg_dir = os.path.join(PROJECTS_DIR, project_name, "cfg-files")
    if not os.path.isdir(cfg_dir):
        return []
    return [f for f in os.listdir(cfg_dir) if os.path.isfile(os.path.join(cfg_dir, f))]


@app.route("/")
def index():
    projects = list_projects()
    return render_template("index.html", projects=projects)


@app.route("/project/<project_name>")
def project_view(project_name: str):
    projects = list_projects()
    if project_name not in projects:
        return redirect(url_for('index'))

    state = read_state(project_name)
    cfgs = list_cfgs(project_name)
    selected_cfg = request.args.get('cfg')
    commands = None
    cfg_path_display = None
    if selected_cfg:
        # build path
        cfg_path = selected_cfg
        if not os.path.isabs(cfg_path):
            cfg_path = os.path.join(PROJECTS_DIR, project_name, 'cfg-files', selected_cfg)
        if os.path.isfile(cfg_path):
            commands_lists = generate_docker_commands(cfg_path)
            # convert lists to strings for display
            commands = [" ".join(c) for c in commands_lists]
            cfg_path_display = cfg_path

    return render_template(
        "project.html",
        projects=projects,
        project_name=project_name,
        state=state,
        cfgs=cfgs,
        selected_cfg=selected_cfg,
        commands=commands,
        cfg_path_display=cfg_path_display,
    )


@app.route("/project/<project_name>/commands.json")
def project_commands_json(project_name: str):
    cfg = request.args.get('cfg')
    if not cfg:
        return jsonify({"error": "cfg parameter required"}), 400
    cfg_path = cfg if os.path.isabs(cfg) else os.path.join(PROJECTS_DIR, project_name, 'cfg-files', cfg)
    if not os.path.isfile(cfg_path):
        return jsonify({"error": "cfg not found", "path": cfg_path}), 404
    cmds = generate_docker_commands(cfg_path)
    # return as array of string commands
    return jsonify({"cfg": cfg, "path": cfg_path, "commands": [" ".join(c) for c in cmds]})


@app.route('/process_info')
def process_info():
    """Return JSON with PID and running status (from logs/bg.pid)."""
    pid = _read_pid()
    if not pid:
        return jsonify({"pid": None, "running": False})
    running = _is_running(pid)
    return jsonify({"pid": pid, "running": running})


@app.route('/process_kill', methods=['POST'])
def process_kill():
    """Attempt to kill the PID stored in logs/bg.pid. Returns JSON result."""
    pid = _read_pid()
    if not pid:
        return jsonify({"ok": False, "msg": "No PID file found."}), 400

    if not _is_running(pid):
        # remove stale pid file
        try:
            os.remove(PID_FILE)
        except Exception:
            pass
        return jsonify({"ok": False, "msg": f"Process {pid} is not running."}), 400

    ok = _kill_pid(pid)
    if ok:
        try:
            os.remove(PID_FILE)
        except Exception:
            pass
        return jsonify({"ok": True, "msg": f"Process {pid} terminated."})
    else:
        return jsonify({"ok": False, "msg": f"Failed to terminate process {pid}."}), 500


if __name__ == "__main__":
    # Run the dev server on port 8080 by default (changed from 5000)
    app.run(debug=True, host='127.0.0.1', port=8080)
