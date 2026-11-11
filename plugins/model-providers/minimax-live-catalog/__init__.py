"""MiniMax provider profiles with a working live models endpoint.

The bundled ``plugins/model-providers/minimax`` profiles point their inference
base at ``https://api.minimaxi.com/anthropic`` but leave ``models_url`` empty.
``ProviderProfile.fetch_models`` then probes ``<base_url>/models`` =
``https://api.minimaxi.com/anthropic/models``, which answers **404** — so the
live catalog fetch fails and ``/model`` falls back to the curated static list
(``_MINIMAX_MODELS``), which has no ``MiniMax-M3.1-Flash`` and no ``-highspeed``
variants even though the account can call them.

Pointing ``models_url`` at the Anthropic-style catalog
(``https://api.minimax.cn/anthropic/v1/models``) makes the live fetch
succeed, so the picker lists everything the key can actually serve.

The CN route here is the one from MiniMax's own integration docs:
``POST https://api.minimax.cn/anthropic/v1/messages`` with
``Authorization: Bearer $MINIMAX_CN_API_KEY`` and
``{"model": ..., "output_config": {"effort": ...}}``.

This is a user-level override (``$HERMES_HOME/plugins/model-providers/``): it
replaces the bundled profiles by name and survives ``hermes update``.
"""

from providers import register_provider
from providers.base import ProviderProfile

minimax = ProviderProfile(
    name="minimax",
    aliases=("mini-max",),
    api_mode="anthropic_messages",
    env_vars=("MINIMAX_API_KEY",),
    base_url="https://api.minimax.io/anthropic",
    models_url="https://api.minimax.io/anthropic/v1/models",
    auth_type="api_key",
    default_aux_model="MiniMax-M3",
)

minimax_cn = ProviderProfile(
    name="minimax-cn",
    aliases=("minimax-china", "minimax_cn"),
    api_mode="anthropic_messages",
    env_vars=("MINIMAX_CN_API_KEY",),
    base_url="https://api.minimax.cn/anthropic",
    models_url="https://api.minimax.cn/anthropic/v1/models",
    auth_type="api_key",
    default_aux_model="MiniMax-M3",
)

register_provider(minimax)
register_provider(minimax_cn)
