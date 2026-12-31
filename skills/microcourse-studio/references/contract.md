# 项目合同与版本控制

仅需教学设计、审稿或清单时，由 AI 按需整理[记录](../assets/records.md)，直接交约定的成果。无需为讲稿预填画幅、字体、角色、帧率等视频信息。保留真实审稿意见和文稿版本。转为整课项目时再确定规格，核对原审稿范围与实际内容包，禁止伪造批准。

以下约定用于有完整时间轴的项目。`--action content` 仅检查立项字段，`--fingerprint content` 才要求实际内容包文件。两者都不能代替审稿。`--action paid` 的批次数据用于外部动画镜头，不能用来证明千问语音请求已获授权。语音沿用实际授权范围，单独记批次与用量。

项目文件夹独立于 Skill。复用 assets/project.example.json，确认输入后再运行。选题是必填信息；已有风格、主题、字体必须复用。学科、学段、时长、目标、设备、画幅、用途不全时先提出明确假设并随内容包送审。示例参数不沿用到新课。批准前不能把估计当用户要求。竞赛文件、版本、素材授权和评分细则只有用户提供或能核实时才引用。

**机器字段**　新课用 version=2。brief 中 subject、audience、topic、theme、style、objective 为非空文本。fps、width、height、duration_frames 为正整数。shots 按展示顺序列出连续不重叠的整数帧区间，起含止不含。例如 `{"id":"S01","start":0,"end":180,"route":"local","visual":"web"}`。静帧填 still 配 still，local 配 web、geometry 或 footage，分别表示实际课堂、精确教学图形、实录。不要把人物木偶或生成场景伪装成教学图形。默认禁用 external。只有本次用户明确另行指定外部动画，才记录 brief.animation_request 的原始要求，单列 external 配 commissioned，并另核授权与计费。

**交付索引**　bundles 的每一项是“产物角色 → 项目内非空文件相对路径”的字典。content 要 outline/script/transcript；board 要 frames/shot_script/transcript/design/tech_audio_plan/sample（真实渲染样张或短录屏）；prototype 要 browser/timeline/scene/expect；final 要 browser/video/transcript/qa 及[统一验收证据](delivery.md)；editor 要 draft/sources/import_qa。加入所有影响审阅的输入、单张分镜图、声音参考、共享样式、网页资源和实际媒体为额外键，或交含全套依赖的版本化压缩包。只有索引而没有被引用的文件不能冻结完整版本。审阅交付前实际打开文件，空壳或链接占位不得列作成品。

**依成品选择要求**　下列字段相互独立，由 AI 按本轮实际任务在内容审定前填写。旧版仅回看时不改原件。重新交付时在新版本补齐实测，旧项目不能跳过最终验收。仅编讲稿或设计课堂活动无需使用时间轴合同。

- `brief.presentation` 默认 combined。完整微课用此模式，final 的 video 指向独立完整成片，browser 指向配套 Web 入口，两项不能用同一内容重复登记。qa 分别留存成片播放与[课堂接管](classroom.md)的实际证据。文件不同只证明内容有别，不能证明可接管。明确只交影片时设为 film，prototype 将 browser 换为 preview（可播放粗剪），保留 timeline。final 去掉 browser，保留 video 和 qa。
- `brief.text_roles` 只列实际显示的文字角色，例如 `["title"]` 或 `["heading","pinyin"]`。名称为非空、不重复的字符串，首尾不留空格。各角色在 brief.fonts 里有对应的非空字体名。新课必填 brief.fonts.group（字符串组号，另选用 custom 并记 reason），用于记录[字体组](fonts.md)，不能当作文字角色。完全无字时填 `[]`，可省略 fonts。未声明时按原约定核对 title、body、caption。
- `brief.narration` 填布尔值。有人声讲述或对白时为 true，默认按 true 处理。明确无人声时设为 false，content、board、final 可省略 transcript，board 还可省略 tech_audio_plan。保留 outline、script（可为无声动作脚本）、frames、shot_script 和 design。没有人声也可能需要音效，请按实际交付独立检查音轨。
- `brief.records_answers` 在课堂有首答记录时填 true。示范、提示、教师代答与学生独立完成分开测试。

