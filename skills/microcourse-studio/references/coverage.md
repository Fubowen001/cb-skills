# 选试片与局部返修

[check_coverage.py](../scripts/check_coverage.py) 使用 Python 3.9+ 标准库，只读取项目记录并输出 JSON。由 AI 整理表，老师只需看推荐片段、漏项与涉及的改动。口头试讲、纸面活动、未排时间的创意不必建帧表。

## 哪段值得先做

先找学生最容易被误导的时刻。辩论课可选“看完反证、允许改判、首次宣布结果”，动作课可选“接触、发声、收势”，操作课可选“动作中途交给学生、保留现场、第一次输入”。必须连看的一组动作填成**一个完整区间**，包括必要的前因和结果保持时间。分别看两个截图片段无法证明交接连续。

```bash
python scripts/check_coverage.py preview PROJECT/coverage.json
```

```json
{
  "version":"cut-b",
  "fps":30,
  "duration_frames":900,
  "required":[
    {"id":"独立判断到首个提示","start":50,"end":150},
    {"id":"反例出现到改判","start":490,"end":620}
  ],
  "captured":[
    {"id":"片甲","version":"cut-b","start":30,"end":180},
    {"id":"片乙","version":"cut-b","start":500,"end":750}
  ],
  "candidates":[
    {"id":"补拍改判","version":"cut-b","start":465,"end":660}
  ]
}
```

- `version` 用能区分内容的源时间轴版本标识，优先用项目指纹。各段按同一源片帧率，整数帧从零计，含 start 不含 end。跨版本或变速后先核对时钟。片段明确标有异版时列入 `ignored_versions`。各组内部编号唯一。
- `required` 由已审分镜独立列出。`captured` 仅填已取片的实际连续源帧范围，从剪辑记录或实片核对。剪去中间帧、换机位跳时等须分段。仅做规划时留空。候选范围放 `candidates`。两者均可省略。
- 上例中片乙漏了开头 10 帧，`missing` 仍列“反例出现到改判”。`recommend` 每轮优先选能完整覆盖最多剩余动作的候选，数量相同取较短片段。无适合候选时，`need_clip` 给出至少应补的完整区间。实际漏项和输入错误均退出 2。仅已取片全部覆盖时返回 pass，退出 0。
- 范围齐全只代表有材料可审。继续按[对时与画面检查](cues.md)核对揭晓、动作、指向、读数、字幕与真实播放。每次改版重新判断原样片是否有效。

## 改一句会牵动什么

```bash
python scripts/check_coverage.py diff BEFORE/lines.json AFTER/lines.json
```

前后两份均沿用[逐句表](../assets/lines.example.json)。一条朗读原声保留一个稳定 `id`，用 `captions` 数组保存多条字幕。试听、成片可用各自的分句表，比较同用途版本。角色与朗读稿放 `role`、`tts_text`。改稿不随行号重编 ID。已有材料可附以下字段。

- `shot_id`，`start` 和 `end`。帧值成对填写，按同一帧率的实测绝对时间记录。未测就省略，不能假定补录等长。
- `voice`、`provider`、`model`、`rate`、`speech_key`。需要时把角色配置展开到各句。发音覆盖、重录版次等其他合成条件可汇入 speech_key，不放凭据。把服务原声与听审成品摘要放进该句的 `audio` 对象，保留来源对照。

输出 `compared` 表示比对完成。按以下范围复查，不自动重录或授权。

1. `rerecord` 列出角色、读法或合成条件有变的句子。`added` 是新句，`removed` 和 `reordered` 提示检查删改接缝。先核对符合当前要求的[已有原声与在线配音约定](voice.md)。
2. `captions_only` 只需复查字幕、含义、揭晓与遮挡。`verify_audio` 表示音源记录改变，即使键名相同也要核听。其他差异见 `changed_fields`。
3. `before` 与 `after` 各列前后相邻台词、已填写的相邻镜号。`frame_changes` 给出已登记起点偏移及句长差。沿 `recheck_to_end_from` 核对后续对齐与片尾，未受影响部分可复用。无对白的镜头、跨镜动作与全局配置另按[制作流程](production.md)补查。仅凭文字差异不能确认实际音轨、可用授权或学生表现。
