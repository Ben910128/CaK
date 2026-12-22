# CaK 2.1 使用指南 · Windows 与 VS Code

第一次使用，建议用自带的 `deposit/campaign1` 跑一遍。你会看到 CaK 怎样从 15 个 SAS 文件中选出 12 个脚本、生成执行图，并把 `WRK.CLEAN.METRIC_WAN` 追溯到原始金额字段。

**只想先看页面？** 解压后用 VS Code 打开包含 `install.py` 的文件夹，选择 Python 解释器，打开 `start_advanced.py`，点击右上角的 **Run Python File**。保持运行窗口开启，浏览器会打开[内置示例工作台](http://127.0.0.1:8772/)。选择 `deposit/campaign1` → **审核执行图**。这条路径不需要安装 Agent，使用的工作区与下文新建的独立项目分开。

**准备在自己的项目中长期使用？** 按下面的步骤安装一次。之后每次打开业务项目即可继续工作。

## 1. 准备环境和目录

- Windows 上可运行的 Python 3.9 或更高版本，建议 3.11 或 3.12。
- VS Code 和 Microsoft 发布的 **Python** 扩展。按 `Ctrl+Shift+X` 可以查找扩展。
- 要通过对话操作，请登录公司允许使用的 Codex 或 GitHub Copilot。没有 AI 扩展也能在本机运行示例工作台。
- 本地静态分析只用 Python 标准库。SFTP 接入需要安装可选依赖。下载 ZIP 的方式也不需要 Git。

从 GitHub 仓库选择 **Code → Download ZIP**，通常得到 `CaK-main.zip`。收到同事分发的 `CaK-Windows.zip` 也可以直接使用。将 ZIP 完整解压到可写目录，不要在压缩包内直接运行。

| 目录示例 | 用途 |
|---|---|
| `D:\Tools\CaK-main` | 解压后的程序目录，里面能直接看到 `install.py`、`control.py`、`.agents` 和 `integrations` |
| `D:\CaK-Projects\RetailBanking-Demo` | 首次试用的空文件夹 |
| `D:\CaK-Projects\RetailBanking` | 日后接入真实代码的独立项目 |

没有 D 盘时可以在自己的用户目录下创建这些文件夹。**真实项目请放在公开仓库之外。**

## 2. 安装并检查入口

1. 在 VS Code 选择 **File → Open Folder**，打开程序目录。如果只看到另一个同名文件夹，再进入一层。
2. 按 `Ctrl+Shift+P`，运行 **Python: Select Interpreter**，选择 Python 3.9 或以上的解释器。
3. 打开 `install.py`，点击编辑器右上角的 **Run Python File**。也可以右键选择 **Run Python → Run Python File in Terminal**。无需手动输入终端命令。
4. 查看输出。成功时会显示 `version`、`engine`、`launcher` 和 `integrations`。2.1.2 首次安装显示 `"verified": false` 是正常的。这个字段表示本次是否使用了单独的 `--check` 校验模式。
5. 按 `Ctrl+Shift+P`，执行 **Developer: Reload Window**。随后用 **File → Open Folder** 切换到刚才准备的空示例目录，新建对话。

可以在 Windows 文件资源管理器的地址栏输入 `%USERPROFILE%\.cak`。安装后应看到 `launch.py`、`installed.json` 和 `releases` 目录。

| 客户端 | 在新的业务项目窗口中操作 |
|---|---|
| Codex | 输入 `$cak`，选择 **CaK · Code as Knowledge**。下文的对话示例可直接复制。 |
| GitHub Copilot | 在 Agent 列表选择 **CaK**。使用下文的自然语言请求时省略开头的 `$cak`。 |

两种入口都使用当前项目下的任务和审核数据。客户端是否展示自定义入口取决于版本与组织设置。默认只有主控入口全局可见，专项工作流由主控按需加载。


<a id="campaign-id"></a>
## 从 Campaign ID 开始

使用真实项目时，先完成上面的用户级安装，在 VS Code 打开独立的业务项目。旧版用户从新版目录运行 `install.py`，重载窗口并重启本机工作台。保留原项目及其任务和审批库。

### 一次性准备

本地分析可离线运行。通过 SFTP 同步时，请让 IT 在运行 CaK 的同一 Python 环境安装 `requirements-sftp.txt` 所列的 Paramiko 及其依赖。离线 ZIP 不含第三方安装包。若 IT 提供了与 Windows、处理器及 Python 版本匹配的完整 wheel 目录，可将下面的 Python 文件放在解压目录中，修改路径后在 VS Code 运行。

```python
from pathlib import Path
import subprocess
import sys

requirements = Path(__file__).with_name("requirements-sftp.txt")
subprocess.run([
    sys.executable, "-m", "pip", "install", "--no-index",
    "--find-links", r"D:\ApprovedWheels", "-r", str(requirements)
], check=True)
```

SFTP 只使用账号和密码登录，无需个人 SSH 密钥。密码按次输入，不写入配置。不要在对话或启动参数中输入密码。服务器身份仍需验证。可以在环境设置填写管理员提供的服务器 SHA256 指纹，或使用用户目录下已有的 `.ssh/known_hosts`。非默认端口在该文件中用 `[host]:port` 记录。

**首次连接排查**

先填主机、端口、账号和密码，再点「测试连接」。无需先填写目录。测试成功后保存设置，同步或取回 CSV 时重新输入密码。

| 提示 | 处理方法 |
|---|---|
| HOST_UNKNOWN | 向管理员独立核对服务器指纹。确认一致后填入环境设置的 SHA256 指纹栏，再测试。请勿直接信任首次显示的指纹。 |
| HOST_CHANGED | 停止登录，请管理员确认服务器身份或密钥变更。 |
| DNS、TIMEOUT、REFUSED、NETWORK | 主机栏只填域名或 IP，端口单独填写。检查公司网络、VPN 和服务状态。 |
| SSH | 核对端口提供的是 SFTP 服务，请管理员核实 SSH 握手兼容性。 |
| AUTH_FAILED、AUTH_METHOD、AUTH_TIMEOUT | 核对账号、域名前缀和密码，或请管理员确认认证方式及账号状态。 |
| SFTP_CHANNEL | 账号已登录，请管理员检查 SFTP 服务和权限。 |
| DIRECTORY_MISSING、DIRECTORY_DENIED | 已建立 SFTP 连接。核对登录后可见的绝对目录及列出目录的权限。 |

旧版任务和审核记录保留。旧任务可用 `resume --task <原任务号>` 继续，新的同步入口仅使用九位 ID。

1. 在正式业务目录输入 `$cak setup`。首次使用时先初始化正式项目，打开返回的本机工作台地址，点击 **项目初始化 → 环境设置**。
2. 填写 SFTP 主机、端口、用户名，以及 SAS 和 SFTP 都能按相同绝对路径访问的可写结果目录，例如 `/home/me/cak_exports`。提前在服务器上准备此目录。
3. 点击 **增加根目录**，逐项选择类型、填写唯一别名和绝对路径。可以勾选启用、停用或移除。可测试连接后保存。设置只属于当前项目。

| 类型 | 别名示例 | 路径示例 |
|---|---|---|
| Campaign 代码 | deposit | `/team/deposit/campaigns` |
| Campaign 代码 | wealth | `/team/wealth/campaigns` |
| 公共 Macro | shared_macro | `/team/common/macros` |
| Include / Libname | shared_lib | `/team/common/libname` |
| 本地同步日志 | sharepoint | `D:\SharePoint\Campaign Logs` |

### 工作台诊断与升级

工作台顶部显示当前服务版本。升级到 2.1.2 后，如果启动时发现相同项目仍在运行旧服务，请先保存草稿，在原 VS Code 终端停止旧进程，再启动 `$cak setup` 并刷新页面。

打开 **诊断日志**，可按页面报错中的诊断编号、操作名、Campaign ID 或错误码搜索最近 300 条事件。点击「下载日志」导出这批记录。项目内的 `.cak/workbench.jsonl` 按 1 MiB 滚动，保留一份旧日志 `.cak/workbench.1.jsonl`。时间为 UTC。记录包括版本、耗时、异常类型或错误码、调用位置和处理数量。日志不保存密码、请求正文、SAS 源码或采集 CSV。记录可含 Campaign ID，分享前请检查。

### 全局路径映射

在 **项目初始化 → 全局路径映射** 增加一条规则。可以在未配置 SFTP 的项目中使用。比如把 `/legacy/macros/` 映射到 `source/common/macros/team/`，则 `%include "/legacy/macros/qc/run.sas";` 会从 `source/common/macros/team/qc/run.sas` 读取。文件需要先同步或放到项目中。

- 目标使用项目 `source` 下的公共目录，不允许上级路径、符号链接、Campaign 目录或日志目录。
- 输入一个实际源文件路径，点「检查路径」预览目录替换。保存后重扫项目，所有 Campaign 共用新规则。规则保存在 `.cak/mappings.json`。
- 分析先解析宏变量。单文件手工绑定优先，随后匹配最长目录前缀。同一前缀优先采用手工映射。嵌套 Include 也使用这些规则。未显式引入的宏优先在映射目录中查找，多个同名宏仍需核实。
- 规则只改变分析时的资源定位，不改写原 SAS、业务数据路径或已发布基线。变更后请复核草稿。

### 同步时的权限提示

无权读取的远端文件和子目录会跳过，工作台列出路径。目录末尾有 `/` 时代表整个目录无法列出。同步后，可在项目初始化页或执行 DAG 页的「跳过」按钮重新打开清单。已缓存但本次被拒绝的文件保留在磁盘，成功同步后的扫描会排除这些文件，权限恢复后重新读取。

增量同步不会重新打开所有未变化的文件。若服务器权限发生变化，请勾选「重新读取所有文件」。当没有可读 SAS 脚本时保留上一份快照，不启动新分析。认证和网络故障仍会报错。Metadata 结果无读取权限时可改用本地 CSV。

### 同步、审核和采集

1. 输入 `$cak A1B2C3D4E`，或在 **按 ID 分析** 输入九位 ID。代码根目录下的直接子目录以 ID 开头，例如 `a1b2c3d4e 存款客户`。多个命中时先选择一个来源，之后按绑定路径刷新。若路径改变，先核实来源。另一套同 ID 代码可放在独立项目。
2. Campaign 内递归保留所有子目录，只下载 `.sas`、`.inc`、`.log`，扩展名不区分大小写。公共资源只取 SAS 和 INC。SharePoint 使用本地已同步的 ID 目录或其父目录，只读 LOG。符号链接跳过。数据集、Excel、普通 TXT 和 CSV 均不在代码下载范围。
3. 进入 **执行 DAG → 目录视图**，复核批次、候选、日志和废弃代码。各子目录共同组成一个 DAG。按目录或文件调整范围，应用后检查执行顺序，可撤销。处理宏变量后保存草稿。
4. 打开 **表结构 → 生成采集 SAS**。默认全扫 WRK、OUT、SEN 的列信息，其他自有库可在生成前补充 Libref。WORK 靠静态推断。公共库只采集当前已解析且缺少结构的引用表。相同表名末尾的有效年月或年月日共用一份结构，例如 `ODS.DEP_202611` 和 `ODS.DEP_202612`。可勾选重新采集公共表。检查未解析变量和采集范围。
5. 在 VS Code 的 SAS 会话中自行执行所需的环境设置和 Libref 分配，再在**同一会话**运行页面给出的本地 SAS 文件。CaK 不执行 libname.sas 或 Campaign 代码。程序从 dictionary.columns 导出字段信息，不读取业务数据行。
6. 在 **表结构 → 导入已有结果** 取回本次指定的远端 CSV，或选择本地副本。新请求会替代旧请求。若输入或草稿已变化，请重新生成。核对序号、字段、Label、Type、Length、Format、Informat 以及物理结构与最后一次写入的差异。检查未返回的库和表。导入会刷新本次全库范围，公共缓存按逻辑表复用。
7. 原任务自动重算到审核点。完成审核和基线确认后输入 `$cak resume A1B2C3D4E`。只需预览草稿时可明确要求加 `--preview`。同步和采集不会代替人工审批。

### 刷新与恢复

`$cak refresh A1B2C3D4E` 重新检查已绑定来源，按路径、大小、修改时间增量读取。若怀疑远端有同大小、同时间的修改，勾选重新读取所有文件。同步会将被替换或已移除的托管文件移入项目 `.cak/history/`，遇到本地内容冲突时停止。建议把手工维护的源码与同步目录分开。

使用 Python 入口时，向用户目录下的 `.cak/launch.py` 分别传入以下参数。每个参数单独传递，可加 `--project` 和项目路径。交互终端会提示输入密码。非交互环境请打开本机工作台登录。

| 目的 | 参数 |
|---|---|
| 打开本机工作台 | `setup` |
| 只查候选 | `lookup A1B2C3D4E` |
| 首次同步 | `campaign A1B2C3D4E`，有歧义时加 `--choice` 和选定的完整远端路径 |
| 增量刷新 | `refresh A1B2C3D4E`，可加 `--force` |
| 生成 SAS | `prepare A1B2C3D4E`，可加 `--extra` 和额外库名，`--force` 刷新公共表 |
| 取回或导入 | `fetch A1B2C3D4E` 或 `import A1B2C3D4E --csv` 加本地文件路径 |
| 离线续跑 | `resume A1B2C3D4E` |

请将业务项目保存在公开仓库以外。项目的 `.cak/` 包含本地环境、服务器路径、来源清单、采集请求、字段字典和历史文件。不要将这些内容、源文件、日志、审核数据库和交付物提交到公共仓库。

## 3. 跑通第一个 Campaign

### 创建项目并停在审核点

确认 VS Code 左侧打开的是空的 `RetailBanking-Demo` 文件夹。在 AI 对话框中输入以下内容。

```text
$cak 请在当前空文件夹初始化内置示例项目 RetailBanking-Demo。
使用 init --sample，列出扫描到的 Campaign。
分析 deposit/campaign1，任务编号设为 deposit-c1。
生成执行 DAG 后暂停，启动当前项目的本机审核工作台，
返回任务号、待审事项和浏览器链接。不要替我审批。
```

首次初始化会复制合成数据。项目里应有 deposit 和 wealth 两条业务线，共四个 Campaign。若已有 `project.json`，直接查询进度，不要重复初始化。

| 核对项 | 内置示例初始结果 |
|---|---|
| 任务编号 | `deposit-c1` |
| 分析范围 | `deposit/campaign1` |
| 输入 | 15 个 SAS 文件、3 份日志 |
| 推荐执行链 | 12 个脚本、14 项分析提示 |
| 任务状态 | `awaiting_review`，等待人工审核 |

按 Agent 返回的链接打开浏览器。**独立项目的端口可能与 8772 不同**，请核对页面上的项目和 Campaign 名称。保持工作台所在的 Python 进程运行。

### 在浏览器里审核

1. **公共宏审核**　核对实际调用的宏、输入表、输出表和动态逻辑。示例公共库中有 14 个宏，本次涉及 7 个待核对的宏。
2. **执行 DAG**　点击节点查看备选文件及日志依据。可替换版本、删除节点或切换到列表检查执行顺序。注意同一 SAS Session 下的 WORK 表依赖。
3. **参数与外部输入**　核对宏变量的来源、适用批次和引用范围。重点检查 `&target_count`、`&qc_errors` 及上批输入 `WRK.LAST_TARGET_202610`。运行时取值没有依据时不要猜填。
4. **保存草稿**　需要中途离开时先保存。未保存的浏览器编辑不会出现在恢复任务中。只是试用时可以先看下一节的预览，无需发布。
5. **正式发布**　逐项处理问题，核对执行链后填写审核人，选择 **确认基线 → 确认并发布**。仅在理解且接受缺口时记录理由。发布确认由审核人本人完成。

### 发布前先预览九步结果（可选）

在 Codex 对话框中输入以下内容。

```text
$cak resume --task deposit-c1 --preview
```

Copilot 用户可说「请以预览方式继续任务 deposit-c1，生成九步草稿和两个交付包，保留待审核状态」。

未发布时状态为 `draft_ready`。在项目文件夹中打开 **`delivery\CaK.html`**，点击任务编号，查看逐步结果和下载链接。

| 步骤 | 预览中可以核对的内容 |
|---|---|
| 01–03 项目、宏和 DAG | 文件清单、宏、选用脚本、执行顺序和待审事项 |
| 04 标准化 SAS | 约 999 行分析代码和源码定位 |
| 05 字段血缘 | 167 条表与步骤关系、658 条字段依赖 |
| 06–08 属性发现、模板和匹配 | 16 个保留候选、16 个模板、16 个实例。独立项目不会自动导入旧工作台的模拟参考目录。 |
| 09 知识交付 | Campaign Migration Package 和 Attribute Knowledge Package，含离线首页与 ZIP |

这些数字用于核对原始合成示例。替换脚本、修改参数或更新解析器后，结果可能变化。发布执行基线后仍需单独审核属性和匹配决定。CaK 做静态分析，没有实际运行 SAS。

## 4. 从字段反查 SAS 代码

在第五步选择表 `WRK.CLEAN` 和字段 `METRIC_WAN`，沿上游节点查看表达式和来源。也可以在对话中输入以下内容。

```text
$cak 请反查任务 deposit-c1 中的 WRK.CLEAN.METRIC_WAN。
给我字段取值链、源文件、行号和相应 SAS 代码块。
区分金额加工、单位换算和客群筛选，并解释 5 万元门槛的作用。
```

原始示例中，以下三处最值得核对。

| 源码位置 | 逻辑 | 业务解释 |
|---|---|---|
| `02_Measure.sas` 第 6 行 | `sum(principal) as metric` | 汇总来自 `ODS.TERM_CONTRACT.PRINCIPAL` 的本金 |
| `02_Measure.sas` 第 20 行 | `having calculated metric >= &floor_amt.` | 本例的 50,000 元门槛决定哪些客群保留 |
| `04_Base.sas` 第 35 行 | `metric / 10000 as metric_wan` | 将金额换算为万元 |

金额经 `WORK.MEASURE` 和 `WORK.JOINED` 进入 `WRK.BASE`，需要核对 BASE 的两次写入，再跟踪至 `WRK.CLEAN`。可输入 `$cak benchmark --task deposit-c1` 检查来源、版本顺序、聚合、单位和门槛五项样例回归。通过五项检查不能推出真实项目的整体准确率。

## 5. 关掉 VS Code 后如何继续

重新打开**同一个业务项目文件夹**，在新对话中逐条输入。使用 Copilot 时可直接说「列出当前项目的任务，检查 deposit-c1 的最新审核状态，继续该任务」。

```text
$cak list
$cak status --task deposit-c1
$cak resume --task deposit-c1
```

| 看到的状态 | 下一步 |
|---|---|
| `paused` | 到达指定停点，可以继续 |
| `awaiting_review` | 打开审核工作台，处理待审事项 |
| `draft_ready` | 可查看完整预览，正式交付仍需本人发布基线 |
| `completed` | 已按校验过的发布基线生成交付物，另查属性待审项 |
| `stale: true` | 输入、决定或产物有变化，恢复后再引用结果 |

正常发布后，如果项目输入和宏审核状态不变，主控会复用前两步，从 DAG 开始按发布版本重新生成。恢复需要手动触发。仅保存草稿不会解除发布前的等待。

## 6. 接入正式项目

另建并打开 `D:\CaK-Projects\RetailBanking`，不要在示例目录中覆盖合成数据。先确认组织允许对应的 AI 客户端接触这些资料。本机分析与浏览器工作台可以独立使用，AI 对话的数据处理范围遵循公司政策。

```text
$cak 请在当前目录初始化正式项目 RetailBanking。
业务线和 Campaign 共两层，使用 init --depth 2，不导入示例。
先列出目录和配置检查项，等我放好授权文件再分析。
```

若已存在 `config.json`，请省略 `--depth` 并核对其中的 `campaign_depth`。在本例中应为 2。

```text
RetailBanking/
├── project.json
├── config.json
├── source/
│   ├── campaigns/deposit/campaign1/
│   ├── common/macros/
│   ├── common/libname/
│   └── logs/deposit/campaign1/
├── metadata/
│   ├── source_tables/
│   └── campaign_base/deposit/campaign1/
├── knowledge/
├── output/
├── .cak-tasks/
└── delivery/
```

源表结构可放在 `metadata/source_tables/` 下的 UTF-8 CSV 中。下面是两行示例数据。

```csv
table,column
ODS.TERM_CONTRACT,CUST_ID
ODS.TERM_CONTRACT,PRINCIPAL
```

核对 `config.json` 中的 `paths` 和 `macro_search`，让公共库映射与 SAS 原路径一致。先试跑一个已知执行顺序的 Campaign，再扩大范围。项目目录包含源码、可能的参数值和审批记录，请按公司规定保管。

## 7. 常见问题

| 现象 | 处理方法 |
|---|---|
| 找不到 `install.py` | 确认已完整解压，并打开真正包含该文件的目录 |
| 没有运行按钮 | 检查 Microsoft Python 扩展并重新选择解释器 |
| 安装时报权限或同名文件冲突 | 保留原文件，查看报错路径，联系管理员确认用户目录写入策略 |
| Codex 找不到 `$cak` | 检查 `%USERPROFILE%\.agents\skills\cak\SKILL.md`，重新加载窗口并新建对话 |
| Copilot 找不到 CaK | 检查 `%USERPROFILE%\.copilot\agents\cak.agent.md` 及组织允许的自定义 Agent 设置 |
| 浏览器链接打不开 | 在同一业务项目中说「请启动当前项目的 serve，核对端口并返回审核链接」 |
| 任务列表为空 | 核对项目根目录。旧程序目录、独立示例和正式项目各有自己的任务记录 |
| 公司暂不允许用户级安装 | 直接运行 `start_advanced.py` 查看内置示例，或按部署指南使用 `control.py` |

更多信息见 [部署与升级](Deploy.md)、[任务检查点](Harness.md)、[高级示例](Advanced.md)、[知识交付](Delivery.md) 和 [Ground Truth 审核](GroundTruth.md)。
