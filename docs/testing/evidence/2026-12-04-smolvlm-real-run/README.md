# SmolVLM 真实运行证据（2026-12-04）

## 固定方案

- 模型：`HuggingFaceTB/SmolVLM-500M-Instruct`
- revision：`753c1752602b5e739af7a7fa6947a635051897a3`
- license：Apache-2.0
- Python：3.12
- torch：2.7.1，MPS 可用
- transformers：4.53.3
- av：15.1.0
- Pillow：13.0.0
- num2words：0.5.14

依赖清单：`scripts/vlm_requirements.txt`。

## 真实运行

```bash
PYTHONPATH=data-platform /tmp/lerobot-verify-v04/bin/python \
  scripts/run_smolvlm.py \
  /tmp/hf_pusht_e2e/real_hf.mp4 \
  --episode-id 9dfd9fe7-9a9d-4b3c-94c5-2e0de8c18f6b \
  --model-dir /tmp/smolvlm-500m \
  --output /tmp/smolvlm-event-graph.json
```

结果：

- 真实视频首帧解码并送入真实 SmolVLM 权重；
- 真实模型输出解析为 `embodied_event_graph_v1`；
- 事件图适配器成功产生 1 条 `event.move` 建议；
- 建议带有 model id、固定 revision、prompt version、confidence、frame span 和相对纳秒映射；
- 未调用本地 adapter，不把分类器结果冒充 VLM；
- 输出仍需经过服务端 AI suggestion bridge 与人工复核，不能自动写入人工真值。

这是**真实 VLM 帧级运行证据**；模型对单帧输出的时间范围只能代表采样帧，不宣称完整视频时序定位能力。
