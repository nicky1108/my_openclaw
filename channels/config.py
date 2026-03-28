"""
channels/config.py — 渠道配置标准 + ChannelRegistry 注册中心
Step 16：定义"接入一个渠道需要哪些信息"的标准，以及渠道类型到 Adapter 类的映射。

设计目标：
    1. 用户只需要编辑 channels.yaml，按标准格式填写渠道配置，不改任何 Python 代码就能增删渠道
    2. 新渠道开发者只需要：
        a. 实现继承 ChannelAdapter 的 Adapter 类
        b. 在类上声明 CHANNEL_TYPE（渠道类型名，如 "dingtalk"）
        c. 实现 from_config(config: ChannelConfig) 工厂方法
        d. 调用 ChannelRegistry.register() 注册进来
       完成上述 4 步，用户就能在 channels.yaml 里通过 type: dingtalk 使用这个渠道
    3. 加载流程：读 channels.yaml → 按 type 从注册中心找 Adapter 类 → from_config() 实例化

channels.yaml 标准格式：
    channels:
      - type: dingtalk         # 渠道类型，必须是已注册的类型名
        name: 我的钉钉机器人     # 渠道名称，方便日志识别（可选，默认用 type）
        enabled: true          # 是否启用，false 则跳过（可选，默认 true）
        params:                # 渠道特定参数，由各 Adapter 的 from_config() 解析
          client_id: xxx
          client_secret: xxx
"""

from dataclasses import dataclass, field   # 用 dataclass 定义数据类，省去 __init__ 样板代码
from typing import Any, Dict, Optional, Type, TYPE_CHECKING

if TYPE_CHECKING:
    from channels.base import ChannelAdapter   # 仅用于类型提示，避免循环 import


# ── ChannelConfig：单个渠道的配置数据类 ────────────────────────────────────────────

@dataclass
class ChannelConfig:
    """
    单个渠道的配置，对应 channels.yaml 里的一个 channels 列表项。

    使用 dataclass 的好处：自动生成 __init__、__repr__，代码更简洁。
    每个字段对应 channels.yaml 里同名的键。
    """
    type: str                              # 渠道类型名（必填），如 "dingtalk"、"terminal"
    params: Dict[str, Any] = field(        # 渠道特定参数字典（可选），由各 Adapter 自行解析
        default_factory=dict               # 默认空字典，不传 params 也不报错
    )
    name: Optional[str] = None             # 渠道显示名称（可选），用于日志，默认用 type
    enabled: bool = True                   # 是否启用（可选），False 则加载时跳过

    @property
    def display_name(self) -> str:
        """返回渠道的显示名称：有 name 就用 name，没有就用 type"""
        return self.name or self.type      # 短路表达式：name 非空则取 name，否则取 type

    @classmethod
    def from_dict(cls, data: dict) -> "ChannelConfig":
        """
        从字典（channels.yaml 里 parse 出来的一条记录）构造 ChannelConfig 实例。

        为什么用 classmethod 而不是直接 ChannelConfig(**data)：
            yaml 里可能有多余的键，直接 ** 展开会报 TypeError。
            这里只取我们认识的字段，其他的忽略，更健壮。
        """
        return cls(
            type=data["type"],                             # type 字段必填，缺了直接报 KeyError
            params=data.get("params", {}),                 # params 可选，默认空字典
            name=data.get("name"),                         # name 可选，默认 None
            enabled=data.get("enabled", True),             # enabled 可选，默认 True
        )


# ── ChannelRegistry：渠道类型注册中心 ───────────────────────────────────────────────

