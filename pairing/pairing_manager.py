# pairing/pairing_manager.py
# Pairing 配对管理：新设备通过 6 位配对码授权，token 持久化
# Step 71 新增：实现设备安全接入机制
#
# 配对流程：
#   1. 设备发起 POST /pairing/request → 服务端生成 6 位配对码，显示在终端
#   2. 用户在设备端输入配对码 POST /pairing/confirm → 返回 access_token
#   3. 后续所有请求携带 Bearer token → auth_middleware 验证
#   4. Token 持久化到 data/paired_devices.json，服务重启后已配对设备仍可用
#
# 安全设计：
#   - 配对码 3 分钟后自动过期，防止泄露后被滥用
#   - Token 使用 secrets.token_urlsafe(32)，256 位熵，不可暴力穷举
#   - 过期的 pending 请求在每次 initiate 时自动清理，避免内存泄漏

import json                          # JSON 序列化，用于持久化已配对设备列表
import secrets                       # 密码学安全的随机数生成器，用于配对码和 token
import time                          # 时间戳，用于配对码过期判断和设备创建时间记录
import logging                       # 标准日志模块
from dataclasses import dataclass    # 数据类装饰器，简化结构体定义
from pathlib import Path             # 路径对象
from typing import Optional          # 类型注解

logger = logging.getLogger(__name__)  # 本模块专属 logger

# 配对码有效期（秒）：3 分钟
# 足够用户从终端看到码并在设备端输入，同时限制暴露窗口
PAIRING_TIMEOUT_SECONDS = 180

# 已配对设备持久化文件路径
# 存放在 data/ 目录下，与 sessions.db 等数据文件同级
DEVICES_FILE = Path("data/paired_devices.json")


@dataclass
class PairingSession:
    """
    待确认的配对请求（尚未完成配对）。
    
    从 initiate_pairing() 创建，在 confirm_pairing() 中消费。
    过期后会被自动清理。
    """
    code: str           # 6 位数字配对码（如 "042857"）
    device_id: str      # 设备标识，由设备端提供（如 MAC 地址或 UUID）
    expire_at: float    # 过期时间（Unix epoch 秒），超过后配对码失效


@dataclass
class PairedDevice:
    """
    已完成配对的设备（拥有有效 token）。
    
    token 是设备的长期凭证，重启后仍然有效，直到被 revoke。
    """
    device_id: str      # 设备标识（与 PairingSession 中的一致）
    token: str          # 访问 token（secrets.token_urlsafe(32)，32 字节 = 256 位）
    created_at: float   # 配对完成时间（Unix epoch 秒）


