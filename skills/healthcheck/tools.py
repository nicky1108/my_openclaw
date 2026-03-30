"""
skills/healthcheck/tools.py — 系统健康检查工具

检查系统资源、服务状态等健康指标。
"""

import asyncio
import json
import logging
import os
import platform
import shutil
import subprocess
from datetime import datetime

logger = logging.getLogger(__name__)


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def health_check_handler(params: dict) -> dict:
    """执行全面健康检查"""
    results = {
        "timestamp": datetime.now().isoformat(),
        "platform": platform.system(),
        "platform_version": platform.version(),
        "python_version": platform.python_version(),
        "checks": {}
    }
    
    issues = []
    
    # 1. 磁盘检查
    try:
        disk = shutil.disk_usage("/")
        disk_percent = (disk.used / disk.total) * 100
        results["checks"]["disk"] = {
            "total_gb": round(disk.total / (1024**3), 1),
            "used_gb": round(disk.used / (1024**3), 1),
            "free_gb": round(disk.free / (1024**3), 1),
            "used_percent": round(disk_percent, 1),
            "status": "warning" if disk_percent > 90 else "ok"
        }
        if disk_percent > 90:
            issues.append(f"磁盘使用率过高: {disk_percent:.1f}%")
    except Exception as e:
        results["checks"]["disk"] = {"status": "error", "message": str(e)}
        issues.append(f"磁盘检查失败: {e}")
    
    # 2. 内存检查
    try:
        if platform.system() == "Darwin":
            # macOS
            proc = await asyncio.create_subprocess_exec(
                "vm_stat", " | head -10",
                shell=True,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await proc.communicate()
            # 简化处理
            proc2 = await asyncio.create_subprocess_exec(
                "sysctl", "-n", "hw.memsize",
                stdout=asyncio.subprocess.PIPE
            )
            stdout2, _ = await proc2.communicate()
            total_mem = int(stdout2.decode().strip()) / (1024**3)
            
            proc3 = await asyncio.create_subprocess_exec(
                "psutil", "--mempercent",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            # 如果没有 psutil，使用替代方法
            results["checks"]["memory"] = {
                "total_gb": round(total_mem, 1),
                "status": "ok",
                "note": "详细内存信息需要 psutil"
            }
        else:
            # Linux
            with open("/proc/meminfo", "r") as f:
                meminfo = f.read()
            mem_total = int([l for l in meminfo.split("\n") if "MemTotal" in l][0].split()[1]) / (1024**2)
            mem_available = int([l for l in meminfo.split("\n") if "MemAvailable" in l][0].split()[1]) / (1024**2)
            mem_used_percent = ((mem_total - mem_available) / mem_total) * 100
            
            results["checks"]["memory"] = {
                "total_gb": round(mem_total, 1),
                "available_gb": round(mem_available, 1),
                "used_percent": round(mem_used_percent, 1),
                "status": "warning" if mem_used_percent > 90 else "ok"
            }
            if mem_used_percent > 90:
                issues.append(f"内存使用率过高: {mem_used_percent:.1f}%")
    except Exception as e:
        results["checks"]["memory"] = {"status": "error", "message": str(e)}
    
    # 3. CPU 检查
    try:
        cpu_count = os.cpu_count() or 1
        load_avg = os.getloadavg() if hasattr(os, "getloadavg") else (0, 0, 0)
        cpu_load = (load_avg[0] / cpu_count) * 100
        
        results["checks"]["cpu"] = {
            "cores": cpu_count,
            "load_avg_1m": round(load_avg[0], 2),
            "load_avg_5m": round(load_avg[1], 2),
            "load_avg_15m": round(load_avg[2], 2),
            "load_percent": round(cpu_load, 1),
            "status": "warning" if cpu_load > 80 else "ok"
        }
        if cpu_load > 80:
            issues.append(f"CPU 负载过高: {cpu_load:.1f}%")
    except Exception as e:
        results["checks"]["cpu"] = {"status": "error", "message": str(e)}
    
    # 4. 网络检查
    try:
        # 尝试 ping 一个公共 DNS
        proc = await asyncio.create_subprocess_exec(
            "ping", "-c", "1", "-W", "2", "8.8.8.8",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL
        )
        await proc.wait()
        network_ok = proc.returncode == 0
        
        results["checks"]["network"] = {
            "internet": "ok" if network_ok else "error",
            "status": "ok" if network_ok else "error"
        }
        if not network_ok:
            issues.append("网络连接异常")
    except Exception as e:
        results["checks"]["network"] = {"status": "error", "message": str(e)}
    
    # 5. 服务检查（检查 my_openclaw 服务）
    try:
        import httpx
        async with httpx.AsyncClient(timeout=5) as client:
            try:
                r = await client.get("http://localhost:8765/")
                results["checks"]["my_openclaw"] = {
                    "status": "ok",
                    "response_code": r.status_code
                }
            except:
                results["checks"]["my_openclaw"] = {
                    "status": "not_running",
                    "note": "服务未运行或端口非 8765"
                }
    except Exception as e:
        results["checks"]["my_openclaw"] = {"status": "unknown", "message": str(e)}
    
    # 总结
    results["summary"] = {
        "total_checks": len(results["checks"]),
        "issues_count": len(issues),
        "issues": issues,
        "overall_status": "healthy" if len(issues) == 0 else "warning"
    }
    
    return {"success": True, "data": results}


async def system_status_handler(params: dict) -> dict:
    """获取系统资源状态"""
    status = {
        "timestamp": datetime.now().isoformat(),
        "platform": {
            "system": platform.system(),
            "node": platform.node(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "processor": platform.processor(),
        },
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
        },
        "resources": {}
    }
    
    # CPU
    cpu_count = os.cpu_count() or 1
    load_avg = os.getloadavg() if hasattr(os, "getloadavg") else (0, 0, 0)
    status["resources"]["cpu"] = {
        "cores": cpu_count,
        "load_avg": list(load_avg),
    }
    
    # 磁盘
    try:
        disk = shutil.disk_usage("/")
        status["resources"]["disk"] = {
            "total_gb": round(disk.total / (1024**3), 1),
            "used_gb": round(disk.used / (1024**3), 1),
            "free_gb": round(disk.free / (1024**3), 1),
        }
    except Exception as e:
        status["resources"]["disk"] = {"error": str(e)}
    
    # 进程信息
    status["process"] = {
        "pid": os.getpid(),
        "cwd": os.getcwd(),
    }
    
    return {"success": True, "data": status}


async def service_status_handler(params: dict) -> dict:
    """检查服务运行状态"""
    service_name = params.get("service", "my_openclaw")
    port = params.get("port", 8765)
    
    result = {
        "service": service_name,
        "port": port,
        "status": "unknown",
        "checks": []
    }
    
    # 检查端口是否被监听
    try:
        proc = await asyncio.create_subprocess_exec(
            "lsof", "-i", f":{port}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, _ = await proc.communicate()
        
        if stdout:
            result["checks"].append({"name": "port_listening", "status": "ok"})
            result["status"] = "running"
        else:
            result["checks"].append({"name": "port_listening", "status": "not_listening"})
            result["status"] = "not_running"
    except Exception as e:
        result["checks"].append({"name": "port_listening", "status": "error", "message": str(e)})
    
    # 尝试 HTTP 健康检查
    try:
        import httpx
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"http://localhost:{port}/")
            result["checks"].append({
                "name": "http_response",
                "status": "ok",
                "code": r.status_code
            })
            result["http_code"] = r.status_code
    except Exception as e:
        result["checks"].append({
            "name": "http_response",
            "status": "error",
            "message": str(e)
        })
    
    return {"success": True, "data": result}


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "health_check": health_check_handler,
    "system_status": system_status_handler,
    "service_status": service_status_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "health_check",
        "description": "执行全面的系统健康检查，包括磁盘、内存、CPU、网络、服务等。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "system_status",
        "description": "获取系统资源状态，包括平台信息、CPU、磁盘等。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "service_status",
        "description": "检查指定服务的运行状态。",
        "parameters": {
            "properties": {
                "service": {"type": "string", "description": "服务名称（默认 my_openclaw）"},
                "port": {"type": "integer", "description": "端口号（默认 8765）"}
            },
            "required": []
        }
    },
]
