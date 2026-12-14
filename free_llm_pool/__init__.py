"""free-llm-pool: 免费大模型额度池路由器。

把多家 OpenAI 兼容的免费额度按优先级组成一个池子，单家限流
（429）、故障（5xx）或超时时自动切换到下一家。

>>> from free_llm_pool import Pool
>>> pool = Pool()                      # 从环境变量读取各家 API Key
>>> print(pool.chat("用一句话介绍你自己"))
"""

from .errors import (
    AllProvidersFailedError,
    NoProviderConfiguredError,
    PoolError,
    ProviderFailure,
    UnknownProviderError,
)
from .pool import ChatResult, Pool, TransportError
from .providers import PROVIDER_PRESETS, ProviderConfig, ProviderPreset

__version__ = "0.1.0"

__all__ = [
    "AllProvidersFailedError",
    "ChatResult",
    "NoProviderConfiguredError",
    "PROVIDER_PRESETS",
    "Pool",
    "PoolError",
    "ProviderConfig",
    "ProviderFailure",
    "ProviderPreset",
    "TransportError",
    "UnknownProviderError",
    "__version__",
]
