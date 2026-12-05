# 固定任务循环与工程验收

## 完整循环

了解能力 → 确定模式 → 确认成果位置和数据去向 → 环境检查/准备 → 创建单条回执 → 获取媒体 → 识别 → 全文校对 → 质量验收 → 总结 → 英转中（需要时） → 事务导出 → 文件核验 → 交付 → 查询状态/按失败阶段恢复。

只下载在视频验证后交付，不进入识别。先跑通一个样例，再处理真实单条内容，最后才按用户要求批量。脚本返回成功退出码不等于内容已完成：所有 `*_pending` 都要求继续处理。

## 固定步骤、输入输出与职责

| 步骤 | 输入 | 输出 | 可脚本化部分 | Agent 判断 |
| --- | --- | --- | --- | --- |
| 1 首次介绍 | 版本、个人配置、已明确意图 | 三种用法、请求示例、缺少的选择 | guide.py：只读配置和工具存在性 | 用日常语言说明；已有明确模式不再询问 |
| 2 偏好确认 | 用户选定目录、解析服务偏好 | 已确认配置/临时位置 | preferences.py：锁、可写性检查、原子保存 | 不能把默认值或沉默视为确认；说明数据去向 |
| 3 环境准备 | mode、配置、依赖清单 | 安装计划、独立 Python、doctor 结果 | setup.py、setup_models.py、transcribe.py doctor | 按宿主权限准备系统工具；不能伪造环境就绪 |
| 4 创建任务 | 唯一链接/文件、mode、输出、翻译模式 | request.json 回执、确定的 job | workflow.py、inputs.py | 多个链接不猜测；批量必须用户要求 |
| 5 获取媒体 | 回执及来源 | 视频、音轨、来源记录 | sources.py、video_download.py、public_http.py、resources.py | 来源权限、是否接受第三方服务；失败不强行换作品 |
| 6 识别 | 标准音轨、模型、语言 | 原文段落、说话人候选、review_pending | engine.py、transcribe.py | 人数依据、姓名身份、语言确认 |
| 7 校对 | 全部原稿、术语和必要音轨证据 | edits、reviewed_ids | review、clip、recheck、apply-edits：分页、提取、校验、保存 | 实际阅读、保留原意、听清与否；不能自动替用户声明听审 |
| 8 质量验收 | 当前稿和疑点快照 | 有效的验收记录 | quality.py：查疑点、绑定指纹 | 逐项核查和保留疑点理由，零疑点不代表准确 |
| 9 总结 | 已核查全文 | overview/timeline | summaries.py：范围和版本校验 | 概括观点、话题边界；不能拿简介替代全文 |
| 10 英转中 | 校对英文全文 | 完整译文、translation_saved | translations.py：段落覆盖、原文绑定、数字校验 | 翻译、术语、否定和单位；逐段对照回读 |
| 11 导出 | 原稿、校对稿、有效验收/总结/译文 | 4 或 7 份成品、哈希 | documents.py：事务、恢复、不覆盖旧成品 | 回读内容与用户需求是否一致 |
| 12 交付检查 | 回执、输出文件 | 文件完整性结果、下一步 | task_status.py：只读状态和哈希核验，组合模式同时检查视频与文稿 | 区分识别/校对/听审/翻译；提供文件链接 |
| 13 失败恢复 | failed_stage/script/input、原回执 | 同一任务继续 | workflow resume/finish、各原子命令 | 只修失败步骤，不删除缓存重做，不重复请求限流来源 |

## 脚本调用顺序

以下命令里的 `<python>` 是安装返回的独立解释器，首次只读引导可用已有 Python。`<skill>`、输入、目录均按实际路径使用参数数组，不拼接外部分享文案。

