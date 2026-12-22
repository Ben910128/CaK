# CaK · Code as Knowledge

CaK 面向一个人在本机审核多个 SAS Campaign。主流程在 Python 和浏览器中可独立使用。VS Code 中的 Codex 作为同一个 Agent，使用随项目提供的 17 个 Skills 协助分析。静态分析离线运行。项目工作台可按需通过 SFTP 同步源文件及取回字段字典，SAS 采集程序由用户自行执行。使用 Codex 时仍须遵守公司的模型授权和数据边界。

**[Windows 与 VS Code 使用指南](Guide.md)** · 安装 CaK、试跑 deposit/campaign1、审核执行图并从断点继续。

## 从 GitHub 开始

使用 Python 3.9 或更高版本。克隆仓库，或下载并解压源码，在 VS Code 中打开包含本文件的目录。

- **本地试用**　运行 `start_advanced.py`，使用合成数据查看 `deposit/campaign1` 的执行 DAG、字段血缘和知识交付。试用无需安装用户级 Agent。
- **个人安装**　运行 `install.py`，再按 [部署指南](Deploy.md) 在独立业务目录中使用。
- **构建离线包**　运行 `build.py`，在当前目录生成 `CaK-Windows.zip`。请将真实项目、审核数据库和交付包保存在仓库外。
- **验证**　用 Python 的 unittest 在 `tests/` 目录中发现并运行测试，再运行 `test_advanced.py` 验证四个 Campaign。静态检查不能替代 SAS 执行验证。

## CaK 2.1.2 部门分发

工作台顶部可查看运行版本与诊断日志。项目初始化页支持全局路径映射。遇到无权读取的 SFTP 文件时，工作台列出跳过的路径，继续处理可读文件。

