# CaK 在 VS Code 中的用法

使用 2.0 用户级安装及独立业务目录时请看 [部门安装与使用指南](Deploy.md)。下文适用于直接打开 CaK 程序目录、使用内置示例或恢复原任务。

## 第一次运行

用 VS Code 直接打开含 `AGENTS.md`、`harness.py`、`.agents/skills/` 的 **CaK** 文件夹，选择 Python 3.9 或更高版本。在 Codex 面板新建本地对话，输入 `$cak`，选择项目中的「CaK 任务主控」。以下内容每次输入一行，放在 Codex 对话框里。

```text
$cak analyze deposit/campaign1 --workspace advanced --task deposit-c1 --until macro
$cak status --task deposit-c1
$cak resume --task deposit-c1
```

第一次停在公共宏清单。下一次恢复会核对前两步、生成执行图并交接审核。若本机已经有 deposit-c1，直接从 status 开始。平时只要一句「$cak 分析 advanced 里的 deposit/campaign1，停在需要我审核的位置」即可。省略任务号时主控生成编号。若只指定工作区，范围为创建任务时的整个项目。

若未出现项目 Skill，请核对打开的目录和隐藏目录是否完整，并在新对话中让 Codex 读取 `.agents/skills/cak/SKILL.md`。若公司禁用项目 Skill，可以用 VS Code 的 Python 运行配置直接运行 `harness.py`。工作目录选 CaK，参数数组例如 `["status", "--task", "deposit-c1"]`。没有安装依赖包的步骤，无需批处理脚本。

## 审核和恢复

1. 在主控返回的本机链接打开工作台。示例使用 [8772 端口](http://127.0.0.1:8772/?task=deposit-c1&review=deposit%2Fcampaign1)。服务未启动时，让主控启动同一工作区的服务，或在 VS Code 运行 `start_advanced.py`。请核对项目路径和 Campaign。
2. 第二步核实实际调用的公共宏及输入输出。第三步核对 DAG、候选文件、批次、Include 和宏值。修改后保存草稿可跨会话继续。浏览器内尚未保存的编辑不会被主控读到。
3. 示例初始有 14 项提示。重点检查上批输入 WRK.LAST_TARGET_202610、Hash 查找、动态过程、报表输出及 &target_count 和 &qc_errors 的运行时来源。无可靠证据时不要猜值。只有在业务上可接受且页面允许时才记录接受缺口的理由。
4. 确认无误后填写审核人，选择「确认基线」，检查摘要并「确认并发布」。页面的「VS Code 续跑」显示对应任务指令。发布操作仅由审核人执行。
5. 随时可以关闭原对话。回到同一个 CaK 文件夹的 Codex 面板，在新对话输入 `$cak resume --task deposit-c1`。这是手动触发的恢复，没有后台轮询。主控重新验证基线版本、审核人、输入和文件摘要，并报告复用和重算的步骤。
6. 查看任务首页的两包、版本、待审项和断点记录。执行基线发布后属性归类、模板和匹配仍单独审核。工作台第六至九步采用项目范围。单 Campaign 任务的模板仅在选定范围归纳，项目级合并决策可能需要重新核对。

| 本机状态 | 主控行为 |
|---|---|
| paused | 已到指定停点，resume 从下一步继续 |
| awaiting_review | 第三步已完成，未取得有效发布基线 |
| draft_ready | 九步预览已完成，仍需本人审核 |
| completed | 两包已按校验过的发布基线生成，独立列出属性待审项 |
| failed 或意外退出后留下 running | 先核对原因，resume 检查已落盘步骤并从首个无效步骤恢复 |

只保存新草稿时不会使用旧基线发布。输入和公共宏不变时，首次发布会复用前两步，从第三步按冻结版本重建。公共宏复核状态变化会从第二步开始。项目扫描输入、文件时间或核心分析程序变化可能触发全量重算。知识决策或参考目录变化会使第六步及以后重新计算。产物损坏时从对应阶段恢复。若已发布版本校验失败，先查明原因，主控会阻止读取该版本。相同输入再次恢复复用全部有效步骤。

## 查看结果和证据

| Codex 对话示例 | 用途 |
|---|---|
| `$cak list` | 找回本机任务编号 |
| `$cak status --task deposit-c1` | 查看上次状态、当前审核信息、是否过期、可复用步骤 |
| `$cak resume --task deposit-c1 --preview` | 人工审核前查看第 4 至 9 步草稿，保留待审状态 |
| `$cak trace WRK.CLEAN.METRIC_WAN --task deposit-c1` | 查找取值链、条件及源代码位置 |
| `$cak-template 核对 deposit-c1 的金额模板` | 检查实例和参数，区分业务口径与筛选条件 |
| `$cak-matching 解释 deposit-c1 的匹配冲突` | 查看参考目录、候选及已确认关联 |
| `$cak-delivery 交付 deposit-c1` | 检查两包版本与文件摘要，返回离线首页和 ZIP |
| `$cak-ground-truth 打开 deposit-c1 的字段标注页` | 交接示例草稿的 Field View 与 Code View |
| `$cak-benchmark 检查 deposit-c1 的 METRIC_WAN` | 核对五项固定回归。提供同版人工标注 JSON 时可评估已标注的 L1 来源 |

主控和五个新增入口共用 `harness.py`。直接传给 Python 时，字段追溯使用参数 `["trace", "--task", "deposit-c1", "--table", "WRK.CLEAN", "--field", "METRIC_WAN"]`。评估用 `["benchmark", "--task", "deposit-c1", "--truth", "个人导出.json"]`。辅助标注仅覆盖同版本草稿中人工核对的取值来源，不代表独立 Gold 或整体准确率。原有八个入口见 [README](README.md)。

## 示例核对结果

初始示例扫描到 15 个 SAS 文件、3 份日志，选中 12 个脚本。预览生成 999 行标准化 SAS、167 条表与步骤关系和 658 条字段依赖。16 个保留候选对应 16 个模板和 16 个实例，2 对候选冲突。16 项匹配待审。

METRIC_WAN 从 ODS.TERM_CONTRACT.PRINCIPAL 聚合得到 METRIC，经 WORK.JOINED 关联后除以 10000，以万元表示。WRK.BASE 有两次写入，随后流入 WRK.CLEAN。HAVING 中的 50000 在此例中筛选客群。回归检查覆盖来源、版本顺序、聚合、单位换算和门槛。

## 本机文件与版本边界

- 每个任务在 `.cak-tasks/<任务号>/` 下保存 `state.json`、`index.html`、分阶段产物及失效前的历史。查看旧首页前先查 status。若 stale 为 true，请恢复后再取结果。任务文件含源码和分析值，请按项目数据权限保管。
- 一次只运行一个本机写任务。程序逐步保存，恢复时重新检查文件。工作区和任务目录需要留在原位置。历史目录可用于对照，不能手工覆盖当前检查点。
- Windows 离线包包含程序、文档、测试和示例，不含本地任务、审批库及个人产物。在另一台电脑上解压后从首次运行开始。Python 只做静态分析，不执行 SAS，也不会自动提交至 AMP。
