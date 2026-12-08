# 20 种格式的本地协作实测

本页记录第一轮基线。后续已接通 PPTX、PDF、DOCX、IDML 和 JPEG、PNG 换图，更新后的流程、桌面应用验证及复跑方法见[六种文件的返回验收](file-returns.zh-CN.md)。

2026-11-29，在 Windows 上用两个只监听本机的 HTTP 服务分别扮演负责人和受邀人。样本覆盖门店库存、供应商调价、网站图文、活动讲稿、本地化、排版与审稿、地图点位、交易说明、客户选片、字幕及录音。本轮使用虚构业务数据；没有向真实商店、网站或账本写入内容。

## 每种格式拿回了什么

| 格式 | 从 COAT 拿回的结果 | 如何核对 |
| --- | --- | --- |
| XLSX | 两位填表人各改一个库存数，负责人一次接受并拿回工作簿副本 | Excel 16.0 build 20527 打开副本，两行数量为 8、12，公式重算为 36、72。粗体、其他表和原文件均保留。另一次实验中，主表被改过，晚到的回填被拦截。 |
| CSV | 按单元格回传库存、商品价格、交易用途和选片决定 | 重新解析每行；核查商品变体、其他部门数据和同名照片的资产编号。 |
| TXT | 改好的门店告示 | 逐字节比较修改范围之外的内容，包括 CRLF。 |
| JSON | 改好营业时间的内容文件 | 只授权一个字段，访客读取不到另一个私有字段，结果与预期 JSON 对象一致。 |
| Markdown、HTML | 通过文本选区改好的页面文案 | 本机 Chrome 158 打开返回的 HTML，显示新营业时间，两张本地图片均按 300 × 160 像素载入。Markdown 转为 HTML 后也在浏览器核对了段落和链接。未运行 Astro 发布或 WordPress 导入。 |
| gettext PO、XLIFF | 通过文本选区改好的一条译文 | PO 编译成 MO，占位符和另一条复数记录保留；重新解析 XLIFF 1.2，确认行内标记及标识保留。专用语法保护、游戏内显示和 Xcode 导入有待验证。 |
| TeX | 通过文本选区改好的论文正文 | 用本机 MiKTeX 25.12 编译两次，从 PDF 提取到改后的营业时间和已解析的章节引用。 |
| GeoJSON | 通过文本选区改好的一处树木状态 | 解析要素集合，核对点位标识、坐标和另一棵树。QGIS 界面和按地图选点仍待验证。 |
| JPEG、PNG | 带源图摘要、区域坐标和说明的 JSON 旁注 | 核对旁注对应正确图片。另备有替换图并检查了 PNG 透明通道；现有图片任务不能让访客上传替换图并写回网站。 |
| SRT、WebVTT | 改好第一句的字幕副本 | 比较时间码、VTT 文件头、第二句和原文件。 |
| SESX、WAV | 新会话和关联的新音轨 | 检查第二段从第 96,000 个采样点开始，媒体文件与提交的 8 秒、48 kHz 单声道 PCM 一致。此次使用合成音轨。真人录音和 Audition 的历史验证详见[录音记录](../verification.md#assisted-windows-recording-2026-11-29)。 |
| PPTX、PDF | 选择文件时提示当前没有可用编辑器，未生成邀请 | 原稿与替换稿各两页，检查第二页确实改变。PowerPoint 打开替换样本并读出新标题。另一个 PDF 校样含有可解析的第二页批注。 |
| DOCX、IDML | 选择文件时提示当前没有可用编辑器，未生成邀请 | Word 打开对照稿，识别到一处删除和一处插入。IDML 检查样本摘要、ZIP 完整性和非空文章正文。没有 InDesign 原生复开记录。 |

因此，8 种在限定范围内拿回对应文件（含录音流程交付的 WAV），6 种能拿回经通用文本选区修改的文件，2 种能拿回图片旁注，4 种尚不能直接发起邀请。每份测试源文件在流程结束后均核对过摘要。成功读取第三方格式的样本，只计入样本核验。

## 两个实际使用边界

- **已有工作簿的分人回填已走通。** 负责人从“Review table cells”选择 XLSX，并在邀请说明里给出负责的 SKU；访客只收到选中格的地址和值。还用两个独立 Chrome 会话完成了选格、复制邀请、填写、提交、审核和返回，访客页面采用 390 像素宽度。这个版本可修改已有的普通文本或数值，单邀请最多 32 格。公式、受保护工作表和数组公式工作表不作为编辑目标。空白区域建表、宏和复杂工作簿没有验收。源文件发生变化时需发新邀请。
- **供应商调价能测到“异常由谁确认”。** 样本中一款商品有两个报价，另一条 SKU 在目录中不存在。测试脚本负责匹配 SKU，COAT 负责把冲突报价发给模拟供应商确认，并把两人的结果合回商品 CSV。同名照片也用已有资产编号核对。自动匹配、导入 Shopify、同步 Lightroom 收藏或写入 QuickBooks 仍属于后续平台工作。

桌面与手机宽度浏览器均检查了透明 logo。页面和 README 使用项目原稿的清晰化图像版本，原始 PNG/PDF 随项目保留。[透明大图](../images/coat-transparent.png) · [界面资源](../../coat/web/coat-mascot.png)

## 复跑与样本来源

```sh
python -m pip install -e ".[dev,scenarios]"
python -m scenarios.format_trial
python -m scenarios.format_trial --browser chrome
```

每次运行会在 `artifacts/format-trials/` 下新建独立目录。`project/` 保存源文件和返回件，`results.json` 逐项记录格式、实际路径和核对结果。可选的 Chrome 运行另存工作簿访客页面截图。上表的原生 Office 和 MiKTeX 核验在 Windows 上单独执行。独立用户试用和真实业务节时仍按[扩展调研](format-expansion.zh-CN.md)记录。

库存表、演示稿、批注与修订样本、网站内容、示例图片和音频均由[生成脚本](../../scenarios/format_fixtures.py)构建，Audition 会话复用仓库的合成模板。双文章 IDML 取自 SimpleIDML 的 BSD 许可回归样本，固定提交 `f72114d42c0def3cbe0e52b2733f9e18cdda44fd`，SHA-256 为 `18be13c436920b8590a916c5d1f169eea9ff2811a0952e0724294e70cf241e0f`。样本和原始许可证随仓库保存，复跑无需重新下载素材。[上游文件](https://github.com/Starou/SimpleIDML/blob/f72114d42c0def3cbe0e52b2733f9e18cdda44fd/tests/regressiontests/IDML/2articles-0photo.idml) · [许可证](../../scenarios/fixtures/SimpleIDML-LICENSE.txt)
