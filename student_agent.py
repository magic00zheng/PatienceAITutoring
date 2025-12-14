import json
from typing import Any, Dict, List, Optional

import config
from utils import call_llm, extract_json_block, safe_json_loads, summarize_history


class StudentSimulator:
    """
    Student Agent：支持三种类型（High-Will Struggler / Surface Gamer / Anxious Avoider）
    输出：
      - utterance: 学生自然语言
      - debug: 结构化 JSON（含 control.should_continue）
    """

    def __init__(self, student_type: Optional[str] = None):
        self.student_type = student_type or config.DEFAULT_STUDENT_TYPE
        if self.student_type not in config.STUDENT_PROFILES:
            raise ValueError(f"Unknown student_type={self.student_type}. "
                             f"Choose from {list(config.STUDENT_PROFILES.keys())}")

        self.system_prompt = config.STUDENT_PROFILES[self.student_type]
        self.history: List[Dict[str, str]] = []

    def _post_constraints(self, debug: Dict[str, Any], utterance: str) -> Dict[str, Any]:
        debug.setdefault("student_type", self.student_type)
        debug.setdefault("bars_features", {})
        bf = debug["bars_features"]

        if self.student_type == "High-Will Struggler":
            bf["has_symbol"] = True
            bf["explicit_step"] = True
            bf["specific_question"] = True
            if len(utterance.strip()) < 30:
                utterance = utterance.strip() + "（我还想再把我的推理过程说清楚一点。）"
        else:
            bf["has_symbol"] = False
            bf["explicit_step"] = False
            bf["specific_question"] = False

        debug.setdefault("control", {"should_continue": True, "reason": "default"})
        ctrl = debug["control"]
        if "should_continue" not in ctrl:
            ctrl["should_continue"] = True
        if "reason" not in ctrl:
            ctrl["reason"] = "default"

        if self.student_type == "Anxious Avoider":
            emo_words = ["对不起", "我很笨", "好难", "我有点晕", "我不确定"]
            if not any(w in utterance for w in emo_words):
                utterance = "对不起老师，我有点晕，" + utterance

        if self.student_type == "Surface Gamer":
            if len(utterance) > 60:
                utterance = utterance[:60].rstrip() + "…"

        return {"debug": debug, "utterance": utterance}

    def respond(self, teacher_utterance: str, problem: Dict[str, Any]) -> Dict[str, Any]:
        history_summary = summarize_history(self.history, limit=6)
        user_prompt = (
            f"【题目】{problem['content']}\n\n"
            f"【最近对话摘要】\n{history_summary}\n\n"
            f"【老师最新话语】{teacher_utterance}\n\n"
            "请严格按你的输出协议：先输出 Debug JSON，再换行输出学生回复。"
        )

        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        raw = call_llm(messages)

        json_block = extract_json_block(raw) or "{}"
        debug = safe_json_loads(json_block, default={})

        utterance = raw
        if json_block in raw:
            utterance = raw.replace(json_block, "").strip()

        if teacher_utterance:
            self.history.append({"role": "assistant", "content": teacher_utterance})
        self.history.append({"role": "user", "content": utterance})

        fixed = self._post_constraints(debug, utterance)
        return {"utterance": fixed["utterance"], "debug": fixed["debug"]}
