"""Smoke E2E da plataforma SDD — exercita SC-1/SC-2/SC-3 (AT-1..AT-8).

Sobe registry + engine como subprocessos, publica/habilita um workflow, verifica a governança
(404 sem enable) e — se houver ANTHROPIC_API_KEY — roda os fluxos ao vivo (paridade local e split
local+engine). Sem chave, as fases ao vivo são PULADAS com aviso (a governança/plumbing roda sempre).

Uso:
    .venv/Scripts/python.exe scripts/smoke_e2e.py
    .venv/Scripts/python.exe scripts/smoke_e2e.py --keep   # não derruba os servidores no fim

Saída: PASS/FAIL/SKIP por etapa; exit 0 só se nenhuma etapa executada falhar.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PKGS = ROOT / "packages"
PY = sys.executable
REGISTRY_PORT = 8001
ENGINE_PORT = 8002
REGISTRY_URL = f"http://127.0.0.1:{REGISTRY_PORT}"
ENGINE_URL = f"http://127.0.0.1:{ENGINE_PORT}"
TEAM = "squad-smoke"

_results: list[tuple[str, str, str]] = []  # (status, nome, detalhe)


def record(status: str, name: str, detail: str = "") -> None:
    _results.append((status, name, detail))
    print(f"[{status}] {name}" + (f" - {detail}" if detail else ""), flush=True)


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PKGS) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    if extra:
        env.update(extra)
    return env


def start_server(module_app: str, port: int, env: dict[str, str]) -> subprocess.Popen:
    return subprocess.Popen(
        [PY, "-m", "uvicorn", module_app, "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(ROOT), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )


def wait_ready(url: str, timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=2.0).status_code < 500:
                return True
        except Exception:
            time.sleep(0.4)
    return False


def run_cli(args: list[str], env: dict[str, str], timeout: float = 600.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, "-m", "sdd_cli.main", *args],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=timeout,
    )


_AUTH_HINTS = ("authentication_error", "invalid x-api-key", "401", "AuthenticationError")


def live_run(args: list[str], env: dict[str, str], name: str) -> None:
    """Roda um fluxo ao vivo; classifica erro de credencial como SKIP (problema de ambiente)."""
    cp = run_cli(args, env)
    out = (cp.stdout or "") + (cp.stderr or "")
    if cp.returncode == 0:
        record("PASS", name, "ok")
    elif any(h in out for h in _AUTH_HINTS):
        record("SKIP", name, "chave de API inválida/ausente no ambiente")
    else:
        record("FAIL", name, out.strip()[-300:])


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="não derrubar os servidores no fim")
    opts = ap.parse_args()

    has_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    tmpdb = Path(tempfile.mkdtemp(prefix="sdd-smoke-")) / "registry.db"

    reg_env = child_env({"SDD_REGISTRY_DB": str(tmpdb)})
    eng_env = child_env()  # engine usa as chaves "corporativas" do ambiente atual
    cli_env = child_env({"SDD_REGISTRY_URL": REGISTRY_URL, "SDD_TEAM": TEAM,
                         "SDD_ENGINE_URL": ENGINE_URL})

    procs: list[subprocess.Popen] = []
    try:
        # ---- subir servidores ----
        procs.append(start_server("sdd_registry.app:app", REGISTRY_PORT, reg_env))
        procs.append(start_server("sdd_engine.app:app", ENGINE_PORT, eng_env))

        if wait_ready(f"{REGISTRY_URL}/openapi.json"):
            record("PASS", "registry up", REGISTRY_URL)
        else:
            record("FAIL", "registry up", "timeout")
            return summarize()
        if wait_ready(f"{ENGINE_URL}/health"):
            record("PASS", "engine up", json.dumps(httpx.get(f"{ENGINE_URL}/health").json()))
        else:
            record("FAIL", "engine up", "timeout")
            return summarize()

        base = json.loads((ROOT / "examples" / "sdd-padrao.json").read_text(encoding="utf-8"))

        # ---- SC-3: governança (sem chave) ----
        r = httpx.post(f"{REGISTRY_URL}/workflows", json=base, timeout=10)
        record("PASS" if r.status_code == 200 else "FAIL", "publish base (plataforma)",
               f"HTTP {r.status_code}")

        r = httpx.get(f"{REGISTRY_URL}/teams/{TEAM}/workflows/sdd-padrao/resolved", timeout=10)
        record("PASS" if r.status_code == 404 else "FAIL", "AT-3: bloqueia antes de habilitar",
               f"HTTP {r.status_code} (esperado 404)")

        r = httpx.post(f"{REGISTRY_URL}/teams/{TEAM}/workflows/sdd-padrao/enable", timeout=10)
        record("PASS" if r.status_code == 200 else "FAIL", "TL habilita workflow", f"HTTP {r.status_code}")

        r = httpx.get(f"{REGISTRY_URL}/teams/{TEAM}/workflows/sdd-padrao/resolved", timeout=10)
        record("PASS" if r.status_code == 200 else "FAIL", "AT-3: resolve após habilitar",
               f"HTTP {r.status_code} (esperado 200)")

        # overlay com budget excessivo deve ser rejeitado (FR-12 / AT-8 parcial)
        r = httpx.put(f"{REGISTRY_URL}/teams/{TEAM}/workflows/sdd-padrao/overlay",
                      json={"limits": {"per_run": {"max_cost_usd": 9999}}}, timeout=10)
        record("PASS" if r.status_code == 422 else "FAIL", "AT-8: overlay acima do cap rejeitado",
               f"HTTP {r.status_code} (esperado 422)")

        # ---- SC-1 / SC-2: fluxos ao vivo (precisam de chave válida) ----
        if not has_key:
            record("SKIP", "SC-1 paridade local (run sdd-padrao)", "sem ANTHROPIC_API_KEY")
            record("SKIP", "SC-2 split local+engine (run sdd-split-demo)", "sem ANTHROPIC_API_KEY")
        else:
            live_run(["run", "sdd-padrao", "--story-id", "SMOKE-1", "--non-interactive"],
                     cli_env, "SC-1: run sdd-padrao via catálogo")
            live_run(["run", str(ROOT / "examples" / "sdd-split-demo.json"),
                      "--story-id", "SMOKE-2", "--engine-url", ENGINE_URL, "--non-interactive"],
                     cli_env, "SC-2: run split local+engine")

        return summarize()
    finally:
        if not opts.keep:
            for p in procs:
                p.terminate()
            for p in procs:
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()
        else:
            print(f"\n[--keep] servidores no ar: registry {REGISTRY_URL}, engine {ENGINE_URL}")


def summarize() -> int:
    fails = [r for r in _results if r[0] == "FAIL"]
    skips = [r for r in _results if r[0] == "SKIP"]
    print("\n" + "-" * 60)
    print(f"RESUMO: {sum(r[0]=='PASS' for r in _results)} PASS | "
          f"{len(fails)} FAIL | {len(skips)} SKIP")
    if skips:
        print("  (SKIP = fase ao vivo pulada: ANTHROPIC_API_KEY ausente ou inválida)")
    print("-" * 60)
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
