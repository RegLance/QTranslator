# 服务商品牌标识资产

仅作服务商识别（nominative fair use），不代表背书或合作；商标归各品牌方。
运行时由 `ui/provider_icons.py` 统一按主题 `text_secondary` 单色化渲染
（SVG 换根 fill；位图用 alpha / 色度键做掩膜），深浅色与 7 主题均适配。

| 文件 | 品牌 | 来源 |
| --- | --- | --- |
| openai.svg | OpenAI | Wikimedia Commons `OpenAI_Logo.svg`，裁 viewBox 至左侧花结 |
| deepseek.svg | DeepSeek | simple-icons（CC0） |
| qwen.svg | 通义千问 | simple-icons（CC0） |
| kimi.svg | Kimi / Moonshot | simple-icons（CC0） |
| zhipu.png | 智谱 GLM | 品牌归档透明底标识（traictory，mono/dark 变体） |
| siliconflow.png | 硅基流动 | 官网 favicon（透明底 PNG） |
| openrouter.svg | OpenRouter | simple-icons（CC0） |
| groq.png | Groq | 官网 apple-touch-icon（色度键去色底） |
| ollama.svg | Ollama | simple-icons（CC0） |

新增服务商：放 `<key>.svg|png|ico` 并在 `provider_icons.PROVIDER_KEYS` 登记显示名映射；
缺文件时自动回退品牌首字母字标，不会开天窗。