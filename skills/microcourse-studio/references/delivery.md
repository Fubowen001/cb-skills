# 统一验收一条主线

AI 在工程内采证和跑检查，老师只审实际作品。按[合同](contract.md)记录版次，先用短样跑通以下步骤。只要设计、讲稿或单个模块时只查对应项。不要为检查旧版而改写原件或伪造审批。

## 制作时保留的依据

1. 分镜前用目标渲染器试做最难的一段，按课程范围保存实机截图或短片为 board 的 `sample`。先确认决策、错误后果及反馈看得清，再扩展。人物默认固定立绘或画外音。用[真实文字](fonts.md)对照两个字体组。
2. 按原速语音重排主线。在切镜前、后及物体移动时检查数量、位置、状态、标签和计时。要学生写、画、讨论时留给教师主动暂停。有声片和有声 Web 的完整自动轴都检查[两秒上限](speech.md)。
3. 初版包 `prototype.scene` 指向实际教学场景源或包含依赖的归档。网页和视频都从它输出。改变素材或代码后重验初版，保留旧版。不要把两份相似画面合装进一个压缩包来声称同源。
4. `prototype.expect` 是从教案、试讲和逐句稿独立写出的[预期表](cues.md)，先于成片实测冻结。按教学需要列齐关键事件 `events` 和持续状态区间 `states`，例如证据第一次出现前必须隐藏、切镜前后仍保留学生原答案。[基础示例](../assets/expected.example.json)仅展示局部字段，整课须补全说话人、动作目标，按需加 `allow_from`、`tolerance_frames` 和 `resume_routes`。揭晓条件与两端实测对应，口播与动作容差默认 0，按教学需要明确允许帧差。列全支持的[续讲路径](classroom.md)。有声时列出全部 `cue_ids`、逐句 `roles` 和每处指向动作的 `targets`、`beats`。有字幕时逐句列 `captions`，不可只抽几句。不要在实测后按结果填预期。
5. 从交付版本分别采集，禁止用计划时间、相同截图或预填结论代替实测。个人信息、密码和无权分发的字体不进入交付包。

有声课还要在 expect 的 `event_links` 逐项标明事件对应的台词及拍次，拍次从 1 起。例如 `{"点亮左图":["compare",1],"点亮右图":["compare",2],"题面出现":"先出题再发问"}`。前两项需要 `beats` 里的 `compare` 为 2，并有目标。无同步口播的事件写具体理由。检查器逐项比对实测的动作帧和事件帧，不允许漏登记。完整交付用 `check.py`，单独运行 `check_cues.py` 时只传[基础预期字段](cues.md)。

## 最终清单

所有引用填入 `bundles.final`，键映射到项目内相对路径。除合同规定的交付件，再登记下列文件。每次运行重新校验这些文件，指纹随任一文件变化。

|文件键|内容|
|---|---|
|scene|与初版相同的场景源，校验内容摘要|
|video_cues|从最终解码画面、原声与字幕测得的[对时记录](cues.md)|
|web_cues|整课在 Web 实际自动播放采集的同结构记录，未接手、未改速|
|web_frames|同一 Web 实景的 PNG 截图 ZIP，按下节取样|
|verification|指向人声、字体及课堂记录各文件键的 JSON|

两份对时记录各自加入 `source_sha256` 和 `scene_sha256`，依次对应成片或课堂入口、共用场景文件。按同一逻辑帧号采集事件、答题条件、逐句起止与动作落点。两端允许控件不同，讲解、教学状态、字幕与首次揭晓时刻必须对应。若附每句原始 WAV，按项目根解析相对路径。 完整语句按开头所在镜号登记，允许跨切点。两端须观察同一批状态，连续同值可以分段记录。

下面是 verification 的结构示例。右侧字符串都是最终清单中的键，在同一清单中逐个登记文件。

```json
{
  "speech": {"stems":["teacher","partner"],"web_audio":"mix"},
  "fonts": {"coverage":"fontCheck","browser":"fontBrowser","video":"fontVideo"},
  "classroom": {"trace":"classroom_trace"}
}
```

- [人声](speech.md)来自对齐的纯人声分轨。只录主讲人时保留一条。动态加载用 web_trace。明确无旁白和对白时省略 speech，不能为绕过检查把有声课标成无声。
- [字体](fonts.md)用实际加载字形和录制源的证据，视频文字另验真实抽帧。完全无画面文字时省略 fonts。
- [课堂](classroom.md)保留自动播放、原位暂停、首次有效输入、方案保存和各续讲路径的实测。记录学生作品时区分独立首答和受助尝试。
- 明确只做影片时省略 web_cues、web_frames、classroom 及两处 Web 音源、浏览器字体记录。无声无字纯片的 verification 可为 `{}`，仍验可见事件、状态、场景来源和媒体。

## 同帧比对与收尾

按成片尺寸在同一 Web 入口隐藏教师工具。使用课堂本身的资源、字体、对象状态与时钟。保留实际教学文字和字幕。按帧定位后等待资源、字体和绘制完成，用浏览器截图。调用 [landmarks](../scripts/check_frames.py) 取得各镜首帧、中点、末帧及关键事件前一帧、当帧、状态边界前后和动作落点。ZIP 根目录保存 `0.png`、`1.png` 等十进制实际帧号，零起算，不补零。可在原有 Playwright 采集流程直接写入。

```python
from check_frames import landmarks
from zipfile import ZipFile
with ZipFile("classroom.zip", "w") as output:
    for frame in landmarks(manifest["shots"], observations):
        seek_and_wait(frame)  # 由课堂适配器定位到该帧并等实际绘制完成
        output.writestr(f"{frame}.png", page.screenshot(type="png"))
```

[检查器](../scripts/check_delivery.py)用 FFmpeg 解码 MP4 取同帧，比较整图和局部色差。8 位 RGB 整图任一通道平均差大于 6、约 24 像素局部块亮度平均差大于 24 或单通道平均差大于 42 时停下核对。阈值用于发现明显偏差。遇到压缩误报时复核源、色彩空间、缩放和截图时钟。像素相近也可能读错数字，必须原速核对每个关键指向和相邻切点。

使用 Python 3.11+、NumPy、Pillow、fontTools 和 FFmpeg，必要时用环境变量 FFMPEG 指定可执行文件。浏览器采集另需 Playwright 与 Chromium。运行以下命令，后一条只在用户已审定对应版本后执行。

```text
python scripts/check.py PROJECT/manifest.json --fingerprint final
python scripts/check.py PROJECT/manifest.json --action final
```

送审、定稿、导入、交接均自动重验。失败按报告修正源头并复测，不能删掉失败记录换成“通过”。另做原速完整播放、实际课堂改答再续讲与无提示迁移。声音活动不能判断字音或语义。声明和截图不能证明所有画面都未生成、主观美术质量或学生真的学会。分开报告机器检查、原速听审、设备和真实试教范围。