```text
python <skill>/scripts/guide.py --mode transcribe
python <skill>/scripts/preferences.py set-output PATH --confirmed
python <skill>/scripts/setup.py --plan
python <skill>/scripts/setup.py
<python> <skill>/scripts/transcribe.py doctor
<python> <skill>/scripts/workflow.py start INPUT --mode transcribe --translate-to auto
<python> <skill>/scripts/transcribe.py review JOB --next --count 60 --max-chars 6000
<python> <skill>/scripts/workflow.py finish RECEIPT --edits FILE
<python> <skill>/scripts/workflow.py finish RECEIPT --acceptance FILE
<python> <skill>/scripts/workflow.py finish RECEIPT --summary FILE
<python> <skill>/scripts/workflow.py finish RECEIPT --translation FILE
python <skill>/scripts/task_status.py RECEIPT
```

已确认位置不重复设置；只下载的安装和 doctor 加 `--download-only`。中文任务不提交不需要的译文。JSON 材料格式分别见 [operations.md](operations.md) 和 [translation.md](translation.md)。用户明确关闭第三方解析时，执行 `preferences.py set-parser disabled --confirmed`，不手工覆盖整个配置。

## 失败归因与恢复

| 失败脚本/阶段 | 检查输入 | 恢复方式 |
| --- | --- | --- |
| guide.py / preferences.py | config.json、目录、选择 | 修正同一配置或按用户指定新位置；不开始媒体任务 |
| setup.py environment / dependencies | requirements.txt、uv、独立环境 | 修正依赖后重跑安装；模型缓存保留 |
| setup.py models | runtime/models、setup_models.py | 检查模型下载与网络；此处不是外部文字模型调用 |
| transcribe.py doctor / preflight | 缺失工具或模型 | 修复实际缺项，再 resume 原回执 |
| preferences.py check_writable / output_check | 回执中的输出目录 | 恢复目录可用性后 resume；改目录应由用户选择 |
| transcribe.py download/run | 来源、任务 manifest、component_stage | 获取/识别用 resume；不重建整套流程 |
| apply-edits / accept-quality / apply-summary / apply-translation | 对应 JSON 文件、段落 ID、当前指纹 | 修正材料，再 finish 原回执 |
| finalize / artifact_mismatch | 导出事务、成品哈希 | 先核查变化；使用 finish 恢复或重新导出，不默默覆盖外部改动 |

脚本不调用外部文字模型，所以不能编造模型 API 名称或调用 ID。ASR/说话人推理是本地 `engine.py`；网站或解析服务失败属于媒体获取阶段。Agent 自身调用服务失败时由宿主报告，保留回执与材料，从未完成的语义步骤继续。

## 最小验收与回归

```text
<python> <skill>/scripts/smoke_test.py --output <私有验证目录>
<python> -m unittest discover -s <skill>/scripts -p test_*.py
```

smoke_test.py 不接收真实媒体输入：只创建 3 秒正弦波和固定合成英文稿，使用识别/说话人替身；实际执行本地音轨转换、调度、校对材料校验、验收、总结、翻译、事务导出、文件哈希和同回执恢复。它故意提交一次错误段落 ID 并验证恢复路径。返回 `sample_kind: synthetic_fixture`、`model_inference: mocked`，不能声称证明识别质量或平台可下载。固定夹具的自动验收逻辑绝不能复制到真实用户任务。

真实最小验收：用户提供一段短音视频，按上表运行一个任务；实际阅读原文、校对、验收、总结，英文需要时翻译，回读成品；分别记录平台获取、本地识别、文本校对、听审和说话人确认的结果。没有真实素材或听审条件时说明验证边界，不批量试下载。

## 面向购买者的交付包

```text
python <skill>/scripts/package_skill.py --output <私有交付目录>
```

`release-files.json` 是经过维护者审核的固定文件清单。打包脚本拒绝路径越界、个人配置、运行目录与媒体文件，只放源码、规则、文档和测试；生成 `PACKAGE-MANIFEST.json` 与逐文件 SHA-256，并回读 ZIP 校验。ZIP 可独立解压使用，不依赖 Git 或开发者路径。打包通过只证明清单和文件完整性，不证明商业授权或所有平台可用。

