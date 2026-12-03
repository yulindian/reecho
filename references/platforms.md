# 平台与语言支持

平台接入表示有处理路线，不等于所有链接均可获取。公开入口、地域、登录要求及上游服务状态会影响实际结果；以本次命令返回为准。

| 来源 | 获取路线 | 输入范围 |
| --- | --- | --- |
| Instagram（Ins） | yt-dlp 优先；已配置的匿名解析兜底 | 单条 Reel、视频帖子、TV；支持分享链接，图集与 Stories 不作为单条视频 |
| TikTok（TK） | yt-dlp 优先；已配置的匿名解析兜底 | 单视频及 vm/vt/t 分享短链；不接主页、照片集或直播 |
| 快手 | 已配置的匿名解析；也可配置精确域名解析器 | short-video、f 分享链接、v.kuaishou.com 短链、gifshow 的 fw/photo 链接；返回必须是视频 |
| X/Twitter、Facebook、Vimeo、Dailymotion、Reddit | yt-dlp | 单条包含音视频的作品；合集返回会被拒绝 |
| Twitch | yt-dlp | 已完成且可下载的录播与 Clip；进行中、预告、尚未生成录播的直播不支持 |
| SoundCloud | yt-dlp | 单音轨转录；纯音频不能按“下载视频”交付 |
| 西瓜视频、AcFun | yt-dlp | 单条视频；权限与网站变化可能导致失败 |
| 小红书、抖音、视频号、B站、YouTube、小宇宙 | 沿用原有路线；支持可选 `fallback_resolvers` 按精确域名兜底 | 单条音视频或播客；视频号支持 `weixin.qq.com/sph/...` 与 `channels.weixin.qq.com/finder-preview/pages/sph?id=...` 分享/预览链接；小宇宙以音频为主 |
| 其他公开网站、媒体直链、本地文件 | yt-dlp 通用提取、直链获取或本地读取 | 尝试解析实际媒体；未知网站不自动发送给第三方解析服务 |

以上平台共用 `workflow.py start INPUT --mode download|transcribe|both`，取得媒体后复用音轨检查、识别、校对、验收、总结及导出流程。没有音轨的视频可以下载，但不能生成讲话全文。原始 URL、签名参数与查询顺序保留；新增平台不合并未知短链任务，避免错误复用。

## 匿名解析配置

新安装的示例配置在原有名单上增加 `Instagram`、`TikTok`、`快手`。旧配置不会因代码升级自动扩大名单：需要在现有 `anonymous_api.platforms` 中加入对应名称。已有 `enabled: false`、自定义服务及其他个人设置应保留。

快手当前依赖解析服务，不能宣称 yt-dlp 原生支持。服务关闭或未包含快手时，可用自定义解析器、媒体直链或本地文件。Instagram/TikTok 未启用匿名服务时仍尝试 yt-dlp。

公开分享链接会发送到用户配置的解析服务；Cookie 文件仅用于原生下载，不交给匿名服务。不要自动读取浏览器登录态。配置命令解析器的方法见[运行参考](operations.md#可选平台解析适配器)。

## 语言与校对

当前 SenseVoice 识别入口接受 `auto`、`zh`、`en`、`yue`、`ja`、`ko`，对应自动检测、中文、英语、粤语、日语、韩语。新增平台不扩大模型语言范围；西班牙语等其他语言不能直接承诺识别质量，需要另行接入合适模型。

保留个人 `asr_language` 设置；新配置示例为 `auto`。校对按原语言修正有依据的词句、标点和断句，英文内容按[英转中规范](translation.md)额外交付中文稿；其他语言不自动翻译，不凭上下文改动数字或人名。下载和识别成功不等于完成听审。

## 验证边界与上游来源

维护时分别验证域名与路由、匿名服务权限隔离、实际媒体下载、音轨解码和语音识别。模拟测试不能当作真实平台可用性证明；真实链接和当次测试报告只留在私有目录，不随 skill 发布。

- [yt-dlp 官方平台列表](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)：通用下载能力依据，列表不保证所有网站实时可用。
- [BugPk 聚合解析文档](https://api.bugpk.com/doc-short_videos.html)：列出了 Instagram、TikTok 和快手。
- [yt-dlp 快手支持请求](https://github.com/yt-dlp/yt-dlp/issues/14010)：快手不能按内置提取器宣称支持。
