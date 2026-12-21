# CaK 多业务线验收记录

在 VS Code 运行 `start_advanced.py`，打开本机审核工作台。示例中的代码、日志和表结构都是合成数据。当前只验证静态分析和平台操作，没有运行 SAS 引擎，没有替审核人确认宏或基线。样本保留了需要人工决策的歧义。

## 本轮结果

64 个 Campaign 脚本共 4,469 行，平均 69.8 行。另有四个公共脚本，共 264 行。按 UTF-8 文本的物理行统计，最短文件 61 行。以下文件数含历史版本和副本。每个 Campaign 推荐 12 个脚本，假定同一个 SAS Session 内整文件依次提交。日志只有 6 份，未提供调度配置。

| Campaign | 文件 | 平均行数 | DAG 节点 / 边 | 静态步骤 | 待审核 | 血缘提示 | 自动检查 |
|---|---:|---:|---:|---:|---:|---:|---:|
| deposit/campaign1 | 15 | 70.2 | 12 / 59 | 93 | 14 | 41 | 35 / 35 |
| deposit/campaign2 | 24 | 69.7 | 12 / 61 | 91 | 12 | 32 | 35 / 35 |
| wealth/campaign3 | 13 | 69.7 | 12 / 60 | 88 | 17 | 21 | 34 / 34 |
| wealth/campaign4 | 12 | 69.8 | 12 / 61 | 91 | 16 | 31 | 35 / 35 |

另有 5 个 Project 检查。总计 144 项，涵盖自动选码、边界、候选替换、缺失输入、变量冲突、结果重算和指定字段链。多种证据可在同一对节点之间形成多条边。血缘提示包含同类问题在不同步骤的重复出现。全部检查通过仅说明所列断言成立，不能推算全部字段的准确率。

## 如何验证这四条业务链

从首页点击 Campaign 名称，打开第 3 步。其他步骤也可直接切换。第 5 步默认显示 WRK.CLEAN.METRIC_WAN。点击 WORK.MEASURE.METRIC 核对聚合代码，再点“定位 DAG 节点”。四个样例按客户聚合，随后在 WORK.JOINED 合并客户信息，在 WRK.BASE 将金额除以 10000。公共宏 %suppress 排除 CRM.EXCLUSION 命中的客户。

| 样例 | 应看到的取值 | 可复现实验 |
|---|---|---|
| 定存到期 | ODS.TERM_CONTRACT.PRINCIPAL 求和，日志门槛 50000 | 选择 02_Measure_v2.sas，源表应切换到 HIST。11 月失败日志不能覆盖成功版本。撤销后恢复 ODS。完整副本和 xxx 旧版均不进入推荐。WRK.BASE 在一个文件内先后写入两次 |
| 储蓄日均 | ODS.DAILY_BALANCE.CLOSING_BAL 均值，日志门槛 25000 | 由 202611 切换到 202610 快照，检查客户源表、参考运行和上批名单一起变化。样例假定每名客户每日一行 |
| 基金持仓 | ODS.FUND_POSITION.MARKET_VALUE 求和，无日志 | 三个阶段目录内按文件时间选择 04_Base.sas。旧 v3 使用错误单位，仅为测试候选。可试填 floor_amt 为 200000，比较代码和过滤条件 |
| 债券赎回 | ODS.BOND_LOT.FACE_VALUE 最大值 | 参考日志同时出现 100000 和 125000。检查宏变量面板中的两条证据，取值应保持冲突。最后一个节点回读 Excel 和短信文件 |

共用流程包含环境初始化、客户去重、金额计算、专项指标、Base、Hygiene、Precount、QC、邮件、短信、SAS 名单归档和专项复核。调整参数后检查四处引用。删除 02_Measure 时必须报告 WORK.MEASURE 缺失。交换 Precount 与 QC 应产生阻断。上批名单只作为外部输入。Excel 和 TXT 的字段集合应严格等于 CUST_ID、DESTINATION、OFFER_ID、SEND_KEY。

## 语言覆盖与复核范围

| 模块 | 覆盖 | 人工复核重点 |
|---|---|---|
| common/libname | LIBNAME、FILENAME、嵌套 %include、FORMAT、INVALUE、字典表 | 物理路径、表结构、库权限和日期格式 |
| common/macros | 14 个公共宏，含位置参数、关键字与默认值、隐式上下文、嵌套片段、间接引用、%IF、%DO、%SYSFUNC、%SUPERQ | 只使用当前调用的宏。库中未调用的定义用作负例。另有 4 处脚本内宏定义，包括两份月度快照。不可将分支当成已执行 |
| 通用脚本 | PROC SQL、JOIN、CASE、HAVING CALCULATED、日期运算、PRX、FIRST./LAST.、PROC REPORT、TABULATE、FREQ、MEANS、UNIVARIATE、ODS、EXPORT、FILE/PUT | SQL INTO、CALL SYMPUTX 依赖真实行数。没有运行证据时应保留未解析。复杂统计过程的输出列需核实 |
| 定存 | Hash、RETAIN、临时数组、LAG、分流输出、索引、KEY=、SURVEYSELECT、COMPARE、相关子查询 | 跨行状态和索引匹配的成功分支 |
| 储蓄 | TRANSPOSE、MERGE、IN=、RENAME、数组、DIF、CORR、可选 IML、SGPLOT、PDF | 动态列、矩阵和匹配合并 |
| 基金 | FCMP、SQL 视图、SUMMARY、DS2、可选 LOGISTIC 与 GLM、RTF、默认关闭的 ODBC 透传 | 自定义函数、专用过程与远端 SQL 只能部分解析 |
| 债券 | UNION ALL CORR、DATALINES4、CALL EXECUTE、APPEND、INFILE、IMPORT、名称文字、CNTLIN | 集合操作的多来源映射、生成代码、外部文件模式 |

这是围绕 Campaign 业务的高级语法覆盖集，未穷尽所有 SAS 模块。ODS 报表、动态代码和复杂投影在此版本仅作为静态线索。审核时请检查原始源码、取值证据和提示。源代码中的 /lab 路径、数据表、运行时入口参数和可选组件均为假定条件，样例不提供真实 SAS 数据或运行环境。

## 复测与证据

运行 `test_advanced.py` 会核对样例清单，复制到临时目录，按清单还原原始时间，调用项目 CLI 和 Agent。实际测试不读取当前用户的草稿与审批，结果写入 `advanced_results/results.json`。每个业务目录下有草稿标准化代码 draft.sas、dag.json、steps.json、lineage.json、source_map.json 和 review.json。最后一份含待处理事项与变量，文件名不代表已审批。

运行 `tests/test_cak.py` 检查单元与集成回归。包含相同叶目录名的业务隔离、字母顺序及跨文件覆盖、KEEP/DROP、临时测试基线校验、过期版本与缺口阻断。仅使用 Python 标准库。测试工作台实际打开过四个执行图和四条金额血缘，核对了公共宏、标准化代码和冲突提示。没有在 Windows 实机验证。
