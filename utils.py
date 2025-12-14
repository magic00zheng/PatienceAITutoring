import json
import re
from openai import OpenAI
from colorama import Fore, Style
import config  # 导入配置文件

# ==============================================================================
# 1. 初始化 OpenAI 客户端
# ==============================================================================
client = None

# 检查 config.py 中是否填入了真实的 Key
def _has_real_key() -> bool:
    """
    判断当前 API_KEY 是否是真实的，而不是占位符。
    规则：
    - 不能为空
    - 不包含 'YourOpenAIKey' 这个占位字符串
    """
    return bool(config.API_KEY) and ("YourOpenAIKey" not in config.API_KEY)

# 检查 config.py 中是否填入了真实的 Key
if _has_real_key():
    client = OpenAI(api_key=config.API_KEY, base_url=config.BASE_URL)
else:
    print(
        f"{Fore.YELLOW}[System] Warning: API Key not configured for LLM '{config.CURRENT_LLM}'. "
        f"Agents will fail to respond until you set a real key in config.py.{Style.RESET_ALL}"
    )


# ==============================================================================
# 2. 通用 LLM 调用函数 (包含 JSON 清洗逻辑)
# ==============================================================================
def call_llm(system_prompt, user_prompt, json_mode=False):
    """
    统一的 LLM 接口。
    :param system_prompt: 系统提示词 (来自 config.py)
    :param user_prompt: 用户输入或动态构建的 Context
    :param json_mode: True 表示强制尝试解析 JSON，False 返回纯文本
    """
    # 1. 安全检查
    if not client:
        print(f"{Fore.RED}[Error] 无法调用 LLM：未配置 API Key。{Style.RESET_ALL}")
        return {} if json_mode else "[System Error: No API Key]"

    try:
        # 2. 发起请求
        response = client.chat.completions.create(
            model=config.MODEL_NAME,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.7  # 保持一定的创造性，但不过分发散
        )
        content = response.choices[0].message.content

        # 3. 如果需要 JSON 格式
        if json_mode:
            # 3.1 清洗 Markdown 标记 (例如 ```json ... ```)
            content = re.sub(r"```json\s*", "", content)
            content = re.sub(r"```", "", content)

            # 3.2 深度清洗：尝试提取第一个 { ... } 结构，防止 LLM 在 JSON 前后废话
            json_match = re.search(r"\{.*\}", content, re.DOTALL)
            if json_match:
                content = json_match.group(0)

            # 3.3 解析
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                print(f"{Fore.RED}[Warn] JSON 解析失败。LLM 返回原始内容:\n{content[:100]}...{Style.RESET_ALL}")
                return {}  # 解析失败返回空字典，防止程序崩溃

        # 4. 如果只需要纯文本
        return content

    except Exception as e:
        print(f"{Fore.RED}[Error] LLM 网络或 API 请求异常: {e}{Style.RESET_ALL}")
        return {} if json_mode else ""


# ==============================================================================
# 3. 历史记录格式化工具
# ==============================================================================
def format_history(interactions, limit=3):
    """
    将 Memory 中的 interactions 列表转换为 LLM 易读的字符串摘要。
    :param limit: 只读取最近 N 轮对话 (控制 Token 消耗)
    """
    summary = ""
    # 取最后 limit 条记录
    recent_logs = interactions[-limit:]

    if not recent_logs:
        return "No history (New Topic)."

    for log in recent_logs:
        # 将 'user' 转为 'Student', 'assistant' 转为 'Teacher' 以便 Prompt 理解
        role = "Student" if log['role'] == 'user' else "Teacher"
        content = log['content']
        summary += f"[{role}]: {content}\n"

    return summary