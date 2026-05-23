import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SOURCE = PROJECT_ROOT / "data" / "fine_tune" / "intent_samples.jsonl"
EVAL_SOURCE = PROJECT_ROOT / "data" / "evals" / "rag_eval_set.jsonl"
OUTPUT = PROJECT_ROOT / "data" / "fine_tune" / "intent_train.jsonl"

SYSTEM_PROMPT = "识别手机售后用户问题意图，输出 JSON。"

# eval 集的 intent 字段映射到微调格式的 intent/sub_intent
INTENT_SUB_MAP = {
    "故障诊断": "故障诊断",
    "政策咨询": "政策咨询",
    "维修流程": "维修流程",
    "服务中心查询": "工具调用",
    "产品使用": "产品使用",
    "模糊问题": "澄清",
    "闲聊": "闲聊",
}


def load_samples() -> list[dict]:
    rows = []
    for line in SOURCE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        rows.append({
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                item["messages"][0],
                {"role": "assistant", "content": json.dumps(item["label"], ensure_ascii=False)},
            ]
        })
    return rows


def load_eval_as_finetune() -> list[dict]:
    rows = []
    for line in EVAL_SOURCE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        raw_intent = item.get("intent", "")
        mapped_intent = INTENT_SUB_MAP.get(raw_intent, raw_intent)
        label = {"intent": mapped_intent, "sub_intent": raw_intent}
        rows.append({
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": item["query"]},
                {"role": "assistant", "content": json.dumps(label, ensure_ascii=False)},
            ]
        })
    return rows


def main() -> None:
    rows = load_samples() + load_eval_as_finetune()
    # 去重（按 user content）
    seen = set()
    deduped = []
    for row in rows:
        key = row["messages"][1]["content"]
        if key not in seen:
            seen.add(key)
            deduped.append(row)
    OUTPUT.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in deduped), encoding="utf-8")
    print(f"Wrote {len(deduped)} fine-tune samples to {OUTPUT}")


if __name__ == "__main__":
    main()


if __name__ == "__main__":
    main()
