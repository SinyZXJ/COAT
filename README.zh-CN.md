<div align="center">

<img src="docs/readme/hero.png" width="860" alt="COAT 的吉祥物：一只穿蓝色雨衣的小老鼠，旁边是 coat 字标。">

**Collaborate, anytime, anywhere, anyway.**

[English](README.md) · 简体中文

[![Verify COAT](https://github.com/SinyZXJ/COAT/actions/workflows/ci.yml/badge.svg)](https://github.com/SinyZXJ/COAT/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-003E87)](pyproject.toml)
[![Release 1.0.0rc1](https://img.shields.io/badge/release-1.0.0rc1-8FD3F0)](docs/roadmap.md)
[![Apache-2.0 license](https://img.shields.io/badge/license-Apache--2.0-F2C21B)](LICENSE)

[快速开始](#快速开始) · [工作原理](#工作原理) · [支持的格式](#可以协作的内容) · [机器人案例](#真实演练一个机器人工位七位协作者) · [自定义工作流](#接入自己的工作流) · [常见问题](#常见问题)

</div>

COAT 是一个可以自行部署的通用任务协作框架。你定义一项任务允许协作者看到什么、提交什么，以及审核通过后要生成什么结果。COAT 提供邀请、协作者工作区、发起人审核和结果交付，让不同业务可以共用一套协作流程。

把 COAT 运行在存放项目文件的电脑上。协作者用电脑或手机浏览器打开邀请即可参与，无需安装 COAT 或注册账号。脚本和智能体也能通过同一份邀请，用 Python 客户端或命令行提交结果。

<p align="center"><img src="docs/readme/examples.png" width="860" alt="三个邀请示例：协作者在手机上翻译一句字幕、听着参考音轨录一段声音、交回一份修订后的幻灯片。"></p>

> [!IMPORTANT]
> 发起人工作区只监听 `127.0.0.1`。对外只开放**访客端口**（默认 `8766`），不要开放发起人端口。拿到邀请链接的人，在邀请过期或关闭前都能打开这一项任务。

## 快速开始

### 1. 启动主机

准备 Python 3.11 或更高版本。在仓库根目录运行 `python -m venv .venv`。Windows PowerShell 用 `.\.venv\Scripts\Activate.ps1` 激活环境，macOS 或 Linux 用 `source .venv/bin/activate`。然后安装 COAT，把下面的路径换成已有的项目文件夹。

```sh
python -m pip install .
coat start "path/to/your/project"
```

Windows 用户要打开视频中的 Raincoat 界面，请选择 **v1.0.0rc1** 预发布版的 `COAT-Windows-first-use.zip`。完整解压后，把项目文件夹拖到 `coat.exe` 上。旧版 v0.3.0a2 使用此前的界面。RC 上线前也可以从当前源码生成同名 ZIP。[RC 发布与下载](https://github.com/SinyZXJ/COAT/releases/tag/v1.0.0rc1) · [本地打包说明](docs/verification.md#first-use-browser-regression)

<details>
<summary>通过 SSH 在服务器上运行</summary>

在自己的电脑上用 `ssh -L 127.0.0.1:8765:127.0.0.1:8765 user@your-server` 连接服务器。在这次会话里激活服务器上的 COAT 环境，运行 `coat start "/path/to/project" --no-browser`。将终端打印的私人地址粘贴到自己电脑的浏览器，保持 SSH 会话开着。协作者使用下文单独生成的邀请链接。

</details>

### 2. 发出邀请

发起人的私人工作区在主机的 localhost 上打开。点 **New invitation**，选择文件和要共享的范围，写明交给对方做什么。然后点 **Connect to share**，按协作者所在的网络选择连接方式。

| 协作者从哪里连接 | 主机如何设置 |
| --- | --- |
| 同一局域网 | 选 **Local network**。 |
| 不同网络，例如手机流量 | 在主机登录 Tailscale，选 **Remote**，按提示启用 Funnel。协作者无需安装 Tailscale。 |
| 已有 HTTPS 服务 | 把代理或隧道转发到**访客端口**（默认 `8766`），保留 Host 请求头，选 **Existing HTTPS address**。 |

用 **Copy invitation link** 复制链接发给对应的人。在另一台设备上录音需要可信的 HTTPS 连接和麦克风权限。[连接设置](docs/connections.md)

### 3. 审核并交付

提交会出现在 **Your work** 里。选择 **Preview selected** 查看将要生成的结果，再点 **Accept and return**。COAT 会在原件旁边写入一份新文件，并把结果记入协作者可以查看的回执。交付完成前请保持主机运行。

<details>
<summary>用字幕示例试一试</summary>

在仓库根目录运行 `coat start examples/first-invitation.srt`，邀请对方翻译第一句。对方在原文下方填写译文，点 **发送译文（Send translation）**。**Draft saved on this device** 表示草稿还在本机，**Received by the owner** 表示发起人已收到。回到 **Your work**，选择 **Preview selected** 预览，再点 **Accept and return**，新字幕文件会出现在原件旁边。[Windows 字幕协作步骤](docs/first-use.zh-CN.txt)

<img src="docs/images/subtitle-invitation.png" width="680" alt="协作者正在翻译一条字幕，译文框紧接在原文下方，下方有发送按钮">

</details>

## 工作原理

<p align="center"><img src="docs/readme/architecture.png" width="860" alt="你通过 127.0.0.1 进入发起人端。协作者、脚本和智能体经由局域网、隧道或 HTTPS 进入独立的访客端，访客端无法调用发起人端。两端共用协作内核：提交、预览、你来确认、发布、回执。适配器接入内核，审核通过的结果会作为新文件出现在项目文件夹里的原件旁边。"></p>

**两个入口，一个内核。** 发起人端只绑定在本机。访客端是独立的应用，只提供各自范围内的邀请，即使拿到发起人令牌也没有发起人路由。协作者只收到你选定的内容，可以小到一个字段，也可以是整份文件。源文件路径留在主机上。

**协作内核**负责各类任务共有的流程。提交按原样保存，并附带 SHA-256 校验信息。预览会先保存为一次操作，再等你决定，因此确认后发布的正是你看过的结果。内核先核对源文件没有变化，再把每个输出写入临时文件、落盘后链接到原件旁边，从不覆盖已有路径。日志让中断的发布在重启后继续完成。[内核设计](docs/kernel-design.md) · [HTTP 协议](CONTRACT.md)

**任务适配器**负责每种文件特有的规则。它准备协作者需要的内容和素材，指定编辑界面，校验提交，并计算供发起人预览的结果。对同一源文件互不冲突的提交，例如不同的单元格或字幕条目，可以合并到一次审核里。[适配器接口](coat/contracts.py)

## 可以协作的内容

<p align="center"><img src="docs/readme/formats.png" width="860" alt="在样本实测中通过 COAT 往返的 20 种格式：XLSX、DOCX、PPTX、PDF、IDML、SRT、WebVTT、SESX、WAV、JPEG、PNG、CSV、JSON、TXT、Markdown、HTML、TeX、GeoJSON、PO 和 XLIFF，另有一格表示可以用适配器加入自己的格式。"></p>

| 内置工作流 | 协作者提交什么 | 发起人拿回什么 |
| --- | --- | --- |
| 字幕翻译 · SRT、WebVTT | 选中字幕的译文 | 保留原时间码的字幕副本 |
| 录音 · Audition SESX、PCM WAV | 听着参考音轨录制的一段声音 | 时间线上已放好新录音的会话副本，以及录音 WAV |
| 数据回填 · XLSX、CSV、JSON | 选定单元格或字段的新值 | 已回填的工作簿、表格或 JSON 副本 |
| 文案修订 · DOCX、IDML、UTF-8 文本 | 选中段落的修改 | 带修订标记的 DOCX、已改文字的 IDML 包或文本副本 |
| 整稿审核与图片圈注 · PPTX、PDF、JPEG、PNG | 完整修订稿、替换图片或标记区域 | 通过审核的文件，或单独记录位置与说明的 JSON 旁注文件 |

整份文件的邀请也会共享其中的演讲者备注、PDF 批注和图片元数据等内容。[20 种格式的样本实测](docs/research/format-trial.zh-CN.md) · [文档与图片返回验收](docs/research/file-returns.zh-CN.md) · [Audition 录音指南](docs/audition.md)

## 真实演练：一个机器人工位，七位协作者

新零件 Bracket B-17 送到机械臂工位。要让机械臂抓起它，需要六个人和一个调参智能体各自修改不同的文件。没有人需要仓库权限，也没有人拿到整个项目。

<p align="center"><img src="docs/readme/robot-story.png" width="860" alt="六格画面：新支架放在工位台面上；发起人的七份邀请列表；Mei 在相机画面上标出抓取区域；Arjun 和 Lena 修改抓取参数与工具偏移；发起人确认前审核运动参数的修改；机械臂按 Mei 标出的位置抓起支架。"></p>

| | 协作者 | 看到的部分 | 做什么 |
| --- | --- | --- | --- |
| <img src="docs/readme/avatar-mei.png" width="40" alt=""> | **Mei** | 顶部相机的一帧画面 | 标出抓取区域 |
| <img src="docs/readme/avatar-arjun.png" width="40" alt=""> | **Arjun** | `workcell.json` 的三个字段 | 抓取宽度、抓取力、操作门禁区 |
| <img src="docs/readme/avatar-lena.png" width="40" alt=""> | **Lena** | `calibration.yaml` 的 `tool_offset` 段 | 新夹爪的工具偏移 |
| <img src="docs/readme/avatar-agent.png" width="40" alt=""> | **Tuning agent** | 同一文件的 `motion` 段 | 用 Python 客户端提交更保守的运动限制 |
| <img src="docs/readme/avatar-tomas.png" width="40" alt=""> | **Tomás** | `trials.xlsx` 的上午几行 | 第 1–2 次试抓结果 |
| <img src="docs/readme/avatar-kofi.png" width="40" alt=""> | **Kofi** | `trials.xlsx` 的下午几行 | 第 3–4 次试抓结果 |
| <img src="docs/readme/avatar-sara.png" width="40" alt=""> | **Sara** | `line-instructions.docx` 的一个步骤 | B-17 的操作步骤，以修订标记交回 |

每一份成果都作为新文件回到原件旁边，原件没有被改动。

<p align="center"><img src="docs/readme/folder.png" width="860" alt="Arm cell 3 文件夹：五个原件，每个旁边都有一份 COAT 交回的副本，并标出了参与的协作者。"></p>

<sub>机械臂和零件是仿真场景。上面的邀请、提交、审核和交回的文件都来自一次真实的 COAT 运行。</sub>

## 接入自己的工作流

**复用已有工作流。** 如果内置工作流已经能接收你要的结果，在 **New invitation** 里选择它，选好源文件和范围，写明交给对方做什么即可。例如，供应商确认单价和门店回填库存都可以复用表格工作流，每个人只看到自己要填的单元格。

**添加新的任务类型。** 如果需要自己的业务校验或输出格式，可以给主机安装受信任的 Python 适配器。要让任务出现在文件选择界面里，适配器需要声明唯一的 `kind`、版本 `version`，并用 `file_workflow` 指定操作名称和文件扩展名。

| 需要实现的接口 | 由你决定的规则 |
| --- | --- |
| `inspect_source`、`prepare` | 发起人能选什么？协作者收到哪些内容和素材，用哪个编辑器，按什么结构提交？ |
| `validate_result` | 哪些值和附件符合这项任务的要求？ |
| `plan` | 发起人会预览到什么，交付前要核对哪个源文件版本，接受后生成哪些文件？ |

在扩展包的 `pyproject.toml` 中注册适配器类或工厂函数。在 COAT 的 Python 环境里运行 `python -m pip install ./my-workflow`，重启 COAT，新任务就会出现在 **New invitation** 里。编辑界面可以复用内置编辑器，也可以使用通用 JSON 编辑器。[扩展开发指南](CONTRIBUTING.md#adapters)

```toml
[project.entry-points."coat.adapters"]
project-review = "my_workflow:ProjectReview"
```

仓库里的[简报扩展](examples/brief-extension)是一个完整示例，只共享项目简报的标题。在已经安装 COAT 的环境中，从仓库根目录运行以下命令，选择 **Revise a brief title**，打开 `launch.brief`。你接受后会得到一份新的 `.brief` 文件，里面是改好的标题和原有的内部备注。

```sh
python -m pip install ./examples/brief-extension
coat start examples/brief-extension
```

**让脚本和智能体参与。** COAT 本身不需要模型。程序提交的结果和人提交的是同一种类型，你的审核流程也不变。客户端只通过 HTTP(S) 访问这份邀请，接触不到主机的数据库或文件。

```python
import uuid
from coat.client import Client

key = str(uuid.uuid4())  # 发送前先保存，原样重试时复用。
with Client(invitation_url) as client:
    task = client.task()  # 先读 task["context"] 和 task["result_schema"]。
    receipt = client.submit({"replacement": "A clearer passage."}, "Assistant", key=key)
```

命令行的等价写法是 `coat contribute "$INVITATION_URL" --result result.json --name Assistant --key "$SUBMISSION_UUID"`。[Python 客户端与命令行](docs/agent-client.md)

## 常见问题

<details>
<summary>协作者需要安装什么吗？</summary>

不需要。协作者在电脑或手机浏览器里打开邀请链接即可。主机确认收到前，草稿一直保存在对方设备上，网络中断也不会丢失。

</details>

<details>
<summary>COAT 会覆盖我的文件吗？</summary>

不会。审核通过的结果作为新文件发布在原件旁边，已有路径从不被覆盖。如果发出邀请后源文件被改过，工作区会提示冲突，你可以从新版重新发邀请。

</details>

<details>
<summary>AI 智能体可以参与吗？</summary>

可以。智能体和人使用同一份邀请、同一套协议，通过 Python 客户端或命令行提交。授权和完整性由代码保证。当前版本不包含 MCP 服务器、LLM 规划器或预装的智能体技能；它们可以封装这套 API，而不会新增一条写入结果的通道。

</details>

<details>
<summary>有哪些限制？</summary>

COAT 面向有边界的协作，不用于复制整个项目。当前限制包括：每次提交的素材不超过 24 MiB，每个录音任务不超过 60 秒，每项任务最多 20 份提交、50 份邀请。实时协同编辑和自动变基不在本版本范围内。[版本与限制](docs/kernel-design.md#versions-and-limits)

</details>

## 文档

- [内核设计](docs/kernel-design.md)：数据模型、合并、发布与恢复
- [HTTP 协议](CONTRACT.md)：发起人端与访客端接口
- [连接设置](docs/connections.md)：局域网、Tailscale Funnel 和已有 HTTPS
- [Python 客户端与命令行](docs/agent-client.md)：用代码提交
- [Audition 录音指南](docs/audition.md)：录音工作流
- [验证记录](docs/verification.md)：测了什么，怎么测的
- [发布路线图](docs/roadmap.md)
- [参与开发](CONTRIBUTING.md)：开发环境与适配器

## 许可证

COAT 代码采用 Apache License 2.0。COAT 名称和标志属于商标，标志与吉祥物插画 © jingjing，保留所有权利。Raincoat 使用的三款字体采用 SIL Open Font License 1.1。[代码许可证](LICENSE) · [署名与旧版许可](NOTICE) · [字体许可证](FONT-LICENSES.txt)

<div align="center">

<img src="docs/readme/mascot.png" width="80" alt="">

</div>
