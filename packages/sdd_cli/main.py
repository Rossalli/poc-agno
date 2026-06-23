"""CLI do dev (FR-3). Orquestra o Workflow Agno no harness local + loop HITL + relatório.

Comandos:
  sdd validate <arquivo.json>     valida um workflow contra o schema
  sdd list                        lista o catálogo do time (via registry)
  sdd run <nome|arquivo.json>     roda um workflow (registry por nome, ou arquivo local)
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

import typer
from dotenv import load_dotenv

from sdd_core import report
from sdd_core.builder import BudgetStop, InteractionAbort, RunContext, build
from sdd_core.cost import CostLedger
from sdd_core.dispatch import EngineClient, LocalRunner
from sdd_core.env_profile import discover
from sdd_core.hitl import make_reviewer, run_workflow
from sdd_core.identity import Identity
from sdd_core.loader import WorkflowValidationError, load, load_path
from sdd_core.models import Execution, Interaction, WorkflowModel
from sdd_core.secrets import SecretBag

# .env tem prioridade sobre vars já presentes no shell (igual à POC).
load_dotenv(override=True)

app = typer.Typer(add_completion=False, help="Plataforma de workflows SDD (CLI do dev).")

OUTPUT = Path("output")

# Força UTF-8 no stdout/stderr p/ não quebrar em consoles cp1252 (Windows) — vide POC.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


@app.command()
def validate(path: str) -> None:
    """Valida um arquivo de workflow contra o schema + regras de runtime."""
    try:
        wf = load_path(path)
    except (WorkflowValidationError, json.JSONDecodeError) as e:
        typer.secho(f"INVÁLIDO: {e}", fg="red")
        raise typer.Exit(1) from e
    typer.secho(f"OK: '{wf.name}' — {len(wf.steps)} steps", fg="green")


@app.command(name="list")
def list_cmd() -> None:
    """Lista o catálogo de workflows habilitados para o time (via registry)."""
    from sdd_cli.registry_client import RegistryClient

    items = RegistryClient.from_env().list_workflows()
    if not items:
        typer.echo("(catálogo vazio)")
        return
    for it in items:
        typer.echo(f"  {it.get('name')}  v{it.get('version', '?')}  — {it.get('description', '')}")


def _resolve_source(target: str) -> WorkflowModel:
    p = Path(target)
    if p.exists():
        return load_path(p)
    from sdd_cli.registry_client import RegistryClient

    return load(RegistryClient.from_env().get_resolved(target))


@app.command()
def run(
    target: str = typer.Argument(..., help="nome no catálogo OU caminho de um workflow.json"),
    story_id: str = typer.Option(None, "--story-id"),
    repo_name: str = typer.Option(None, "--repo-name"),
    branch: str = typer.Option(None, "--branch"),
    non_interactive: bool = typer.Option(False, "--non-interactive",
                                         help="força interaction=auto (sem TTY)"),
    engine_url: str = typer.Option(None, "--engine-url", envvar="SDD_ENGINE_URL"),
) -> None:
    """Executa um workflow no harness local (steps engine vão para o engine API)."""
    try:
        wf = _resolve_source(target)
    except (WorkflowValidationError, LookupError) as e:
        typer.secho(f"erro: {e}", fg="red")
        raise typer.Exit(1) from e

    if non_interactive:
        wf = wf.model_copy(update={"interaction": Interaction.auto})

    run_id = uuid.uuid4().hex[:8]
    run_dir = OUTPUT / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    profile = discover("local")
    secrets = SecretBag({k: os.environ.get(k.upper(), "") for k in wf.sensitive_inputs})
    ledger = CostLedger(limits=wf)
    local = LocalRunner(profile, secrets, wf.requirements)

    engine = None
    if any(s.execution is Execution.engine for s in wf.steps):
        if not engine_url:
            typer.secho("workflow tem step 'engine' mas --engine-url/SDD_ENGINE_URL não definido", fg="red")
            raise typer.Exit(1)
        engine = EngineClient(base_url=engine_url, headers=Identity.from_env().auth_headers(),
                              requirements=wf.requirements.model_dump())

    inputs = {k: v for k, v in
              {"story_id": story_id, "repo_name": repo_name, "branch": branch}.items() if v}

    ctx = RunContext(run_id=run_id, run_dir=run_dir, workflow=wf, ledger=ledger,
                     local=local, engine=engine, workflow_inputs=inputs,
                     confirm_cb=(lambda _m: True) if non_interactive else _stdin_confirm,
                     log=typer.echo)

    wf_obj = build(wf, ctx)
    reviewer = make_reviewer(wf, run_dir)

    typer.secho(f"\n▶ run {run_id}: {wf.name} ({len(wf.steps)} steps) → {run_dir}", fg="cyan")
    try:
        asyncio.run(run_workflow(wf_obj, inputs, reviewer))
    except BudgetStop as e:
        typer.secho(f"\n⛔ encerrado por budget: {e}", fg="yellow")
    except (InteractionAbort, RuntimeError) as e:
        typer.secho(f"\n✖ run abortado: {e}", fg="red")
        typer.echo(report.render(ledger))
        raise typer.Exit(1) from e

    typer.secho(f"\n✔ concluído. Artefatos em {run_dir.resolve()}", fg="green")
    typer.echo(report.render(ledger))


def _stdin_confirm(msg: str) -> bool:
    try:
        return input(f"{msg} [s/N]: ").strip().lower() in ("s", "y")
    except (EOFError, KeyboardInterrupt):
        return False


if __name__ == "__main__":
    app()
