---
name: expressive-voice
description: Generate online Qwen narration and character dialogue with consistent selected voices and contextual listening review. Use longanlingxin for default narration; select other character voices separately.
---
# 有情感的角色配音

使用在线 Qwen TTS `qwen-audio-3.0-tts-plus` 制作口播、对白、讲解与朗诵。默认口播人物为 `longanlingxin`。已有用户指定的角色音色继续沿用；其他人物从当前服务实际支持的音色中选择，不再固定 Vivian、Serena，也不把所有角色都设为口播音色。

本技能不下载或运行本地配音模型，在线失败不自动回退到 MLX、PyTorch、CustomVoice 或 Base。已有录音仍可复用。

## 选角色与试音

1. 区分旁白/主持口播与剧情人物。口播使用 `kind: narrator`，未指定 `voice` 时采用 `longanlingxin`；其他人物使用 `kind: character`，必须选择有效 `voice` 后才能生成该角色台词。不要编造当前服务的音色 ID；目录不可用时向用户索取已知音色或提供可核实的候选。
2. 为角色记录年龄感、音色、口音、语速、说话对象与意图。先生成一句有辨识度的短句，放回相应片段试听，再锁定音色。默认每句一个候选，额外调用遵守任务已批准的费用范围。
3. 在线接口与旧本地模型能力不同。当前适配器只发送模型、文本、音色、WAV 格式与采样率；`direction`、`delivery` 是制作和听审记录，不作为情绪控制参数发送，不承诺参考音频克隆或声音设计。

## 生成与验收

按[在线运行说明](references/runtime.md)准备认证，从[任务示例](assets/job.example.json)建立项目配置。`python scripts/synthesize.py JOB.json --validate-only` 仅检查配置，不读密钥、不联网。`--out RUN_DIR` 生成到全新目录。

以自然完整的语义句生成；`text` 保存字幕原文，`spoken_text` 仅用于已确认的发音纠正。原始服务 WAV 和 manifest 保存在用户项目内；不上传到技能仓库。补录仅列需要修改的句子，避免重复计费。HTTP 401/403 只报状态码并停止，不重试、不打印服务响应或凭证。

按[情绪与听感验收](references/performance-and-review.md)检查错漏字、角色身份、情绪、接缝与爆音。ASR 与波形只能辅助定位，不能代替听审。工具不可听音时明确标为 `needs_listening_review`。视频配音放回画面、字幕、音乐与转场中试听；补录后重新对齐口型、字幕与动作。

## 续作与迁移

交付可播放音频、角色音色 ID、候选编号与待修正项。沿用已选角色与发音修正。`references/presets.md` 的[历史预设说明](references/presets.md)只保留旧项目来源与表演参考，不是本地安装入口，也不证明新在线音色与旧录音相同。
