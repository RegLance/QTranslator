<p align="center">
  <img src="assets/icon.png" alt="QTranslator" width="96" height="96" />
</p>

<h1 align="center">QTranslator</h1>

<p align="center">
  <strong>简体中文</strong> | <a href="./README.en.md">English</a>
</p>

<p align="center">
  <strong>一个安静待在托盘里的 AI 翻译工作台 —— 划词即译、截图即读、双击即查、润色即改。</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License" />
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white" alt="Platform" />
  <img src="https://img.shields.io/badge/python-3.13+-3776AB?logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/UI-PyQt6-41CD52?logo=qt&logoColor=white" alt="PyQt6" />
</p>

---

大多数翻译工具的工作流是：**复制 → 切窗口 → 粘贴 → 等结果 → 切回来**。

QTranslator 的工作流是：**选中，然后继续干你的事。**

- 📄 读论文遇到生词？**双击它**——音标、释义、形态变化、速记直接浮在屏幕上，不用打开任何词典网站；
- 🖼️ 报错弹窗、扫描版 PDF、生肉截图里的外文？**框一下截图**——多模态大模型直接把图里的字"读"出来，顺手译好；
- ✍️ 英文邮件拿不准措辞？**一键润色**——改动处红绿分明，改了哪儿、怎么改的，一眼看清；
- ⭐ 查过的词点个星标，攒上一阵子，**AI 把它们编成一篇小故事**——原来复习生词可以不用死背。

它不打断你的心流：你继续手头的事，它在需要的那一刻出现。

<div align="center">
  <img src="Animation.gif" alt="QTranslator 演示" width="800" />
</div>

## ✨ 特色功能：和同类工具不一样的地方

| 常见翻译工具 | QTranslator |
|---|---|
| 图片先走传统 OCR，再翻译，两步割裂 | **多模态大模型直接"读图"**，识别后可继续翻译 / 润色 / 总结 |
| 查词要切到词典网站或 App | **屏幕上任意英文单词双击即查**，卡片带音标、释义、速记 |
| 音标由大模型"顺手生成"，偶有错音、重音漂移 | **本地开源音标词典离线匹配**（ipa-dict，美式 12.6 万 / 英式 6.5 万词条），英美双音标、词典级准确 |
| 生词本是个越攒越不想看的"死"列表 | 收藏词**自动编成短文**，在阅读中复习，还能朗读 |
| 润色只给一个结果，改了哪儿全靠猜 | **词 / 短语级差异高亮**，浅红删、浅绿增，改动一目了然 |

### 🖼️ 大模型识图翻译 —— 截图即读，不是传统 OCR

识别引擎不是传统 OCR，而是**多模态大模型**（OpenAI 兼容的 vision API）：把整张图交给模型"阅读"，提取文字后自动接上翻译 / 润色 / 总结流水线。

- **两种入口**：翻译窗口原文框右下角「截图」按钮框选屏幕区域（回车 / 双击 / ✓ 确认，Esc 取消）；或直接 `Ctrl+V` 粘贴剪贴板里的图片
- **识图模型可独立配置**：翻译用主力模型，识图用便宜的视觉模型（如 `qwen-vl-plus`），互不干扰；也可勾选「与翻译模型相同」一键共用
- 报错截图、扫描文档、幻灯片照片、路牌菜单……凡是"字在图里"的场景，框一下就行

### 📇 单词卡片 —— 整个屏幕都是你的词典

开启「划词查词（应用外）」后，**在桌面任何地方**——浏览器、PDF、Word、代码注释——双击选中一个英文单词，卡片即刻浮现：

- **音标（本地词典匹配）、释义、形态变化、速记**，一卡看全
- ⭐ 一键收进生词本，🔊 即时朗读发音
- 点卡片外任意位置关闭；查询中双击新单词直接切换，查词如翻页
- 应用内（原文框 / 译文框）同样支持，可分别开关

### 🔤 音标准确 —— 查词典，不是让 AI"猜"

很多工具的音标是大模型翻译时"顺手生成"的，偶有错音、重音漂移、英美混写。QTranslator 的英文音标**不经过模型**：

