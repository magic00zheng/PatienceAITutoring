import json
import re

import config
from utils import call_llm


class StudentSimulator:
    def __init__(self, problem_content: str):
        """
        初始化学生模拟器
        :param problem_content: 题目内容 (如 GSM8K Q1)
        """
        self.problem_content = problem_content

    def reply(self, teacher_input: str):
        """
        核心交互函数：接收老师的话 -> 心理推演 -> 生成回复
        :param teacher_input: 老师上一轮的回复
        :return: (debug_json, response_text) 元组
        """

        # 1. 动态构建 User Prompt
        user_prompt = f"""
Current Problem Context: {self.problem_content}
Teacher said: "{teacher_input}"

Task:
1. 先根据你在 System Prompt 中的“高意愿受挫者”画像和 Dynamic Reaction Engine，
   更新自己的认知/情绪/误解状态，并输出 Debug JSON（放在 ```json ... ``` 代码块中）。
2. 然后给出你会对老师说的中文自然语言回复。
"""

        # 2. 调用 LLM（学生端 System Prompt）
        response_text = call_llm(
            config.STUDENT_SYSTEM_PROMPT, user_prompt, json_mode=False
        )

        # 3. 解析结果：分离 Debug JSON 和自然语言正文
        debug_json = {}
        content = response_text or ""

        # 优先寻找 ```json ... ``` 代码块
        match = re.search(r"```json(.*?)```", response_text, re.DOTALL)
        if match:
            json_str = match.group(1).strip()
            try:
                debug_json = json.loads(json_str)
                # 从总回复中移除 JSON 部分，剩下的是给老师看的自然语言
                content = response_text.replace(match.group(0), "").strip()
            except json.JSONDecodeError:
                # 如果 JSON 坏了，就退化为“全文都是自然语言”，debug_json 保持空
                pass

        # 把 control 字段做个兜底（避免 KeyError）
        control = debug_json.get("control", {})
        if "should_continue" not in control:
            control["should_continue"] = True
        debug_json["control"] = control

        return debug_json, content
