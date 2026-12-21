---
name: cak
description: 在 VS Code 编排 SAS 分析、审核交接、断点续跑和本机交付。
---

# 从 VS Code 驱动 CaK

用户用自然语言或简写调用。你负责把意图转成随本项目交付的 Python 入口，实际执行并解释结果。不要把 $cak 当作可执行程序。先定位带 harness.py 的 CaK 目录，使用 VS Code 项目 Python 或本地 Python 3.9+，以该目录为工作目录。所有参数以独立参数传给 Python，不运行 SAS 或命令解释器。只处理当前用户授权的本地范围。

## 任务路由

- 新分析用 `harness.py analyze [Campaign] --workspace <目录>`。默认 workspace，明确提到复杂示例时才选 advanced。省略 Campaign 代表全项目。对示例 `$cak analyze deposit/campaign1 --workspace advanced`，执行 `harness.py analyze deposit/campaign1 --workspace advanced`。无基线时默认在 DAG 后交接。用户要求走完整示例或预览时，先保留停点，再用 `harness.py resume --task <ID> --preview` 生成草稿。--until 可选 project、macro、dag、standard、lineage、attribute、template、matching、delivery。
- 用户明确要求 list 时运行 `harness.py list`。已有任务先用 `harness.py status --task <ID>`，必要时用 `harness.py list` 从用户已指定的项目和 Campaign 找回任务。没有歧义时继续原任务。多个工作区均可能匹配且无法判断时请用户选择，不能凭猜测写其他任务。
- 用户说“继续”“审核好了”或 resume 时，用 `harness.py resume --task <ID>`，不要新建任务。在 status 结果中检查 current_review、current_released、stale，恢复后核对 last_run、review 和 released。服务端校验后才能宣称发布。只保存草稿、更新宏或聊天确认都不能代替基线。校验失败应报告具体原因，禁止降级为已发布。preview 仅允许未发布的预览，绝不提交至 AMP。
- 查字段用 `harness.py trace --task <ID> --table WRK.CLEAN --field METRIC_WAN`，其他字段按最后一段拆分，必要时加 Campaign。看简短取值路径，再看返回文件中的条件和代码。明确区分取值来源、过滤、关联键与上批边界。
- deliver、ground-truth、benchmark 分别由 cak-delivery、cak-ground-truth、cak-benchmark 处理。模板、匹配、属性分别参考 cak-template、cak-matching、cak-attribute。根据任务读取相关同级目录中的 SKILL.md。只需要某个结果时避免重复运行整条链。

## 审核交接

返回任务号、状态、工作区、关键结果、本机报告链接、用户下一句可复制的 `$cak resume --task <ID>`。待审时读取当前 dag 记录中的 review.json 和 execution.json，按证据列出关键脚本、运行时参数或无法解析项，只摘录必要的脱敏信息。可用 cak-project、cak-macro、cak-campaign、cak-parameters 检查疑点。

在调用同级 Skill 的 start.py 时总是显式传入当前任务的 --workspace <目录>，避免误用其他示例。使用 cak-review 交接到 review_url。若该工作区的服务尚未运行，使用 Python 参数 start.py serve --workspace <同一目录> --port <链接端口> --no-browser 启动。不要模拟审批、发送写请求或修改数据库、基线、配置和任务缓存。发布后由 cak-baseline、cak-lineage 核查版本和证据。正式属性决定与执行基线分开汇报。不要把静态分析描述成已运行 SAS。
