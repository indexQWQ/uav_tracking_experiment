# Phase 1A Tracker Papers

论文按 Tracker 的逐项接入进度归档。HyperAI 中文论文页用于定位论文，仓库内 PDF 是该页面链接的 arXiv 原始版本。

## 已接入并验证

### BoT-SORT

- 论文：BoT-SORT: Robust Associations Multi-Pedestrian Tracking
- HyperAI：[中文论文页](https://hyper.ai/cn/papers/2206.14651)
- arXiv：2206.14651v2
- 本地文件：[BoT-SORT_2206.14651.pdf](BoT-SORT_2206.14651.pdf)
- SHA-256：`4D6C8CDF0EE444DC886B5BC67B56CD11694D74D0E5E047718CD0311A5E5ED9B8`
- 说明：同一篇论文同时描述 BoT-SORT 与 BoT-SORT-ReID；两种配置均已完成运行验证。当前ReID结果仍需人工审阅，不据无Ground Truth的运行统计判断身份准确率。

### ByteTrack

- 论文：ByteTrack: Multi-Object Tracking by Associating Every Detection Box
- HyperAI：[中文论文页](https://hyper.ai/cn/papers/2110.06864)
- arXiv：2110.06864v3
- 本地文件：[ByteTrack_2110.06864.pdf](ByteTrack_2110.06864.pdf)
- SHA-256：`772E647095359C8F0DB537B04DD41C48E77C17EDF83A6D17F7E22DADAC0261AD`

### Deep OC-SORT

- 论文：Deep OC-SORT: Multi-Pedestrian Tracking by Adaptive Re-Identification
- arXiv：[2302.11813](https://arxiv.org/abs/2302.11813)
- 说明：普通 Deep OC-SORT 与 Deep OC-SORT + ReID 配置均已完成完整视频运行验证。ReID 运行记录了实际 CUDA ONNX Runtime provider；无 Ground Truth 时不据运行统计判断身份准确率。本地论文 PDF 尚未归档。

### TrackTrack

- 论文：Focusing on Tracks for Online Multi-Object Tracking（CVPR 2025）
- 说明：普通 TrackTrack 与 TrackTrack + ReID 配置均已完成完整视频运行验证。ReID 运行记录了实际 CUDA ONNX Runtime provider；无 Ground Truth 时不据运行统计判断身份准确率。当前统一实验接口使用相同的检测后结果，不接入可选的 Predictor 内部松散 NMS 恢复钩子。本地论文 PDF 尚未归档。
