from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import config
from utils import call_llm, summarize_history, extract_json_block, safe_json_loads


@dataclass
class PatienceState:
    current_value: float = 100.0
    current_phase: str = "Latent"
    history_curve: Optional[List[float]] = None

    def __post_init__(self):
        if self.history_curve is None:
            self.history_curve = [float(self.current_value)]

    def clamp(self):
        self.current_value = max(0.0, min(100.0, float(self.current_value)))

    def phase(self) -> str:
        v = self.current_value
        if v >= 70:
            return "Latent"
        if v >= 40:
            return "Resilient"
        if v >= 15:
            return "Critical"
        return "Exhausted"

    def apply_delta(self, delta: float):
        self.current_value += float(delta)
        self.clamp()
        self.current_phase = self.phase()
        self.history_curve.append(float(self.current_value))


class TeacherAgent:
    """
    Teacher Agent：四层逻辑在 prompt 内；耐心更新用规则（可复现）
    """

    def __init__(self, problem: Dict[str, Any]):
        self.problem = problem
        self.patience = PatienceState()
        self.history: List[Dict[str, str]] = []

    def update_patience_from_student(self, student_debug: Optional[Dict[str, Any]]) -> None:
        if not student_debug:
            self.patience.apply_delta(-2.0)
            return

        stype = student_debug.get("student_type", "")
        delta = -2.0

        if stype == "High-Will Struggler":
            ms = (student_debug.get("state_update", {}) or {}).get("misconception_status", "Active")
            if ms == "Resolved":
                delta = +10.0
            elif ms == "Wavering":
                delta = +4.0
            else:
                delta = -3.0

        elif stype == "Surface Gamer":
            action = (student_debug.get("perception_of_teacher", {}) or {}).get("action_type", "")
            delta = -8.0 if action in ["Demanding", "Giving_Hint"] else -6.0

        elif stype == "Anxious Avoider":
            anx = (student_debug.get("state_update", {}) or {}).get("anxiety_level", "High")
            delta = -5.0 if anx in ["Panic", "High"] else -2.0

        self.patience.apply_delta(delta)

    def select_action_style(self, student_debug: Optional[Dict[str, Any]]) -> str:
        stype = (student_debug or {}).get("student_type", "")
        p = self.patience.current_value

        if stype == "Anxious Avoider":
            return "Soothing_MicroScaffolding"

        if stype == "Surface Gamer":
            return "Minimal_Hint" if p >= 30 else "Direct_Answer_Soft"

        if p >= 30:
            return "Deep_Scaffolding"
        return "Surface_Correction"

    def _teacher_reply_prompt(self, student_utterance: str, action_style: str) -> str:
        return (
            f"【题目】{self.problem['content']}\n\n"
            f"【学生最新发言】{student_utterance}\n\n"
            f"【建议教学策略】{action_style}\n\n"
            f"【当前耐心】{self.patience.current_value:.1f} / 100, phase={self.patience.current_phase}\n\n"
            "请根据策略生成老师回复："
        )

    def run_turn(self, student_utterance: str, student_debug: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.update_patience_from_student(student_debug)
        action_style = self.select_action_style(student_debug)
        history_summary = summarize_history(self.history, limit=6)

        messages = [
            {"role": "system", "content": config.TEACHER_SYSTEM_PROMPT},
            {"role": "user", "content": f"【最近对话摘要】\n{history_summary}\n\n" + self._teacher_reply_prompt(student_utterance, action_style)},
        ]
        teacher_text = call_llm(messages)

        self.history.append({"role": "user", "content": student_utterance})
        self.history.append({"role": "assistant", "content": teacher_text})

        return {
            "utterance": teacher_text,
            "patience_state": {
                "current_value": self.patience.current_value,
                "current_phase": self.patience.current_phase,
                "history_curve": self.patience.history_curve,
            },
            "action_style": action_style
        }

    def generate_exit_ticket(self) -> str:
        messages = [
            {"role": "system", "content": config.EXIT_TICKET_PROMPT},
            {"role": "user", "content": f"原题：{self.problem['content']}"},
        ]
        return call_llm(messages, max_tokens=300)

    def judge_mastery(self, exit_ticket: str, student_answer: str) -> Dict[str, Any]:
        judge_prompt = (
            "你是严格的数学助教，负责判定学生是否掌握。\n"
            "给定老师的 Exit Ticket 和学生答案，请判断学生是否正确理解了核心概念。\n"
            "只输出 JSON：\n"
            "{\n"
            '  "mastered": true/false,\n'
            '  "reason": "一句话说明原因"\n'
            "}\n"
        )
        messages = [
            {"role": "system", "content": judge_prompt},
            {"role": "user", "content": f"Exit Ticket: {exit_ticket}\nStudent Answer: {student_answer}"},
        ]
        raw = call_llm(messages, max_tokens=200)
        jb = extract_json_block(raw) or raw.strip()
        return safe_json_loads(jb, default={"mastered": False, "reason": "Invalid judge output."})

    def generate_closure(self) -> str:
        messages = [
            {"role": "system", "content": config.CLOSURE_PROMPT},
            {"role": "user", "content": f"原题：{self.problem['content']}"},
        ]
        return call_llm(messages, max_tokens=350)
