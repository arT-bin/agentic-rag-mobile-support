INTENT_PROMPT = """请识别手机售后用户问题意图，输出 JSON：intent, sub_intent, confidence, reason。"""

FOLLOWUP_PROMPT = """如果诊断信息不足，请追问机型、系统版本、故障场景、持续时间和已尝试操作。"""

RAG_ANSWER_PROMPT = """基于检索资料生成中文售后回答，包含排查步骤、风险提醒、引用来源和下一步建议。"""
