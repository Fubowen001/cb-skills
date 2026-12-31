# 新课自动选组与字体实测

有屏幕文字的新课在第一张实际样张前对照用户提供的第二、第四组。先试覆盖、可读性和授权适合本次用途的一整组。标题、按钮、图例、字幕按需要选用，只有标题就只排标题。沿用本课已审选字和用户明确指定的字体。无字画面、纯讲稿跳过。只要试排就只出样张。只登记时不改课、不安装字体。

|叫法|大标题 title|小标题 heading|正文 body 和字幕 caption|
|---|---|---|---|
|字体2、第二组、画报童趣|字魂画报体|字魂童年快乐体|字小魂温暖童稚体|
|fonts-group4、第四组、圆润活泼|站酷快乐体|寒蝉全圆体|小赖字体（比例版）|

第四组按随附说明整组使用，标题避免二次加粗，正文不加粗描边。第二组以文件名末尾的 (1)、(2)、(3) 定顺序。见[内置清单](../assets/font-groups.json)。分别核实使用、嵌入和交接条件。版本名含 trial 或授权不明时先核对，能选另一组就继续。没有合适候选时说明原因和备选样张，不能暗改系统字体。

## 制作时选组

1. AI 提取本课所有可见文字，按用途去重。含动态数字、拼音、单位、符号、最长按钮与全片字幕。自定义用途归入对应字形，如拼音归 body。将实际用到的键写入项目 UTF-8 文件。
2. 从技能目录运行 [font_groups.py](../scripts/font_groups.py)。使用装有 fontTools 的 Python，把标准输出作为 UTF-8 JSON 保存在项目内。默认查当前目录的 fonts 子目录和用户主目录下的 Downloads。可重复指定 `--root`，指向各组所在的父目录。发现首个同名目录残缺时保留该组诊断，不能从别处拼组。
3. `--compare` 对照所有已登记的组。读取 `candidates` 中的字形和错误，`covered` 仅表示字形有映射。无组覆盖全体文字时返回非零。用真实工程在最拥挤的一屏试排，核对实际字号和换行，选择适合本课的完整一组。无参数只列登记组，单传组号只检查文件。
4. 在 `brief.text_roles` 列出实际角色。将选中组号字符串和对应文件的 `family` 填入 `brief.fonts`。例如 `{"group":"4","title":"ZCOOL KuaiLe","caption":"Xiaolai"}`。按实际文件设置 Web 字体并等待加载，录制和课堂用相同字体。字幕改稿后重扫全部文字。

```json
{"title":"图形的运动（二）","heading":"试一试","body":"P′ 向右平移，面积是 24 cm²","caption":"数一数，几格？"}
```

```text
python scripts/font_groups.py --compare --text PROJECT/screen-text.json
python scripts/font_groups.py 4 --root PROJECT/fonts --text PROJECT/screen-text.json
python scripts/font_groups.py --custom PROJECT/faces.json --text PROJECT/screen-text.json
```

明确指定或已审旧版可在 `brief.fonts.reason` 记录原始依据后单组扫描。组外指定用 `group="custom"`，保留依据。用 `--custom` 读取本机配置，例如 `{"title":"fonts/title.ttf","caption":"fonts/subtitle.otf"}`，路径相对配置文件。旧课只读检查无需改写原件。

缺字先核对本组其他层级。保留所有符号、单位与原文。确需补字时在 `brief.fonts.supplement_reason` 记录获准依据。按角色用 `--custom` 单测补字文件与缺失字符，补字不能覆盖原本有映射的字。两端都要实测补字，不能只填回退列表。

## 验收实际字形

[交付检查](../scripts/check_fonts.py)由[总验收](../scripts/check.py)调用。AI 将以下对象放在 `verification` 对应文件的 `fonts` 字段。值都指向 `bundles.final` 文件键。纯视频省略 browser。按需另加 `supplement` 指向补字扫描结果、`catalog` 指向扩展组清单、自定义角色的 `aliases` 如 `{"phonetic":"body"}`。

```json
{"coverage":"fontCheck","browser":"fontBrowser","video":"fontVideo"}
```

- `coverage` 用上述比较输出。新课至少含两组同文对照或对应缺组诊断。实际字幕全部字符要纳入 caption 扫描。
- `browser` 与 `video` 分别存 `{"sha256":"对应交付文件的完整 SHA-256","method":"chromium","samples":[]}`。在最终课堂和录制源分别测每个角色，使用实际可见的最难片段。不得复制一端的结果充当另一端实测。
- Chromium 用 [probe_fonts.mjs](../scripts/probe_fonts.mjs) 的 `await probeFonts(page, {title:'h1',caption:'#line'})`。传入已定位的 Playwright 页面及唯一、可见、无子元素的文字选择器。将各次返回的行追加到 samples。探针读取实际字形，屏幕字不同步变化时先固定该帧再取样。
- Canvas、三维贴图或后期排字用 `method="renderer"`。从真实绘制记录采集每行 `role`、`characters` 及 `fonts`。每种实际使用的字体提供 `postScriptName`、正整数 `glyphCount` 和实际字体文件的 `sha256`。只声明 CSS 或截图无法确认字形，缺实测记未测。
- 视频行再填从零开始的 `frame` 和 `crop`。后者指向此帧从成片解码的 PNG 或 JPEG 文字区域文件键。程序用 Pillow 检查图像可读、非纯色及帧号范围。MP4 本身不保留字体名，要将实拍区域与渲染源对照复看，检查细笔画、暗底、换行和遮挡。 每个成片样本还要写 `box`，例如 `[60,124,520,110]`，依次为左、上、宽、高的整数像素。统一验收从实际 MP4 解码对应帧，比较同一文字区域。 按实际解码后的 RGB 帧取区域，避免色度抽样导致奇数坐标被取整。
- 交付时说明选组和实际用途、缺字补救、未测项。离线版断网重测。换组后复查受影响的课堂、字幕、成片和原生工程。AI 记录证据，不让老师填写配置。

## 以后增加字体组

收到目录后 AI 读取文件名、字体内部名称和随附说明，确认三个用途。用新编号把配置追加到本机主目录下的 `.config/microcourse-studio/font-groups.json`，已有组和内置编号不覆盖。只在项目内使用时指定 --extra 加载项目的附加清单，显式文件优先于本机附加清单。自定义根目录用 --root 指明。用户不必写 JSON。以下是新清单的示例。

```json
{"6":{"label":"新组","folder":"fonts-group6","files":{"title":"标题.ttf","heading":"小标题.otf","body":"正文.ttf"}}}
```

追加后重新列组、读文件、测本课文字、出样张。清单仅记录组号和文件名。换电脑时由接手人提供有使用权的字体目录。发布、内嵌或移交字体文件前分别核实来源和对应许可，缺少凭据时说明限制。公共技能库、通用试用包不附用户字体、个人路径或许可凭证。