每次发布前：版本一致 → 单条冒烟通过 → 回归通过 → 文档引用有效 → 检查清单 → 构建 ZIP → 在解压目录执行首次引导和冒烟 → 按用户授权发布。不要把个人 config.json、Cookie、模型、回执、真实素材、结果或测试报告加入清单。

售卖说明还需由维护者明确交付方式、使用授权、支持范围与更新安排；第三方依赖/模型/解析服务的许可和可用性不能由“打包通过”代替核实。本工程不生成未经用户确认的销售合同或百分百成功承诺。

## 多人复核队列

`<python> scripts/review_queue.py JOB --offset 0 --limit 20`：输入已有任务；输出源指纹、疑点计数、前后段落、局部回听命令参数及下一页。只读、不联网、不加载模型、不自动验收。失败输出脚本、输入和错误，修正原任务后重试。由 Agent 判断语义与说话人，正文改动后重新生成队列并走原质量验收流程。

后续工程重点：封面本地化与导出哈希事务统一；元数据字段来源及缺失原因统一记录；真实平台样例的独立验收记录。上述尚未实现，不对购买者宣称已经交付。

## 固定验证入口

`<python> scripts/verify_skill.py --output PRIVATE_DIR [--stress]`

输入：当前技能源码、同版本入口、具备现有依赖的Python；输出：独立验证目录、report.json、逐阶段日志及经过校验的ZIP。顺序固定为版本核对 → 单条合成样例 → 全量回归 → 可选压力 → 打包。前一步失败不继续；不会安装依赖、推送GitHub或改写用户任务。回归失败的具体测试名见 regression.log；无模型调用时不得报告模型调用ID。

## 回执驱动的下一步

`<python> scripts/task_status.py RECEIPT` 返回 dispatch：读取命令参数、规则文件、所需材料、提交命令参数。review_pending需要edits，quality_pending需要acceptance，summary_pending需要summary，可选translation_pending需要translation。参数中的JSON_FILE是待生成材料的位置，不是可直接执行的命令。Agent完成内容判断后才提交，脚本负责校验与状态推进。

## 可执行入口与运行方式

| 脚本 | 输入 → 输出 | 运行方式（省略python前缀） |
| --- | --- | --- |
| guide.py | 模式、配置 → 首次引导及缺项 | guide.py --mode transcribe |
| preferences.py | 用户选定目录 → 持久偏好 | preferences.py set-output PATH --confirmed |
| setup.py | 依赖、配置 → 安装计划或环境 | setup.py --plan；setup.py |
| transcribe.py | 环境 → 就绪或缺项 | transcribe.py doctor |
| workflow.py | 单条输入 → 回执及待处理状态 | workflow.py start INPUT --mode transcribe |
| task_status.py | 回执 → 完整性、失败定位和下一步 | task_status.py RECEIPT |
| review_queue.py | 已识别任务 → 分页疑点与上下文 | review_queue.py JOB --limit 20 |
| workflow.py finish | 校对/验收/总结材料 → 下一状态或成品 | workflow.py finish RECEIPT --edits FILE（其他材料用对应参数） |
| workflow.py resume | 失败回执 → 续跑状态 | workflow.py resume RECEIPT |
| smoke_test.py | 私有输出目录 → 单条合成验证报告 | smoke_test.py --output PRIVATE_DIR |
| stress_test.py | 段数及并发规模 → 合成压力报告 | stress_test.py --output PRIVATE_DIR --workers 4 --runs 8 |
| package_skill.py | release-files.json → 校验过的源码包 | package_skill.py --output PRIVATE_DIR |
| verify_skill.py | 当前源码 → 顺序验证报告及源码包 | verify_skill.py --output PRIVATE_DIR |

内部模块 sources、engine、quality、summaries、documents 等由上述入口调用，不要求用户分别运行。
