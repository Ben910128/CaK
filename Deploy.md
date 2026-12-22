# CaK 2.1 · 部门安装与使用指南

## 交给同事的三个步骤

1. 解压 `CaK-Windows.zip` 到新的程序目录。在 VS Code 打开其中的 CaK 文件夹，选择 Python 3.9 或更高版本，打开 `install.py`，点击「运行 Python 文件」。看到版本号 2.1.1 和入口路径后即安装完成。安装器不下载依赖，不需要改 PATH。公司需要允许相应的 VS Code 扩展及本机 Python 程序。
2. 重新加载 VS Code 窗口，打开一个独立的业务项目文件夹，例如 `D:\Projects\RetailBanking`。新建对话。Codex 输入 `$cak`，Copilot 在 Agent 列表选择 **CaK**。使用个人配置受限时可用下方的 Python 入口。
3. 在新的空文件夹中试用时，输入「请在当前目录初始化 CaK 内置示例，分析 deposit/campaign1，给我审核链接」。Codex 用户可在句首加 `$cak`。看到项目名和任务号后，浏览器完成审核。在同一个项目的新对话输入「继续任务 任务号」。也可以换用另一种客户端。

## 正式项目

使用 SFTP 时按 [从 Campaign ID 开始](Guide.md#campaign-id) 准备可选依赖和主机密钥。项目 `.cak/` 存放环境、来源清单、历史文件与字段字典，须同其他项目输入一起保密和备份。

用本地业务目录作为 VS Code 工作区。若有现成的 CaK 数据目录，先备份并确认其 `config.json`、`source` 和 `metadata` 的位置。请勿将个人项目放进安装目录。项目按目录划分，当前目录或其最近的上级目录应含 CaK 的 `project.json`。多根工作区应显式指定业务目录。

在新项目中说「在当前目录初始化正式项目 RetailBanking。Campaign 按业务线和名称分两级，不要导入示例」。创建后将授权的代码和表结构放入对应目录，按实际情况配置 SAS 物理路径映射。初始化保留现有 config.json，不覆盖同名非 CaK 项目标识。

```text
RetailBanking/
  project.json                       项目标识、端口、示例标记
  config.json                        扫描和 SAS 路径规则
  source/campaigns/deposit/campaign1/
  source/common/macros/
  source/common/libname/
  source/logs/deposit/campaign1/
  metadata/source_tables/
  metadata/campaign_base/deposit/campaign1/
  knowledge/                         审核数据库及目录决定
  output/                            人工发布的版本和证据
  .cak-tasks/                        任务、历史、标准化代码和两个包
  delivery/CaK.html                  当前项目的任务与交付入口
```

旧版程序目录中的 `harness.py` 和原来的 `.cak-tasks` 仍可使用。旧任务保留原工作区绝对路径，未迁移到其他项目。新项目的同名编号对应独立记录。新建的示例使用打包的 SAS、日志和表结构，不带旧工作台数据库，也不自动载入模拟属性目录。需要匹配时在工作台导入经审核的参考目录。旧版高级样例的模拟目录仍可在原入口查看。

## 常用操作

| 业务请求 | Python 参数示例 |
|---|---|
| 初始化新项目 | `init --depth 2 --name RetailBanking` |
| 在空目录新建演示 | `init --sample` |
| 查看当前项目 | `info` |
| 生成初步 DAG | `analyze deposit/campaign1 --task deposit-c1` |
| 启动当前项目的审核工作台 | `serve` |
| 查看任务列表 | `list` |
| 检查进度和输入变化 | `status --task deposit-c1` |
| 人工发布后恢复 | `resume --task deposit-c1` |
| 预览尚未发布的九步草稿 | `resume --task deposit-c1 --preview` |
| 查字段 | `trace --task deposit-c1 --table WRK.CLEAN --field METRIC_WAN` |
| 样例回归 | `benchmark --task deposit-c1` |

无需在聊天中输入命令行。若要直接使用 Python，运行文件是用户主目录下的 `.cak/launch.py`，工作目录选业务项目。VS Code 的 Python 启动配置可以把参数写成数组，如 `["status", "--task", "deposit-c1"]`。工作目录不在业务文件夹时可追加 `--project` 和绝对路径。未安装的环境也可从解压目录运行 `control.py` 并传入同一组参数。

工作台只在本机监听。可以用 `init --port 8782` 为新项目指定固定端口。若端口被其他服务占用，先核实当前项目和占用情况，避免误审。保存草稿后可以继续编辑，只有「确认并发布」后才会生成执行基线。Agent 不代签，不执行 SAS，不自动提交 AMP。两个客户端共用同一台电脑上的项目文件。当前版本不支持多用户并发审批或跨电脑自动同步。

## 用户级安装和升级

| 用户主目录中的位置 | 内容 |
|---|---|
| `.cak/releases/<版本摘要>/` | Python 分析引擎、工作台、17 项内部工作流及合成示例 |
| `.cak/installed.json` 和 `.cak/launch.py` | 当前版本记录和启动入口 |
| `.agents/skills/cak/` | 全局 Codex 主控入口 |
| `.codex/agents/cak.toml` | Codex 自定义 Agent 定义，可用方式取决于客户端 |
| `.copilot/agents/cak.agent.md` | Copilot 个人 CaK Agent |

安装只新增或更新 CaK 管理的文件。若检测到同名自定义文件，程序停止并显示路径，保留个人改动。安装器不改 VS Code 设置或其他 Agent。全局只暴露主控入口，13 个专项工作流由它按需读取。Codex 默认使用 `$cak`，不依赖 Agent 下拉框。

升级时先保存未提交的网页编辑并停止旧工作台。在新的解压目录运行新版 `install.py`，无需复制业务项目。用 `install.py` 加参数 `--check` 校验当前安装。旧程序版本保留在 releases 下。升级后新开对话并先查状态。分析引擎变更时，任务会检查原始输入和已发布基线再重算。应用升级不会把审核记录写入分发包。

本机规则分析和浏览器可独立运行。使用 AI 对话时，模型访问范围和网络要求取决于公司的客户端策略。请勿把业务源码、日志、任务缓存和审批库打进公共安装包。

配置格式参考 [VS Code 自定义 Agent](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference)、[Codex Skills](https://developers.openai.com/codex/skills/) 和 [Codex 自定义 Agent](https://developers.openai.com/codex/subagents/)。
