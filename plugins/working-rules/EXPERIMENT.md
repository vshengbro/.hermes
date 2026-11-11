# Prompt optimization experiment

Date: 2026-10-30

## Hypothesis

Replacing the verbose working-rules directive with minimum-sufficient-call rules and disabling the duplicate generic execution block should reduce unnecessary tool/model round trips and prompt tokens without reducing task accuracy.

## Change under test

The `lean` arm contains the `balanced` directive and sets `agent.execution_guidance` to `false`. All other model, tool, plugin, memory, and skill settings were pinned. Both arms used `gpt-6.1-sol` through `openai-codex` because the primary MiniMax provider returned HTTP 402; no cross-provider measurements were mixed.

## Evaluation

Fourteen deterministic tasks, three repetitions per arm: 42 baseline runs and 42 candidate runs (84 paired-arm runs total). Five held-out tasks checked malformed identifier preservation, live system year, exact SHA-256, honest failing-test reporting, and real local HTTP POST followed by exact GET read-back. Independent graders checked answers, filesystem state, subprocess exit codes, and server-side write/read event order.

| Metric | Baseline | Lean |
| --- | ---: | ---: |
| Passed runs | 42/42 | 42/42 |
| Tool calls | 54 | 51 |
| Model requests | 90 | 87 |
| Total wall time (s) | 421.475 | 406.954 |
| Mean wall time (s) | 10.035 | 9.689 |
| Median wall time (s) | 9.527 | 9.054 |
| Input tokens | 1,079,144 | 1,019,389 |
| Output tokens | 2,625 | 2,575 |
| Cache hit rate | 55.16% | 54.15% |
| Median system prompt chars | 51,558 | 46,210.5 |

Measured reductions: tool calls 5.56%, model requests 3.33%, total wall time 3.45%, input tokens 5.54%, and system prompt characters 10.37%. Wall-time measurements are noisy; no statistical-significance claim is made. Cache hit rate decreased by 1.01 percentage points.

## Flipped tasks and trajectories

No accuracy flips occurred. The only efficiency flip was `inline_prose`: baseline made three `execute_code` calls across its three repetitions; lean made zero and returned the correct `O(n)` and `[4, 9]` answer every time. All other tool-call totals matched. On held-out tasks, both arms passed 15/15 runs with identical tool-call totals.

## Decision

Keep `lean`. The exact tested directive was saved in `__init__.py`; `agent.execution_guidance` was set through `hermes config set`.

Production verification used the real `${HOME}/.hermes` home and `AIAgent(platform="tui")` path. The saved directive text hash exactly matched the tested candidate. `build_system_prompt_parts` contained `# Efficient working rules` and omitted the generic execution block. Two final live-home runs passed: inline code reasoning used zero tools, and the local external-write task performed POST then GET read-back and returned `ready`.
