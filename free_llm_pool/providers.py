"""Built-in provider presets.

Every preset talks to an OpenAI-compatible ``/chat/completions`` endpoint.
API keys are never stored in code: each preset names the environment
variable its key is read from.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderPreset:
    """Static description of one provider (no secrets)."""

    name: str
    display_name: str
    base_url: str
    default_model: str
    env_var: str


# Priority order: providers are tried top to bottom, skipping any whose
# API key is not configured.
PROVIDER_PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset(
        name="zhipu",
        display_name="智谱 GLM",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        default_model="glm-4-flash",
        env_var="ZHIPU_API_KEY",
    ),
    ProviderPreset(
        name="siliconflow",
        display_name="SiliconFlow",
        base_url="https://api.siliconflow.cn/v1",
        default_model="Qwen/Qwen3-8B",
        env_var="SILICONFLOW_API_KEY",
    ),
    ProviderPreset(
        name="groq",
        display_name="Groq",
        base_url="https://api.groq.com/openai/v1",
        default_model="openai/gpt-oss-120b",
        env_var="GROQ_API_KEY",
    ),
    ProviderPreset(
        name="deepseek",
        display_name="DeepSeek",
        base_url="https://api.deepseek.com/v1",
        default_model="deepseek-chat",
        env_var="DEEPSEEK_API_KEY",
    ),
)

PRESETS_BY_NAME: dict[str, ProviderPreset] = {p.name: p for p in PROVIDER_PRESETS}


@dataclass
class ProviderConfig:
    """A provider ready to call: preset data plus its key and timeout."""

    name: str
    base_url: str
    model: str
    api_key: str
    timeout: float = 30.0
    display_name: str = ""

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")
        if not self.display_name:
            self.display_name = self.name
        if self.timeout <= 0:
            raise ValueError(f"timeout for provider {self.name!r} must be > 0")

    @property
    def chat_completions_url(self) -> str:
        return f"{self.base_url}/chat/completions"
