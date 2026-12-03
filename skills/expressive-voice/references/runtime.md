# 在线 Qwen 配音

## 服务与认证

当前适配器使用 `qwen-audio-3.0-tts-plus`，口播默认 `longanlingxin`。接口为 `https://token-plan.maas.qianwenaiapi.com/api/v1/services/audio/tts/SpeechSynthesizer`，属于所选 Token Plan 服务，不把其模型名、音色 ID 或认证配置当成其他 Qwen 服务通用配置。

Python 3.9+ 标准库即可在线生成，不需要显卡、MLX、PyTorch、模型权重或 FFmpeg。requirements.txt 仅用于旧音频工具函数及其测试。不要安装本地配音模型作为备用。

认证优先读取当前进程 `TOKEN_PLAN_API_KEY`；Windows 中缺失时读取 `HKCU\Environment\TOKEN_PLAN_API_KEY`。原字符串可能夹带换行或附加说明，脚本仅在内存中执行 `re.findall(r'[A-Za-z0-9._-]{24,}', raw_value)`，取最长匹配项作为单行密钥。没有匹配项则停止；不硬编码长度，不擅自截断。正则匹配不代表服务已经认可该凭证。

禁止打印、回显、写入 manifest 或日志的内容包括原始配置值、Token、Authorization 头、完整请求对象、响应正文及带签名音频 URL。401/403 只输出 `HTTP 401` 或 `HTTP 403` 并立即退出；不自动重试、不更换账号或回退本地模型。下载音频时不携带 API 认证头，请求不自动跟随重定向。

## 配置与执行

```bash
python SKILL_DIR/scripts/synthesize.py voice-job.json --validate-only
python SKILL_DIR/scripts/synthesize.py voice-job.json --out project-audio/take-01
```

`SKILL_DIR` 为技能目录。配置检查无需密钥、联网或付费；真正生成前确认使用的服务与费用范围。输出目录必须是新目录。每完成一句即写入音频与 manifest，中断后查看已完成记录，仅为缺失台词新建补录任务；不要盲目重跑整批。

任务的 `model` 可省略，默认上述在线模型。每个角色写 `kind`、`voice`，可附 `direction`；每句写 `id`、`role`、`text`，可附 `spoken_text`、`delivery`。`candidates` 默认为 1，支持 1–3，计费次数随之增加。

旁白/主持角色用 `kind: narrator`，默认 `longanlingxin`；角色有明确用户选择时填写该 `voice`。教师、学生、其他人物用 `kind: character`，先从当前服务目录选择音色。使用中的角色未选音色时拒绝生成；尚无台词的角色可以暂留 `voice: null`。不将 Vivian、Serena 等旧本地说话人名称自动映射为在线 ID。

## 参数与能力边界

请求体：`model` 及 `input.text`、`input.voice`、`input.format: wav`、`input.sample_rate: 24000`。以响应 WAV 记录实际采样率与时长，不凭请求值断言服务返回的格式。

`direction`、`delivery` 仅存入听审记录，manifest 明确标记 `performance_notes_sent: false`。当前适配器不发送未经核实的情绪指令、语速、seed、temperature、top_p、参考音频或克隆字段。需要这些能力时先核实所选服务的接口并单独适配，不把台词之外的表演说明拼进朗读文本。

旧任务移除本地 `mode/model/speaker/reference_audio/reference_text/voice_description` 和采样参数，改成顶层在线模型、角色 `kind/voice`。保留原文、发音修正、角色 ID 和表演意图。旧录音可继续复用，但新音色须重新试听，不能声称身份完全一致。

输出为服务原始 WAV，不自动加速、切停顿或归一化；混音在上下文听审后另行处理。不会启动 FFmpeg 等子进程；项目另需调用这类工具时，在 Windows 使用 `CREATE_NO_WINDOW`。

适配器通过模拟响应测试不等于在线鉴权、音色可用性或真人听审已验证。真实验证必须在当前任务允许的调用范围内完成。