class PairingManager:
    """
    管理设备配对和 token 验证。
    
    数据结构：
      _pending:  dict[code → PairingSession]  — 等待确认的配对请求
      _devices:  dict[token → PairedDevice]   — 已完成配对的设备
    
    线程安全：
      基于 asyncio 单线程调用，无需加锁。
      _pending 和 _devices 只在主线程的同步方法中读写。
    """

    def __init__(self):
        # 待确认的配对请求：code → PairingSession
        # 配对码是 key，因为 confirm 时用户提供的是 code
        self._pending: dict[str, PairingSession] = {}
        # 已配对设备：token → PairedDevice
        # token 是 key，因为 verify_token 时验证的是 token
        self._devices: dict[str, PairedDevice] = {}
        # 从文件恢复已配对设备（服务重启时保持设备授权不丢失）
        self._load_devices()

    def initiate_pairing(self, device_id: str) -> str:
        """
        设备发起配对请求：生成 6 位配对码，显示在终端。
        
        每次调用前会清理过期的 pending 请求，防止内存无限增长。
        配对码保证在当前 pending 中唯一（虽然 6 位数字空间足够大，碰撞概率极低）。
        
        参数：
            device_id: 设备标识（由设备端提供，用于在终端展示和持久化记录）
        
        返回：
            str — 6 位配对码字符串（如 "042857"）
        """
        now = time.time()  # 当前时间戳

        # 清理所有已过期的 pending 请求（防止旧请求占用内存和配对码空间）
        expired_codes = [
            code for code, s in self._pending.items()
            if s.expire_at < now  # 过期时间早于当前时间 → 已过期
        ]
        for code in expired_codes:
            del self._pending[code]  # 从 pending 中移除过期请求

        # 生成 6 位不重复配对码
        # secrets.randbelow 使用密码学安全的随机源（/dev/urandom）
        # zfill(6) 补前导零，确保始终为 6 位（如 42 → "000042"）
        while True:
            code = str(secrets.randbelow(1_000_000)).zfill(6)
            if code not in self._pending:
                break  # 确保不与现有 pending 请求的配对码重复

        # 创建 PairingSession 并存入 pending 表
        self._pending[code] = PairingSession(
            code=code,                              # 配对码
            device_id=device_id,                    # 设备标识
            expire_at=now + PAIRING_TIMEOUT_SECONDS,  # 3 分钟后过期
        )

        # 在服务端终端醒目显示配对信息（用户需要在终端看到配对码）
        # 使用分隔线和缩进让信息在日志中易于辨认
        print(f"\n{'='*40}")
        print(f"  新设备请求配对")
        print(f"   设备 ID：{device_id[:24]}...")     # 截断展示，避免过长
        print(f"   配对码：  {code}")                  # 6 位数字码
        print(f"   有效期：  3 分钟")
        print(f"{'='*40}\n")

        logger.info(f"[Pairing] 新配对请求: device={device_id[:16]}... code={code}")

        return code  # 返回配对码（API 响应不暴露此值，只在终端显示）

    def confirm_pairing(self, code: str) -> Optional[str]:
        """
        用户在设备端输入配对码，完成配对。
        
        验证配对码有效性和时效性，成功则生成 access_token 并持久化。
        
        参数：
            code: 用户输入的 6 位配对码
        
        返回：
            str  — 成功时返回 access_token
            None — 配对码无效或已过期时返回 None
        """
        # 查找配对码对应的 pending session
        session = self._pending.get(code)

        if not session:
            # 配对码不存在：可能从未生成，或已被使用/清理
            logger.warning(f"[Pairing] 无效的配对码: {code}")
            return None

        if time.time() > session.expire_at:
            # 配对码已超过有效期，拒绝配对并清理 pending
            del self._pending[code]
            logger.warning(f"[Pairing] 配对码已过期: {code}")
            return None

        # 生成 access_token（32 字节 = 256 位熵，URL-safe base64 编码）
        # token_urlsafe 使用 secrets 模块的密码学安全随机源
        token = secrets.token_urlsafe(32)

        # 创建已配对设备记录
        device = PairedDevice(
            device_id=session.device_id,  # 从 pending session 中取设备 ID
            token=token,                  # 新生成的 access_token
            created_at=time.time(),       # 配对完成时间
        )

        # 注册到已配对设备表，并从 pending 中移除（配对码只能使用一次）
        self._devices[token] = device     # token 为 key，verify_token 时查找用
        del self._pending[code]           # 消费掉 pending 请求，防止重复配对

        # 持久化到文件（重启后仍可使用已配对设备的 token）
        self._save_devices()

        print(f"  设备 {session.device_id[:16]}... 配对成功")
        logger.info(f"[Pairing] 设备配对成功: {session.device_id[:16]}...")

        return token  # 返回 access_token 给设备端

    def verify_token(self, token: str) -> bool:
        """
        验证 access_token 是否属于已配对设备。
        
        由 auth_middleware 在每次 HTTP 请求时调用。
        O(1) 哈希表查找，不影响请求延迟。
        
        参数：
            token: 请求头中的 Bearer token
        
        返回：
            True  — token 有效（设备已配对）
            False — token 无效或为空
        """
        # 空 token 直接返回 False（防止 "" in self._devices 意外匹配）
        return bool(token) and token in self._devices

    def revoke_device(self, token: str) -> None:
        """
        撤销设备授权（使其 token 失效）。
        
        适用场景：设备丢失、泄露 token、不再信任某设备。
        撤销后立即持久化，确保重启后也不会恢复该设备的授权。
        
        参数：
            token: 要撤销的设备 access_token
        """
        if token in self._devices:
            device = self._devices.pop(token)  # 从已配对表中移除
            self._save_devices()               # 持久化更新后的设备列表
            logger.info(f"[Pairing] 撤销设备: {device.device_id[:16]}...")

    def list_devices(self) -> list:
        """
        列出所有已配对设备的摘要信息。
        
        脱敏处理：device_id 和 token 只显示前几位，防止在 API 响应中泄露完整凭据。
        
        返回：
            设备信息列表，每项包含 device_id（截断）、token_prefix、paired_at
        """
        return [
            {
                "device_id": d.device_id[:24] + "...",          # 截断设备 ID
                "token_prefix": d.token[:8] + "...",            # 只展示 token 前 8 位
                "paired_at": time.strftime(                     # 格式化配对时间
                    "%Y-%m-%d %H:%M",
                    time.localtime(d.created_at),
                ),
            }
            for d in self._devices.values()  # 遍历所有已配对设备
        ]

    def _save_devices(self) -> None:
        """
        持久化已配对设备到 JSON 文件。
        
        文件格式：{ token: { device_id, created_at } }
        token 作为 key，加载时直接用作 _devices 的 key，保持一致。
        """
        # 确保 data/ 目录存在（首次保存时可能不存在）
        DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)

        # 序列化：只保存 device_id 和 created_at，token 本身是 key 无需重复存储
        data = {
            token: {
                "device_id": d.device_id,       # 完整设备 ID
                "created_at": d.created_at,     # 配对时间戳
            }
            for token, d in self._devices.items()
        }

        # 写入文件（indent=2 方便人工查看和调试）
        DEVICES_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _load_devices(self) -> None:
        """
        从文件加载已配对设备（服务重启时恢复授权状态）。
        
        加载失败时不抛异常（降级为空列表），避免影响服务启动。
        """
        if not DEVICES_FILE.exists():
            return  # 文件不存在 = 首次启动，无需加载

        try:
            # 读取 JSON 文件并反序列化
            data = json.loads(DEVICES_FILE.read_text(encoding="utf-8"))

            for token, d in data.items():
                # 重建 PairedDevice 对象（从文件恢复）
                self._devices[token] = PairedDevice(
                    device_id=d["device_id"],            # 设备标识
                    token=token,                         # token 即为 dict 的 key
                    created_at=d.get("created_at", 0),   # 兼容旧格式（无 created_at 字段）
                )

            logger.info(f"[Pairing] 已加载 {len(self._devices)} 个配对设备")

        except Exception as e:
            # 文件损坏或格式错误时只记录错误，不影响服务启动
            logger.error(f"[Pairing] 加载配对设备失败: {e}")


# ── 全局单例 ──────────────────────────────────────────────────────────────
# 使用模块级单例模式：首次调用 get_pairing_manager() 时创建，后续复用
# 为什么不用类变量？→ 延迟初始化，避免模块 import 时就读取文件
_manager: Optional[PairingManager] = None


def get_pairing_manager() -> PairingManager:
    """
    获取 PairingManager 全局单例。
    
    首次调用时创建实例（触发 _load_devices 从文件恢复），
    后续调用返回同一实例。
    """
    global _manager
    if _manager is None:
        _manager = PairingManager()  # 首次创建，内部会自动加载持久化的设备列表
    return _manager
