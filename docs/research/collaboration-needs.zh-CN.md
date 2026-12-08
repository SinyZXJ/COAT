# COAT 第一轮协作需求调查

2026-11-29 · 公开资料调研

**建议先验证外部字幕校对，再验证按台词编号补录。** 两个场景都有明确的交接物。对方知道哪句话要改，也能给出正确的文字或声音，但项目负责人还要把它放回正确的位置。一次拿回能用的结果，能省掉哪道工序，可以实际计时。

## 1. 剪辑师请外部人员校对几句字幕

一位 Premiere 用户在 2024 年描述，同事把字幕改法交给自己，自己再逐句修改，希望同事直接改，即使对方电脑上没有 Premiere。另一支长期做长访谈的团队在 Reddit 描述，校对员在 Frame.io 打标记，剪辑师逐条照改。还有纪录片从业者分享，他们曾给译者带时间码的视频和示例表格，收回译稿后再从表格生成 SRT。三者分别说明了责任分工、重复劳动和可行的现有做法。[Adobe 用户原帖](https://community.adobe.com/questions-729/allow-my-colleague-to-adjust-subtitles-1406248) · [长访谈团队的工作流](https://www.reddit.com/r/editors/comments/1n6o8ix/caption_proofing_is_killing_us/) · [纪录片译制实例](https://www.reddit.com/r/editors/comments/1r97s5e/need_niche_language_translations_into_subtitle/)

**已有替代。** Frame.io V4 的项目编辑角色可以修改转录或字幕，只有评论或查看权限的角色不能修改；Happy Scribe 可以给持链接者编辑权限。中文 MingYSub 字幕组也明确区分翻译、时轴和校对岗位，但岗位分工本身不能证明团队缺工具。[Frame.io 权限表](https://help.frame.io/en/articles/10966531-frame-io-transcription-overview) · [Happy Scribe 分享权限](https://help.happyscribe.com/en/articles/6622810-about-sharing) · [MingYSub 工作手册](https://mingysub.github.io/Handbook/roles/overall/)

**值得验证的人群。** 本地剪辑、偶尔请嘉宾核实人名或请母语者翻译几句、手里已有 SRT 的小团队。COAT 已能只发选中字幕并返回新 SRT。待验证的增量是让对方能听到对应的一小段原声或看到画面，剪辑师批准后直接导入。访谈团队特别指出，只看文字可能发现不了“拼写没错、实际听错”的问题。如果必须先传整部片，这一步的成本也要计入。[用户对上下文的反馈](https://www.reddit.com/r/editors/comments/1n6o8ix/caption_proofing_is_killing_us/) · [COAT 当前的实测边界](../verification.md)

## 2. 游戏或有声项目只返录几句台词

Beyond Skyrim 的制作手册记录了实际交接方式。实施人员收到演员录音后切句，从台本复制目标文件名，给音段打标签；读错时在台本留备注，请演员重录。该项目的文件名与任务、对白和 FormID 有关，台词挪位置后名字可能变化。这里值得解决的是**新录音属于哪一句、替换哪个版本**。它和乐手合奏所需的节拍对齐是两项不同任务。[Beyond Skyrim 语音实施手册](https://wiki.beyondskyrim.org/wiki/Arcane_University:Voice_Line_Implementation)

**已有替代。** 开源 Replik 已提供导入 CSV/JSON 台本、逐句录音和自动命名导出。中文麦麦有声已提供审听报告和按段补返音。另一个相邻场景中，REAPER 用户交流过从零点导出音轨的做法，也有人觉得这种方法足够省事；Take 的 REAPER 面板已能按时间码导入音轨。这些都是开发新适配器前必须比较的做法。[Replik](https://github.com/EdgeTypE/Replik) · [麦麦有声制作教程](https://maimaiyousheng.com/help/article/index) · [录音师讨论](https://www.reddit.com/r/Reaper/comments/1tjyorh/how_do_you_tell_a_remote_collaborator_where_their/) · [Take 的 REAPER 面板](https://takeaudio.com/reaper-collaboration)

**值得验证的人群。** 用本地台本管理对白、偶尔请外部演员返录的小组。给演员三句返录任务，附上原读音和修改意见，让负责人逐句试听、接受，再拿回具有正确文件名的 WAV。观察是否省掉人工切句、改名、找版本，以及演员是否需要上传自己录音棚的高质量素材。候选输入是已有的台本和音频，不必先支持整个游戏工程。这个新流程尚未在 COAT 实现或由独立团队验证。

## 3. 摄影客户选片后，摄影师找回本地原片

一位 Lightroom Classic 用户收到客户选中的 **300 个文件名**，要逐个搜索、选中、标记。这是具体个案。另一场讨论里，摄影师描述外置硬盘上的 300–400 张照片不好交接，也有人说自己的 Pixieset 工作流已经足够顺畅。[300 个编号的原帖](https://www.reddit.com/r/Lightroom/comments/16k4zw5/locating_client_selections_in_lrc_using_text_field/) · [摄影师对现有交付方式的比较](https://www.reddit.com/r/Lightroom/comments/1kaupq1/sharing_selects_with_a_client/)

**暂缓通用选片图库。** Pixieset 已能复制客户收藏名单回 Lightroom 批量查找。它的官方手册也给出两个具体边界：部分文件名匹配可能多选，虚拟副本可能匹配不到。只有摄影师能在近期真实订单中重现这些问题，并愿意让 COAT 帮忙把结果关联到具体版本时，才值得原型验证。即使立项，先测 JPEG 样片与本地资产的对应关系；能看几十种 RAW 文件并不能自动解决对应错误。[Pixieset 操作说明及限制](https://help.pixieset.com/hc/en-us/articles/115003505192-Viewing-Client-Favorites-in-Lightroom)

## 可以暂缓的其他方向

- **整份办公文档或排版稿的共同编辑。** Word、Excel、PowerPoint 已有基于 OneDrive/SharePoint 的共同编辑。InDesign 用户确实提到客户把文字修改写进不易应用的 PDF 注释；另一方面，Adobe 的 InCopy on the web（beta）已经允许受邀人员在浏览器直接改文字框。还需要找到因文件存储、权限或版本条件而持续受阻的具体人群，才能决定是否开发 DOCX、XLSX、PPTX 或 IDML。[Microsoft 共同编辑](https://support.microsoft.com/en-us/sharepoint/get-started-with-sharepoint/document-collaboration-and-co-authoring) · [排版人员反馈](https://www.reddit.com/r/indesign/comments/1s595ik/indesign_team_researching_review_workflows_what/) · [Adobe 浏览器文字编辑](https://helpx.adobe.com/indesign/desktop/collaborate-and-review/share-and-collaborate/edit-with-incopy-on-the-web.html)
- **通用游戏文本翻译。** 翻译人员描述过用问题表来回询问开发者，也希望看到截图。Capcom 本地化团队在 X 的原文说明了语境对台词的重要性。Weblate 已能给待译字符串关联截图，单凭“翻译需要上下文”还不足以让团队迁移。[译者工作经验](https://www.reddit.com/r/gamedev/comments/13gletf/) · [Capcom 团队在 X 的原文](https://x.com/CapcomL10N/status/1778657301551038721) · [Weblate 截图上下文](https://docs.weblate.org/en/weblate-2026.6/admin/translating.html)

## 下一次实测怎么判

建议先找 **3 个上个月确实请外部人员改过字幕的团队**，看他们最近一次的脱敏素材、批注和最终字幕。先问上次谁做了什么、改了几句、回填花了多久、已有工具为什么够用或不够用。随后用两组难度接近的字幕，分别走原流程和 COAT，交替先后顺序。最终由剪辑师在自己常用的播放器或剪辑软件里验收。

记录发起方人工分钟数（包括建邀请、准备参考片段和导入）、来回确认次数、错句或错版数，以及下一个真实项目是否再次使用。**建议的开发判断线**是至少 2 个团队能省掉逐条回填、总人工时间下降，并且有团队在下一单主动复用。如果给已有平台开合适的权限就同样快，应降低优先级。这些指标用于评估需求，1.0 的发布条件见[路线图](../roadmap.md)。

20 种格式保留为扩展方向。依据实测填写“谁在什么软件里、要交付什么、现有办法卡在哪里、接受后能打开什么结果”，再选需要的适配器。小段 MP4 可用作字幕判断依据；能播放它只证明能提供参考画面，距离能把协作结果写回视频项目还有一步。

## 取样边界

本轮从 Reddit、Adobe 社区、X、小红书和中文制作手册定向查找字幕校对、按句返录、客户选片等案例，优先采用有实际素材、操作步骤或失败结果的亲述，同时核对厂商当前功能。X 的站内搜索要求登录，但上述 Capcom 公开原帖可直接读取，属于制作团队背景资料。小红书的站内搜索要求登录；从麦麦有声教程点入的补返音笔记也未能读取正文，本轮没有可计入的独立小红书用户样本。中文手册可证明具体工序，厂商教程可证明已有替代。尚未访谈用户或测量使用频率、付费意愿与市场规模。
