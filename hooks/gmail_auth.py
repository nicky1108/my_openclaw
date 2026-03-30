# hooks/gmail_auth.py
# Gmail OAuth 2.0 认证模块
# Step 70 新增：封装 Google OAuth 2.0 授权流程 + token 自动续期
#
# 职责：
#   1. setup_oauth()       — 引导用户一次性完成浏览器授权，保存 token
#   2. get_credentials()   — 获取有效 credentials（expired 时自动 refresh）
#   3. get_access_token()  — 返回当前 access_token 字符串（供 aiohttp 请求头使用）

import json                          # JSON 序列化，用于读写 token 文件
import logging                       # 标准日志，记录 token 刷新等关键操作
from pathlib import Path             # 路径对象，比 os.path 更简洁

logger = logging.getLogger(__name__)  # 本模块专属 logger，方便按模块级别过滤日志

# token 文件路径：存放在用户家目录下，避免与项目代码混在一起
# 使用 ~/.my_openclaw/ 而非项目目录，防止 token 被意外提交到 git
TOKEN_PATH = Path.home() / ".my_openclaw" / "gmail_token.json"

# credentials.json 默认搜索路径（Google Cloud Console 下载的 OAuth 客户端凭据）
CREDENTIALS_DEFAULT = Path("credentials.json")

# Gmail API 所需的 OAuth scopes（权限范围）
# 按最小权限原则：只申请功能所需的 scope，减少授权风险
GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",   # 读取邮件（轮询需要）
    "https://www.googleapis.com/auth/gmail.send",        # 发送邮件（Agent 回复时可用）
    "https://www.googleapis.com/auth/gmail.modify",      # 修改邮件状态（如标记已读、归档）
]


def setup_oauth(credentials_path: str = None) -> None:
    """
    引导用户完成 Gmail OAuth 2.0 授权（交互式，只需运行一次）。
    
    流程：
      1. 检查 credentials.json 是否存在（Google Cloud Console 下载的客户端 ID）
      2. 打开浏览器让用户授权
      3. 授权成功后把 token 保存到 ~/.my_openclaw/gmail_token.json
    
    之后每次调用 get_credentials() 会自动用 refresh_token 续期，
    无需再次打开浏览器。
    
    参数：
        credentials_path: 自定义 credentials.json 路径（默认当前目录）
    """
    # 确定 credentials 文件路径（优先使用用户传入的路径）
    creds_file = Path(credentials_path or CREDENTIALS_DEFAULT)

    # 检查 credentials.json 是否存在，不存在时给出详细指引
    if not creds_file.exists():
        # 打印操作指引，降低用户配置门槛
        print(f"\n[Gmail] credentials.json 不存在（查找路径: {creds_file}）")
        print("\n请按以下步骤操作：")
        print("1. 访问 https://console.cloud.google.com/")
        print("2. 创建项目 → 启用 Gmail API")
        print("3. 创建凭据 → OAuth 2.0 客户端 ID → 桌面应用")
        print("4. 下载 JSON 文件，保存为 credentials.json（与项目同目录）")
        raise FileNotFoundError(f"credentials.json 不存在: {creds_file}")

    try:
        # InstalledAppFlow 是 Google 官方库提供的桌面应用 OAuth 2.0 流程
        # 适合需要本地运行的工具（非 Web 服务器），会在本地启动临时 HTTP 服务器接收回调
        from google_auth_oauthlib.flow import InstalledAppFlow

        print("\n[Gmail] 正在打开浏览器完成 Gmail 授权...")
        # from_client_secrets_file：从 credentials.json 读取 client_id/client_secret
        # GMAIL_SCOPES：告知 Google 本应用需要哪些权限
        flow = InstalledAppFlow.from_client_secrets_file(
            str(creds_file),
            GMAIL_SCOPES,
        )

        # run_local_server：在本地启动临时 HTTP 服务器，port=0 表示自动选择可用端口
        # 授权完成后 Google 会重定向到 localhost:<port>，flow 自动读取 code 换取 token
        creds = flow.run_local_server(port=0, open_browser=True)

        # 确保 token 存储目录存在（首次运行时可能不存在）
        TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)

        # 把 credentials 序列化为 JSON 写入文件
        # creds.to_json() 会包含 access_token、refresh_token、expiry 等所有字段
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

        print(f"[Gmail] 授权成功！Token 保存到：{TOKEN_PATH}")

    except ImportError:
        # 依赖缺失时给出明确的安装命令，而不是让用户猜错误原因
        raise ImportError("请先安装：pip3 install google-auth-oauthlib")


def get_credentials():
    """
    获取有效的 Google credentials 对象（自动处理 token 续期）。
    
    逻辑：
      1. 读取 TOKEN_PATH 的 token 文件
      2. 若 access_token 已过期且有 refresh_token → 自动刷新
      3. 刷新成功后把新 token 写回文件（保持持久化）
    
    返回：
        google.oauth2.credentials.Credentials 对象
    
    异常：
        RuntimeError — token 文件不存在（尚未授权）
    """
    # token 文件不存在说明用户从未授权，给出明确的操作提示
    if not TOKEN_PATH.exists():
        raise RuntimeError(
            "Gmail 未授权，请先运行：\n"
            "  python3 cli.py hooks gmail setup\n"
            f"（token 路径：{TOKEN_PATH}）"
        )

    # 延迟导入：只在实际调用时才引入 google 库，避免未安装时影响整个模块导入
    from google.oauth2.credentials import Credentials      # OAuth2 凭据对象
    from google.auth.transport.requests import Request     # 用于发起 token 刷新 HTTP 请求

    # 从文件恢复 credentials（包含 access_token、refresh_token、expiry 等）
    creds = Credentials.from_authorized_user_file(
        str(TOKEN_PATH),
        GMAIL_SCOPES,    # 传入 scopes 用于验证 token 的权限范围是否匹配
    )

    # 检查 access_token 是否过期，过期时自动用 refresh_token 换取新 token
    # creds.expired：根据 token 的 expiry 字段判断是否已过期
    # creds.refresh_token：只有首次授权时会颁发，刷新时不重新颁发
    if creds.expired and creds.refresh_token:
        logger.info("[Gmail] access_token 已过期，正在自动刷新...")
        # Request() 创建一个标准 HTTP 请求对象，用于向 Google 发起 token 刷新请求
        creds.refresh(Request())
        # 刷新成功后立即写回文件，保证下次启动也能复用新 token
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        logger.info("[Gmail] token 刷新成功，已写回文件")

    return creds  # 返回有效的 credentials 对象（调用方用于构造 Authorization 头）


async def get_access_token() -> str:
    """
    获取当前有效的 access_token 字符串。
    
    GmailWatcher 在每次 HTTP 请求前调用此函数，确保使用的 token 始终有效。
    为 async 是因为调用方是异步代码，虽然 get_credentials() 本身是同步的，
    但异步包装保持了调用风格的一致性，未来可无缝替换为真正的异步刷新实现。
    
    返回：
        str — Bearer token 字符串，直接放入 Authorization 请求头
    """
    # get_credentials() 内部会自动处理 token 续期，此处无需额外判断
    creds = get_credentials()
    return creds.token  # .token 属性即为 access_token 字符串
