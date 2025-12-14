
import json
from copy import deepcopy

from colorama import Fore, Style
import config
from utils import call_llm, format_history


class TeacherAgent:
    def __init__(self, problem_id, problem_meta):
        """
        初始化教师智能体 & Memory v9.2 结构
        """
        self.problem_id = problem_id

        # === Memory v9.2 初始化 ===
        self.memory = {
            "problem_meta": problem_meta,  # 题目信息
            "patience_state": {
                "current_value": 100.0,        # 初始满血
                "current_phase": "Latent",
                "history_curve": [100.0],      # 记录曲线用于复盘
            },
            "snapshots": [],                   # Layer 1 的感知记录（每轮一条）
            "interactions": [],                # 完整的对话流水账（Student/Teacher）
        }

    # ----------------------------------------------------------------------
    # 公开接口：单轮 Teacher 处理
    # ----------------------------------------------------------------------
    def run_turn(self, user_input: str) -> str:
        """
        执行一轮完整的 4 层架构处理流程
        Pipeline: Layer 1 -> Layer 2 -> (Logic Update) -> Layer 3 -> (Math Calc) -> Layer 4
        """
        print(f"\n{Fore.CYAN}--- [Teacher Pipeline Start] ---{Style.RESET_ALL}")

        # ==================================================================
        # Layer 1: 感知层 (Perception) - 分析 BARS + 认知 & 情绪
        # ==================================================================
        l1_prompt = (
            config.TEACHER_PROMPTS["LAYER1"]
            .replace("{{user_input}}", user_input)
            .replace("{{problem_content}}", self.memory["problem_meta"]["content"])
        )

        l1_out = call_llm(l1_prompt, "Analyze Effort", json_mode=True)
        if not l1_out:
            l1_out = {
                "effort_score": 0,
                "effort_features": {},
                "cognitive_level": "L1",
                "emotion_state": "Neutral",
            }

        snapshot = {
            "turn": len(self.memory["snapshots"]) + 1,
            "effort": l1_out.get("effort_score", 0),
            "effort_features": l1_out.get("effort_features", {}),
            "cognitive_level": l1_out.get("cognitive_level", "L1"),
            "emotion_state": l1_out.get("emotion_state", "Neutral"),
            "stuck_counter": self._get_stuck_counter(),  # 先读旧值，Layer 2 跑完再更新
        }
        self.memory["snapshots"].append(snapshot)

        print(
            f"{Fore.GREEN}[Layer 1] Effort={snapshot['effort']} "
            f"| Cog={snapshot['cognitive_level']} | Emo={snapshot['emotion_state']} "
            f"| Features={snapshot['effort_features']}{Style.RESET_ALL}"
        )

        # ==================================================================
        # Layer 2: 诊断层 (Diagnosis) - 判断错误类型
        # ==================================================================
        history_str = format_history(self.memory["interactions"])

        l2_prompt = (
            config.TEACHER_PROMPTS["LAYER2"]
            .replace("{{history_summary}}", history_str)
            .replace("{{user_input}}", user_input)
            .replace("{{layer1_output}}", json.dumps(l1_out, ensure_ascii=False))
        )

        l2_out = call_llm(l2_prompt, "Diagnose State", json_mode=True)
        if not l2_out:
            l2_out = {
                "diagnosis": {
                    "report_text": "Fallback diagnosis.",
                    "tags": {"type": "New Topic", "root_cause": "None"},
                }
            }

        diag = l2_out["diagnosis"]
        diag_tags = diag.get("tags", {})
        diag_type = diag_tags.get("type", "New Topic")
        root_cause = diag_tags.get("root_cause", "None")

        print(
            f"{Fore.GREEN}[Layer 2] Diagnosis: type={diag_type}, "
            f"root_cause={root_cause}{Style.RESET_ALL}"
        )

        # 更新 Stuck Counter
        self._update_stuck_counter_logic(diag_type)

        # 把更新后的 stuck_counter 写回 snapshot
        self.memory["snapshots"][-1]["stuck_counter"] = self._get_stuck_counter()

        # ==================================================================
        # Layer 3: 决策层 (Decision) - 计算耐心 & 制定策略
        # ==================================================================
        p_val = self.memory["patience_state"]["current_value"]
        phase = self._get_phase(p_val)
        effort = snapshot["effort"]

        l3_prompt = (
            config.TEACHER_PROMPTS["LAYER3"]
            .replace("{{patience_value}}", str(p_val))
            .replace("{{current_phase}}", phase)
            .replace("{{layer2_report_text}}", diag.get("report_text", ""))
            .replace("{{effort_score}}", str(effort))
        )

        l3_out = call_llm(l3_prompt, "Decide Strategy", json_mode=True)
        if not l3_out:
            l3_out = {
                "strategy_directive": {
                    "type": "Fallback",
                    "action_prompt": "请用温和语气简单解释一下可能的误解点。",
                    "tone_prompt": "Neutral",
                }
            }

        directive = l3_out["strategy_directive"]
        print(
            f"{Fore.YELLOW}[Layer 3] Strategy type={directive.get('type')} "
            f"| Phase={phase}{Style.RESET_ALL}"
        )

        # 耐心消耗 / 恢复
        delta = self._calculate_delta(diag_type, effort)
        old_patience = p_val
        new_patience = max(0.0, min(100.0, old_patience + delta))
        self.memory["patience_state"]["current_value"] = new_patience
        self.memory["patience_state"]["current_phase"] = self._get_phase(new_patience)
        self.memory["patience_state"]["history_curve"].append(new_patience)

        sign = "+" if delta >= 0 else "-"
        print(
            f"{Fore.RED}          Patience: {old_patience:.1f} {sign}{abs(delta):.1f} "
            f"→ {new_patience:.1f}{Style.RESET_ALL}"
        )

        # ==================================================================
        # Layer 4: 行动层 (Action) - 生成回复
        # ==================================================================
        l4_prompt = (
            config.TEACHER_PROMPTS["LAYER4"]
            .replace("{{user_input}}", user_input)
            .replace("{{action_prompt}}", directive.get("action_prompt", ""))
            .replace("{{tone_prompt}}", directive.get("tone_prompt", "Neutral"))
        )

        final_response = call_llm(l4_prompt, "Generate Response", json_mode=False)

        # 记录交互历史（供下一轮 diagnosis 使用）
        self.memory["interactions"].append({"role": "user", "content": user_input})
        self.memory["interactions"].append(
            {"role": "assistant", "content": final_response}
        )

        return final_response

    # ----------------------------------------------------------------------
    # 公开接口：导出状态，给 simulation.py 写 JSON 日志用
    # ----------------------------------------------------------------------
    def get_patience_state(self):
        """浅拷贝一份耐心状态，方便序列化"""
        return deepcopy(self.memory["patience_state"])

    def export_memory(self):
        """导出完整 Memory（如需在 JSON 里保存教师内部轨迹）"""
        return deepcopy(self.memory)

    # ----------------------------------------------------------------------
    # 内部逻辑方法 (The Logic Glue)
    # ----------------------------------------------------------------------
    def _get_stuck_counter(self) -> int:
        """安全读取当前的 Stuck Counter"""
        if not self.memory["snapshots"]:
            return 0
        return self.memory["snapshots"][-1].get("stuck_counter", 0)

    def _update_stuck_counter_logic(self, diag_type: str):
        """
        状态机逻辑：
        - Looping / Passive / New Error -> 计数器 +1
        - Progress / New Topic -> 计数器归零
        """
        if not self.memory["snapshots"]:
            return

        idx = len(self.memory["snapshots"]) - 1
        prev = 0
        if idx > 0:
            prev = self.memory["snapshots"][idx - 1].get("stuck_counter", 0)

        if diag_type in ["Looping", "New Error", "Passive"]:
            new_count = prev + 1
        elif diag_type in ["Progress", "New Topic"]:
            new_count = 0
        else:
            new_count = prev

        self.memory["snapshots"][idx]["stuck_counter"] = new_count

    def _calculate_delta(self, diag_type: str, effort: int) -> float:
        """
        耐心变化公式（ΔPatience）：
        - 负值表示“扣血”，正值表示“恢复/奖励”。
        - 结合文档中的 Route A / Route B 思路：
          * 进步/配合时适度回血；
          * 一直循环、不投入时大幅扣血。
        """
        # 基础轻微衰减
        base = -1.0

        # 错误类型影响
        if diag_type == "Looping":
            # 一直兜圈子，很伤
            error = -15.0
        elif diag_type == "New Error":
            error = -6.0
        elif diag_type == "Passive":
            error = -8.0
        elif diag_type == "Progress":
            # 真正进步时给奖励
            # effort 越高，奖励越多（鼓励高意愿学生）
            reward = 4.0 + effort * 1.2  # 大约 +4 ~ +10
            return base + reward
        elif diag_type == "New Topic":
            # 新话题/重新开始，略微恢复
            return +2.0
        else:
            error = 0.0

        # Effort 越低，摩擦越大
        effort = max(0, min(5, effort))
        friction = (5 - effort) * 1.8  # Effort=5 -> 0, Effort=0 -> 9

        return base + error - friction

    def _get_phase(self, p: float) -> str:
        """根据耐心值判断阶段"""
        if p >= 60:
            return "Latent"
        if p >= 20:
            return "Resilient"
        return "Critical"
