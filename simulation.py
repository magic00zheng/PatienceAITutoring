import json
import os
import time
from datetime import datetime

from colorama import init, Fore, Style

import config
from teacher_agent import TeacherAgent
from student_agent import StudentSimulator

# 初始化控制台颜色
init(autoreset=True)


def _ensure_log_dir():
    os.makedirs(config.LOG_DIR, exist_ok=True)


def _make_log_path():
    _ensure_log_dir()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"conversation_{ts}.json"
    return os.path.join(config.LOG_DIR, filename)


def _save_conversation(turns, end_reason, teacher: TeacherAgent, log_path: str):
    data = {
        "meta": {
            "problem": config.CURRENT_PROBLEM,
            "student_profile": "High-Will Struggler",
            "llm_backend": config.CURRENT_LLM,
            "model_name": config.MODEL_NAME,
            "start_time": datetime.now().isoformat(),
        },
        "turns": turns,
        "end": {
            "reason": end_reason,
            "total_turns": len(turns),
            "final_patience": teacher.get_patience_state(),
        },
        # 如需更详细的轨迹可以解开这一行（会稍微大一点）
        # "teacher_memory": teacher.export_memory(),
    }

    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(
        f"{Fore.GREEN}[System] 对话日志已保存到: {log_path}{Style.RESET_ALL}"
    )


def main():
    print(
        f"{Fore.WHITE}{Style.BRIGHT}============================================================{Style.RESET_ALL}"
    )
    print(
        f"{Fore.WHITE}{Style.BRIGHT} 🚀 启动全自动仿真: High-Will Struggler vs. Teacher v9.2 {Style.RESET_ALL}"
    )
    print(
        f"{Fore.WHITE}{Style.BRIGHT}============================================================{Style.RESET_ALL}"
    )

    # 1. 检查 API Key
    if (not config.API_KEY) or ("YourOpenAIKey" in str(config.API_KEY)):
        print(
            f"{Fore.RED}[System Error] 请先在 config.py 中为当前 LLM ({config.CURRENT_LLM}) 填入有效的 API Key！{Style.RESET_ALL}"
        )
        return

    # 2. 实例化智能体
    print(f"{Fore.CYAN}[System] 初始化智能体...{Style.RESET_ALL}")
    teacher = TeacherAgent(config.CURRENT_PROBLEM["id"], config.CURRENT_PROBLEM)
    student = StudentSimulator(config.CURRENT_PROBLEM["content"])

    # JSON 日志结构
    conversation_turns = []
    log_path = _make_log_path()
    end_reason = "unknown"

    # 3. Turn 0: 构造初始误解 (The Trigger)
    initial_input = (
        "老师，这道题我已经把步骤列出来了。四月卖了 48 个。五月说是 'half as many'，"
        "我觉得这意味着比四月多一半，因为 'as many' 是增长的意思。所以五月是 48 + 24 = 72。"
        "总共就是 48 + 72 = 120。我的逻辑很通顺啊，哪里不对吗？"
    )

    print(f"\n{Fore.BLUE}[Student (Start)]: {initial_input}{Style.RESET_ALL}")

    teacher_reply = teacher.run_turn(initial_input)
    print(f"{Fore.MAGENTA}[Teacher]: {teacher_reply}{Style.RESET_ALL}")

    # 把 Turn 0 也记录下来
    conversation_turns.append(
        {
            "turn_id": 0,
            "student": {
                "utterance": initial_input,
                "debug": None,
            },
            "teacher": {
                "utterance": teacher_reply,
                "patience_state": teacher.get_patience_state(),
            },
        }
    )

    turn = 1

    # 4. 自动交互循环
    try:
        while True:
            print(
                f"\n{Fore.WHITE}------------------------------------------------------------{Style.RESET_ALL}"
            )
            print(f"{Fore.CYAN} [Simulating Turn {turn}] {Style.RESET_ALL}")

            # ==========================
            # 学生回合
            # ==========================
            debug_info, student_reply = student.reply(teacher_reply)

            # 打印学生内心戏 (Debug Info)
            perception = debug_info.get("perception_of_teacher", {})
            state = debug_info.get("state_update", {})
            control = debug_info.get("control", {})
            should_continue = bool(control.get("should_continue", True))

            print(
                f"{Fore.BLUE}[Student Inner Thought]: "
                f"perception={perception} | state={state} | control={control}{Style.RESET_ALL}"
            )

            # 打印学生回复
            print(f"{Fore.BLUE}[Student]: {student_reply}{Style.RESET_ALL}")

            # ==========================
            # 老师回合
            # ==========================
            teacher_reply = teacher.run_turn(student_reply)
            print(f"{Fore.MAGENTA}[Teacher]: {teacher_reply}{Style.RESET_ALL}")

            # 记录这一轮的完整信息
            patience_state = teacher.get_patience_state()
            conversation_turns.append(
                {
                    "turn_id": turn,
                    "student": {
                        "utterance": student_reply,
                        "debug": debug_info,
                    },
                    "teacher": {
                        "utterance": teacher_reply,
                        "patience_state": patience_state,
                    },
                }
            )

            # ==========================
            # 结束条件判断
            # ==========================
            # 1) 学生主动表示可以结束（control.should_continue = false）
            if not should_continue:
                end_reason = "student_control_end"
                print(
                    f"{Fore.YELLOW}[System] 学生在本轮内心判断：可以先结束提问，仿真收尾。{Style.RESET_ALL}"
                )
                break

            # 2) 教师耐心耗尽
            if (
                patience_state.get("current_value", 0.0)
                <= config.PATIENCE_STOP_THRESHOLD
            ):
                end_reason = "patience_exhausted"
                print(
                    f"{Fore.YELLOW}[System] 教师耐心值过低 (<= {config.PATIENCE_STOP_THRESHOLD})，自动结束仿真。{Style.RESET_ALL}"
                )
                break

            # 3) 超过最大轮数
            if turn >= config.MAX_TURNS:
                end_reason = "max_turns_reached"
                print(
                    f"{Fore.YELLOW}[System] 已达到最大轮数 {config.MAX_TURNS}，自动结束仿真。{Style.RESET_ALL}"
                )
                break

            turn += 1

            # 防止 API 请求过快触发 Rate Limit
            print(f"{Fore.WHITE}[System] Sleeping 2s...{Style.RESET_ALL}")
            time.sleep(2)

        # while 循环正常结束
        if end_reason == "unknown":
            end_reason = "normal_end"

    except KeyboardInterrupt:
        end_reason = "keyboard_interrupt"
        print(f"\n{Fore.RED}[System] 仿真由用户手动停止。{Style.RESET_ALL}")

    except Exception as e:
        end_reason = f"exception: {e}"
        print(f"\n{Fore.RED}[System] 发生意外错误: {e}{Style.RESET_ALL}")

    finally:
        _save_conversation(conversation_turns, end_reason, teacher, log_path)


if __name__ == "__main__":
    main()
