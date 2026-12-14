# free-llm-pool

**免费大模型额度池路由器：把多家 OpenAI 兼容的免费额度按优先级组成一个池子，单家限流、故障或超时时自动切换到下一家。**

*A failover router that pools free-tier LLM quotas across OpenAI-compatible providers — when one is rate-limited, down, or slow, the next one answers.*

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-lightgrey)

---

## 这是什么？（大白话版）

你可以把 `free-llm-pool` 理解成一个「免费大模型排队窗口」：你把问题交给它，它先去问第一家免费大模型；如果第一家正忙、被限流或者没回应，它会自动转头去问第二家、第三家，直到有一家给出回答为止。你不用自己记四套账号、四种限流规则，也不用在脚本里手写一堆切换逻辑。它适合想用免费额度做日常小任务、又不想被某一家限流卡住的人，比如个人开发者、内容创作者和写自动化脚本的人。简单说：**你只管提问，哪家有空哪家答。**

适合你，如果你：

- 已经在智谱、SiliconFlow、Groq、DeepSeek 里注册了一家或几家，手里有免费额度，却经常被限流打断；
- 写了需要调用大模型的脚本（润色、翻译、摘要、分类、生成标题等），希望它跑得稳一点；
- 不想为了一个小工具引入一堆第三方依赖——本项目只用 Python 标准库。

## 为什么需要它

各家大模型平台的免费额度有个共同特点：**分散、且单家很容易被限流**。

- 智谱有免费的 GLM-4-Flash，SiliconFlow 有免费的 Qwen3-8B，Groq 有免费的 gpt-oss-120b，DeepSeek 也有低价/赠送额度——但它们分散在四个账号、四套 Key、四种限流策略里。
- 只接一家时，遇到 `429 Too Many Requests`、服务 `5xx` 或请求超时，你的脚本就直接报错停摆，哪怕另外三家的额度还闲着。
- 手写切换逻辑又烦又容易写错：每家的 base URL、默认模型、超时都要记。

`free-llm-pool` 把这件事收敛成一个池子：**你只管提问，池子按优先级挨个试，哪家能答用哪家**。全部失败时抛出聚合错误，一眼看清每家失败的原因。

特性：

- 🔁 **优先级轮换 + 自动故障切换**：429 / 5xx / 超时 / 网络错误自动切下一家
- 🔑 **只用配了 Key 的 provider**：配几家用几家，没配的自动跳过
- 🧩 **零依赖**：只用 Python 标准库（`urllib` 发 HTTP），Python 3.10+
- 💻 **CLI + 库双入口**：命令行一句话提问，或 `from free_llm_pool import Pool` 嵌入你的脚本
- 🛡️ **Key 只走环境变量**：代码和仓库里不存放任何密钥

## 典型使用场景

**场景一：批量润色文章，跑到一半被限流。** 你写了个脚本，逐篇把草稿发给大模型润色。跑到第 30 篇时，第一家返回 `429` 限流。没有池子时脚本直接报错，你得手动等额度恢复或改代码换一家；用池子时，这一次请求会自动切到第二家继续，脚本不用停，你甚至不用知道中间换过人（想知道的话，`chat_result` 会告诉你最终是哪家答的）。

**场景二：每天定时生成一堆标题和摘要。** 你的定时任务每天早上要为几十条内容生成标题、摘要和标签，单家免费额度的每分钟请求数不够用。把几家的 Key 都配进池子，请求会按优先级依次尝试，相当于把几家的免费额度拼成一个更耐用的整体，单家被限流时自动由下一家顶上。

**场景三：命令行随手问一句。** 你在终端里写代码，临时想让大模型解释一段报错、翻译一句话或想几个变量名，不想打开网页、也不想记哪家现在有额度。一句 `python -m free_llm_pool "解释一下这个报错：..."` 就能拿到回答，哪家有空哪家答。

## 快速开始

### 0. 先申请免费 Key（配几家都行，至少一家）

四家都在各自官网注册后创建 API Key 即可，流程以官网页面为准：

