"""
hooks/bundled/bootstrap_files_hook.py — 上下文文件注入 Hook
Step 67 新增：自动注入 CLAUDE.md 等上下文文件到系统提示词

功能：
  1. 自动扫描并加载上下文文件（CLAUDE.md, SYSTEM.md 等）
  2. 将文件内容注入到基础系统提示词中
  3. 支持多种文件格式和优先级排序
  4. 提供灵活的配置选项

集成点：
  - 在 agent.py 的 build_base_system_prompt 方法中调用
  - 调用时机：构建系统提示词时

使用方式：
    from hooks.bundled.bootstrap_files_hook import inject_bootstrap_context
    system_prompt = await inject_bootstrap_context(base_prompt, config)
"""

import logging
from pathlib import Path
from typing import Dict, List, Optional, Set

# 模块级 logger
_logger = logging.getLogger(__name__)

# 默认上下文文件搜索顺序（按优先级降序）
DEFAULT_BOOTSTRAP_FILES = [
    "CLAUDE.md",      # 最高优先级：Claude专用说明
    "SYSTEM.md",      # 系统说明文件
    "CONTEXT.md",     # 通用上下文文件
    "BOOT.md",        # 启动说明文件
    "README.md",      # 项目说明文件
]

# 支持的文件扩展名
SUPPORTED_EXTENSIONS = {".md", ".txt", ".rst", ".adoc"}


def _find_bootstrap_files(search_paths: List[str] = None) -> List[Path]:
    """
    查找可用的上下文文件。
    
    参数：
        search_paths: 搜索路径列表，默认为当前目录
        
    返回：
        按优先级排序的文件路径列表
    """
    if search_paths is None:
        search_paths = ["."]
    
    found_files = []
    processed_names: Set[str] = set()
    
    for search_path_str in search_paths:
        search_path = Path(search_path_str)
        if not search_path.exists():
            continue
            
        # 按默认顺序查找文件
        for filename in DEFAULT_BOOTSTRAP_FILES:
            file_path = search_path / filename
            if file_path.exists() and file_path.name not in processed_names:
                found_files.append(file_path)
                processed_names.add(file_path.name)
                _logger.debug(f"[bootstrap_hook] 找到上下文文件: {file_path}")
        
        # 查找其他支持的文件（非默认文件）
        for file_path in search_path.iterdir():
            if (file_path.is_file() and 
                file_path.suffix.lower() in SUPPORTED_EXTENSIONS and
                file_path.name not in processed_names and
                file_path.name not in DEFAULT_BOOTSTRAP_FILES):
                found_files.append(file_path)
                processed_names.add(file_path.name)
                _logger.debug(f"[bootstrap_hook] 找到额外上下文文件: {file_path}")
    
    return found_files


def _read_context_file(file_path: Path) -> Optional[str]:
    """
    安全地读取上下文文件内容。
    
    参数：
        file_path: 文件路径
        
    返回：
        文件内容字符串，如果读取失败则返回 None
    """
    try:
        # 尝试不同的编码格式
        encodings = ['utf-8', 'gbk', 'gb2312', 'latin1']
        
        for encoding in encodings:
            try:
                content = file_path.read_text(encoding=encoding).strip()
                if content:
                    _logger.debug(f"[bootstrap_hook] 成功读取 {file_path.name} (编码: {encoding})")
                    return content
            except UnicodeDecodeError:
                continue
                
        _logger.warning(f"[bootstrap_hook] 无法解码文件 {file_path.name}")
        return None
        
    except Exception as e:
        _logger.error(f"[bootstrap_hook] 读取文件 {file_path.name} 失败: {e}")
        return None


def _format_context_content(content: str, file_path: Path) -> str:
    """
    格式化上下文内容，添加文件标识和分隔符。
    
    参数：
        content: 原始文件内容
        file_path: 文件路径（用于提取文件名）
        
    返回：
        格式化后的内容
    """
    filename = file_path.name
    separator = "=" * 60
    
    formatted = f"\n\n{separator}\n"
    formatted += f"📄 来源文件: {filename}\n"
    formatted += f"{separator}\n\n"
    formatted += content
    formatted += f"\n\n{separator}\n"
    
    return formatted


