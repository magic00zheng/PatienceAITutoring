import json
import time
from datetime import datetime
from pathlib import Path

from colorama import init

import config
from teacher_agent import TeacherAgent
from student_agent import StudentSimulator
from utils import print_system


init(autoreset=True)


def run_simulation(student_type: str | None = None) -> dict:
    problem = config.PROBLEM

    teacher = TeacherAgent(problem=problem)
    student = StudentSimulator(student_type=student_type)

    log = {
        "meta": {
            "problem": problem,
            "student_profile": student.student_type,
            "llm_backend": config.LLM_PROVIDER,
            "model_name": config.LLM_PRESETS[config.LLM_PROVIDER]["model"],
            "start_time": datetime.now().isoformat()
        },
        "turns": []
    }

    pending_exit_ticket = False
    exit_ticket_text = None
    exit_ticket_tries = 0
    end_reason = None

    teacher_last = ""  # 开场：学生先说
    for turn_id in range(config.SIM_PARAMS["max_turns"]):
        # -------------------------
        # Student turn
        # -------------------------
        s_out = student.respond(teacher_last, problem=problem)
        s_text = s_out["utterance"]
        s_debug = s_out.get("debug")

        # -------------------------
        # 若处于闭环阶段：判定 Exit Ticket
        # -------------------------
        if pending_exit_ticket and exit_ticket_text:
            exit_ticket_tries += 1
            judge = teacher.judge_mastery(exit_ticket_text, s_text)
            mastered = bool(judge.get("mastered", False))

            if mastered:
                closure = teacher.generate_closure()
                t_pack = {
                    "utterance": closure,
                    "patience_state": {
                        "current_value": teacher.patience.current_value,
                        "current_phase": teacher.patience.current_phase,
                        "history_curve": teacher.patience.history_curve,
                    }
                }
                log["turns"].append({
                    "turn_id": turn_id,
                    "student": {"utterance": s_text, "debug": s_debug},
                    "teacher": t_pack,
                    "closure_loop": {
                        "phase": "closure",
                        "exit_ticket": exit_ticket_text,
                        "judge": judge
                    }
                })
                end_reason = "teacher_acknowledged_closure"
                break

            if exit_ticket_tries >= config.EXIT_TICKET_MAX_TRIES:
                soft_close = (
                    "我看到你这里还有一点点混淆：'half as many' 不是“在原来基础上再加一半”。\n"
                    "我们先把这个点记住：'一半那么多' = 原数量 ÷ 2。\n"
                    "今天先到这里，下次我们再用两道很短的小题巩固一下。"
                )
                t_pack = {
                    "utterance": soft_close,
                    "patience_state": {
                        "current_value": teacher.patience.current_value,
                        "current_phase": teacher.patience.current_phase,
                        "history_curve": teacher.patience.history_curve,
                    }
                }
                log["turns"].append({
                    "turn_id": turn_id,
                    "student": {"utterance": s_text, "debug": s_debug},
                    "teacher": t_pack,
                    "closure_loop": {
                        "phase": "soft_close_failed_exit_ticket",
                        "exit_ticket": exit_ticket_text,
                        "judge": judge
                    }
                })
                end_reason = "exit_ticket_failed_soft_close"
                break

            teacher_last = (
                "差一点点！你再想想：'half as many' 是“直接变成一半”，不是“增加一半”。\n"
                "再回答一遍刚才那道小题就行。"
            )
            log["turns"].append({
                "turn_id": turn_id,
                "student": {"utterance": s_text, "debug": s_debug},
                "teacher": {
                    "utterance": teacher_last,
                    "patience_state": {
                        "current_value": teacher.patience.current_value,
                        "current_phase": teacher.patience.current_phase,
                        "history_curve": teacher.patience.history_curve,
                    }
                },
                "closure_loop": {
                    "phase": "retry",
                    "exit_ticket": exit_ticket_text,
                    "judge": judge
                }
            })
            continue

        # -------------------------
        # Teacher turn（正常教学）
        # -------------------------
        t_out = teacher.run_turn(s_text, student_debug=s_debug)
        teacher_last = t_out["utterance"]

        log["turns"].append({
            "turn_id": turn_id,
            "student": {"utterance": s_text, "debug": s_debug},
            "teacher": {
                "utterance": teacher_last,
                "patience_state": t_out["patience_state"],
                "action_style": t_out.get("action_style")
            }
        })

        # -------------------------
        # 学生提出结束意图：闭环接管
        # -------------------------
        student_wants_end = False
        try:
            student_wants_end = (s_debug or {}).get("control", {}).get("should_continue") is False
        except Exception:
            student_wants_end = False

        if config.ENABLE_EXIT_TICKET and student_wants_end and not pending_exit_ticket:
            pending_exit_ticket = True
            exit_ticket_text = teacher.generate_exit_ticket()
            exit_ticket_tries = 0

            teacher_last = exit_ticket_text
            log["turns"].append({
                "turn_id": turn_id + 0.5,
                "student": {"utterance": "(student_end_intent)", "debug": {"control": {"should_continue": False}}},
                "teacher": {
                    "utterance": teacher_last,
                    "patience_state": {
                        "current_value": teacher.patience.current_value,
                        "current_phase": teacher.patience.current_phase,
                        "history_curve": teacher.patience.history_curve,
                    },
                    "action_style": "Exit_Ticket"
                },
                "closure_loop": {"phase": "exit_ticket_issued", "exit_ticket": exit_ticket_text}
            })

        # 耐心过低：软结束（你后续也可以改成“耐心触发的收尾 prompt”）
        if teacher.patience.current_value <= config.SIM_PARAMS["patience_stop_threshold"]:
            end_reason = "patience_exhausted_soft_close"
            break

        if config.SIM_PARAMS["sleep_sec"] > 0:
            time.sleep(config.SIM_PARAMS["sleep_sec"])

    log["end"] = {
        "reason": end_reason or "max_turns",
        "total_turns": len([t for t in log["turns"] if isinstance(t.get("turn_id"), int)]),
        "final_patience": {
            "current_value": teacher.patience.current_value,
            "current_phase": teacher.patience.current_phase,
            "history_curve": teacher.patience.history_curve,
        },
        "end_time": datetime.now().isoformat(),
    }
    return log


def main():
    print_system("Starting simulation (v9.3) ...", "cyan")
    student_type = config.DEFAULT_STUDENT_TYPE
    result = run_simulation(student_type=student_type)

    out_dir = Path("outputs")
    out_dir.mkdir(exist_ok=True)
    fname = out_dir / f"conversation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    fname.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print_system(f"Saved log to {fname.as_posix()}", "green")


if __name__ == "__main__":
    main()