- **本地开源词典精确匹配**：内置 [ipa-dict](https://github.com/open-dict-data/ipa-dict)（MIT 许可）离线词典，美式 **125,927** 条、英式 **65,119** 条词条。查到的就是词典里写的那一个，**不会被模型幻觉改音**。
- **英式 / 美式双音标**同时给出（两者相同则合并显示一个），并归一化为谷歌 / Oxford 词典的展示风格——眼熟、可信、可直接跟读。
- **零网络、零 token**：匹配在本地毫秒级完成，不占 API 用量，断网也照样有音标。
- **两处覆盖**：单词卡片、翻译结果中的单词音标，都走这套本地匹配。
- **诚实的回退**：词典未收录的极生僻词，翻译结果保留模型生成的音标；单词卡片则宁缺毋错——未收录就不显示音标行。
- 默认开启；如想回到模型生成音标，可在 `config.yaml` 中设 `phonetic.enabled: false`。

### ⭐ 单词收藏 + 词汇短文 —— 让生词本"活"过来

- 译文区点一下**星标**，「原文 + 译文」配对收藏
- 托盘打开**收藏窗口**：浏览、搜索、双击回译、删除、导出 JSON、逐词朗读
- 真正的杀手锏是**词汇短文**：选一种体裁（小故事 / 简报 / 歌词 / 诗……），AI 按复习次数挑出最多 **50** 个收藏词，织成一篇约 **160 词**的英语短文，流式生成、可朗读——**你攒下的每个词，都会在一篇为你定制的文章里再次与你见面**

### ✍️ 润色差异高亮 —— 看见 AI 改了哪儿

开启「显示润色差异」后，原文与润色结果做**词 / 短语级比对**：浅红 = 删除 / 替换前，浅绿 = 新增 / 替换后。不只是拿到一个更好的版本，更能看清好在哪里——顺手就是写作课。

## 🧰 更多能力

- **划词工具栏**（默认）：选中文本弹出悬浮工具栏，翻译 / 润色 / 总结 / AI对话 一键直达，流式输出；可切换经典图标按钮模式，托盘「启用划词」一键总开关
- **选中翻译**（默认 ``Ctrl+` ``）：主动取词弹窗，专治 Excel / PowerPoint 等不显示划词工具栏的场景
- **自定义功能**：`actions/` 目录放 `.py` 扩展即成工具栏按钮，`run(text)` 结果显示在 AI 对话窗口，热加载即时生效
- **划词写作**（`Ctrl+I`）：译文直接替换原文，可选保留原文、逐字动画输入、换行键可选
- **AI 对话**（`Ctrl+Shift+P`）：多会话、流式输出、Skills 专项能力、MCP 工具、消息回退 ↵、一键清空上下文、上下文超长自动摘要压缩、可用独立 API
- **总结**：长文本一键结构化摘要
- **翻译历史**：持久化保存，支持搜索、复制、朗读、导出 JSON、清空
- **朗读 (TTS)**：Edge 在线 / 系统离线，失败自动回退；Edge 音色 / 语速 / 音量可调
- **语种检测**：百度 / Google / Bing 联网检测（失败回退本地），或纯本地
- **多主题**：深色 / 浅色 + 海洋、森林、紫色、暖橙、玫瑰、薄荷、自定义
- **界面语言与字体**：跟随系统 / 中文 / English 即时切换，界面字体大小可调
- **提醒**：间隔 / 一次性 / 每日 / 每周 / 每月，到点悬浮窗提醒
- **划词黑名单**：指定程序不显示划词工具栏，避免与自带浮动工具栏冲突，支持手动管理
- **开机自启**：换 exe 位置后启动路径自动修复；**更新检查**：新版本标题栏提示
- **窗口行为**：固定高度 / 固定大小 / 记忆位置 / 始终置顶；**快捷键全可自定义**

## 🎯 快速开始

1. 托盘 → **设置**，配置 **API Key**、**Base URL**、**Model**（兼容 OpenAI 格式）
2. 在任意应用选中文本，或从托盘打开**翻译窗口**
3. Office 等场景若不见划词工具栏，请用**选中翻译**快捷键（默认 ``Ctrl+` ``，Esc 下方那个键）
4. 想用识图翻译：设置 → API 中配置**识图模型**（或勾选「识图模型与翻译模型相同」）

## 📖 使用说明

### 首次使用

1. 右键托盘图标 → **设置**
2. 配置 API Key、Base URL、Model（OpenAI 兼容格式；可用「服务商」下拉一键填入，点「测试连接」验证）
3. 如需识图翻译，在同一页配置识图模型（或勾选「识图模型与翻译模型相同」）
4. 保存后即可使用

### 划词工具栏与选中翻译

选中文本后，默认在光标附近弹出**悬浮工具栏**：**翻译 / 润色 / 总结 / AI对话** 四个按钮一键直达（AI对话会预填选中文本），支持流式输出；工具栏不抢焦点，鼠标移开自动隐藏。可在 设置 → 划词工具栏 切换为「翻译图标按钮（经典模式）」；托盘右键「启用划词」可一键总开关。

为减少与 **Excel、PowerPoint** 等自带划词 / 浮动工具栏的冲突，这些程序**默认不显示**划词工具栏。请先**选中**内容，再按**选中翻译**（默认 ``Ctrl+` ``，可在设置中修改）。

若未取到选区，可先 **Ctrl+C** 复制后再试，或确认焦点在可读 / 可编辑区域。取词路径包括：编辑器直读、UI Automation、`selection-hook` 主动查询，必要时剪贴板探测。

### 识图翻译（截图 / 粘贴图片）

将图片中的文字识别出来，再执行翻译、润色或总结，两种方式：

- **软件内截图**：点击翻译窗口原文框右下角「截图」按钮 → 拖动框选屏幕区域 → 回车 / 双击 / ✓ 确认（Esc / ✗ 取消）→ 原文框显示 `[图片]`
- **直接粘贴图片**：先复制一张图片（截图到剪贴板，或复制图片文件），再在原文框 `Ctrl+V` 粘贴 → 显示 `[图片]`

图片进入原文框后，点击「翻译」「润色」或「总结」（或按 Enter），程序会**先调用多模态大模型识别图中文字**，再执行对应功能。

**识图模型配置**：设置 → API → 识图模型。可勾选「识图模型与翻译模型相同」共用配置；取消勾选后可单独填写识图的 Base URL、API Key 与 Model（例如 `qwen-vl-plus`）。

### 单词卡片

- **应用内**：设置 → 翻译窗口设置 → 勾选「启用划词查词（应用内）」，在原文框或译文框中双击选中单个英文单词
- **应用外**：勾选「启用划词查词（应用外）」后，在桌面任意位置（浏览器、文档等）双击选中单词
- 卡片显示音标、释义、形态变化、速记；⭐ 收藏、🔊 朗读
- 音标为**英式 / 美式双音标**（本地 ipa-dict 词典匹配，相同则合并）；词典未收录的词不显示音标行，不以模型生成充数
- 点击卡片外任意位置关闭；查询中双击新单词会直接切换为新单词的卡片

### AI 对话

- **入口**：翻译窗口标题栏「AI」按钮、托盘 → AI 对话，或快捷键 `Ctrl+Shift+P`
- **会话管理**：左侧会话列表支持新建、重命名、删除，对话内容与上下文保存在本地
- **Skills**：顶部选择 Skill 注入专项能力；设置 → 划词工具栏 →「打开技能目录」可自行添加（`skills/技能名/SKILL.md`）
- **MCP**：勾选启用已配置的 MCP 工具；「打开 MCP 配置」编辑服务器配置，自动重连
- **上下文管理**：可设模型上下文长度（「测试连接」通过后自动探测）；历史不限条数，超约 70% 窗口自动把较早对话压缩为摘要
- **回退**：悬停某条消息，点击气泡右下角 ↵（或右键 → 回退到这条消息），丢弃之后的对话并从该句重新开始
- **清空上下文**：一键让 AI 忘记之前的对话
- **API 配置**：设置 → AI 对话中可取消「与翻译共用 API 配置」单独配置模型

### 单词收藏与词汇短文

**单词收藏**：翻译完成后点击译文区右下角**星标**；托盘打开**单词收藏**集中管理（浏览、搜索、双击回译、删除、导出 JSON、朗读）。

**词汇短文**：在收藏窗口下方选择体裁 → **生成短文**；按复习次数优先选取最多 50 条收藏词，生成约 160 词英语短文；生成中可**停止**，可用播放按钮朗读（依赖 TTS 设置）。

### 划词黑名单

- 黑名单中的程序不显示划词工具栏（避免与 Excel、PowerPoint 等自带浮动工具栏冲突），可改用「选中翻译」快捷键
- 设置 → 划词黑名单：左侧为生效中的黑名单，点「→」移出；右侧为已移出的条目，点「←」重新加入
- 支持手动添加：直接输入进程名（如 `EXCEL.EXE`，可在任务管理器「详细信息」页查看）

### 自定义功能扩展

设置 → 划词工具栏 →「打开自定义功能目录」，在 `actions/` 目录放 `.py` 文件，每个文件即一个工具栏按钮：

```python
ACTION_NAME = "解释代码"   # 可选，缺省用文件名
ACTION_ICON = "🧩"         # 可选，按钮前缀图标

def run(text):
    # text 为当前选中的文本，返回值显示在 AI 对话窗口
    return "..."
```

在设置中勾选后显示按钮；文件每次弹出工具栏时重新加载，改完即时生效。

### 提醒

托盘 → **提醒**：循环（每隔 N 分钟）/ 指定时间 / 每天 / 每周 / 每月五种模式，预置喝水、久坐、护眼内容，也可自定义；每条可单独开关、编辑、删除，到点屏幕右下角悬浮窗提示。

### 界面语言与字体

设置 → 外观设置 → 界面语言：跟随系统 / 中文 / English，即时生效；设置 → 字体设置可调界面字体大小。

### 快捷键一览

| 功能 | 默认快捷键 |
|------|------------|
| 唤醒翻译窗口 | `Ctrl+O` |
| 选中翻译 | ``Ctrl+` `` |
| 划词写作 | `Ctrl+I` |
| AI 对话 | `Ctrl+Shift+P` |
| 关闭窗口 | `Esc` |
| 执行当前默认功能 | `Enter` |
| 换行 | `Shift+Enter` |

以上全局快捷键均在**设置 → 快捷键**中可自定义。

## ⚙️ 配置说明

配置文件 **`config.yaml`** 位于应用数据目录（**Windows**：`%LOCALAPPDATA%\QTranslator`）。

### API 格式（OpenAI 兼容）与服务商速查

翻译 / 润色 / 总结 / 词汇短文 / AI 对话 / 识图全部走 **OpenAI 兼容接口**：`POST {Base URL}/chat/completions`。

- **Base URL 填到 `/v1` 为止**（智谱为 `/api/paas/v4`），**不要**带 `/chat/completions`，程序会自行拼接
- 任何兼容 OpenAI 格式的服务或中转（OneAPI / NewAPI 等）都可直接使用
- 设置 → API 提供**「服务商」下拉一键填入** Base URL 与推荐模型，以及**「测试连接」**按钮：用当前填写的配置发一条最小请求，**无需先保存**；失败时给出可操作的排查建议（路径 / Key 权限 / 模型名 / 限流 / 超时 / 代理）
- **识图**模型除兼容格式外还须支持图片输入（`image_url`），如 `qwen-vl-plus`、`glm-4v-flash`、`gpt-4o`

| 服务商 | Base URL | 推荐文本模型 | 推荐识图模型 |
| --- | --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` | `gpt-4o` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` | — |
| 通义千问（兼容模式） | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` | `qwen-vl-plus` |
| Kimi（Moonshot） | `https://api.moonshot.cn/v1` | `moonshot-v1-8k` | `moonshot-v1-8k-vision-preview` |
| 智谱 GLM | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-flash` | `glm-4v-flash` |
| 硅基流动 SiliconFlow | `https://api.siliconflow.cn/v1` | `deepseek-ai/DeepSeek-V3` | `Qwen/Qwen2.5-VL-72B-Instruct` |
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini` | `openai/gpt-4o` |
| Groq | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` | — |
| 本地 Ollama | `http://localhost:11434/v1` | `qwen2.5:7b` | `llava` |

> 模型名以服务商控制台为准，表中为常见可用值；「测试连接」通过即代表该组合可用。

```yaml
translator:
  api_key: "your-api-key"
  model: "gpt-4o-mini"
  base_url: "https://api.openai.com/v1"
  timeout: 60
  no_proxy: ""

vision:                      # 识图翻译（多模态大模型）
  use_shared_model: false    # true = 与翻译共用 URL/Key/模型
  api_key: ""
  base_url: ""
  model: "qwen-vl-plus"
  timeout: 60

language_detection:
  engine: "baidu"   # baidu | google | bing | local
  timeout: 3

phonetic:
  enabled: true    # 本地 ipa-dict 词典音标替换模型生成音标（英美双显）

theme:
  popup_style: "dark"
  custom_accent: "#007AFF"
  custom_bg: "#2d2d2d"
font:
  size: 15

hotkey:
  translator_window: "Ctrl+O"
  writing: "Ctrl+I"
  selection_translate: "Ctrl+`"
  ai_chat: "Ctrl+Shift+P"

tts:
  provider: "edge"
  edge_voice: ""
  edge_rate: "+0%"
  edge_volume: "+0%"

writing:
  keep_original: false

translator_window:
  fixed_height_mode: false
  remember_window_position: false
  default_function: "translate"

startup:
  auto_start: false
```

## 🏗️ 技术架构

| 模块 | 技术栈 |
|------|--------|
| 界面 | PyQt6（无边框、主题系统） |
| 翻译 / 识图 | OpenAI 兼容 API，SSE 流式输出；识图走多模态 vision 接口 |
| 文本捕获 | selection-hook（Node 原生）+ UI Automation / 剪贴板管道 |
| 全局热键 | pynput 低级键盘钩子（精确组合匹配，防误触） |
| 朗读 | 系统语音（SAPI/pyttsx3）或 Edge TTS |
| 语种检测 | 百度/Google/Bing + **langdetect** 回退，或仅本地 |
| 音标 | 本地开源词典 **ipa-dict**（MIT）离线匹配，英美双音标 + 谷歌/Oxford 风格归一化 |

## 📁 目录结构

```
QTranslator/
├── build.py / build.bat        # 打包构建
├── requirements.txt
├── src/
│   ├── main.py                 # 入口：托盘、设置、全局调度
│   ├── config.py
│   ├── core/
│   │   ├── translator.py       # 翻译 / 识图 / 润色 / 总结
│   │   ├── phonetic.py         # 本地音标词典匹配（ipa-dict）
│   │   ├── writing.py
│   │   ├── text_capture.py
│   │   ├── selection_detector.py
│   │   └── reminder.py
│   ├── utils/
│   │   ├── theme.py
│   │   ├── history.py
│   │   ├── vocabulary.py
│   │   ├── hotkey_manager.py
│   │   └── …
│   └── ui/
│       ├── tray_icon.py
│       ├── translate_button.py
│       ├── translator_window.py
│       ├── chat_window.py
│       ├── word_popup.py       # 单词卡片
│       ├── history_window.py
│       ├── vocabulary_window.py
│       └── …
├── native/
│   └── selection-service.js    # selection-hook 服务
├── scripts/
└── assets/
    └── phonetic/               # ipa-dict 英式 / 美式音标词典
```

## 🛠️ 开发与构建

**环境要求**：Python **3.13+**、Node.js（用于 selection-hook）。

```bash
pip install -r requirements.txt
cd native && npm install
python src/main.py
```

**嵌入式 Node.js 运行时**

仓库已内置 `native/node/win-x64/node.exe`（v20.12.0），克隆后可直接打包，**最终用户免装 Node.js**。
从源码运行时若该文件缺失，安装系统 Node.js（≥18）即可；需要更换版本或补齐文件时执行：

```bash
python scripts/prepare_node_runtime.py                      # 官方源 + SHA256 校验
python scripts/prepare_node_runtime.py --mirror npmmirror    # 国内加速
```

**构建可执行文件**

```bash
python build.py
```

输出位于 **`dist/`** 目录。

## ⚠️ 注意事项

- 使用前请确认 **API Key、Base URL、Model** 配置正确；识图翻译需额外配置识图模型（或勾选共用）
- 流式润色、总结、词汇短文、AI 对话、识图等均消耗已配置的 **LLM** 用量
- **联网语种检测**会外传短文本；如需更高隐私可改为 **local**
- **Edge 朗读**需网络；异常时可升级 `edge-tts` 或改用系统语音
- 翻译与生成内容仅供参考，重要信息请人工核实
- Excel、PowerPoint 等若不见划词工具栏，请使用**选中翻译**快捷键

## 📄 开源协议

MIT License

---

<p align="center">
  若 QTranslator 帮你少切换一次窗口，欢迎点个 Star ⭐，或顺手提一则 Issue / PR。
</p>