class ChannelRegistry:
    """
    渠道类型注册中心。

    维护一个字典：渠道类型名（str）→ Adapter 类（Type[ChannelAdapter]）。
    server.py 在加载 channels.yaml 时，按 type 字段从这里查找对应的 Adapter 类，
    再调用 Adapter 的 from_config() 工厂方法实例化。

    使用类变量（_registry）而不是实例变量的原因：
        注册中心是全局唯一的，不需要多个实例。用类变量 + 类方法，不用实例化就能调用。
    """

    _registry: Dict[str, Type["ChannelAdapter"]] = {}   # 类变量：类型名 → Adapter 类

    @classmethod
    def register(cls, adapter_class: Type["ChannelAdapter"]) -> Type["ChannelAdapter"]:
        """
        注册一个 Adapter 类。

        使用方式（在 Adapter 类定义之后调用）：
            ChannelRegistry.register(DingTalkAdapter)
        或者用作装饰器：
            @ChannelRegistry.register
            class DingTalkAdapter(ChannelAdapter):
                ...

        参数：
            adapter_class — 要注册的 Adapter 类，必须有 CHANNEL_TYPE 类属性

        返回：
            adapter_class 本身（支持用作装饰器，装饰器要求返回被装饰的类）

        为什么返回 adapter_class：
            用作 @ChannelRegistry.register 装饰器时，Python 要求装饰器返回被装饰的对象。
            如果不返回，类名就变成 None 了。
        """
        channel_type = getattr(adapter_class, "CHANNEL_TYPE", None)   # 读取类属性 CHANNEL_TYPE
        if not channel_type:
            raise ValueError(
                f"{adapter_class.__name__} 必须定义 CHANNEL_TYPE 类属性，"
                f"例如：CHANNEL_TYPE = 'dingtalk'"
            )
        cls._registry[channel_type] = adapter_class   # 存入注册表
        return adapter_class                           # 返回原类（支持装饰器用法）

    @classmethod
    def get(cls, channel_type: str) -> Optional[Type["ChannelAdapter"]]:
        """
        按渠道类型名查找 Adapter 类。

        返回：
            找到则返回 Adapter 类；找不到返回 None（由调用方决定如何处理）
        """
        return cls._registry.get(channel_type)        # 查不到返回 None，不抛异常

    @classmethod
    def list_types(cls) -> list:
        """返回所有已注册的渠道类型名列表（用于日志/错误提示）"""
        return list(cls._registry.keys())

    @classmethod
    def create_from_config(cls, config: ChannelConfig) -> "ChannelAdapter":
        """
        按 ChannelConfig 创建对应的 Adapter 实例。

        这是最主要的使用入口：server.py 读完 channels.yaml 后，
        对每条配置调用这个方法得到 Adapter 实例，再注册到 Gateway。

        流程：
            1. 按 config.type 从 _registry 查找 Adapter 类
            2. 调用 Adapter 类的 from_config(config) 工厂方法实例化
            3. 返回 Adapter 实例

        抛出：
            ValueError — 渠道类型未注册时（告诉用户 channels.yaml 里的 type 写错了）
        """
        adapter_class = cls.get(config.type)           # 按类型名找 Adapter 类
        if adapter_class is None:
            raise ValueError(
                f"未知的渠道类型 '{config.type}'，"
                f"已注册的类型有：{cls.list_types()}。"
                f"请检查 channels.yaml 里的 type 字段，或先注册对应的 Adapter。"
            )
        # 调用 Adapter 类的 from_config 工厂方法实例化
        # 为什么用工厂方法而不是 __init__：
        #   各渠道的 __init__ 参数不同（钉钉要 client_id/secret，Telegram 要 token）。
        #   统一用 from_config(ChannelConfig) 作为标准入口，Registry 不需要知道各渠道的参数细节。
        return adapter_class.from_config(config)


# ── 从 YAML 文件加载所有渠道配置 ────────────────────────────────────────────────────