用 `$cak setup` 增加代码、公共资源和本地日志根目录，随后用 `$cak A1B2C3D4E` 开始。详见 [从 Campaign ID 开始](Guide.md#campaign-id)。

第一次安装请先看 [部门安装与使用指南](Deploy.md)。在新的解压目录运行 `install.py`，然后使用 VS Code 打开业务项目。Codex 输入 `$cak`，Copilot 选择 CaK。全局入口和 Python 分析引擎按用户安装，任务和审核数据按项目保存。无需安装新的 VS Code 扩展。已有任务仍可按原来的步骤使用。

## 原有项目升级

全新安装可直接解压并打开 CaK。已有本机数据时，先保存网页中的编辑、关闭工作台并备份原目录。将原程序目录在原位置改名为 `CaK`，将其中原任务目录改名为 `.cak-tasks`。把新版程序和文档复制到新目录，保留原工作区、数据库、配置、输入文件、已发布目录和任务目录。用新版的 `cak/`、`.agents/skills/cak*` 和 `tests/` 替换旧程序对应的模块、项目技能和测试，避免新旧入口同时出现。

在 VS Code 中重新打开 CaK，使用 `$cak list` 和 `$cak status --task 任务号` 复核路径，再用 `$cak resume --task 任务号` 恢复。旧目录已移走时，主控会识别同一父目录下改名的内置工作区。需要草稿预览时追加 `--preview`。首轮可能重算，旧快照保留在任务历史中。工作台继续使用原浏览器配置、主机名和端口，以便读取浏览器内的审核人和标注草稿。旧的独立 HTML 标注页请先导出重要草稿。

## 属性发现、模板归纳和属性匹配

第九步 [Knowledge Delivery](Delivery.md) 生成 Campaign Migration Package 与 Attribute Knowledge Package，均附离线浏览页和字段血缘图。

第六至八步已接入原工作台。交接说明、待审核决策和输入格式见 [M3-M5.md](M3-M5.md)。用 Python 运行 `start_discovery.py` 在 8773 端口打开八个对照样例。推荐选择 Term30，点击第六步的 METRIC_WAN，再点“查看模板”。原复杂样例仍由 `start_advanced.py` 在 8772 端口启动。两套示例使用模拟目录，正式工作区初始目录为空。

## 多业务线复杂样例

用 Python 运行 `start_advanced.py` 打开本机 8772 端口的工作台。用 `test_advanced.py` 在临时目录复测并生成 `advanced_results/`。四个 Campaign 的覆盖清单、预期金额链和已知限制见 [Advanced.md](Advanced.md)。

正式项目沿用默认的一层目录。如果代码按业务线分组，在对应工作区的 config.json 中加入 `"campaign_depth": 2`。工作台使用 `deposit/campaign1` 这样的完整名称。保持 `source/campaigns/`、`source/logs/` 和 `metadata/campaign_base/` 下的业务线及 Campaign 路径一致。公共库可放在 `source/common/macros/` 和 `source/common/libname/`。请在 paths 配置 SAS 原路径映射，并在 macro_search 加入 `common/macros/`。参照 `advanced/config.json`。

## 工作台前五步

在 VS Code 运行 `start_demo.py`，进入隔离示例。日常项目运行 `start.py`。两种入口使用同一套工作台，导航切换保留当前草稿。只有一个可用 Campaign 时自动选中。离线文件 `TD-Walkthrough.html` 只供对照早期测试结果。

1. **项目初始化**　选中 TD，查看 12 个脚本和 2 份日志。最新成功记录对应 `02_Balance.sas`，另有一个 v2 候选和一个 xxx 旧版。
2. **公共宏审核**　查看已引用的 `%eligible` 和 `%hygiene`。审核人可填写说明后确认各定义。下方给 `min_bal` 输入 `50000` 并应用一次，核对三个引用脚本。未点击应用的输入不会带到下一步。
3. **执行 DAG**　点击 Balance 节点，对比后临时替换成 v2。也可以在执行列表调序。替换后原日志不能继续证明 `biz_dt` 的值，按所选脚本和批次重新核对。
4. **标准化 SAS**　按文件跳转，检查 `ods.deposit_hist`、原始宏变量和行尾取值。草稿可下载。每次应用编辑都会重算，点击“重新生成代码和血缘”可对当前选择再计算一次。磁盘上的文件有变动时请先保存，再到第一步重新扫描。
5. **字段血缘图**　选择 `WRK.CLEAN@1.BALANCE_WAN`，查看汇总、单位换算和筛选规则。选择 `WORK.BAL` 节点并定位回 DAG，撤销替换。再次打开第 4、5 步，核对来源恢复为 `ODS.DEPOSIT`，日期恢复为 `20261130`。可下载带有待处理项的血缘 JSON。

第三步将同一对节点的多种依赖合并为一条实线。第五步默认显示「字段 DAG」，按表版本展示取值、关联与筛选分支。点击节点可逐项检查字段和对应的 SAS 代码。切换到「执行全图」可在第三步的脚本布局中查看字段来源，灰色表示仅作执行背景的节点或连线。

草稿只在当前页面中保留，刷新或离开前请保存。两个结果页的草稿标识来自同一次分析。待处理项可能使结果不完整。TD 示例还需要人工核对上批输入 `WRK.LAST_TARGET_202610`。完成复核后由审核人确认发布。第 4、5 步将显示已校验的只读版本。历史版本通过第一步的版本号查看，可派生草稿继续编辑。

## 从 Windows 开始

1. 解压完整目录，保留隐藏的 `.agents`。在 VS Code 中打开含 `start.py` 的 **CaK 根目录**。选择已安装的 Python 3.9 或更高版本，建议 3.11 或 3.12。本地试用只用标准库。SFTP 接入另需可选依赖。
2. 在编辑器打开 `start.py`，使用 Python 的“运行 Python 文件”功能。入口会自动创建 `workspace` 目录，打开 http://127.0.0.1:8767/ 。保留这个 Python 进程。启动失败时检查终端的报错，端口被占用可给 Python 入口传入 `--port 0`。停止时使用 VS Code 的停止按钮或 Ctrl+C。
3. 把 SAS 和日志复制到下表目录，保留原始修改时间，再点“重新扫描”。不需要改 Python。首次试用可先运行 `start_demo.py`，打开端口 8768，演示状态单独写入 `example`。
4. 在工作台右上角填写审核人。先在公共宏页查看需要的定义、补充审核说明，再审核 Campaign。审批仅代表分析选择。姓名是单人环境的署名，未接入公司身份认证。

| 相对 CaK 的目录 | 放置内容 |
|---|---|
| `workspace/source/campaigns/TD/` | TD 的 SAS 文件和原目录结构。其他 Campaign 分别新建同级目录 |
| `workspace/source/logs/TD/2026-11-30/` | 可选日志。按运行批次分目录，例如 `02_Balance.sas` 对应 `02_Balance.log`。无批次也可直接放在 TD 下 |
| `workspace/source/macros/` | 部门或共享 Macro 库，保留子目录 |
| `workspace/source/includes/` | 公共配置、业务逻辑及混合 Include |
| `workspace/metadata/source_tables/` | 可选 UTF-8 CSV，列名 `table,column`，每行如 `ODS.CUSTOMER,CUST_ID`。也接受 libname、memname、name |
| `workspace/metadata/campaign_base/TD/` | 可选实际 Base 结构，同上格式，表名 WRK.BASE |
| `workspace/proposals/` | 可选的 Codex 宏建议，格式见 cak-macro Skill |
| `workspace/knowledge/` | 本地 SQLite 索引、草稿、审批、修订摘要。不要当输入目录 |
| `workspace/output/TD/v0001/` | 确认后生成的版本。需要备份时同时保留 knowledge 和 output |

## 路径、日志和字符集

`workspace/config.json` 自动生成。以下是可直接修改的完整例子。Windows 路径建议用正斜线，映射到 source 下的相对路径，末尾保留斜线。

```json
{
  "project_id": "RETAIL",
  "encoding": "auto",
  "paths": {
    "D:/sas/common/macros/": "macros/",
    "/shared/include/": "includes/"
  },
  "macro_search": ["macros/"],
  "logs": {"TD": "TD_Retention"}
}
```

logs 为空时，Campaign 和日志目录同名。自动识别 UTF-8、带 BOM 的 UTF-16、GB18030 和部分西文文本。若有乱码请明确设置 `encoding`，例如 `cp1252` 或 `gb18030`。同一工作区统一应用该选项。改完配置后重新扫描。当前只处理普通文本 SAS、INC 和 LOG/TXT。没有调度信息也可启动。保留最新成功证据，未观察到成功时按源文件时间给出待核实候选。按路径中的日期或批次匹配，不能证明历史源码与当前内容相同。不同命名规则、子目录快照和特殊结束标记需用实际样本校准。

## 审核、冻结和追溯

- 在 DAG 选中节点可查看源码、证据、切换候选。执行列表用上下箭头调序。右侧移出只改变草稿，左侧可恢复。额外顺序约束在详情底部指定，冲突时需调整全序。
- 点击底部“宏变量”，选择变量名高亮所有引用。查看日志行、审核具体值，或在任一入口补一次。手工值按批次及绑定保存。切换参考运行只改变证据。整套快照切换会重新推荐，请先保存草稿。已改动源文件时先重新扫描。
- 公共资源页可指定未定位 Include。待处理页可确认上批输入。WORK 缺生产者或顺序冲突必须修复。只能在确认影响后为非阻断缺口写明理由，发布会保留 WITH_GAPS。对旧批次或重排后的取值重新复核。
- 查看标准化预览，再点“确认基线”。首次打开已校验版本后可以查字段来源、过滤条件、原始代码和步骤。返回首页点击版本号可再读。旧基线文件变更将导致校验失败。重新编辑请派生草稿，不能修改已发布版本。
- 示例 TD 的两个相关公共宏是 eligible、hygiene。确认两个定义，为 min_bal 输入 50000，确认上批名单。预览中会保留 %eligible，并显示展开条件。发布示例后反查 WRK.CLEAN 的 BALANCE_WAN，可以看到金额汇总、单位换算和筛选条件。示例审批不会进入正式库。

## 与 Codex 协作

先看 [VS Code 主控与断点续跑](Harness.md)。用 VS Code 单独打开 CaK 文件夹，在 Codex 对话输入 `$cak analyze deposit/campaign1 --workspace advanced`。发布后用 `$cak resume --task 任务号` 继续。下表列出底层查询入口。

在该目录中打开新的 Codex 对话。可要求“使用 $cak-project 扫描工作区，列出需我确认的 Campaign 和宏”，或“使用 $cak-attribute 从 TD 已确认版本反查 WRK.CLEAN.BALANCE_WAN”。每个 Skill 也可以在 `.agents/skills` 下直接查看。若组织的客户端禁用了项目 Skills，使用 AGENTS.md 和各 Skill 的 Python 入口。解析器和审批服务可独立工作。不要直接把未经授权的真实代码、明细、密码或完整日志交给模型。

| Skill | start.py 的参数 | 用途 |
|---|---|---|
| cak-project | project | 列出扫描结果、定义 ID、基线清单 |
| cak-macro | macro --id 定义ID | 解释定义、审查候选、生成带来源的建议 |
| cak-campaign | inspect --campaign TD | 推荐和草稿的执行图 |
| cak-parameters | inspect --campaign TD | 宏取值与引用 |
| cak-review | serve | 将审批交给用户本人 |
| cak-baseline | verify --campaign TD --version v0001 | 核实固定版本 |
| cak-lineage | baseline --campaign TD --version v0001 | 查询步骤、表和字段关系 |
| cak-attribute | discover --mode published | 读取已发布基线的项目属性、模板和目录建议 |
| cak-attribute | trace --campaign TD --version v0001 --table WRK.CLEAN --field BALANCE_WAN | 回溯目标逻辑 |

所有入口可加 `--workspace 目录` 指定项目或用 `--demo` 指定隔离示例。CLI 无发布命令。扫描生成缓存，用户审批只经本机 Web App。用户可在编辑器直接运行 `tests/test_cak.py`，使用临时目录，不动正式输入。运行 `build.py` 重新生成纯程序包，文件清单限定在软件、说明、Skills 和核实过的样例。

## 产物和边界

- D1 原始提交保留在 execution/source，入口 execution/main.sas 假定 SAS 当前目录为 execution。原始 Include 路径、自动调用库、业务参数、权限、外部表与编码须由源环境满足。手工分析值不写回运行代码。禁止未经核对执行，程序可能产生业务输出。此工具从不运行 SAS。
- D2 execution_order.json，D3 dag.json 与 campaign_io.json，D4 resources.json，D5 session_context.json，D6 review.json 和 preparation_report.md。manifest.json 登记版本与文件摘要。
- analysis 下保存 campaign_standardized.sas、按需提取的宏、引用映射、execution_tree.json、lineage.json、attributes.json。标准化版用于阅读和迁移，执行版独立。comments.json 和 source_map.json 回查原文件行。原始源码、业务参数、路径和知识库均可能含敏感内容，请存放在公司批准的受限目录。禁止上传工作区。
- 当前为本机静态分析工具。支持常见无条件 %let、简单替换、独立 Include、简单参数和嵌套宏、DATA/SET、常见 PROC SQL 投影、简单赋值与版本依赖。遇到动态调用、复杂宏引用及分支、生成代码、透传 SQL、条件 Include、隐式状态、多个同名字段、复杂 JOIN/集合运算、数组、跨步骤动态列或特殊文件布局时需要人工核对。解析是启发式的，可能漏报。未报告问题不保证业务正确。字段与 Attribute 结果是分析候选，未自动改写 Spark，也未执行生产审批或验证 SAS 等价性。公司 Windows 环境需用实际脱敏样本复核。


## M7 审核原型

[Field View 和 Code View 联动说明](GroundTruth.md) 使用 deposit/campaign1 的 METRIC_WAN，工作台演示与个人草稿隔离。
