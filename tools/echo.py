"""
tools/echo.py — echo 工具
职责：将输入原样返回，用于测试工具是否正常工作
升级（Upgrade 01）：handler 改为 async def，与 ToolRegistry.execute() 的 await 对齐
"""


async def echo_handler(args: dict, base_dir: str) -> str:
    """
    echo 工具的执行函数。

    async def：与 ToolRegistry.execute() 的 await 对齐。
    echo 本身无 IO 操作，改 async 只是为了统一签名规范，不影响性能。

    参数（来自 LLM 的 args dict）：
        message: 要回显的消息字符串

    返回：原样返回的 message 内容，或错误描述字符串
    """
    # 从 args 取 message，get() 第二个参数是默认值
    message = args.get("message", "")

    # 如果 LLM 没传 message，返回错误提示
    if not message:
        return "错误：缺少 message 参数"

    # 原样返回消息内容
    return message
