"""Cálculo de custo USD e gates de budget (ADR-6, §4.1).

O Agno não precifica Claude — portamos a tabela de preços da POC e estimamos. Os gates
`per_call`/`per_step`/`per_run` são avaliados pelo orquestrador; cada tentativa (retry de
gate/check/técnico) acumula custo (§4.1).

Tabela de preços: USD por 1M tokens (input, output, cache_write, cache_read).
Datada — revisar periodicamente.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sdd_core.models import OnExceed, WorkflowModel

PRICING_DATE = "2026-06-23"

PRICING: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-4": (15.00, 75.00, 18.75, 1.50),
    "claude-sonnet-4": (3.00, 15.00, 3.75, 0.30),
    "claude-haiku-4": (0.80, 4.00, 1.00, 0.08),
    "gpt-4o": (2.50, 10.00, 0.0, 1.25),
    "gpt-4o-mini": (0.15, 0.60, 0.0, 0.075),
}


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


def estimate_cost(model_id: str, usage: TokenUsage) -> float | None:
    """USD estimado para um run, com base no id do modelo e nos tokens. None se desconhecido."""
    for prefix, (p_in, p_out, p_cw, p_cr) in PRICING.items():
        if prefix in model_id:
            return (
                usage.input_tokens * p_in
                + usage.output_tokens * p_out
                + usage.cache_write_tokens * p_cw
                + usage.cache_read_tokens * p_cr
            ) / 1_000_000
    return None


@dataclass
class StepCost:
    step_id: str
    model_id: str
    usage: TokenUsage
    cost_usd: float | None
    duration_s: float = 0.0
    attempt: int = 1


@dataclass
class BudgetVerdict:
    """Resultado de avaliar um gate de budget."""

    exceeded: bool
    action: OnExceed
    scope: str
    detail: str = ""


@dataclass
class CostLedger:
    """Acumula custo por step e total; aplica os gates de budget (§4.1)."""

    limits: WorkflowModel = field(repr=False)
    entries: list[StepCost] = field(default_factory=list)

    @property
    def total_usd(self) -> float:
        return sum(e.cost_usd or 0.0 for e in self.entries)

    def step_total(self, step_id: str) -> float:
        return sum(e.cost_usd or 0.0 for e in self.entries if e.step_id == step_id)

    def account(self, entry: StepCost) -> list[BudgetVerdict]:
        """Registra um custo (de UMA tentativa) e devolve os gates estourados."""
        self.entries.append(entry)
        verdicts: list[BudgetVerdict] = []
        lim = self.limits.limits

        if lim.per_step.max_cost_usd is not None:
            sc = self.step_total(entry.step_id)
            if sc > lim.per_step.max_cost_usd:
                verdicts.append(
                    BudgetVerdict(True, lim.per_step.on_exceed, "per_step",
                                  f"step '{entry.step_id}' ${sc:.4f} > ${lim.per_step.max_cost_usd}")
                )
        if lim.per_run.max_cost_usd is not None:
            tc = self.total_usd
            if tc > lim.per_run.max_cost_usd:
                verdicts.append(
                    BudgetVerdict(True, lim.per_run.on_exceed, "per_run",
                                  f"run ${tc:.4f} > ${lim.per_run.max_cost_usd}")
                )
        return verdicts
