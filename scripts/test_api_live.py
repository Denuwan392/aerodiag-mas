#!/usr/bin/env python3
import subprocess
import time
import httpx

proc = subprocess.Popen(
    [".venv/bin/uvicorn", "aerodiag.api.server:app", "--host", "127.0.0.1", "--port", "8001"],
    env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin:/opt/homebrew/bin"},
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
)
try:
    with httpx.Client(trust_env=False) as client:
        for _ in range(40):
            try:
                r = client.get("http://127.0.0.1:8001/api/health", timeout=1.0)
                if r.status_code == 200:
                    print("HEALTH:", r.json())
                    break
            except Exception:
                time.sleep(0.3)

        r = client.post(
            "http://127.0.0.1:8001/api/replay/start",
            json={"scenario_id": "Exp_1187_pb_ADAPT-Lite", "strategy": "cooperative_mas", "speed": 180.0},
            timeout=5.0,
        )
        print("START:", r.status_code, r.json())

        for _ in range(50):
            time.sleep(0.5)
            st = client.get("http://127.0.0.1:8001/api/replay/state", timeout=2.0).json()
            if st["finished"]:
                hyp = (st.get("conclusion") or {}).get("primary_hypothesis") or {}
                print("FINISHED:", st["sim_time_s"], "msgs:", st["total_messages"], "conc:", hyp.get("component_id"), hyp.get("fault_mode"), "err:", st.get("evaluation"))
                break

        ev = client.post("http://127.0.0.1:8001/api/replay/evaluate", timeout=5.0)
        print("EVAL:", ev.status_code, ev.json()["metrics"]["component_isolated"], ev.json()["metrics"]["mode_identified"])
finally:
    proc.terminate()
    out, _ = proc.communicate(timeout=5)
    print("SERVER LOG TAIL:\n", out[-1200:])
