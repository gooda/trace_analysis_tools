#!/usr/bin/env python3
"""
文件验证工具模块

负责trace文件的验证、完整性检查等
"""

import shutil
import time
from pathlib import Path
from typing import Optional

from ..core.constants import Constants


class FileValidator:
    """文件验证器"""
    
    def __init__(self):
        pass
    
    def validate_trace_file(self, trace_path: Path, timeout: int = Constants.DEFAULT_TIMEOUT) -> bool:
        """验证trace文件是否生成完毕且有效"""
        print(f"🔍 验证trace文件: {trace_path}")
        
        start_time = time.time()
        while time.time() - start_time < timeout:
            if not trace_path.exists():
                time.sleep(1)
                continue
            
            # 使用常量检查trace目录结构
            if self._check_trace_structure(trace_path):
                # 检查文件是否还在写入中
                if self._is_file_stable(trace_path):
                    print(f"✅ Trace文件验证成功: {trace_path}")
                    return True
            
            time.sleep(1)
        
        print(f"⚠️ Trace文件验证超时或失败: {trace_path}")
        return False
    
    def _check_trace_structure(self, trace_path: Path) -> bool:
        """检查trace文件结构是否完整"""
        # 检查必需文件
        for req_file in Constants.REQUIRED_TRACE_FILES:
            if not (trace_path / req_file).exists():
                return False
        
        # 检查必需目录
        for req_dir in Constants.REQUIRED_TRACE_DIRS:
            if not (trace_path / req_dir).exists():
                return False
        
        return True
    
    def _is_file_stable(self, trace_path: Path, check_interval: int = 2) -> bool:
        """检查文件是否稳定（不再变化）"""
        try:
            initial_size = sum(f.stat().st_size for f in trace_path.rglob('*') if f.is_file())
            time.sleep(check_interval)
            final_size = sum(f.stat().st_size for f in trace_path.rglob('*') if f.is_file())
            return initial_size == final_size
        except Exception as e:
            print(f"⚠️ 文件稳定性检查失败: {e}")
            return False
    
    def handle_existing_output(self, output_path_obj: Path) -> bool:
        """处理已存在的输出文件"""
        if not output_path_obj.exists():
            return True
            
        response = input(f"⚠️ 输出文件 {output_path_obj} 已存在，是否覆盖? (y/N): ")
        if response.lower() != 'y':
            print("❌ 操作已取消")
            return False
        
        # 删除现有文件/目录
        try:
            if output_path_obj.is_dir():
                shutil.rmtree(output_path_obj)
            else:
                output_path_obj.unlink()
            return True
        except Exception as e:
            print(f"❌ 删除现有文件失败: {e}")
            return False


class TempFileManager:
    """临时文件管理器"""
    
    def __init__(self):
        pass
    
    def cleanup_temp_files(self, temp_dir: Path, success: bool = True, 
                          keep_temp: bool = False, force_cleanup: bool = False) -> None:
        """清理临时文件
        
        Args:
            temp_dir: 临时目录路径
            success: 分析是否成功，失败时根据配置决定是否保留文件
            keep_temp: 是否保留临时文件（命令行参数）
            force_cleanup: 是否强制清理（命令行参数）
        """
        if not temp_dir.exists():
            return
        
        # 命令行参数优先级最高
        if keep_temp:
            print(f"💡 根据命令行参数保留临时文件: {temp_dir}")
            return
            
        if force_cleanup:
            print(f"🧹 根据命令行参数强制清理临时文件")
        else:
            # 如果分析失败且配置为保留临时文件，则不清理
            if not success and Constants.KEEP_TEMP_ON_ERROR:
                print(f"⚠️ 分析失败，保留临时文件用于调试: {temp_dir}")
                return
                
            # 如果配置为不自动清理，则跳过
            if not Constants.AUTO_CLEANUP_TEMP_FILES:
                print(f"💡 临时文件保留在: {temp_dir}")
                return
            
        try:
            # 统计要删除的文件
            xml_files = list(temp_dir.glob('*.xml'))
            total_size = sum(f.stat().st_size for f in xml_files if f.is_file())
            
            print(f"🧹 清理临时文件: {len(xml_files)} 个文件, {total_size / 1024 / 1024:.1f}MB")
            
            # 删除临时目录
            shutil.rmtree(temp_dir)
            print(f"✅ 临时目录已清理: {temp_dir}")
            
        except Exception as e:
            print(f"⚠️ 清理临时目录失败: {e}")
    
    def should_cleanup_temp_files(self) -> bool:
        """检查是否应该清理临时文件"""
        return Constants.AUTO_CLEANUP_TEMP_FILES
