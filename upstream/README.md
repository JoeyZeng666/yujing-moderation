# Kev upstream code

`kev/model.py` and [LICENSE](LICENSE) come from [Jared Palmer's Kev](https://github.com/jaredpalmer/kev/tree/3293aa87b21a121ea36939f684e740e9d1de9cc6) under Apache-2.0. The original code supplies the decision model, tokenizer, branch encoding, LoRA placement and pointer head.

Local batching and model selection live in [yujing/inference/kev.py](../yujing/inference/kev.py) and [yujing/inference/runtime.py](../yujing/inference/runtime.py). Pinned [Kev](https://huggingface.co/jaredpalmer/kev-0.8b/tree/bf75a6a8848ea6960ff2ed108d9ed44c2941174f) and [Qwen](https://huggingface.co/Qwen/Qwen3.5-0.8B-Base/tree/dc7cdfe2ee4154fa7e30f5b51ca41bfa40174e68) weights are fetched separately with `python -m yujing fetch`. The local adapter is an experimental modification. No upstream endorsement is implied.
