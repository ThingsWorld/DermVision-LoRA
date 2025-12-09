#!/bin/bash

# 推理脚本
llamafactory-cli export \
    --model_name_or_path Qwen/Qwen2-VL-7B-Instruct \
    --adapter_name_or_path saves/Qwen2-VL-7B-Instruct/lora/train_qwen2_vl \
    --template qwen2_vl \
    --finetuning_type lora \
    --export_dir saves/Qwen2-VL-7B-Instruct/lora/merged_model \
    --export_size 2 \
    --export_legacy_format False
