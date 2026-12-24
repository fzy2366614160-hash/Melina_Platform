"""dog_watch 训练流水线。

    extract_clips   视频 → 狗跟踪 → 2 秒狗裁剪片段（+ 检测数据集预标注帧）
    collect         实时流里有狗才录像，积累原始素材
    autolabel_vlm   大模型看关键帧给片段预标注
    label_clips     键盘快速人工标注 / 复核
    train_behavior  训练行为分类模型（3D CNN，Kinetics 预训练）
    infer_behavior  对片段 / 视频跑行为模型，导出 ONNX
    train_detector  微调 YOLO（狗 + 狗玩具等）
"""
