# 09 · Knowledge Delivery

选择 Campaign，在第九步查看整个项目的交付范围。两个下载按钮都重新核对版本。解压任一 ZIP 后先打开 index.html，可离线搜索和查看源代码。文件由本机 Python 标准库生成，SAS 不在导出期间执行。含原始 SAS 和路径的交付包应按内部资料保管。

## 版本与审核

- 草稿模式使用当前 Campaign 在工作台的选择，其他 Campaign 使用已保存草稿或推荐顺序。通过 Python 导出时全部使用磁盘上的草稿或推荐顺序。未确认项、冲突、缺失值和不完整血缘会保留。
- 发布模式读取每个 Campaign 最新基线，校验摘要，缺少基线的 Campaign 列到 excluded，校验失败会停止生成。每一步的审批绑定输入版本。选择不同的 DAG、口径或参考目录后，应复核下游决定。
- 两包 manifest.json 内的 delivery.snapshot 必须一致才属于同一次分析范围。hashes 记录除清单自身以外每个文件的 SHA-256。Project 下有总览、脚本清单、所用宏、审核历史和当前状态。审核历史覆盖项目所有版本，当前状态以本次分析为准。
- 分析提示按 Campaign 统计，候选冲突按实例与目录候选的组合统计。属性使用按保留候选统计，折叠项单独在 folded_candidates.json。属性发现待审核总数包括折叠项。只有已发布基线上确认关联的映射进入 approved_mapping.json。确认新建、排除某个目录候选、延期以及未确认的建议都不会写入该清单。

## Campaign Migration Package

Campaigns 下保留业务目录层级。先看 campaign_profile.md、execution_order.xlsx、execution_dag.json 与 review.json。execution/main.sas 按顺序引用选定脚本，execution/source 保留原始字节及依赖。执行前需在受控 SAS 环境核对相对目录、原始 Include、自动调用库、编码、输入表、会话值、写入位置和覆盖风险。手工分析值不会注入执行版。

standardized.sas 与 source_map.json 用于分析。macro_variables.xlsx、resources.json、comments.json、schema.json、execution_tree.json 记录环境和分析依据。表、字段分别有 JSON。打开 lineage.html 可切换到执行全图或点击字段图节点查看对应代码。campaign_rules.json 逐字段记录规则，同一条件可能出现在多个字段下。

## Attribute Knowledge Package

Attributes 下的目录对应实例，usage 对应使用位置。每个实例有 definition.json、business_definition.md、original_logic.sas 和 lineage.json。后者的 edges 是字段上游取值，consumers 是下游使用，规则与步骤单列。隐含属性在源程序中没有真实目标列，图中补充的推断节点用于定位表达式和使用条件，不代表物理列。图形页内嵌 Campaign 的步骤、原始代码及血缘，知识包也需要限制访问。

Templates 下按模板列出逻辑、参数、实例和 template.sas。计算宏用于单表投影，调用前需核实原始数据粒度、去重、行范围及空值。局部宏只覆盖条件更新、数组计算或排名等特定步骤，输入需由上游准备。无法可靠转换的模板保留复核说明和来源。运行日期不会拆分属性实例。日期参数传 DDMMMYYYY，文本参数不用额外加引号。使用已复核的值和独立输出表。所有模板均未经 SAS 运行验证。

Matching 下提供匹配建议、候选冲突、参考目录、字段映射 CSV、审核决定与正式关联清单。EXACT_MATCH 仅表示实例标识一致，TEMPLATE_MATCH 表示表达式一致，仍需比较范围和参数。SOURCE_MATCH 表示来源对应，POSSIBLE_MATCH 表示弱证据。CONFLICT、NEW_ATTRIBUTE 和 EXCLUDED 分别表示冲突、未命中和已排除候选。

## AMP 本机收件箱

只有人工在已发布范围确认关联或新建后，才可在第九步预览并签名提交。按版本对相同批次去重，提交只在 CaK 本地保存批次与审核记录。平台端可选配置 AMP_CAK_WORKSPACE 为 CaK 工作区绝对路径。使用带收件箱功能的 AMP，登录后在评审页只读查看批次。平台不会自动创建、发布或覆盖正式属性。旧批次作为历史记录保留。

## Python 离线入口

通过 VS Code 运行 deliver.py，参数示例为 `--workspace advanced --destination Delivery/advanced --mode draft`。此例的工作目录为 CaK。目标必须是新目录，内含两个 ZIP 和各自的解压版。正式模式参数为 `--mode published`。工作台支持在第九步分别下载，修改 DAG 后重新生成即可。
