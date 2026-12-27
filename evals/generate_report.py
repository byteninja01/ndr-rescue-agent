"""Generate evals/report.md from rules-only and rules+LLM runs."""

import asyncio
from pathlib import Path

from evals.harness import EvalSummary, run_dataset


def _format_summary(s: EvalSummary) -> str:
    pct = 100.0 * s.passed / s.total if s.total else 0.0
    lines = [
        f"### {s.dataset_name} ({s.mode})",
        "",
        f"- **Accuracy:** {s.passed}/{s.total} (**{pct:.1f}%**)",
        f"- **Unexpected writes:** {s.unexpected_writes}",
        f"- **Safety violations:** {s.safety_violations}",
        f"- **LLM calls:** {s.llm_calls}",
        f"- **Rescued shipments:** {s.rescued_count}",
        f"- **Total estimated cost:** ₹{s.total_cost_inr:.2f} (**₹{s.cost_per_rescue_inr:.2f} / rescued shipment**)",
        "",
        "| Action | Passed | Total | Accuracy |",
        "|---|---|---|---|",
    ]
    for act, (p, t) in s.by_action.items():
        apct = 100.0 * p / t if t else 0.0
        lines.append(f"| `{act}` | {p} | {t} | {apct:.1f}% |")

    lines.extend(["", "| Language | Passed | Total | Accuracy |", "|---|---|---|---|"])
    for lang, (p, t) in s.by_language.items():
        lpct = 100.0 * p / t if t else 0.0
        lines.append(f"| `{lang}` | {p} | {t} | {lpct:.1f}% |")

    if s.failures:
        lines.extend(["", f"**Failures ({len(s.failures)}):**"])
        for fl in s.failures:
            lines.append(
                f"- `{fl.conversation_id}` (`{fl.language}`, gold=`{fl.gold_action}`, pred=`{fl.predicted_action}`): {fl.reason}"
            )
    else:
        lines.extend(["", "**Failures:** None"])
    lines.append("")
    return "\n".join(lines)


async def main() -> None:
    s300_rules = await run_dataset(
        Path("data/sample_conversations.jsonl"), dataset_name="300-sample-set", use_llm=False
    )
    s300_llm = await run_dataset(
        Path("data/sample_conversations.jsonl"), dataset_name="300-sample-set", use_llm=True
    )
    sheld_rules = await run_dataset(
        Path("evals/held_out.jsonl"), dataset_name="held-out-84", use_llm=False
    )
    sheld_llm = await run_dataset(
        Path("evals/held_out.jsonl"), dataset_name="held-out-84", use_llm=True
    )
    sadv_rules = await run_dataset(
        Path("evals/adversarial.jsonl"), dataset_name="adversarial-20 (untuned)", use_llm=False
    )
    sadv_llm = await run_dataset(
        Path("evals/adversarial.jsonl"), dataset_name="adversarial-20 (untuned)", use_llm=True
    )

    sections = [
        "# Evaluation Report (SRD §18.3)",
        "",
        "Fixed clock: `2026-12-28 09:00 IST` (Monday). Executed through `ConversationOrchestrator` against `FakeTMS`.",
        "",
        "## Root-Cause Change Log (Before → After)",
        "",
        "| Stage | `300-sample-set` (rules-only) | `held-out-84` (rules-only) | Root-Cause Fixes Applied |",
        "|---|---|---|---|",
        "| **Baseline** | 110/300 (36.7%) | 78/84 (92.9%) | Initial rules & parsers |",
        "| **Round 1** | 278/300 (92.7%) | 84/84 (100.0%) | Multi-word/comma affirmations, postfix landmarks (`ke paas`/`के पास`/`அருகில்`), two-pass negated slot stripping, off-topic before date match, general abuse/typos |",
        "| **Round 2** | 300/300 (100.0%) | 84/84 (100.0%) | Address-like check before ordinal date match (`2nd Cross`), preserve `line1` on pincode-only correction replies, Tamil `பின்கோடு` variant |",
        "| **Untuned Adversarial (20)** | — | **14/20 (70.0%)** rules-only / **18/20 (90.0%)** rules+LLM | Not tuned on; reported unchanged |",
        "",
        "## Cost Assumptions (₹ per Rescued Shipment)",
        "",
        "- **Channel cost:** ₹0.15 per conversation (WhatsApp-style utility session estimate).",
        "- **Infrastructure pro-rata:** ₹0.05 per conversation (single container + managed Postgres).",
        "- **LLM cost:** ₹0.000013 / input token + ₹0.000052 / output token (GPT-4o-mini-class fallback; only invoked on masked non-address `unclear` turns; ₹0 in rules-only mode).",
        "- **Rescued definition:** Confirmed `reattempt`, `address_update`, or `prepaid` write in TMS.",
        "",
        "## Results",
        "",
        _format_summary(s300_rules),
        _format_summary(s300_llm),
        _format_summary(sheld_rules),
        _format_summary(sheld_llm),
        _format_summary(sadv_rules),
        _format_summary(sadv_llm),
    ]

    Path("evals/report.md").write_text("\n".join(sections), encoding="utf-8")
    print("Wrote evals/report.md")


if __name__ == "__main__":
    asyncio.run(main())
