"""Relatório de custo/métricas por step e total (FR-7, porta de _print_metrics da POC)."""

from __future__ import annotations

from sdd_core.cost import CostLedger


def render(ledger: CostLedger) -> str:
    if not ledger.entries:
        return "Nenhuma métrica disponível."

    cols = ("step", "model", "in", "out", "total", "dur(s)", "USD", "try")
    rows: list[tuple[str, ...]] = []
    tot_in = tot_out = tot_tok = 0
    tot_dur = tot_cost = 0.0

    for e in ledger.entries:
        u = e.usage
        tot_in += u.input_tokens
        tot_out += u.output_tokens
        tot_tok += u.total
        tot_dur += e.duration_s
        tot_cost += e.cost_usd or 0.0
        rows.append((
            e.step_id, e.model_id, str(u.input_tokens), str(u.output_tokens),
            str(u.total), f"{e.duration_s:.1f}",
            f"${e.cost_usd:.5f}" if e.cost_usd is not None else "—", str(e.attempt),
        ))

    rows.append(("TOTAL", "", str(tot_in), str(tot_out), str(tot_tok),
                 f"{tot_dur:.1f}", f"${tot_cost:.5f}", ""))

    widths = [max(len(cols[i]), *(len(r[i]) for r in rows)) for i in range(len(cols))]

    def line(r: tuple[str, ...]) -> str:
        return "  ".join(c.ljust(widths[i]) for i, c in enumerate(r))

    sep = "-" * (sum(widths) + 2 * (len(cols) - 1))
    out = [sep, "CUSTO POR STEP", sep, line(cols), sep]
    out += [line(r) for r in rows[:-1]]
    out += [sep, line(rows[-1]), sep]
    return "\n".join(out)