| Provider | 官网 | 说明 |
| --- | --- | --- |
| 智谱 GLM | [open.bigmodel.cn](https://open.bigmodel.cn) | 注册后在控制台创建 API Key |
| SiliconFlow | [siliconflow.cn](https://siliconflow.cn) | 注册后在控制台创建 API Key |
| Groq | [console.groq.com](https://console.groq.com) | 注册后在控制台创建 API Key |
| DeepSeek | [platform.deepseek.com](https://platform.deepseek.com) | 注册后在控制台创建 API Key |

几点提醒：

- **不用四家全配**，有哪家配哪家，池子只用配了 Key 的；配得越多，容错越好。
- 各家的免费额度、限流规则和模型可用性**以平台官方说明为准，可能随时调整**；本项目不保证任何一家的额度长期不变。
- Key 相当于你账号的密码，不要发给别人、不要提交到 Git 仓库。

### 1. 配置环境变量

只需配置你有额度的 provider，至少一家：

```bash
export ZHIPU_API_KEY="你的智谱 API Key"
export SILICONFLOW_API_KEY="你的 SiliconFlow API Key"
export GROQ_API_KEY="你的 Groq API Key"
export DEEPSEEK_API_KEY="你的 DeepSeek API Key"
```

仓库附带 [`.env.example`](.env.example) 作为配置模板。注意：本项目不自动加载 `.env` 文件，请通过 shell、`direnv` 或你的部署环境把变量注入进程环境；填了真实 Key 的 `.env` 切勿提交到版本库（`.gitignore` 已默认忽略）。

### 2. CLI 使用

无需安装，在项目根目录直接运行：

```bash
# 直接提问
python -m free_llm_pool "用一句话介绍杭州"

# 从 stdin 读取 prompt（适合管道）
echo "把这句话翻译成英文：今天天气不错" | python -m free_llm_pool

# 指定 provider / 覆盖模型 / 系统提示
python -m free_llm_pool --provider groq "你好"
python -m free_llm_pool --model glm-4-flash --system "你是一个简洁的助手" "什么是光合作用？"

# 查看当前已配置（配了 Key）的 provider
python -m free_llm_pool --list-providers
```

全部参数见 `python -m free_llm_pool --help`。回答输出到 stdout，错误输出到 stderr；成功退出码为 `0`，全部 provider 失败为 `1`，用法错误为 `2`，方便在脚本里判断。

也可以用 pip 安装后使用 `free-llm-pool` 命令：

```bash
pip install .
free-llm-pool "你好"
```

### 3. 作为库使用

```python
from free_llm_pool import Pool

pool = Pool()  # 从环境变量读取各家 API Key，按优先级组池

# 最简用法：返回回复文本
print(pool.chat("用一句话介绍你自己"))

# 带系统提示、指定 provider、覆盖模型
print(pool.chat(
    "写一首四行小诗",
    system="你是一个诗人",
    provider="groq",
    model="openai/gpt-oss-120b",
))

# 需要知道最终是哪家答的：用 chat_result
result = pool.chat_result("你好")
print(result.provider, result.model)
print(result.content)
```

全部 provider 失败时抛出 `AllProvidersFailedError`，其 `failures` 属性列出每家的失败原因；一家 Key 都没配时抛出 `NoProviderConfiguredError`，错误信息会列出可设置的环境变量名。

## Provider 一览

按以下优先级顺序尝试（只试配了 Key 的）：

| 优先级 | Provider | 名称（`--provider`） | Base URL | 默认模型 | 环境变量 |
| --- | --- | --- | --- | --- | --- |
| 1 | 智谱 GLM | `zhipu` | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-flash` | `ZHIPU_API_KEY` |
| 2 | SiliconFlow | `siliconflow` | `https://api.siliconflow.cn/v1` | `Qwen/Qwen3-8B` | `SILICONFLOW_API_KEY` |
| 3 | Groq | `groq` | `https://api.groq.com/openai/v1` | `openai/gpt-oss-120b` | `GROQ_API_KEY` |
| 4 | DeepSeek | `deepseek` | `https://api.deepseek.com/v1` | `deepseek-chat` | `DEEPSEEK_API_KEY` |

四家均为 OpenAI 兼容接口，请求统一发往 `{base_url}/chat/completions`。

## 轮换与故障切换机制

```text
提问 ──► 智谱 GLM ──成功──► 返回回答
            │ 429 / 5xx / 超时 / 网络错误
            ▼
        SiliconFlow ──成功──► 返回回答
            │ 失败
            ▼
           Groq ──成功──► 返回回答
            │ 失败
            ▼
         DeepSeek ──成功──► 返回回答
            │ 失败
            ▼
   AllProvidersFailedError（聚合每家的失败原因）
```

规则细节：

- **顺序固定**：严格按上表优先级尝试，第一个成功响应即返回，不做负载均衡或随机打散——行为可预测、好排查。
- **跳过未配置**：没配 Key（或 Key 为空）的 provider 不进池子，不会被尝试。
- **切换条件**：HTTP `429`（限流）、`5xx`（服务故障）、请求超时、网络错误、以及响应格式异常，都会记录原因并切换到下一家。
- **指定 provider**：传 `--provider` / `provider=` 时只用那一家，不再切换；名称不存在报 `UnknownProviderError`，没配 Key 会明确提示该设置哪个环境变量。
- **全部失败**：抛出 `AllProvidersFailedError`，消息形如 `all 4 provider(s) failed: zhipu: HTTP 429: ...; siliconflow: HTTP 503: ...; groq: timed out after 30s; deepseek: ...`。

## 配置说明

| 配置 | 方式 | 默认值 | 说明 |
| --- | --- | --- | --- |
| 各家 API Key | 环境变量（见上表） | 无 | 至少配置一家；不写入代码与仓库 |
| 全局超时 | `FREE_LLM_POOL_TIMEOUT` | `30` 秒 | 每家请求的默认超时 |
| 单家超时 | `FREE_LLM_POOL_<名称>_TIMEOUT`，如 `FREE_LLM_POOL_GROQ_TIMEOUT` | 继承全局 | 覆盖单家 provider 的超时 |
| 单次超时 | CLI `--timeout` / `chat(timeout=...)` | 继承配置 | 覆盖本次调用所有尝试的超时 |
| 模型 | CLI `--model` / `chat(model=...)` | 各家默认模型 | 覆盖默认模型 |
| 系统提示 | CLI `--system` / `chat(system=...)` | 无 | 作为 `system` 消息发送 |
| 温度 | CLI `--temperature` / `chat(temperature=...)` | provider 默认 | 透传给接口 |

进阶用法：也可以绕过环境变量，直接构造池子，或注入自定义 HTTP 传输层（测试即用此方式 mock 网络）：

```python
from free_llm_pool import Pool, ProviderConfig

pool = Pool(providers=[
    ProviderConfig(
        name="zhipu",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        model="glm-4-flash",
        api_key="...",   # 从你自己的密钥管理处读取，勿硬编码提交
        timeout=15,
    ),
])
```

## 运行测试

测试基于标准库 `unittest`，HTTP 层全部 mock，不需要真实 Key、不联网：

```bash
python -m unittest discover -v
```

覆盖：优先级轮换顺序、未配置跳过、429 切换、5xx 切换、超时切换、全部失败的聚合报错、无 Key 时的提示、指定 provider、模型覆盖与系统提示、每家独立超时、CLI 参数与 stdin、真实 `urllib` 传输层的请求形状与错误状态保留。

## 项目结构

```text
free-llm-pool/
├── free_llm_pool/
│   ├── __init__.py      # 公开 API 导出
│   ├── __main__.py      # python -m free_llm_pool 入口
│   ├── cli.py           # 命令行界面
│   ├── pool.py          # 池子路由器与 HTTP 传输层
│   ├── providers.py     # provider 预设（base_url / 默认模型 / 环境变量名）
│   └── errors.py        # 异常类型
├── tests/
│   └── test_pool.py     # 单元测试（mock HTTP）
├── .env.example         # 配置模板（无真实 Key）
├── pyproject.toml
├── LICENSE              # MIT
└── README.md
```

## 常见问题（FAQ）

**Q：用这个项目要花钱吗？**
A：项目本身是 MIT 开源、免费的。它调用的是各平台的接口，费用取决于你用的模型和额度：用各家的免费模型/免费额度时通常不花钱，超出免费范围后是否收费、怎么收费，以各平台官方规则为准。本项目不会替你充值，也不会绕过任何平台的计费或限流——限流时它只是换一家问。

**Q：我的 API Key 安全吗？**
A：Key 只从你本机的环境变量读取，只会发往对应 provider 的官方接口地址（见上表 Base URL），不会上传到其他地方，仓库里也不存放任何密钥。你要做的是：不要把填了真实 Key 的 `.env` 提交到版本库，也不要把 Key 贴到公开场合。

**Q：能加别的 provider 吗？**
A：能。只要对方提供 OpenAI 兼容的 `/chat/completions` 接口，就可以用 `ProviderConfig` 自己构造并传入 `Pool(providers=[...])`（见上文「配置说明」里的进阶用法），填上名称、base URL、模型名和 Key 即可，不需要改源码。

**Q：和直接调一家 API 有什么区别？**
A：直接调一家时，那家限流、故障或超时，你的请求就失败了。用池子时，同一次提问会按优先级自动尝试其他家，成功率和稳定性更高；代价是回答可能来自不同模型，风格和质量会有差异。如果你对模型一致性要求高，可以用 `--provider` 固定只用一家（此时不切换）。

**Q：回答质量由谁决定？**
A：由最终回答的那家模型决定，本项目不做任何加工、过滤或润色，拿到什么就返回什么。想知道某次回答出自哪家，用库里的 `chat_result`，它会返回 provider 和模型名。

**Q：四家都失败了会怎样？**
A：CLI 会以退出码 `1` 结束并在 stderr 说明原因；库用法会抛出 `AllProvidersFailedError`，里面逐家列出失败原因（限流、超时还是服务故障），方便你判断是等一会儿重试，还是去检查 Key 和额度。

## 许可

[MIT](LICENSE) © 2026 free-llm-pool contributors

自由使用、修改与分发；各 provider 的免费额度与使用条款以其官方说明为准，本项目与上述平台无隶属关系。
