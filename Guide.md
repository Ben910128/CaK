# CaK 2.0 使用指南 · Windows 与 VS Code

第一次使用，建议用自带的 `deposit/campaign1` 跑一遍。你会看到 CaK 怎样从 15 个 SAS 文件中选出 12 个脚本、生成执行图，并把 `WRK.CLEAN.METRIC_WAN` 追溯到原始金额字段。

**只想先看页面？** 解压后用 VS Code 打开包含 `install.py` 的文件夹，选择 Python 解释器，打开 `start_advanced.py`，点击右上角的 **Run Python File**。保持运行窗口开启，浏览器会打开[内置示例工作台](http://127.0.0.1:8772/)。选择 `deposit/campaign1` → **审核执行图**。这条路径不需要安装 Agent，使用的工作区与下文新建的独立项目分开。

**准备在自己的项目中长期使用？** 按下面的步骤安装一次。之后每次打开业务项目即可继续工作。

## 1. 准备环境和目录

- Windows 上可运行的 Python 3.9 或更高版本，建议 3.11 或 3.12。
- VS Code 和 Microsoft 发布的 **Python** 扩展。按 `Ctrl+Shift+X` 可以查找扩展。
- 要通过对话操作，请登录公司允许使用的 Codex 或 GitHub Copilot。没有 AI 扩展也能在本机运行示例工作台。
- CaK 使用 Python 标准库，不需要安装 pip 依赖或 SAS。下载 ZIP 的方式也不需要 Git。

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
4. 查看输出。成功时会显示 `version`、`engine`、`launcher` 和 `integrations`。2.0.0 首次安装显示 `"verified": false` 是正常的。这个字段表示本次是否使用了单独的 `--check` 校验模式。
5. 按 `Ctrl+Shift+P`，执行 **Developer: Reload Window**。随后用 **File → Open Folder** 切换到刚才准备的空示例目录，新建对话。

可以在 Windows 文件资源管理器的地址栏输入 `%USERPROFILE%\.cak`。安装后应看到 `launch.py`、`installed.json` 和 `releases` 目录。

| 客户端 | 在新的业务项目窗口中操作 |
|---|---|
| Codex | 输入 `$cak`，选择 **CaK · Code as Knowledge**。下文的对话示例可直接复制。 |
| GitHub Copilot | 在 Agent 列表选择 **CaK**。使用下文的自然语言请求时省略开头的 `$cak`。 |

两种入口都使用当前项目下的任务和审核数据。客户端是否展示自定义入口取决于版本与组织设置。默认只有主控入口全局可见，专项工作流由主控按需加载。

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
