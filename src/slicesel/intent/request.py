"""``IntentRequest``: o pedido que sai da tradução e entra no resto do ciclo.

Dois tipos, como no 3GPP TR 28.836: entregar um slice novo (``new``, descrito
por um NEST) ou modificar um serviço existente (``modify``, relativo ao estado
atual, que vem do digital twin).
"""

from datetime import timedelta
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from slicesel.nest.schema import NEST, Assumption

DEFAULT_DEADLINE_SOURCE = "pressuposto PoC: prazo por omissão do operador"


class IntentKind(StrEnum):
    NEW = "new"
    MODIFY = "modify"


class Metric(StrEnum):
    """Campos numéricos do NEST que uma modificação pode alterar."""

    DL_THROUGHPUT_MBPS = "dl_throughput_mbps"
    UL_THROUGHPUT_MBPS = "ul_throughput_mbps"
    LATENCY_MS = "latency_ms"
    AVAILABILITY_PCT = "availability_pct"
    MAX_DEVICES = "max_devices"


class ChangeType(StrEnum):
    INCREASE_PERCENT = "increase_percent"
    DECREASE_PERCENT = "decrease_percent"
    SET_ABSOLUTE = "set_absolute"


class Criterion(StrEnum):
    """Os 5 critérios MCDM."""

    QOS_FIT = "qos_fit"
    RESOURCE_COST = "resource_cost"
    ISOLATION = "isolation"
    SLA_RISK = "sla_risk"
    DEPLOYMENT_TIME = "deployment_time"


class PriorityLabel(StrEnum):
    """O LLM só devolve rótulos; os multiplicadores aplicam-se na etapa MCDM."""

    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Priorities(_Model):
    """Um rótulo por critério MCDM."""

    qos_fit: PriorityLabel = PriorityLabel.NORMAL
    resource_cost: PriorityLabel = PriorityLabel.NORMAL
    isolation: PriorityLabel = PriorityLabel.NORMAL
    sla_risk: PriorityLabel = PriorityLabel.NORMAL
    deployment_time: PriorityLabel = PriorityLabel.NORMAL
    energy: PriorityLabel = Field(default=PriorityLabel.NORMAL, exclude=True,
                                  description="Campo legado de pedidos com seis critérios")


_MODIFY_REQUIRED = ("target_slice_id", "metric", "change_type", "value")
_MODIFY_ONLY = (*_MODIFY_REQUIRED, "target_cell_id", "deadline")


class IntentRequest(_Model):
    kind: IntentKind
    priorities: Priorities = Priorities()

    # kind="new"
    nest: NEST | None = None

    # kind="modify"
    target_slice_id: str | None = Field(default=None, min_length=1)
    target_cell_id: int | None = Field(default=None, ge=1)
    metric: Metric | None = None
    change_type: ChangeType | None = None
    value: float | None = Field(
        default=None,
        gt=0,
        description="Percentagem (5 = 5 %) ou, em set_absolute, valor na unidade da métrica",
    )
    deadline: timedelta | None = Field(
        default=None,
        gt=timedelta(0),
        description="Prazo a contar do pedido (ISO 8601, ex.: PT30M); o tradutor não o inventa",
    )

    # campos do pedido que o intent não indicava (os do NEST estão em nest.assumed)
    assumed: tuple[Assumption, ...] = ()

    @model_validator(mode="after")
    def _fields_match_kind(self) -> "IntentRequest":
        if self.kind is IntentKind.NEW:
            required, forbidden = ("nest",), _MODIFY_ONLY
        else:
            required, forbidden = _MODIFY_REQUIRED, ("nest",)
        if missing := [name for name in required if getattr(self, name) is None]:
            raise ValueError(f"kind={self.kind.value} exige: {', '.join(missing)}")
        if extra := [name for name in forbidden if getattr(self, name) is not None]:
            raise ValueError(f"kind={self.kind.value} não aceita: {', '.join(extra)}")
        if self.kind is IntentKind.MODIFY:
            self._check_value()
        return self

    def with_default_deadline(self, deadline: timedelta) -> "IntentRequest":
        """Aplica o prazo por omissão do operador a uma modificação sem prazo."""
        if self.kind is not IntentKind.MODIFY or self.deadline is not None:
            return self
        assumption = Assumption(field="deadline", source=DEFAULT_DEADLINE_SOURCE)
        # model_validate em vez de model_copy, que não validaria o prazo
        return IntentRequest.model_validate(
            {**dict(self), "deadline": deadline, "assumed": (*self.assumed, assumption)}
        )

    def _check_value(self) -> None:
        if self.change_type is ChangeType.DECREASE_PERCENT and self.value >= 100:
            raise ValueError("uma redução tem de ser inferior a 100 %")
        if self.change_type is ChangeType.SET_ABSOLUTE:
            if self.metric is Metric.AVAILABILITY_PCT and self.value > 100:
                raise ValueError("a disponibilidade não pode passar de 100 %")
            if self.metric is Metric.MAX_DEVICES and not self.value.is_integer():
                raise ValueError("o número de dispositivos tem de ser inteiro")
