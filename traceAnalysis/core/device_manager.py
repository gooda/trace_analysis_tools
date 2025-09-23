#!/usr/bin/env python3
"""
设备管理模块

负责iOS设备的发现、列举和管理
"""

import subprocess
from typing import List, Dict, Optional, Tuple
from .constants import Constants


class DeviceManager:
    """设备管理器"""
    
    def __init__(self):
        pass
    
    def run_cmd(self, cmd: List[str], timeout: Optional[int] = None, capture_output: bool = True) -> Tuple[int, str, str]:
        """执行命令并返回结果"""
        timeout = timeout or Constants.DEFAULT_TIMEOUT
        try:
            if capture_output:
                proc = subprocess.run(
                    cmd, 
                    capture_output=True, 
                    text=True, 
                    timeout=timeout,
                    encoding='utf-8', 
                    errors='ignore'
                )
                return proc.returncode, proc.stdout, proc.stderr
            else:
                proc = subprocess.run(cmd, timeout=timeout)
                return proc.returncode, "", ""
        except subprocess.TimeoutExpired:
            return -1, "", "Command timeout"
        except Exception as e:
            return -1, "", str(e)
    
    def list_devices(self) -> List[Dict[str, str]]:
        """列出可用的iOS设备"""
        print("🔍 正在查找可用的iOS设备...")
        
        code, out, err = self.run_cmd(["xcrun", "xctrace", "list", "devices"])
        if code != 0:
            print(f"❌ 获取设备列表失败: {err}")
            return []
        
        devices = []
        lines = out.strip().split('\n')
        current_section = ""
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
            
            # 跟踪当前部分
            if line.startswith('== ') and line.endswith(' =='):
                current_section = line.replace('==', '').strip()
                continue
            
            # 解析设备信息
            # 格式1: "Device Name (Version) (Device ID)" - 真实设备
            # 格式2: "Device Name (Device ID)" - Mac或无版本设备
            if '(' in line and ')' in line:
                try:
                    # 找到最后一个括号对，通常包含设备ID
                    last_paren_start = line.rfind('(')
                    last_paren_end = line.rfind(')')
                    
                    if last_paren_start != -1 and last_paren_end != -1:
                        device_id = line[last_paren_start+1:last_paren_end].strip()
                        name_and_version = line[:last_paren_start].strip()
                        
                        # 尝试提取版本信息（如果存在第二个括号）
                        version = "Unknown"
                        name = name_and_version
                        
                        if '(' in name_and_version and ')' in name_and_version:
                            # 有版本信息
                            version_start = name_and_version.rfind('(')
                            version_end = name_and_version.rfind(')')
                            if version_start != -1 and version_end != -1:
                                version = name_and_version[version_start+1:version_end].strip()
                                name = name_and_version[:version_start].strip()
                        
                        devices.append({
                            'name': name,
                            'version': version,
                            'device_id': device_id,
                            'full_name': line,
                            'section': current_section
                        })
                except Exception as e:
                    # 如果解析失败，至少保存原始行
                    devices.append({
                        'name': line,
                        'version': 'Unknown',
                        'device_id': line,
                        'full_name': line,
                        'section': current_section
                    })
        
        return devices
    
    def list_templates(self) -> List[str]:
        """列出可用的trace模板"""
        print("🔍 正在查找可用的trace模板...")
        
        code, out, err = self.run_cmd(["xcrun", "xctrace", "list", "templates"])
        if code != 0:
            print(f"❌ 获取模板列表失败: {err}")
            return []
        
        templates = []
        lines = out.strip().split('\n')
        
        for line in lines:
            line = line.strip()
            if not line or line.startswith('=='):
                continue
            templates.append(line)
        
        return templates