例如无字、无对白的木框演示，在 brief 中加入 `"presentation":"film", "text_roles":[], "narration":false`。仍要审教学内容、分镜和成片，检查时间轴连续、粗剪可播与成片质量。任何声明变化都会改变内容指纹，已列入交付索引的可选文件仍参与校验。脚本核对声明和所列文件，实际画面、音轨是否符合声明另行审片。

**可读制作数据**　按实际媒介保留相应字段。无台词可只标动作和观察区间。有人声时每条 cue 可包含 cue_id、shot_id、说话者、显示原文、发音文本、起止帧、情绪、重音、字幕切分、音源。逐镜制作表包含 start/end、cue_ids、目标与动作、资产ID、首尾状态、背景与固定锚点、构图、入出转场、教具/实验变量、交互及反馈、音乐/音效落点、渲染路线、提示词与验收点。每次导出互查 cue 所引镜号存在、音频时长匹配、字幕与读音版本一致、题目答案可复算、图片真实可读。修改意见接收 {"version":"v3","notes":{"S02":"具体意见"}}；未知镜号、过期版本、重复冲突记录单列请核对，不自动覆写新版。

**运行方法**　在技能目录执行 python scripts/check.py /项目路径/manifest.json --action content。获得产物后用 --fingerprint content 打印本次材料指纹；由 AI 把指纹存入项目版本记录，给用户展示可识别的版次和具体审阅件。得到用户明确回复后，将 approvals.content 写为 {"fingerprint":"返回值","user_message":"原审批消息或可溯源引用"}。board、final 同法。脚本不会代人批准。先审 content，再用 --action storyboard；审 board，再用 --action prototype；初版可播放后 --action refine。脚本指纹逐阶段链入上游文件和时间轴。需要改早期交付件时回到受影响关口重算并送审，不让旧批准给新版本放行。旧的可播放工程另存版本。open_issues 记录尚未解决的意见；用户接受的遗留项移入单独记录并写明依据，不能为过关直接清空。

V2 在内容审定时冻结教学约定和画幅，分镜审定时冻结镜号、顺序、画面来源与实物样张。起止帧和总时长在原速配音后确定，随初版冻结，改时长须重验该版和下游版本。早期内容或分镜文件若实际修改仍按原审批规则。仅调整预计帧数不改已审正文。V1 保留旧指纹算法，重新交审同样要验证实际产物。

**付费批次**　batch 示例：
```json
{"status":"prepared","plan":{"batch_id":"b01","operation":"sample","model":"服务实际模型ID","resolution":"最低可用档","items":[{"shot":"S02","seconds":4,"count":1}],"quote_max":12},"approval":{"fingerprint":"待生成","user_message":"","ceiling":12}}
```
金额仅是语法示例。--batch-fingerprint 打印待审报价指纹；向用户列全内容后记录批准，再执行 --action paid。无预报价用 null，批准记录必须含 accept_actual=true，默认只准备一条一次；额外批量须重新议定。请求ID、目标账号/空间、参考文件摘要、服务返回参数、计费单位等放入 plan 一并冻结。执行者先独占项目写锁、重新校验、原子持久化 status=submitting 及唯一提交ID，然后才发请求，其他执行者不得再投递。accepted/unknown 查原ID，succeeded 保存结果和账本，failed 标记服务是否受理并回到审阅。脚本仅做离线检查，不承担锁、交易、服务端授权或身份认证。定稿审定后，成片或成片加课堂页用 --action final 收尾。该动作检查最终审定、依赖和未解决意见，不要求剪映草稿。--fingerprint final 只生成送审指纹，不能替代验收。另需剪映工程时，导入前用 --action import，草稿真实打开且证据齐全后用 --action deliver。

**配音配置**　有声新课须填 `voice` 对象记录 provider、model、narrator_voice 与 character_voices（角色 ID 到已选音色 ID 的映射）。默认与边界见[配音约定](voice.md)。此配置与角色表应纳入分镜包的 tech_audio_plan 或附加文件，使音色变更进入版本指纹；当前离线门禁不验证远程音色可用性。
