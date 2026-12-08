# COAT 扩展到 20 种格式，先解决哪些交接

2026-11-29 · 第二轮公开需求调查

后续已用模拟业务材料逐项测试。实际返回件、原应用核验和暂不支持的格式见[20 种格式的实测结果](format-trial.zh-CN.md)。

**下一次实测选 Excel 分人回填，第二个选静态网站客户改稿。** 前者能数清要拆发、核对、合并多少份文件；后者能数清开发者替客户搬了多少处文字和图片。两者都能让外部人员只看到自己需要处理的部分，负责人在原来的工作环境中验收。字幕和录音沿用[已有测试记录](../verification.md)，本轮把新增实测机会留给其他场景。

## 值得排在前面的五项

| 顺序 | 平台和人工交接 | COAT 可以交回什么 | 什么情况会改变优先级 |
| --- | --- | --- | --- |
| 1 · 先测 | **Excel / WPS 分人回填。** 一位中文用户描述，多地人员填同一模板，汇总期间反复修订；必须在内网工作，每人只能看自己的数据。另一位用户需要把库存主表按部门拆分，再经 Outlook 分发；另有按月汇总三部门 Excel 的实例。 | 从既有 XLSX 选出各方负责的记录，只给对方所需的行、列与识别信息。回收一份可在 Excel/WPS 打开的副本，保留原公式、其他部门的数据和修订冲突。CSV 可先验证邀请方式。 | Smartsheet 已能向外部人员按行、列请求更新；Power Query 能合并同结构文件。招募手上已有本地总表、有可见范围或版本约束的团队。只收一轮新数据的人已有金山表单可用。[中文用户的明确约束](https://cn.v2ex.com/t/730716) · [库存拆表](https://www.reddit.com/r/excel/comments/yaw1ex) · [月度汇总](https://www.reddit.com/r/excel/comments/1h1rswt/how_to_automatically_import_data_from_other_excel/) · [Smartsheet](https://help.smartsheet.com/articles/2477691-manually-send-an-update-request) · [Power Query](https://support.microsoft.com/en-us/excel/import-data-from-a-folder-with-multiple-files-power-query) · [金山表单](https://www.kdocs.cn/form) |
| 2 · 先测 | **网站工作室收客户文案和配图。** WordPress 开发者把每页所需文案列在 Word / Google Docs，客户填好后自己逐项复制。另一位做 Astro 商户站的开发者已经发了效果图，还要收齐营业时间、服务介绍和照片。 | 先做本地 Astro 或静态站。客户看到对应版面，只改营业时间、一段介绍或指定图片；开发者收到可审查的内容文件和放在正确位置的素材，本地构建即可验收。优先用项目已有的 Markdown 或 JSON。 | WordPress 有编辑角色，Decap CMS 可将草稿变成拉取请求，CloudCannon 可在预览上直接改图文。优先问只偶尔改几处、没有配置 CMS 的工作室。WordPress 的经历是需求证据，接入其草稿接口须单独验证。[WordPress 开发者](https://www.reddit.com/r/Wordpress/comments/dp6kwd/best_tool_for_gathering_content/) · [Astro 商户站实例](https://www.reddit.com/r/webdesign/comments/1u1whbk/how_do_you_collect_content_text_photos_from/) · [Astro 内容格式](https://docs.astro.build/en/guides/content-collections/) · [WordPress 权限](https://wordpress.org/documentation/article/roles-and-capabilities/) · [Decap](https://decapcms.org/docs/editorial-workflows/) · [CloudCannon](https://cloudcannon.com/documentation/developer-articles/what-is-visual-editing/) |
| 3 · 有条件先测 | **供应商 XLSX → Shopify 商品 CSV。** 一位商家说，供应商通过邮件发 SKU 和新价，自己导出商品 CSV，逐个找 SKU，再输入价格。商家还要按自己的折扣规则确定售价。 | 用商品变体匹配两份文件，列出重复、缺失和待确认的行。只把例外发给供货方或商品负责人，商家批准后获得可试导入的 CSV，保留商品标识和选项。 | 单人处理标准价表时，查找公式或 Ablestar 已能批量更新。只有经常需要**第二个人核实异常或批准**，才值得专做邀请流程。验证空列的覆盖行为，并在测试商店核对变体和非目标字段。[商家原帖及追问](https://community.shopify.com/t/how-can-i-efficiently-update-prices-using-a-csv-file/138448) · [Shopify 导入规则](https://help.shopify.com/en/manual/products/import-export/using-csv) · [Ablestar](https://support.ablestar.com/article/37-frequently-asked-questions) |
| 4 · 排队 | **活动演讲稿换版。** 会务技术人员描述用 Dropbox 把演讲稿分送到各分会场。AACRAO 要求已上传材料的讲者把新版交给现场技术人员；东京大学的一场会议按场次和姓氏命名，并单独区分替换稿。 | 每个场次的邀请接收该讲者的新稿。技术人员能看到变更的页、接受版本并取回按场次排列的文件；用 PowerPoint 或 PDF 阅读器在会场机器上核对。 | Dropbox 已能免账号收件，东京大学的实例也已有替换入口。先找仍靠人核对文件名、群聊终稿或不同会场目录的小型活动。PPTX/PDF 仅上传成功，不能算格式验收。[会务技术人员](https://www.reddit.com/r/CommercialAV/comments/e9f2hu/presentation_management_systems_speaker_ready/) · [AACRAO](https://www.aacrao.org/events-training/meetings/sem-conference/presenter-guidelines) · [东京大学会议](https://wttc20.ric.u-tokyo.ac.jp/speaker-guidelines/) · [Dropbox 收件](https://help.dropbox.com/en-us/share/create-file-request) |
| 5 · 排队 | **应用或游戏发版前，请外部人员改几条界面文案。** Unity 开发者在日常项目里把 Excel 寄给本地化公司再收回。Unreal 开发者描述用 PO 编辑器往返，并在游戏里检查长文本。 | 按字符串标识邀请校对，给出界面上下文，收回保留占位符、复数形式和未选条目的资源文件。先测已有 JSON，再按受访团队的工具选 PO 或 XLIFF。 | 对已在用 Weblate、PO 编辑器或 Xcode 本地化目录的团队，原流程可能足够。只测偶尔请外援改少数文案的情况；用实际应用导入并显示目标语言。[Unity 实例](https://www.reddit.com/r/gamedev/comments/1uehe5p/preparing_for_localization_efforts/) · [Unreal 用户的完整往返](https://www.reddit.com/r/GameDevelopment/comments/1tnt8i4/how_do_you_handle_localization_in_your_game/) · [Weblate 支持范围](https://docs.weblate.org/en/weblate-2026.11.2/formats.html) · [Xcode 导出](https://developer.apple.com/documentation/xcode/exporting-localizations) |

## 有需求，暂缓开发

- **印刷品文案改错。** 编辑描述过客户在校样 PDF 贴便签，设计师手工改回 InDesign 时引入新错。Adobe 已能导入 PDF 批注，InCopy 网页版也能编辑文本框。只有团队在这些路径上仍受阻，才测试 PDF 标准替换批注或 IDML 指定段落；让排版师重开文件，检查文字溢出和样式。[编辑亲述](https://www.reddit.com/r/Copyediting/comments/1mhpcnd/best_workflow_can_you_get_designers_to_ditch_adobe/) · [导入批注](https://helpx.adobe.com/ca/indesign/desktop/collaborate-and-review/share-and-collaborate/import-pdf-comments.html) · [InCopy 网页版](https://helpx.adobe.com/indesign/desktop/collaborate-and-review/share-and-collaborate/edit-with-incopy-on-the-web.html)
- **论文或报告的外部审稿。** 有人把旧版 Word 误发给审稿人，需要将修订带回新版。也有博士生反馈，一位导师直接在 Overleaf 评论，另一位看 PDF，手工处理也能接受。普通 Word 多副本已有“合并修订”。只有参与者希望限定章节、又经常审错版本时，再考虑返回带修订的 DOCX 或可编译的 TeX 正文。[Word 旧版审稿实例](https://learn.microsoft.com/en-us/answers/questions/5300876/copy-tracked-changes-from-one-document-version-to) · [博士生的实际结果](https://www.reddit.com/r/LaTeX/comments/1i83pfv/phd_thesis_can_you_track_changes_and_comment_in/) · [Word 合并修订](https://support.microsoft.com/en-us/word/combine-document-revisions) · [Overleaf 审阅](https://docs.overleaf.com/collaborating/reviewing-and-reviewers)
- **志愿者核对地图点位。** Tortworth 树木园把纸上记录和设备数据整理进表格，再导出 CSV 给 QGIS。QField 已能在野外采集并同步。只在临时参与者仅需核对已有少量点位、有团队愿意比较手机邀请与 QField 时，试验按要素标识返回 GeoJSON。树木园的原流程使用 CSV；GeoJSON 是拟议输出。[树木园制作记录](https://tortwortharboretum.org/creating-a-map/) · [QField](https://docs.qfield.org/)
- **记账客户解释交易、摄影客户选片。** 有记账人员把待说明的交易贴进共享表；QuickBooks Online 已可对一笔交易直接向客户提问。摄影师遇到过按名单找原片的问题，Pixieset 已可把收藏名单带回 Lightroom。两类都先沿用既有替代，不因能读取账单或照片就新增专用格式。[记账人员](https://www.reddit.com/r/Bookkeeping/comments/1kh220h) · [QuickBooks 按交易提问](https://quickbooks.intuit.com/learn-support/en-us/help-article/intuit-assist/request-information-transaction/L8ZXmgZYM_US_en_US) · [摄影师选片案例](https://www.reddit.com/r/Lightroom/comments/16k4zw5/locating_client_selections_in_lrc_using_text_field/) · [Pixieset 批量匹配](https://help.pixieset.com/hc/en-us/articles/115003505192-Viewing-Client-Favorites-in-Lightroom)

## 20 种格式如何计数

下表是**累计目标**。每种格式只出现一次，扩展名别名合并计数。同一格式可以服务多个场景。完整支持一项，需要说明可执行的任务、产生的文件、验收应用和限制。通用文本替换、附件收发、预览或一份外部批注 JSON，分别按这些具体能力记录。已有实现可查[文件分派](../../coat/sources.py)、[适配器](../../coat/adapters)和[验证记录](../verification.md)。

| 数量 | 格式 | 现状与计入目标时的验收 |
| ---: | --- | --- |
| 4 | SRT、WebVTT、SESX、WAV | 沿用字幕和录音两条流程。手机回传的是 SRT；VTT 有适配器。Audition 2023 已重开带单声道 WAV 的 SESX；WAV 是音频交付物。各格式的原生验证分别记录。 |
| 2 | CSV、XLSX | CSV 已可选单元格。按责任人分行、按业务标识回收和处理修订仍须实测。XLSX 首测普通无宏工作簿，在原应用检查公式、格式、其他工作表和未授权单元格。 |
| 3 | Markdown、JSON、HTML | JSON 已可修改指定标量；Markdown、HTML 目前可走 UTF-8 文本选区。网站任务以目标组件渲染出正确内容为准。分别验证 Markdown 段落、JSON 字段、静态 HTML 文本节点，保留链接、模板和非目标内容。 |
| 3 | TXT、JPEG、PNG | TXT 已可返回选定段落的文字修订。JPEG 和 PNG 目前可收范围标注并导出旁注 JSON；网站换图另测正确图片位置、文件引用、尺寸及 PNG 透明度，由开发者预览后接受。 |
| 2 | PPTX、PDF | 会务换稿须把接受的版本送回正确场次，并能定位改动页、打开和放映；PDF 也可复用于校样，另验批注在对应阅读器中的位置和类型。 |
| 2 | gettext PO、XLIFF | 先按实际项目限定一种方言或版本。用原工具导入，检查键、占位符、复数或内联标记和界面显示。Xcode 用项目导出的本地化目录往返。 |
| 3 | DOCX、TeX、IDML | 储备。分别验收 Word 可审阅修订、原 TeX 工程可编译且引用保留、InDesign 重开后指定文字样式和版面可用。 |
| 1 | GeoJSON | 储备。限定具有稳定标识的点要素；负责人在 QGIS 打开结果，确认只更新获准的点或属性。 |

## 如何决定开工

先用两位部门填表人和一位汇总人完成一轮真实交接，条件允许时用脱敏的上期主表。在旧流程中记录拆表、催改、核对与合并的人工用时。再走一次 COAT，故意安排一条修订晚到、另一条记录已被主表负责人改过；验收时两位填表人各自只能看见授权内容，汇总人能解释冲突并打开结果。CSV 可先比较邀请和回收的成本，XLSX 必须用团队原工作簿另验。第二个实验用工作室正在交付的网站，客户改一段文字和一张图，开发者只做审核和构建，记录有没有再次复制文字、寻找图片或改路径。

两个场景分别招募最近一个月做过这项工作的 3 个独立团队。建议的投入门槛是至少 2 个团队减少负责人总人工时间、无需人工回填、原应用验收正确，并有至少 1 个团队在下一次真实交接主动复用。若使用现成工具同样顺手，或准备邀请比原交接更费时，该项降级。这里的门槛是产品决策建议，独立用户测试结果另记。

本轮取样来自能描述具体操作的当事人帖子、制作团队的流程记录及平台官方说明。检索也覆盖 X 和小红书的公开索引，本轮没有取得可核实、能新增上述结论的用户原帖。中文直接证据来自 V2EX。排序综合考虑交接是否反复发生、人工步骤是否可省、现有替代及验证成本；公开案例不能推算发生比例。本轮没有新增适配器、访谈或原生软件实测。
