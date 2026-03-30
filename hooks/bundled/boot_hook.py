"""
hooks/bundled/boot_hook.py — 启动检查 Hook
Step 67 新增：在 Gateway 启动时执行 BOOT.md 检查

功能：
  1. 检查 BOOT.md 文件是否存在
  2. 验证关键配置项是否正确设置
  3. 输出启动诊断信息
  4. 记录启动时间戳

集成点：
  - 在 server.py 的 lifespan startup 阶段调用
  - 调用时机：Gateway 启动完成后，服务正式对外提供前

使用方式：
    from hooks.bundled.boot_hook import run_boot_check
    await run_boot_check()
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# 模块级 logger
_logger = logging.getLogger(__name__)

# 启动检查报告文件路径
_BOOT_REPORT_PATH = Path("data/boot_report.json")


async def run_boot_check(config_path: str = "config.json") -> Dict[str, any]:
    """
    执行完整的启动检查流程。

    参数：
        config_path: 配置文件路径，默认为 "config.json"

    返回：
        包含检查结果的字典，结构如下：
        {
            "timestamp": "ISO 时间戳",
            "checks": {
                "boot_md_exists": {"passed": bool, "message": str},
                "config_valid": {"passed": bool, "message": str},
                "required_dirs": {"passed": bool, "message": str},
                "api_keys_configured": {"passed": bool, "message": str}
            },
            "summary": {
                "total_checks": int,
                "passed_checks": int,
                "failed_checks": int,
                "overall_status": "success" | "warning" | "error"
            }
        }
    """
    _logger.info("[boot_hook] 开始执行启动检查...")
    
    # 初始化检查结果
    report = {
        "timestamp": datetime.now().isoformat(),
        "checks": {},
        "summary": {}
    }
    
    checks = report["checks"]
    
    # 1. 检查 BOOT.md 文件
    boot_md_path = Path("BOOT.md")
    if boot_md_path.exists():
        checks["boot_md_exists"] = {
            "passed": True,
            "message": f"BOOT.md 文件存在 ({boot_md_path.stat().st_size} bytes)"
        }
        _logger.debug("[boot_hook] BOOT.md 文件检查通过")
    else:
        checks["boot_md_exists"] = {
            "passed": False,
            "message": "BOOT.md 文件缺失，请创建启动说明文档"
        }
        _logger.warning("[boot_hook] BOOT.md 文件缺失")
    
    # 2. 检查配置文件有效性
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        checks["config_valid"] = {
            "passed": True,
            "message": f"配置文件 {config_path} 加载成功"
        }
        _logger.debug("[boot_hook] 配置文件检查通过")
    except FileNotFoundError:
        checks["config_valid"] = {
            "passed": False,
            "message": f"配置文件 {config_path} 未找到"
        }
        _logger.error("[boot_hook] 配置文件未找到")
    except json.JSONDecodeError as e:
        checks["config_valid"] = {
            "passed": False,
            "message": f"配置文件 JSON 格式错误: {str(e)}"
        }
        _logger.error(f"[boot_hook] 配置文件格式错误: {e}")
    except Exception as e:
        checks["config_valid"] = {
            "passed": False,
            "message": f"配置文件加载失败: {str(e)}"
        }
        _logger.error(f"[boot_hook] 配置文件加载异常: {e}")
    
    # 3. 检查必需目录
    required_dirs = ["data", "logs", "memory"]
    missing_dirs = []
    for dir_name in required_dirs:
        dir_path = Path(dir_name)
        if not dir_path.exists():
            missing_dirs.append(dir_name)
    
    if not missing_dirs:
        checks["required_dirs"] = {
            "passed": True,
            "message": f"必需目录检查通过: {', '.join(required_dirs)}"
        }
        _logger.debug("[boot_hook] 必需目录检查通过")
    else:
        checks["required_dirs"] = {
            "passed": False,
            "message": f"缺少必需目录: {', '.join(missing_dirs)}"
        }
        _logger.warning(f"[boot_hook] 缺少目录: {missing_dirs}")
    
    # 4. 检查 API Keys 配置（如果配置文件加载成功）
    if "config_valid" in checks and checks["config_valid"]["passed"]:
        try:
            api_keys_configured = False
            
            # 检查多种 API Keys 配置方式
            if "api_keys" in config and config["api_keys"]:
                api_keys_configured = True
                message = f"API Keys 已配置 ({len(config['api_keys'])} 个)"
            elif "api_keys_env" in config and config["api_keys_env"]:
                api_keys_configured = True
                message = f"API Keys 环境变量已配置 ({len(config['api_keys_env'])} 个)"
            elif "providers" in config:
                # 检查 providers 中的 API Keys
                provider_keys_count = 0
                for provider in config["providers"].values():
                    if isinstance(provider, dict) and "api_key" in provider:
                        provider_keys_count += 1
                if provider_keys_count > 0:
                    api_keys_configured = True
                    message = f"Providers API Keys 已配置 ({provider_keys_count} 个)"
            
            if api_keys_configured:
                checks["api_keys_configured"] = {
                    "passed": True,
                    "message": message
                }
                _logger.debug("[boot_hook] API Keys 配置检查通过")
            else:
                checks["api_keys_configured"] = {
                    "passed": False,
                    "message": "未检测到有效的 API Keys 配置"
                }
                _logger.warning("[boot_hook] API Keys 未配置")
                
        except Exception as e:
            checks["api_keys_configured"] = {
                "passed": False,
                "message": f"API Keys 配置检查异常: {str(e)}"
            }
            _logger.error(f"[boot_hook] API Keys 检查异常: {e}")
    
    # 5. 生成摘要统计
    total_checks = len(checks)
    passed_checks = sum(1 for check in checks.values() if check["passed"])
    failed_checks = total_checks - passed_checks
    
    # 确定整体状态
    if failed_checks == 0:
        overall_status = "success"
    elif failed_checks <= 1:
        overall_status = "warning"  
    else:
        overall_status = "error"
    
    report["summary"] = {
        "total_checks": total_checks,
        "passed_checks": passed_checks,
        "failed_checks": failed_checks,
        "overall_status": overall_status
    }
    
    # 6. 输出检查结果
    _logger.info(f"[boot_hook] 启动检查完成 - 总计: {total_checks}, 通过: {passed_checks}, 失败: {failed_checks}")
    _logger.info(f"[boot_hook] 整体状态: {overall_status.upper()}")
    
    # 7. 保存检查报告
    try:
        # 确保 data 目录存在
        Path("data").mkdir(exist_ok=True)
        
        with open(_BOOT_REPORT_PATH, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        _logger.debug(f"[boot_hook] 检查报告已保存到 {_BOOT_REPORT_PATH}")
    except Exception as e:
        _logger.error(f"[boot_hook] 保存检查报告失败: {e}")
    
    return report


def get_last_boot_report() -> Optional[Dict[str, any]]:
    """
    获取上次启动检查报告。
    
    返回：
        上次检查报告字典，如果文件不存在则返回 None
    """
    try:
        if _BOOT_REPORT_PATH.exists():
            with open(_BOOT_REPORT_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception as e:
        _logger.error(f"[boot_hook] 读取上次检查报告失败: {e}")
    return None


async def print_boot_diagnosis() -> None:
    """
    打印详细的启动诊断信息（用于调试）。
    """
    report = await run_boot_check()
    
    print("\n" + "="*60)
    print("🚀 OpenClaw 启动诊断报告")
    print("="*60)
    print(f"🕒 检查时间: {report['timestamp']}")
    print(f"📊 检查项: {report['summary']['total_checks']} 项")
    print(f"✅ 通过: {report['summary']['passed_checks']} 项")
    print(f"❌ 失败: {report['summary']['failed_checks']} 项")
    print(f"🎯 整体状态: {report['summary']['overall_status'].upper()}")
    print("-"*60)
    
    for check_name, check_result in report['checks'].items():
        status_icon = "✅" if check_result['passed'] else "❌"
        print(f"{status_icon} {check_name}: {check_result['message']}")
    
    print("="*60 + "\n")