def load_channel_configs(yaml_path: str = "channels.yaml") -> list:
    """
    从 channels.yaml 读取所有渠道配置，返回 ChannelConfig 列表。

    这是 server.py 在启动时调用的函数，把 YAML 文件转换成配置对象列表。

    参数：
        yaml_path — channels.yaml 的路径，默认在项目根目录

    返回：
        启用的渠道配置列表（enabled=False 的条目自动过滤掉）
        如果文件不存在，返回空列表（不报错，服务仍可正常启动，只是没有外部渠道）
    """
    import os
    import yaml   # PyYAML，用于解析 YAML 文件

    if not os.path.exists(yaml_path):
        # 文件不存在不是错误，说明用户还没配置渠道，直接返回空列表
        return []

    with open(yaml_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)   # safe_load 只解析基本类型，比 load 更安全（防止代码注入）

    if not data or "channels" not in data:
        return []   # 文件内容为空或没有 channels 键，返回空列表

    configs = []
    for item in data["channels"]:
        config = ChannelConfig.from_dict(item)   # 把每条 dict 转成 ChannelConfig 对象
        if config.enabled:
            configs.append(config)               # 只保留 enabled=True 的条目
        else:
            print(f"[ChannelConfig] 跳过已禁用的渠道: {config.display_name}")

    return configs


# -- 自动扫描注册（Upgrade 08 #28）-------------------------------------------------

def auto_register_adapters(channels_dir: str = "channels") -> None:
    """
    自动扫描 channels/ 目录下所有 *.py 文件，import 后含 CHANNEL_TYPE 的类自动注册。

    原理：
      1. glob 扫描 channels/*.py（跳过 __init__、base、types、config 及备份文件）
      2. 用 importlib 动态 import 每个模块
      3. 遍历模块属性，找到含 CHANNEL_TYPE 且未注册的类，调用 ChannelRegistry.register()

    好处：
      - 不再需要在 server.py 里手动 `import channels.dingtalk`
      - 新增渠道只需在 channels/ 下新建 py 文件，重启自动发现
      - 热重载时重新扫描，新增渠道无需重启即可识别
    """
    import glob                                    # 文件模式匹配（扫描 *.py 文件）
    import importlib.util                          # 动态模块加载（按文件路径 import）
    import inspect                                 # 类型检查（判断是否是类）
    import os                                      # 路径操作（提取文件名）

    # 跳过这些文件（框架文件，不是 Adapter 实现）
    _SKIP_FILES = {"__init__.py", "base.py", "types.py", "config.py"}

    py_files = glob.glob(os.path.join(channels_dir, "*.py"))  # 扫描目录下所有 .py 文件
    for py_path in py_files:
        filename = os.path.basename(py_path)       # 取文件名（不含目录前缀）
        if filename in _SKIP_FILES:
            continue                               # 跳过框架文件
        if "bak" in filename:
            continue                               # 跳过备份文件（如 dingtalk_up07bak.py）

        module_name = f"channels.{filename[:-3]}"  # 去掉 .py 后缀，构造模块名
        try:
            spec = importlib.util.spec_from_file_location(module_name, py_path)  # 按文件路径创建模块规格
            module = importlib.util.module_from_spec(spec)  # 创建空模块对象
            spec.loader.exec_module(module)        # 执行模块顶层代码（即 import 该模块）
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"[ChannelRegistry] import {py_path} 失败：{e}")
            continue                               # import 失败跳过，不影响其他模块

        # 遍历模块所有属性，找到含 CHANNEL_TYPE 的类
        for attr_name in dir(module):
            attr = getattr(module, attr_name)      # 取属性值
            if (
                inspect.isclass(attr)              # 是类
                and hasattr(attr, "CHANNEL_TYPE")  # 有 CHANNEL_TYPE 属性
                and attr.CHANNEL_TYPE              # CHANNEL_TYPE 非空
                and attr.CHANNEL_TYPE not in ChannelRegistry.list_types()  # 还未注册
            ):
                ChannelRegistry.register(attr)     # 自动注册到注册中心
                import logging
                logging.getLogger(__name__).info(
                    f"[ChannelRegistry] 自动注册：{attr.__name__} (type={attr.CHANNEL_TYPE})"
                )
