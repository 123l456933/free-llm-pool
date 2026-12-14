"""Command-line interface: ``python -m free_llm_pool "问题"``."""

from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from .errors import PoolError
from .pool import Pool
from .providers import PROVIDER_PRESETS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="free-llm-pool",
        description=(
            "免费大模型额度池路由器：在多家 OpenAI 兼容 provider 之间"
            "按优先级轮换，限流/故障时自动切换。"
        ),
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        help="要发送的问题；省略或写 - 时从 stdin 读取",
    )
    parser.add_argument(
        "--provider",
        metavar="NAME",
        help="只使用指定 provider（"
        + " / ".join(p.name for p in PROVIDER_PRESETS)
        + "）",
    )
    parser.add_argument(
        "--model",
        metavar="MODEL",
        help="覆盖 provider 的默认模型",
    )
    parser.add_argument(
        "--system",
        metavar="TEXT",
        help="系统提示词（system prompt）",
    )
    parser.add_argument(
        "--timeout",
        metavar="SECONDS",
        type=float,
        default=None,
        help="单次请求超时秒数（覆盖各 provider 的配置）",
    )
    parser.add_argument(
        "--temperature",
        metavar="VALUE",
        type=float,
        default=None,
        help="采样温度，例如 0.7",
    )
    parser.add_argument(
        "--list-providers",
        action="store_true",
        help="列出已配置（配了 Key）的 provider 后退出",
    )
    return parser


def _read_prompt(argument: Optional[str]) -> Optional[str]:
    if argument is not None and argument != "-":
        return argument
    if argument == "-" or not sys.stdin.isatty():
        text = sys.stdin.read()
        return text.strip() or None
    return None


def main(argv: Optional[Sequence[str]] = None, pool: Optional[Pool] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    pool = pool if pool is not None else Pool()

    if args.list_providers:
        if not pool.providers:
            print(
                "尚未配置任何 provider：请先设置 API Key 环境变量，"
                "见 .env.example",
                file=sys.stderr,
            )
            return 1
        for config in pool.providers:
            print(f"{config.name}\t{config.display_name}\t{config.model}")
        return 0

    prompt = _read_prompt(args.prompt)
    if not prompt:
        parser.print_usage(sys.stderr)
        print(
            "错误：请提供问题参数，或通过 stdin 输入，例如：\n"
            '  python -m free_llm_pool "你好"\n'
            '  echo "你好" | python -m free_llm_pool',
            file=sys.stderr,
        )
        return 2

    try:
        answer = pool.chat(
            prompt,
            system=args.system,
            provider=args.provider,
            model=args.model,
            timeout=args.timeout,
            temperature=args.temperature,
        )
    except (PoolError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    print(answer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
