---
name: cak-sync
description: 同步指定 Campaign 的 SAS、Include、日志及项目公共资源。
---

项目入口 campaign <ID> 和 refresh <ID> 均执行增量同步。只在明确配置密钥时添加 --key。其他情况交接 setup 页面。核对更新、归档、来源、任务号和 review_url。遇到本地修改保留原文件，报告冲突。不要代替审核。