async def inject_bootstrap_context(
    base_system_prompt: str,
    config: Dict = None,
    search_paths: List[str] = None,
    custom_files: List[str] = None,
    exclude_files: List[str] = None
) -> str:
    """
    将上下文文件内容注入到基础系统提示词中。
    
    参数：
        base_system_prompt: 基础系统提示词
        config: 配置字典（可选）
        search_paths: 搜索路径列表，默认为 ["."]
        custom_files: 自定义文件列表（会添加到默认列表前面）
        exclude_files: 排除的文件列表
        
    返回：
        注入上下文后的完整系统提示词
    """
    if config is None:
        config = {}
    
    if search_paths is None:
        search_paths = config.get("bootstrap_search_paths", ["."])
    
    if exclude_files is None:
        exclude_files = config.get("bootstrap_exclude_files", [])
    
    _logger.info("[bootstrap_hook] 开始注入上下文文件...")
    
    # 构建最终的文件列表
    file_list = []
    
    # 1. 添加自定义文件（最高优先级）
    if custom_files:
        for filename in custom_files:
            for search_path_str in search_paths:
                file_path = Path(search_path_str) / filename
                if file_path.exists() and filename not in exclude_files:
                    file_list.append(file_path)
                    _logger.debug(f"[bootstrap_hook] 添加自定义文件: {file_path}")
    
    # 2. 查找默认文件
    default_files = _find_bootstrap_files(search_paths)
    for file_path in default_files:
        filename = file_path.name
        if filename not in exclude_files and file_path not in file_list:
            file_list.append(file_path)
    
    if not file_list:
        _logger.info("[bootstrap_hook] 未找到可注入的上下文文件")
        return base_system_prompt
    
    # 开始注入过程
    injected_content = base_system_prompt
    
    successful_injections = 0
    failed_injections = 0
    
    for file_path in file_list:
        try:
            # 读取文件内容
            content = _read_context_file(file_path)
            if not content:
                failed_injections += 1
                continue
            
            # 格式化内容
            formatted_content = _format_context_content(content, file_path)
            
            # 注入到系统提示词末尾
            injected_content += formatted_content
            successful_injections += 1
            
            _logger.info(f"[bootstrap_hook] 成功注入文件: {file_path.name} ({len(content)} 字符)")
            
        except Exception as e:
            _logger.error(f"[bootstrap_hook] 注入文件 {file_path.name} 失败: {e}")
            failed_injections += 1
    
    # 输出统计信息
    _logger.info(
        f"[bootstrap_hook] 上下文注入完成 - "
        f"总计: {len(file_list)}, 成功: {successful_injections}, 失败: {failed_injections}"
    )
    
    return injected_content


def get_available_bootstrap_files(search_paths: List[str] = None) -> List[Dict[str, any]]:
    """
    获取所有可用的上下文文件信息（用于诊断和配置）。
    
    参数：
        search_paths: 搜索路径列表
        
    返回：
        文件信息列表，每个元素包含文件路径、大小、修改时间等信息
    """
    if search_paths is None:
        search_paths = ["."]
    
    files = _find_bootstrap_files(search_paths)
    file_info_list = []
    
    for file_path in files:
        try:
            stat = file_path.stat()
            file_info = {
                "name": file_path.name,
                "path": str(file_path.absolute()),
                "size_bytes": stat.st_size,
                "modified_time": stat.st_mtime,
                "is_default": file_path.name in DEFAULT_BOOTSTRAP_FILES
            }
            file_info_list.append(file_info)
        except Exception as e:
            _logger.warning(f"[bootstrap_hook] 获取文件信息失败 {file_path}: {e}")
    
    return file_info_list


async def validate_bootstrap_setup(config: Dict = None) -> Dict[str, any]:
    """
    验证上下文文件注入配置的有效性。
    
    参数：
        config: 配置字典
        
    返回：
        验证结果字典
    """
    if config is None:
        config = {}
    
    search_paths = config.get("bootstrap_search_paths", ["."])
    custom_files = config.get("bootstrap_custom_files", [])
    exclude_files = config.get("bootstrap_exclude_files", [])
    
    validation_result = {
        "valid_search_paths": [],
        "invalid_search_paths": [],
        "found_custom_files": [],
        "missing_custom_files": [],
        "excluded_files": exclude_files,
        "total_available_files": 0
    }
    
    # 验证搜索路径
    for path_str in search_paths:
        path = Path(path_str)
        if path.exists() and path.is_dir():
            validation_result["valid_search_paths"].append(path_str)
        else:
            validation_result["invalid_search_paths"].append(path_str)
    
    # 验证自定义文件
    for filename in custom_files:
        found = False
        for search_path_str in search_paths:
            file_path = Path(search_path_str) / filename
            if file_path.exists():
                validation_result["found_custom_files"].append(filename)
                found = True
                break
        if not found:
            validation_result["missing_custom_files"].append(filename)
    
    # 统计可用文件总数
    available_files = get_available_bootstrap_files(search_paths)
    validation_result["total_available_files"] = len(available_files)
    
    return validation_result