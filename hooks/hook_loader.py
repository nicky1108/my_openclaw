"""
hooks/hook_loader.py — Hook 加载器和管理器
Step 67 新增：集中管理所有内置 Hook 的加载和注册

功能：
  1. 统一加载所有内置 Hook
  2. 提供灵活的配置选项
  3. 支持动态启用/禁用特定 Hook
  4. 集成启动检查和上下文注入功能

使用方式：
    from hooks.hook_loader import load_bundled_hooks
    await load_bundled_hooks(config)
"""

import logging
from typing import Dict, Optional

# 模块级 logger
_logger = logging.getLogger(__name__)


async def load_bundled_hooks(config: Optional[Dict] = None) -> Dict[str, any]:
    """
    加载所有内置 Hook 包并注册到系统中。
    
    参数：
        config: 配置字典，可包含各个 Hook 的启用开关
        
    返回：
        加载结果报告
    """
    if config is None:
        config = {}
    
    # 从配置中读取启用开关
    hook_config = config.get("hooks", {}).get("bundled", {})
    
    results = {
        "boot_hook": {"enabled": False, "loaded": False, "error": None},
        "bootstrap_files_hook": {"enabled": False, "loaded": False, "error": None},
        "session_memory_hook": {"enabled": False, "loaded": False, "error": None},
        "summary": {"total": 3, "enabled": 0, "loaded": 0, "errors": 0}
    }
    
    # ── 1. 加载 Boot Hook ────────────────────────────────────────────────────
    boot_enabled = hook_config.get("boot_hook", {}).get("enabled", True)
    results["boot_hook"]["enabled"] = boot_enabled
    
    if boot_enabled:
        try:
            from hooks.bundled.boot_hook import run_boot_check
            boot_report = await run_boot_check()
            results["boot_hook"]["loaded"] = True
            results["boot_hook"]["report"] = boot_report
            _logger.info(f"[HookLoader] Boot Hook 加载成功: {boot_report['summary']['overall_status']}")
        except Exception as e:
            results["boot_hook"]["error"] = str(e)
            _logger.error(f"[HookLoader] Boot Hook 加载失败: {e}")
    
    # ── 2. 加载 Bootstrap Files Hook ─────────────────────────────────────────
    bootstrap_enabled = hook_config.get("bootstrap_files_hook", {}).get("enabled", True)
    results["bootstrap_files_hook"]["enabled"] = bootstrap_enabled
    
    if bootstrap_enabled:
        try:
            # Bootstrap Files Hook 主要在 build_base_system_prompt 中调用
            # 这里只是确认模块可以导入
            from hooks.bundled.bootstrap_files_hook import inject_bootstrap_context
            results["bootstrap_files_hook"]["loaded"] = True
            _logger.info("[HookLoader] Bootstrap Files Hook 加载成功")
        except Exception as e:
            results["bootstrap_files_hook"]["error"] = str(e)
            _logger.error(f"[HookLoader] Bootstrap Files Hook 加载失败: {e}")
    
    # ── 3. 加载 Session Memory Hook ──────────────────────────────────────────
    session_memory_enabled = hook_config.get("session_memory_hook", {}).get("enabled", True)
    results["session_memory_hook"]["enabled"] = session_memory_enabled
    
    if session_memory_enabled:
        try:
            from hooks.bundled.session_memory_hook import (
                session_created_handler,
                agent_finished_handler,
                session_ended_handler
            )
            from core.hooks import hook_registry, HookEvent
            
            # 注册事件处理器
            hook_registry.register(HookEvent.SESSION_CREATED, session_created_handler)
            hook_registry.register(HookEvent.AGENT_FINISHED, agent_finished_handler)
            hook_registry.register(HookEvent.SESSION_ENDED, session_ended_handler)
            
            results["session_memory_hook"]["loaded"] = True
            _logger.info("[HookLoader] Session Memory Hook 加载并注册成功")
        except Exception as e:
            results["session_memory_hook"]["error"] = str(e)
            _logger.error(f"[HookLoader] Session Memory Hook 加载失败: {e}")
    
    # ── 生成汇总统计 ─────────────────────────────────────────────────────────
    for hook_name, result in results.items():
        if hook_name == "summary":
            continue
        if result["enabled"]:
            results["summary"]["enabled"] += 1
        if result["loaded"]:
            results["summary"]["loaded"] += 1
        if result["error"]:
            results["summary"]["errors"] += 1
    
    overall_status = "success"
    if results["summary"]["errors"] > 0:
        if results["summary"]["errors"] == results["summary"]["enabled"]:
            overall_status = "error"
        else:
            overall_status = "partial"
    
    results["summary"]["status"] = overall_status
    
    _logger.info(
        f"[HookLoader] Hook 加载完成 - 总计: {results['summary']['total']}, "
        f"启用: {results['summary']['enabled']}, 成功: {results['summary']['loaded']}, "
        f"失败: {results['summary']['errors']}, 状态: {overall_status}"
    )
    
    return results


def get_hook_status() -> Dict[str, any]:
    """
    获取当前所有 Hook 的状态信息。
    
    返回：
        包含各 Hook 状态的字典
    """
    try:
        from core.hooks import hook_registry
        registered_hooks = hook_registry.list_handlers()
        
        return {
            "registered_events": registered_hooks,
            "total_registered_hooks": sum(len(hooks) for hooks in registered_hooks.values())
        }
    except Exception as e:
        _logger.error(f"[HookLoader] 获取 Hook 状态失败: {e}")
        return {"error": str(e)}


async def run_startup_diagnostics() -> Dict[str, any]:
    """
    运行启动诊断，检查所有 Hook 的健康状态。
    
    返回：
        诊断报告
    """
    diagnostics = {
        "timestamp": __import__('datetime').datetime.now().isoformat(),
        "hook_status": get_hook_status(),
        "boot_check": None,
        "bootstrap_validation": None
    }
    
    try:
        # 运行启动检查
        from hooks.bundled.boot_hook import run_boot_check
        diagnostics["boot_check"] = await run_boot_check()
    except Exception as e:
        diagnostics["boot_check"] = {"error": str(e)}
        _logger.error(f"[HookLoader] 启动诊断 - Boot 检查失败: {e}")
    
    try:
        # 验证上下文文件配置
        from hooks.bundled.bootstrap_files_hook import validate_bootstrap_setup
        diagnostics["bootstrap_validation"] = await validate_bootstrap_setup()
    except Exception as e:
        diagnostics["bootstrap_validation"] = {"error": str(e)}
        _logger.error(f"[HookLoader] 启动诊断 - Bootstrap 验证失败: {e}")
    
    return diagnostics