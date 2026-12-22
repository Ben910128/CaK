---
name: cak-metadata
description: 生成并核对 Campaign 字段字典，复用公共日期表结构。
---

项目入口 prepare <ID> 生成采集程序。核对 WRK、OUT、SEN、额外 Libref、共享表和未解析变量。用户自行在已分配库的 SAS 会话中执行，取回指定 CSV 后核对标签、类型、长度、格式和最终 WRK.BASE 差异。WORK 只做静态推断。不得读取业务行或执行 SAS。
