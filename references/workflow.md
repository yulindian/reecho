# 可执行工作流

执行目录为 Skill 根目录。`<python>` 使用安装返回的独立解释器；参数数组调用，不把分享文案拼成 shell。先跑通单条，再考虑批量。新增入口不安装依赖、不调用其他 Agent 或外部文字模型。

完整输入输出矩阵、首次用法引导、最小验收及打包见[工程循环](engineering.md)。`guide.py` 与 `task_status.py` 是标准库只读入口；状态查询不重新执行任务。

## 任务循环、输入输出和代码边界

| 顺序 | 输入 | 输出 | 负责执行 |
| --- | --- | --- | --- |
| 1 判断用法 | 请求与对话 | download / transcribe / both | Agent 判断，不明确才询问 |
| 2 确认位置 | 用户选择、配置 | 可写目录、确认状态 | Agent 问答；preferences.py 检查、加锁并原子保存 |
| 3 检查环境 | 模式、配置 | ready 或缺失项 | workflow.py 调 transcribe.py 的 doctor；下载跳过语音模型 |
| 4 获取媒体 | 唯一链接或文件 | 视频、音轨、来源记录 | video_download.py、sources.py、transcribe.py；resources.py 限制资源 |
| 5 识别与说话人区分 | 音轨、本地模型 | 原始段落、job | engine.py；transcribe.py 管理任务锁、缓存和恢复 |
| 6 全文校对 | 段落、上下文、音轨证据 | reviewed_ids、edits JSON | Agent 判断；review/clip/recheck 提供材料，documents.py 校验审计、数字和否定词后保存 |
| 7 质量验收 | 校对稿、疑点快照 | 验收 JSON 与指纹 | quality.py 查结构疑点，Agent 逐项判断理由 |
| 8 总结 | 已读全文 | overview / timeline JSON | Agent 概括与选话题；summaries.py 校验真实段落与版本 |
| 8a 英转中（英文任务） | 已校对英文全文 | 逐段中文译文 JSON | Agent 翻译和对照回读；translations.py 校验覆盖、原文绑定和数字 |
| 9 导出核验 | 校对稿、有效验收和总结 | Markdown、原稿、审计、字幕、verified | documents.py 事务导出及哈希核验；workflow.py 强制门槛 |
| 10 交付或恢复 | 状态、实际文件 | 文件链接或具体失败位置 | Agent 回读并说明听审边界，脚本按回执恢复 |

只下载在步骤 4 的 video_ready 结束；其他模式必须完成步骤 9。语义、身份依据、是否听清、保留疑点理由和总结由 Agent 决定。禁止生成“全部已核查”来跳过阅读，不把零自动疑点当准确率保证。

## 脚本与运行方式

```text
<python> scripts/preferences.py status
<python> scripts/preferences.py set-output <用户确认的长期目录> --confirmed
<python> scripts/workflow.py start <INPUT> --mode download
<python> scripts/workflow.py start <INPUT> --mode transcribe
<python> scripts/workflow.py start <INPUT> --mode both --output <仅本次目录>
```

preferences.py 只用标准库。status 只读配置，返回 ready 或 output_choice_required；set-output 检查可写、保留其他设置并记录明确选择。临时目录只传 --output，不改配置。脚本不能证明用户真实说过“确认”；Agent 必须先取得选择。坏 JSON 不覆盖。

workflow.py 在 `<runtime>/workflows/<任务键>/request.json` 保存私有回执，包括模式、输入、目录、已下载视频及哈希、job。输入可能有签名，回执不公开。重复请求复用回执，每次重新校验，不只信任旧成功标记。

```text
<python> scripts/transcribe.py review <job> --next --count 60 --max-chars 6000
<python> scripts/workflow.py finish <receipt> --edits <校对JSON>
<python> scripts/workflow.py finish <receipt> --acceptance <验收JSON>
<python> scripts/workflow.py finish <receipt> --summary <总结JSON>
<python> scripts/workflow.py finish <receipt> --translation <英转中JSON>
<python> scripts/workflow.py finish <receipt>
```

按返回状态逐步调用，不提前填全部材料。JSON 格式见 [operations.md](operations.md)。quality_pending 返回完整疑点；summary_pending 表示需要 Agent 写总结。translation_pending 表示需要 Agent 英转中，格式见[英转中规范](translation.md)。start 可传 --translate-to auto（默认）、zh 或 off；英文自动提示需由 Agent 核实，用户只要原文时使用 off。脚本不代写、不自动验收。局部重识别继续用原子命令，之后 finish；正文改变使旧验收、总结和译文失效。

退出码 0 只表示命令已处理，可能仍需校对；2 表示未确认位置；1 表示失败。只有 video_ready，或 complete/existing 且 verified: true 才可交付。JSON 在 stdout，进度在 stderr。

## 失败定位和恢复

错误返回 failed_stage、failed_script、failed_input、error_code、recovery_hint 和 receipt；识别失败尽量给出 manifest 的 component_stage。本流程用本地模型，不伪造外部模型 API 错误或调用 ID。初始化配置或回执损坏时可能只报告 request 错误，应先检查指定 JSON。

```text
<python> scripts/workflow.py resume <receipt>
```

获取/识别阶段修好原问题后 resume；组合模式验证视频及哈希后继续原 job，不重下。校对失败纠正同一份输入再 finish --edits；验收过期重读当前疑点后提交；总结失效重写总结。没有新证据不自动重试限流或失效链接。Agent 阅读时间不计入脚本推理预算，底层 C++ 推理预算边界仍见运行参考。

## 最小验证

```text
<python> -m unittest discover -s scripts -p test_workflow_driver.py
```

合成测试覆盖配置保留、坏配置、未确认阻断、失败定位、组合模式视频复用、三个人工门槛、文件被改后的重新导出。部分阶段使用替身，不证明语音准确率或平台可下载。

真实最小流程：提供几秒本地口播文件，执行 start --mode transcribe --output <Skill内私有验证目录>；读取实际原稿，完成校对、验收、总结，回读 Markdown 并核对文件。再给校对 JSON 一个不存在的段落 ID，确认失败能定位且不推进审阅。先单条，不批量下载。真实样本、回执和测试报告只留在 .tmp/、jobs/、workflows/ 或 .local/，不提交 Git。
