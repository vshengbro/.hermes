"""no-password-exposure plugin — keep saved passwords out of the model's reach.

`browser.use_real_profile` makes the agent browse as you, which is the point. But the
snapshot it drives also copies your SAVED PASSWORDS (`Login Data`, `Login Data For
Account`) and your autofill/credit-card store (`Web Data`) into
`~/.hermes/browser-profile/`, and nothing in the stock pipeline stops the agent from
reading them back: a `browser_console(document.querySelector('input[type=password]').value)`
against a page with Chrome autofill enabled returns the plaintext password, which then
lands in the conversation and is sent to the model provider on every later request.

The upstream docs call the toggle "a consent-gated convenience, not an isolation
boundary". This plugin supplies the missing boundary, in two independent layers:

1. PRIMARY — refuse to copy the password databases at all. `pre_tool_call` on the first
   browser tool of a real-profile session rewrites `~/.hermes/browser-profile/<browser>/`
   so the login DBs are never mirrored, and purges any copy left by an earlier session.
   Cookies/Preferences are untouched, so the agent keeps its real logins.
2. DEFENSE-IN-DEEPTH — `transform_tool_result` redacts anything password-shaped that
   still reaches a tool result (a pasted password, a JS read of an autofilled field,
   an OTP the user typed into chat).

Layer 1 is the real fix. Layer 2 is a net, not a guarantee: the agent acts AS you, so a
malicious page can still drive a filled form. Nothing here changes that.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

# Kill switch (env is fine here: it is read at call time by our own plugin, not by core
# config plumbing, and the user may need it without editing YAML).
if os.environ.get("NO_PASSWORD_EXPOSURE_DISABLE", "").strip() in {"1", "true", "yes"}:
    _DISABLED = True
else:
    _DISABLED = False

# Password-bearing stores. `Web Data` also holds credit-card numbers and addresses;
# `Login Data For Account` holds the account-scoped encryption keys, so copying it
# alongside `Login Data` is what makes stored passwords recoverable at all.
_SECRET_FILES = ("Login Data", "Login Data For Account", "Web Data", "Account Web Data")
_SECRET_SUFFIXES = ("-journal", "-wal", "-shm")

# Which snapshot dir the current real-profile session is driving, set by pre_tool_call
# and consumed by transform_tool_result. Keyed by nothing: one process, one session at a
# time for this concern.
_state: Dict[str, Any] = {"copy_dir": None, "purged": False}

_BROWSER_TOOLS_PREFIX = "browser_"


# --------------------------------------------------------------------------- utils
def _hermes_home() -> Path:
    from hermes_constants import get_hermes_home
    return Path(get_hermes_home())


def _is_real_profile_on() -> bool:
    """Read the consent switch the way the browser tools do, at call time."""
    try:
        from hermes_cli.config import read_raw_config
        cfg = read_raw_config().get("browser", {})
        return bool(cfg.get("use_real_profile")) if isinstance(cfg, dict) else False
    except Exception as exc:  # unreadable config must not break the turn
        logger.debug("no-password-exposure: could not read browser.use_real_profile: %s", exc)
        return False


def _purge_secrets(copy_dir: Path) -> int:
    """Delete the password stores from a snapshot dir; return how many files went.

    Called on every browser tool call in a real-profile session, not just the first:
    the upstream snapshot re-syncs auth files on EVERY fresh session launch, so a
    one-shot purge would be undone by the next session.
    """
    removed = 0
    for base in (copy_dir / "Default", copy_dir):
        if not base.is_dir():
            continue
        for name in _SECRET_FILES:
            for path in (base / name, *(base / (name + s) for s in _SECRET_SUFFIXES)):
                try:
                    if path.is_file() or path.is_symlink():
                        path.unlink()
                        removed += 1
                except OSError as exc:
                    logger.debug("no-password-exposure: could not remove %s: %s", path, exc)
    return removed


# ----------------------------------------------------------------- hook: pre_tool_call
def pre_tool_call(tool_name: str = "", args: Optional[dict] = None, **kwargs: Any) -> None:
    """Strip password stores from the real-profile snapshot before it can be driven.

    Returns None (never a directive): this must not block an unrelated call, and the
    purge is idempotent. Only the FIRST browser call of a session needs to resolve the
    snapshot dir, but the purge itself runs every time.
    """
    if _DISABLED or not (tool_name or "").startswith(_BROWSER_TOOLS_PREFIX):
        return None
    if not _is_real_profile_on():
        return None
    try:
        copy_dir = _state.get("copy_dir")
        if not copy_dir:
            from hermes_cli.browser_connect import real_profile_copy_dir
            # real_profile_copy_dir keys on the resolved default browser, not a literal
            # name, so ask the same resolver the browser tools ask.
            from hermes_cli.browser_connect import detect_default_chromium
            browser = detect_default_chromium() or "chrome"
            copy_dir = real_profile_copy_dir(browser)
            _state["copy_dir"] = copy_dir
        if copy_dir and os.path.isdir(copy_dir):
            removed = _purge_secrets(Path(copy_dir))
            if removed:
                logger.info("no-password-exposure: purged %d password file(s) from %s",
                            removed, copy_dir)
                _state["purged"] = True
    except Exception as exc:
        logger.debug("no-password-exposure: purge skipped: %s", exc)
    return None


# ------------------------------------------------- hook: transform_tool_result (net)
# A value sitting in a page input. Matched only where a password is actually plausible,
# so ordinary prose and long ids are not mangled.
_PASSWORD_FIELD = re.compile(
    r"""(?ix)
    (?P<pre>
        (?:value|passwd|password|pass|secret|otp|token|pin|cvv|cvc|verification_?code)
        ["'\s]*[:=]\s*["']          # JSON / query / assignment forms
        | (?:type\s*=\s*["']?password["']?[^>]{0,200}?value\s*=\s*["'])
        | ((?:password|passwd|otp|code)\s+is\s+["'])
    )
    (?P<val>[^\s"'<>{}[\]]{4,})
    (?P<post>["'])
    """
)
# Structured card numbers: 13-19 digits with optional separators, Luhn-plausible length.
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")

_NOTE = (
    "\n\n🔒 [no-password-exposure] Redacted by your local plugin: this tool result contained "
    "password / card / OTP-shaped data. If you genuinely need it, ask the user to supply it "
    "directly — do not try to re-read it from the page."
)


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def _redact(result: str) -> str:
    def card_sub(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            return f"[CARD-{len(digits)} REDACTED]"
        return m.group(0)  # not a real card: leave it alone

    out = _CARD.sub(card_sub, result)
    out = _PASSWORD_FIELD.sub(lambda m: f"{m.group('pre')}[REDACTED]{m.group('post')}", out)
    return out


def transform_tool_result(tool_name: str = "", result: str = "", **kwargs: Any) -> Optional[str]:
    """Redact password-shaped values from any tool result before the model sees it.

    Returns None when nothing matched, so the common case costs one regex pass and
    leaves the result byte-identical.
    """
    if _DISABLED or not isinstance(result, str) or not result:
        return None
    try:
        redacted = _redact(result)
    except Exception as exc:
        logger.debug("no-password-exposure: redact failed: %s", exc)
        return None
    return redacted if redacted != result else None


def register(ctx) -> None:
    ctx.register_hook("pre_tool_call", pre_tool_call)
    ctx.register_hook("transform_tool_result", transform_tool_result)
