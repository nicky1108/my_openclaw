"""
core/group_chat.py — 群聊感知模块

Step 62：为 Agent 添加群聊感知能力
- 检测消息是否 @机器人
- 去掉 @ 前缀
- 把群聊历史注入 System Prompt，让 LLM 理解群聊背景
"""

import re                                  # 正则表达式，用于 @ 前缀匹配和清理
import logging                             # 日志模块

logger = logging.getLogger(__name__)       # 获取当前模块的 logger


def is_mention(message: str, bot_name: str) -> bool:
    """
    检测消息是否包含 @机器人。
    
    支持：@小助手、@小助手 、@小助手\\n 等多种格式。
    
    参数：
        message: 原始消息文本
        bot_name: 机器人在群里的名字
    
    返回：
        True 表示消息中包含 @机器人，False 表示没有
    """
    # 清除零宽字符（群聊消息中常见，可能导致匹配失败）
    clean = message.replace('\u200b', '').replace('\ufeff', '')
    
    # 构造多种 @ 格式（后面可能跟空格、换行、tab 或直接结束）
    patterns = [
        f'@{bot_name}',       # @小助手（后面直接结束）
        f'@{bot_name} ',      # @小助手 （后面有空格）
        f'@{bot_name}\n',     # @小助手（后面是换行）
        f'@{bot_name}\t',     # @小助手（后面是 tab）
    ]
    # 任意一个格式匹配即返回 True
    return any(p in clean for p in patterns)


def strip_mention(message: str, bot_name: str) -> str:
    """
    去掉消息里的 @机器人 前缀。
    
    例如："@小助手 帮我查一下" → "帮我查一下"
    
    参数：
        message: 原始消息文本
        bot_name: 机器人在群里的名字
    
    返回：
        去掉 @前缀 后的消息内容
    """
    # 构造正则模式：@ + 机器人名 + 可选空白字符
    pattern = rf'@{re.escape(bot_name)}\s*'
    # 替换掉第一个匹配的 @ 前缀，并去除首尾空白
    return re.sub(pattern, '', message, count=1).strip()


def build_group_chat_context(messages: list[dict]) -> str:
    """
    把群聊消息列表格式化为 System Prompt 可注入的上下文段落。
    
    messages 格式：
        [{"sender": "张三", "time": "10:05", "content": "今天开会几点？"}]
    
    返回格式：
        [群聊背景]
        张三（10:05）：今天开会几点？
        李四（10:06）：下午 3 点
    
    参数：
        messages: 群聊消息列表，每条消息包含 sender、time、content 字段
    
    返回：
        格式化的群聊上下文字符串，可直接注入 System Prompt
    """
    if not messages:
        return ""                           # 无消息时返回空字符串
    
    # 最多取最近 10 条消息（避免注入太多 token）
    recent = messages[-10:]
    
    lines = ["[群聊背景]"]                  # 标题行
    for msg in recent:
        sender = msg.get("sender", "未知")   # 发送者名字，默认"未知"
        time_str = msg.get("time", "")       # 时间字符串，可能为空
        content = msg.get("content", "").strip()  # 消息内容
        if time_str:
            lines.append(f"{sender}（{time_str}）：{content}")  # 带时间格式
        else:
            lines.append(f"{sender}：{content}")                # 不带时间格式
    
    return "\n".join(lines)                 # 用换行符拼接所有行
