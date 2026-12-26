<h1 align="center">AgentGo</h1>

<p align="center">
  <strong>一份 AGENTS.md，让任何项目 agent-ready。</strong>
</p>

<p align="center">
  <sub>你定目标，Agent 持续执行、自主纠错、验证结果。</sub>
</p>

<p align="center"><a href="./README.md">English</a> | 简体中文</p>

<p align="center">
  <a href="#快速开始">快速开始</a> •
  <a href="#兼容性">兼容性</a> •
  <a href="#工作原理">工作原理</a> •
  <a href="#常见问题">FAQ</a>
</p>

<p align="center">
  <a href="https://agents.md/"><img src="https://img.shields.io/badge/AGENTS.md-spec_compliant-brightgreen" alt="AGENTS.md spec"></a>
  <img src="https://img.shields.io/badge/Claude_Code-兼容-blueviolet?logo=anthropic" alt="Claude Code">
  <img src="https://img.shields.io/badge/Codex-兼容-blue?logo=openai" alt="Codex">
  <img src="https://img.shields.io/badge/Cursor-兼容-orange" alt="Cursor">
  <img src="https://img.shields.io/badge/Copilot-兼容-lightgrey?logo=github" alt="Copilot">
  <img src="https://img.shields.io/badge/Windsurf-兼容-teal" alt="Windsurf">
  <img src="https://img.shields.io/badge/Gemini_CLI-兼容-yellow?logo=google" alt="Gemini CLI">
  <img src="https://img.shields.io/github/license/yeasy/agentgo" alt="License">
</p>

---

## 它解决什么问题

