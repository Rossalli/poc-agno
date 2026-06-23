"""Modelos Pydantic v2 — a forma carregada/tipada do workflow JSON (ADR-2).

O JSON Schema (`schemas/workflow.schema.json`) é o contrato de autoria; estes modelos
são a representação em runtime. O `loader` valida o JSON contra o schema e depois faz o
parse para cá. Inclui a normalização de `gate` (compat string `"hma"` → objeto, ADR-5).
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Execution(str, Enum):
    local = "local"
    engine = "engine"


class Interaction(str, Enum):
    ask = "ask"
    auto = "auto"
    fail = "fail"


class OnExceed(str, Enum):
    warning = "warning"
    pause_confirm = "pause-confirm"
    stop = "stop"


class OnReject(str, Enum):
    retry = "retry"
    skip = "skip"
    cancel = "cancel"


class GateType(str, Enum):
    none = "none"
    review = "review"


class OnFail(str, Enum):
    pause = "pause"
    retry = "retry"
    warning = "warning"


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Gate(_Base):
    type: GateType = GateType.none
    on_reject: OnReject = OnReject.retry
    max_retries: int = 3

    @classmethod
    def normalize(cls, value: object) -> Gate:
        """Aceita string (`"none"`/`"hma"`) ou objeto. `"hma"` → review padrão (ADR-5)."""
        if value is None:
            return cls()
        if isinstance(value, str):
            if value == "hma":
                return cls(type=GateType.review, on_reject=OnReject.retry, max_retries=3)
            return cls(type=GateType.none)
        if isinstance(value, Gate):
            return value
        return cls(**value)


class Check(_Base):
    name: str
    on_fail: OnFail = OnFail.warning
    max_retries: int = 1


class ModelSpec(_Base):
    name: str  # alias semântico (ex.: "sonnet", "opus") — resolvido por ambiente (ADR-9)
    extended_thinking: bool = False
    effort: str = "high"


class Uses(_Base):
    skills: list[str] = Field(default_factory=list)
    mcps: list[str] = Field(default_factory=list)


class PerCall(_Base):
    max_context_tokens: int | None = None
    max_output_tokens: int | None = None
    on_exceed: OnExceed = OnExceed.warning


class PerStep(_Base):
    max_iterations: int = 20
    max_cost_usd: float | None = None
    on_exceed: OnExceed = OnExceed.warning


class PerRun(_Base):
    max_cost_usd: float | None = None
    on_exceed: OnExceed = OnExceed.warning


class Limits(_Base):
    per_call: PerCall = Field(default_factory=PerCall)
    per_step: PerStep = Field(default_factory=PerStep)
    per_run: PerRun = Field(default_factory=PerRun)


class Requirements(_Base):
    capabilities: list[str] = Field(default_factory=list)
    min_context_tokens: int = 0


class StepModel(_Base):
    id: str
    prompt: str | None = None
    execution: Execution = Execution.local
    gate: Gate = Field(default_factory=Gate)
    interaction: Interaction | None = None
    uses: Uses = Field(default_factory=Uses)
    model: ModelSpec | None = None
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    checks: list[Check] = Field(default_factory=list)

    @field_validator("gate", mode="before")
    @classmethod
    def _coerce_gate(cls, v: object) -> Gate:
        return Gate.normalize(v)


class WorkflowModel(_Base):
    schema_version: int = 1
    kind: str = "workflow"
    name: str
    version: str = "1.0.0"
    description: str = ""
    interaction: Interaction = Interaction.ask
    requirements: Requirements = Field(default_factory=Requirements)
    limits: Limits = Field(default_factory=Limits)
    inputs: dict[str, object] = Field(default_factory=dict)
    sensitive_inputs: dict[str, object] = Field(default_factory=dict)
    steps: list[StepModel]

    def step_interaction(self, step: StepModel) -> Interaction:
        """Política efetiva: step sobrescreve o run; step `engine` nunca é interativo (ADR-10)."""
        effective = step.interaction or self.interaction
        if step.execution is Execution.engine and effective is Interaction.ask:
            return Interaction.auto
        return effective
