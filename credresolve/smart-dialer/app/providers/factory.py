"""Provider factory."""

from app.providers.base import TelecomProvider
from app.providers.provider_a import ProviderA
from app.providers.provider_b import ProviderB


def get_provider(name: str) -> TelecomProvider:
    providers: dict[str, TelecomProvider] = {
        "provider_a": ProviderA(),
        "provider_b": ProviderB(),
    }
    if name not in providers:
        raise ValueError(f"Unknown provider: {name}")
    return providers[name]