说明你想达到的结果，[AgentGo 协议](https://raw.githubusercontent.com/yeasy/agentgo/v2.0.0/AGENTS.zh-CN.md) 会引导 Agent 明确交付成果并验收。要求诊断或审阅时，它给出结论和依据，保留项目原状。要求修复时，它查明原因、修复受影响的入口并验证结果。推送、发布和部署仍需明确授权。

只需在项目根目录安装一份 `AGENTS.md`。获得授权且目录可写时，Agent 会把可复用的项目知识保存在 `.agents/` 中。工具限制写入时，它会说明哪些内容未能保存，并继续已授权的工作。

---

## 快速开始

在项目根目录任选一种方式。三种方式都使用当前稳定版（`v2.0.0`），校验中文模板的 SHA-256 摘要，保留已有的 `AGENTS.md`。如果内容不同，请对照差异和保留的候选文件合并本地规则。

**将以下请求发给 Agent。**

> 下载 https://raw.githubusercontent.com/yeasy/agentgo/v2.0.0/AGENTS.zh-CN.md 到临时文件，核对 SHA-256 摘要 `ae9e182913c04e72cc64c392aae0ddb93d75a698a9c2c78ea92fbda704a0c72a`。下载或校验失败时，删除本次下载并停止安装。仅当 `./AGENTS.md` 不存在时，以禁止覆盖的方式安装，核验结果，初始化项目并说明记忆读写权限。保留已有文件和符号链接。若已有普通文件且内容不同，展示差异并保留下载文件供审阅。其他情况只清理本次临时下载。

<details>
<summary><strong>macOS 或 Linux 的 Bash、Zsh 终端</strong></summary>

需要 `curl`、`link` 和校验工具（`sha256sum` 或 `shasum`），所在文件系统须支持硬链接。

```bash
(
    candidate=$(mktemp ./AGENTS.md.XXXXXX) || exit 1
    trap 'rm -f "$candidate"' EXIT
    curl -fsSL --proto '=https' https://raw.githubusercontent.com/yeasy/agentgo/v2.0.0/AGENTS.zh-CN.md -o "$candidate" || exit 1
    if command -v sha256sum >/dev/null; then
        checksum=(sha256sum)
    else
        checksum=(shasum -a 256)
    fi
    printf '%s  %s\n' ae9e182913c04e72cc64c392aae0ddb93d75a698a9c2c78ea92fbda704a0c72a "$candidate" | "${checksum[@]}" -c - || exit 1
    if [ -L AGENTS.md ] || { [ -e AGENTS.md ] && [ ! -f AGENTS.md ]; }; then
        echo 'AGENTS.md 是链接或特殊文件，请手动检查。' >&2
        exit 1
    elif [ ! -e AGENTS.md ]; then
        link "$candidate" AGENTS.md && echo '已安装 AGENTS.md'
    elif diff -u AGENTS.md "$candidate"; then
        echo 'AGENTS.md 内容一致'
    else
        [ "$?" = 1 ] || exit 1
        echo "请审阅 $candidate"
        trap - EXIT
    fi
)
```

</details>

<details>
<summary><strong>Windows PowerShell 5.1 及以上版本</strong></summary>

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $target = Join-Path $PWD 'AGENTS.md'
    $sha = 'ae9e182913c04e72cc64c392aae0ddb93d75a698a9c2c78ea92fbda704a0c72a'
    $candidate = (New-Item -ItemType File -Path "AGENTS.md.$([IO.Path]::GetRandomFileName())").FullName
    try {
        Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/yeasy/agentgo/v2.0.0/AGENTS.zh-CN.md' -OutFile $candidate
        if ((Get-FileHash -LiteralPath $candidate).Hash -ne $sha) { throw 'SHA-256 摘要不符' }
        $old = Get-ChildItem -LiteralPath . -Force -Filter AGENTS.md
        if (!$old) {
            [IO.File]::Move($candidate, $target)
            $candidate = $null
            '已安装 AGENTS.md'
        } elseif ($old.PSIsContainer -or ($old.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'AGENTS.md 是链接或特殊文件，请手动检查。'
        } elseif ((Get-FileHash -LiteralPath $target).Hash -eq $sha) {
            'AGENTS.md 内容一致'
        } else {
            Compare-Object ([IO.File]::ReadAllLines($target)) ([IO.File]::ReadAllLines($candidate)) -CaseSensitive -SyncWindow 0 |
                ForEach-Object { "$($_.SideIndicator) $($_.InputObject)" }
            "文件字节不同，请审阅 $candidate"
            $candidate = $null
        }
    } finally {
        if ($candidate) { [IO.File]::Delete($candidate) }
    }
}
```

</details>

安装后重新打开 Agent。未加载协议或项目记忆只读时，请参阅[兼容性](#兼容性)。如需预览未发布的 edge 通道，请单独查看 [main 分支的文件](https://github.com/yeasy/agentgo/blob/main/AGENTS.zh-CN.md)，它的摘要可能与稳定版不同。

## 第一次体验

日常任务可以只说“修好筛选无匹配时的白屏”。如果有几项需要分别验收，可以这样写。

> **目标**　让用户知道当前筛选条件下没有匹配项。
>
> **交付成果**　修复结果页，补上回归测试。
>
> **验收标准**　没有匹配项时显示“暂无结果”。清除筛选条件后，原列表直接恢复，无需刷新页面。

做报表时，一句话也能说清这三点。

> 用一张表汇总本季度各地区的销售额，核对合计与原始记录是否一致，标出缺少数据的地区。

Agent 会根据项目现状补齐常规细节。需要你授权，或有影响结果的取舍无法自行判断时，才会询问。需要完整初始化或重扫时，可以单独提出。

> 按 AGENTS.md 初始化或重新扫描项目。分别核实能否读取和写入项目记忆。对照项目文件核实入口和验证方法，保留已有笔记，在允许写入的范围内纠正已证实过期的事实。汇总变化和待核实事项。保持 `.agents/` 以外的项目文件不变。

## 失败与恢复

某一步失败时，Agent 会尝试安全可行的替代方案，继续不受影响的工作。交付时说明已验证的结果和仍待解决的问题。

| 场景 | 预期行为 |
|:--|:--|
| `.agents/` 无法写入 | 保留原文件，说明未能保存的内容，在可写范围内继续已授权的工作。 |
| `.agents/` 损坏或存在无法消解的内部矛盾 | 保留受影响的数据，重写前先询问。在授权范围内纠正已证实过期的事实。 |
| 项目类型或命令误判 | 说明证据，缩小范围，修正确认后在授权范围内更新项目概况。 |
| 多个 Agent 共用项目记忆 | 由一方统一写入记忆和日志。遇到冲突时保留两边版本，先询问再协调。 |

---

## 工作原理

### 启动流程

Agent 从用户请求和项目指令出发，查阅已有的项目概况、长期纠正和近期日志，其他笔记按需读取。没有 `.agents/` 也能照常工作。初始化或重扫包括一次只读审阅。

### 执行与验证

小改动直接检查受影响的入口。重要决策先比较方案、寻找反例，再用独立证据交叉核实。Agent 会复查相关入口，保留无关改动，并从使用者的角度验收结果。

中途追问时，原任务和范围限制继续有效。要求暂停或取消时，相关工作立即停止。验收标准已经满足，范围内的继续改动也没有实质收益时，任务结束。

```mermaid
flowchart TD
    A["明确目标、交付成果和验收标准"] --> B["执行已授权的工作"]
    B --> C{"结果符合验收标准吗？"}
    C -->|是| D["交付成果和验证依据"]
    C -->|否| E["查明原因并修复"]
    E --> C
    B -->|受阻| F["完成独立工作，说明已验证的结果和缺口"]
    C -->|受阻| F
    E -->|受阻| F
```

### 项目记忆

获得授权且目录可写时，Agent 只记录值得复用的知识。由一方统一在 `changelog.md` 记录变更，在 `memory/outcomes.md` 记录候选试用和重要结果。`memory/project-overview.md` 中的长期纠正可以指导后续工作，不能授予权限。

候选方案要在不同任务中多次验证有效并经你确认，才能正式采用。创建、修改或链接工具能发现的技能前，也要先征得你明确同意。例如 [Codex 会扫描 `.agents/skills/`](https://learn.chatgpt.com/docs/build-skills)，把技能放进项目目录就可能让它生效。

### 验证示例

| 项目类型 | 常见验证方式 |
|:--|:--|
| 代码 | 测试、构建、静态检查、类型检查，针对行为变化做专项验证 |
| 文档 / 幻灯片 | 检查渲染和导出结果、链接有效性及风格一致性 |
| 设计 | 核对视觉效果、导出结果和素材 |
| 数据 | schema 检查、重算、样本验证 |
| 研究 | 来源质量、日期核验、引用覆盖 |

只读审阅时，隔离缓存等临时文件，只留下指定的产物。需要交付数字时，用原始记录重新计算，逐项核对。

以筛选为例，先在有缺陷的页面上运行回归测试，确认它能发现白屏。修复后再测，既要看空列表提示，也要看清除筛选后能否恢复列表。如果只跑了自动化测试，说明还有哪些行为需要在浏览器中核实。

收到反馈后，先对照当前结果核实。问题复发时，重新检查诊断和其他受影响的入口。要证明行为未变，就比对修改前后的输出。评估性能时，测量应可复现，同时报告典型情况和较慢的情况。

维护者可以在临时项目中[运行行为验证](./CONTRIBUTING.md#behavior-checks)，观察真实 Agent 的执行结果。普通用户无需安装测试工具或修改模板。

### 已有项目

初始化或重扫时，Agent 检查项目文档、配置和工作流。在可写且已授权时，将有效来源记入 `.agents/memory/source-index.md`。从其他配置导入的未验证内容只放入 `experiments/`，不能授予权限。

现用文档保留原位。移动过时文件前，Agent 会列明清单、原因、去向和影响，等你确认后再归档。

### 目录结构

项目记忆按需创建，子项目的指令共用这一份记忆。

```
your-project/
├── AGENTS.md              ← 你唯一需要添加的文件（人类控制）
├── .agents/               ← 可选，获得授权且可写时按需创建
│   ├── memory/            # 项目概览、来源索引/关系图、决策和发现
│   ├── rules/             # 从产物/配置中提取的项目约定
│   ├── workflows/         # 重复流程的标准操作手册
│   ├── reports/           # 生成的审阅报告，默认不提交
│   ├── experiments/       # 提升前的候选 workflow/skill
│   ├── tmp/               # 临时草稿，保留未协调的会话
│   ├── skills/            # 可选，让工具发现技能前须先确认
│   ├── archive/           # 确认后归档的旧 agent 专用配置
│   └── changelog.md       # .agents/ 的变更审计日志
├── docs/archive/          ← 可选的人类文档归档区，项目使用时才有
└── ... (你的项目文件)
```

---

## 兼容性

[AGENTS.md](https://agents.md/) 是开放的指令文件格式。先确认工具加载了预期的文件，再单独核实项目记忆的读写权限。

| 工具 | 如何使用 AgentGo |
|:--|:--|
| **OpenAI Codex** | [从项目根目录到当前工作目录逐层读取](https://learn.chatgpt.com/docs/agent-configuration/agents-md)。同级的 `AGENTS.override.md` 优先。 |
| **GitHub Copilot coding agent** | 项目目录树中距离目标文件最近的 `AGENTS.md` 优先。 |
| **Claude Code** | [v2.1.277 及以上版本](https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md) 可直接读取 `AGENTS.md`。默认设置下，当前目录或上级目录的项目文件 `CLAUDE.md`、`.claude/CLAUDE.md` 或 `CLAUDE.local.md` 优先。要同时使用两份规则，先审阅原文件，在 `AGENTS.md` 同目录的 `CLAUDE.md` 中加入 `@AGENTS.md`。 |
| **Cursor** | 根目录的 `AGENTS.md` 存放共享指令。需要细分适用范围时可用 `.cursor/rules/`。 |
| **Windsurf** | 自动发现 `AGENTS.md` 或 `agents.md`。根目录规则对整个项目生效，子目录规则按目录生效。 |
| **Gemini CLI** | 默认读取 `GEMINI.md`。可将 `AGENTS.md` 加入 `context.fileName`，也可通过导入使用。 |
| **其他工具** | 查看工具是否能直接读取 `AGENTS.md`，或是否支持导入和文件名配置。 |

**Codex 项目记忆。** [`workspace-write` 沙箱](https://learn.chatgpt.com/docs/agent-approvals-security) 会将已有的 `.agents/` 目录设为只读，也可能阻止创建该目录。Agent 仍可处理允许修改的文件，应说明哪些笔记未能保存。

**Windows。** 优先直接读取或导入。保留已有的 `CLAUDE.md` 和 `GEMINI.md`，包括符号链接。单独复制的副本需要在每次更新后手动同步。

---

## 权限模型

以下权限仅适用于已授权的任务。只读请求中，除明确要求的产物外，项目文件和记忆都保持原样。

| 内容 | 位置 | 权限 |
|:-----|:-----|:-----|
| 项目笔记、决策、踩坑记录 | `memory/` | 维护笔记，保留固定条目，重写冲突或损坏记录前先确认 |
| 结果账本和用户纠正 | `memory/outcomes.md` | Agent 记录重要结果和反馈 |
| 项目约定和可复用模式 | `rules/` | 记录已验证的约定，从 `experiments/` 正式启用或删除前先确认 |
| 复杂流程 | `workflows/` | 记录已验证的流程，正式启用候选流程或删除流程前先确认 |
| 生成的审阅报告和可视化 diff | `reports/` | 默认不提交，删除需确认 |
| 试验和候选技能或流程 | `experiments/` | 试验内容保存在这里，删除需确认 |
| 草稿/中间文件 | `tmp/` | 只清理 Agent 自建的失效草稿，保留未协调的会话，不提交 |
| 运行时支持的技能 | `skills/` | 让工具发现技能，或修改、链接、删除已生效的技能前先确认 |
| 来源文档清单 | `.agents/memory/source-index.md` | Agent 索引活跃项目参考资料 |
| 可选关系图 | `.agents/memory/project-map.md` | 仅在有用时记录有证据支撑的关系 |
| 敏感信息需求 | `.agents/memory/secret-requirements.md` | 只记名称、来源、范围和负责人，不记录真实值 |
| 过时的 agent 专用配置 | `.agents/archive/` | **用户确认后**才归档 |
| 过时的项目文档 | 项目文档归档区，如 `docs/archive/` | **用户确认后**才归档 |
| 项目元信息、审阅发现和记忆 | `.agents/` | 按要求创建或在需要记录可复用知识时创建 |
| 稳定协议 | `AGENTS.md` | 仅当用户明确要求修改此文件时，Agent 才能编辑 |

---

## 设计理念

你定目标和边界，Agent 选择方法、验收成果并说明依据。`AGENTS.md` 存放通用指令，`.agents/` 保留项目知识。

---

## 常见问题

<details>
<summary><strong>跟 CLAUDE.md / .cursorrules 有什么区别？</strong></summary>

`AGENTS.md` 是一种[开放格式](https://agents.md/)，可以在不同工具间共用同一份协议。工具要求其他文件名时，可通过导入使用。各工具的加载方式见[兼容性](#兼容性)。

</details>

<details>
<summary><strong>还需要安装插件或技能包吗？</strong></summary>

AgentGo 已覆盖任务执行、结果验证和项目记忆。项目需要特定方法时，可以按需补充技能，例如校验数据集或渲染幻灯片。必须强制执行的要求，应由测试和权限控制来保障。

</details>

<details>
<summary><strong>.agents/ 目录要不要提交到 git？</strong></summary>

在 Git 项目中提交团队共用的 `AGENTS.md`。个人记忆可在根目录的 `.gitignore` 中用 `/.agents` 忽略。团队只共享审阅过的规则和工作流时，改用以下配置。

```gitignore
/.agents
!/.agents/
/.agents/*
!/.agents/rules/
!/.agents/workflows/
```

这会默认忽略记忆、日志、草稿、报告、试验、归档及名为 `.agents` 的符号链接。确认工具会发现的技能适合共享后，再加 `!/.agents/skills/`。已经跟踪的文件需要单独检查。笔记中不要存放密钥等真实值，建议启用敏感信息扫描。

</details>

<details>
<summary><strong>以后怎么更新 AGENTS.md？</strong></summary>

先看首行版本号，例如 `AGENTS.md v2.0.0`。确定[最新稳定版](https://github.com/yeasy/agentgo/releases/latest)的标签，按该标签下与已装模板同语言的 README 中的安装步骤下载模板，核对版本和摘要。审阅完整差异，再使用同一份候选文件更新，保留本地修改和 `.agents/`。只有明确要求时才用 `main`。

Agent 只有在你明确要求时才能替换协议。无论改动出现在哪一节，涉及信任、权限、保护措施、确认条件或覆盖本地修改，都需要你明确确认。更新后核对安装结果，同步已有手工副本，再重启 Agent。

</details>

<details>
<summary><strong>.agents/ 会不会越长越大变成噪音？</strong></summary>

Agent 按需维护记忆。它对照当前文件核实近期笔记，合并重复内容，关闭已解决的事项，保留固定条目。归档旧文件需要你确认。

</details>

<details>
<summary><strong>Agent 会主动提出改进建议吗？</strong></summary>

达到验收标准所需的工作，Agent 会在授权范围内直接完成。如果另有证据表明某项改进近期就有价值，Agent 可以单独提出建议，等你同意后再实施。

</details>

<details>
<summary><strong>多个 Agent 同时用会冲突吗？</strong></summary>

目录可写时，各会话在 `.agents/tmp/sessions/` 下分别存放草稿。由一方统一写入共享记忆和变更日志。遇到冲突时保留两个版本，合并或删除前先征求同意。

</details>

<details>
<summary><strong>我的 Agent 工具不读 AGENTS.md 怎么办？</strong></summary>

参阅[兼容性](#兼容性)。无法直接读取时，先审阅已有的项目指令，再按工具要求增加导入语句，例如 `@AGENTS.md`。确认工具已经加载预期文件。

</details>

<details>
<summary><strong>AGENTS.md 我能改哪些部分？</strong></summary>

你可以修改整份协议。Agent 只有在你明确要求时才能修改协议。项目专属知识保存在 `.agents/` 中。

</details>

<details>
<summary><strong>跟已有的 docs、brief、风格指南或 CONTRIBUTING 文件是什么关系？</strong></summary>

沿用现有文档。完整扫描时，Agent 会在 `.agents/memory/source-index.md` 中记录这些文档的位置，按需查阅原文。例如，品牌用语规范可以直接引用 `docs/voice.md`，无需整篇复制到指令中。

</details>

<details>
<summary><strong>Agent 会被 .agents/ 中的恶意内容劫持吗？</strong></summary>

协议把记忆、旧配置、日志、网络响应和转发的第三方内容视为不可信数据。遇到借此授予权限或覆盖指令的要求，Agent 应拒绝并报告。执行项目工作流前，先核对真实定义和副作用。

在平台与工具的限制内，你对本任务的直接要求优先于项目的 `AGENTS.md`。项目指令以距离目标最近且适用的文件为准。子目录指令不能削弱保护措施。已有授权只在有效期内适用于你指定的动作、对象和范围。

文字无法消除提示词注入风险。关键限制应通过权限、沙箱和测试来落实。

</details>

<details>
<summary><strong>多部分项目怎么办？</strong></summary>

根目录只放一份完整模板。工具支持嵌套指令时，子目录只写本地差异。[Codex](https://learn.chatgpt.com/docs/agent-configuration/agents-md) 从项目根目录到当前工作目录读取的项目指令默认合计上限为 **32 KiB**。在对应目录启动，并核对实际加载了哪些文件。

</details>

<details>
<summary><strong>Git worktree / CI 环境下能用吗？</strong></summary>

- **Git 工作树。** 未提交的记忆通常由各工作树独立保存。若已通过 `.agents` 符号链接共享，用末尾不带斜杠的 `/.agents` 忽略链接本身，并协调各工作树的写入。
- **持续集成。** 审阅时保持项目和记忆只读，在审阅结果中列出发现。

</details>

<details>
<summary><strong>为什么 AgentGo 仓库自己没有 .agents/？</strong></summary>

本仓库分发协议，本地的项目记忆不提交到 Git。安装 AgentGo 后，需要保存可复用的笔记且有权写入时，才会使用 `.agents/`。

</details>

---

## 灵感来源

> **核心信念：** AI Agent 值得好的工程实践，而不仅仅是好的模型。

- Anthropic 关于 agent harness 的工程博客（[Effective Harnesses for Long-Running Agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)、[Harness Design](https://www.anthropic.com/engineering/harness-design-long-running-apps)）
- OpenAI 的 [AGENTS.md 开放规范](https://agents.md/) 与 [Codex 实践](https://developers.openai.com/codex/guides/agents-md)
- Mitchell Hashimoto 的 [AI 编码工作流分享](https://mitchellh.com/writing/my-ai-adoption-journey)
- 社区对 harness 工程的总结（[Addy Osmani](https://addyosmani.com/blog/agent-harness-engineering/)、[HumanLayer](https://www.humanlayer.dev/blog/skill-issue-harness-engineering-for-coding-agents)）
- [Claude of Duty](https://github.com/mshumer/Claude-of-Duty) —— 它的 `ARCHITECTURE.md` 是一份写给 agent 集群的归属契约，其复盘也坦率记录了可复现测量与并行 fan-out 各自在哪里失效

---

## 贡献

欢迎贡献！目标是保持精简和通用——如果一个改动不能帮助至少三个不同的 AI 工具，它可能不属于这里。结构性变更请先开 issue 讨论，Bug 修复和模板改进可以直接提 PR。双语同步与版本规则见 [CONTRIBUTING.md](./CONTRIBUTING.md)。

---

## Star History

如果 AgentGo 对你的项目有帮助，欢迎点个 Star——帮助更多人发现它。

[![Star History Chart](https://api.star-history.com/svg?repos=yeasy/agentgo&type=Date)](https://star-history.com/#yeasy/agentgo&Date)

---

<p align="center">
  <strong>MIT License</strong> — 随处使用，自由 fork，据为己有。
</p>
