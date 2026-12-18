# Research graph

```mermaid
flowchart TD
    S([start]) --> C[collect]
    C --> FA[fundamental_analyst] --> TA[technical_analyst] --> FO[forecast_analyst] --> NA[news_analyst] --> SH[shariah_screener]
    SH --> BU[bull] --> BE[bear]
    BE -->|round <= rounds| BU
    BE -->|debate done| RM[risk_manager] --> RD[research_director] --> RW[report_writer] --> V{verifier}
    V -->|issues and retries left| RW
    V -->|passed or retries exhausted| F[finalize] --> E([end])
```

- Analysts run one after another by default to keep one model in memory on small machines. Set `MIZAN_DEBATE__PARALLEL_ANALYSTS=true` to fan them out in parallel.
- State holds only JSON data, so checkpoints are portable and safe to load. With `MIZAN_DEBATE__CHECKPOINT_PATH` set, `MizanGraph.resume(thread_id)` continues a crashed run without repeating finished steps.
- Every node emits a progress event (`MizanGraph.stream`) for live interfaces.

## Verifier

The verifier is deterministic. It splits the draft into sentences and, for every number written in prose, requires a cited fact (`[F:id]`) whose value matches after rounding, in any common scale (raw, percent, thousands, millions, billions). It rejects unknown fact or source ids. Years, ticker codes and period lengths such as "50-day" are not treated as claims.

If the draft fails, the writer gets the exact list of issues and tries again, up to `MIZAN_DEBATE__VERIFIER_MAX_RETRIES` times (default 2). If issues remain, the flagged sentences are removed and the result carries a warning, so an unsupported number never reaches the reader.

## Rating scale

Strong Positive, Positive, Neutral, Negative, Strong Negative, with a 0 to 100 confidence. The rating describes the balance of evidence on the analysis date. It is not a recommendation to trade.
