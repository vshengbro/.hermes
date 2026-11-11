"""working-rules plugin — a compact, always-on operating doctrine for the system prompt.

Why this exists
---------------
Measured against this Hermes home's own session DB (7 days, deduplicated): of
~39,000 tool calls, ~18% were exact repeats of an earlier call with identical
arguments, and ~9,000 of those repeats were non-polling re-runs of a command
whose output the agent already had. The same trace showed 385 ``skill_view``
calls pulling in ~9.1 MB of skill bodies for 83 skills — an average of 23 KB
per skill load, with 292 loads repeating a skill already loaded in that
session.

Those are not model failures; they are prompt failures. The stock guidance
tells the agent to load a skill whenever one is "even partially relevant", to
keep calling tools until the result is verified, and to check prerequisites
before acting — with nothing telling it that a result already in hand is a
result, or that a partially-relevant skill is not worth 23 KB of context.

What this plugin does
---------------------
It registers ONE bounded system-prompt section (the mechanism documented in
``website/docs/user-guide/features/hooks.md`` — "Cache-safe system prompt
sections"). The section is:

  - rendered once per new session and frozen into the cached prompt prefix
    (so it costs one prompt build, not one per turn);
  - placed ``after_memory``, i.e. AFTER the stock guidance blocks it needs to
    override, so the later, more specific instruction wins;
  - delivered by the plugin mechanism rather than by editing
    ``agent/prompt_builder.py`` upstream, because upstream edits are clobbered
    by ``hermes update`` while a user plugin in ``~/.hermes/plugins/``
    survives it;
  - visible to every surface that builds a system prompt — TUI, CLI, cron and
    gateway — because plugin discovery runs inside ``AIAgent`` setup, and it
    also reaches delegated subagents, which inherit the same prompt assembly.

What it deliberately does NOT do
--------------------------------
It does not weaken the finish-the-job, never-fabricate, read-back-after-external
-write or literal-identifier guarantees. Those stay exactly as upstream states
them; this section only removes the incentives that produced redundant calls.
"""

from __future__ import annotations

import os
from typing import Any, Mapping

# Section id: globally unique, lowercase, stable across restarts (the frozen
# bytes are recovered from the persisted prompt by id).
SECTION_ID = "working-rules.directive"

# Kill switch. Set WORKING_RULES_DISABLE=1 to leave the section unregistered
# (used by the A/B harness to build the baseline arm, and as an operational
# escape hatch). Mirrors the SECURITY_GUIDANCE_DISABLE pattern of the bundled
# security-guidance plugin.
_TRUTHY = {"1", "true", "yes", "on"}
if os.environ.get("WORKING_RULES_DISABLE", "").strip().lower() in _TRUTHY:
    _DISABLED = True
else:
    _DISABLED = False

# Kept under the 4,000-char plugin cap with room to spare.
_DIRECTIVE = """\
# Efficient working rules

These override conflicting generic guidance.

- Use the minimum sufficient tool calls to complete and verify the request. Gather only needed context; do not survey directories, explore adjacent problems, or try hypothetical variants.
- Reuse results already in the conversation. Never repeat a read, search, command, or check when its inputs and relevant state are unchanged. After compaction, trust completed steps recorded in the summary.
- An empty result is conclusive for that exact query and scope. Do not retry it with different wording or another tool; broaden only when a different source or scope is genuinely required.
- Load a skill only when it is directly relevant and supplies task-specific knowledge you need. Load the most specific one, not several to confirm each other.
- Never create, update, or persist skills in ~/.hermes, ~/.agents, or any other location by default. Do so only when the user explicitly requests that skill change; otherwise do not offer or perform skill persistence on your own initiative.
- Batch independent reads, searches, and lookups in one response. Serialize only genuine dependencies.
- Use read_file or search_files for file inspection and terminal to execute programs. When the desired content is known, write or patch it directly.
- After an edit, run the affected validation once. Do not reread tool-confirmed internal writes or repeat checks against unchanged state. External writes still require an exact read-back.
- Keep accuracy safeguards: use tools for arithmetic, hashes, current facts, and live file/system/git state; look up retrievable missing context; verify every requested acceptance criterion; never invent results.
- Finish the actual request, then report the result and verification concisely.
"""


def _render(_session_info: Mapping[str, Any]) -> str:
    """Return the directive text. Static, so the rendered bytes never change."""
    return _DIRECTIVE


def register(ctx) -> None:
    """Register the always-on working-rules section."""
    if _DISABLED:
        return
    ctx.register_system_prompt_section(
        SECTION_ID,
        _render,
        position="after_memory",
        max_chars=4000,
    )
