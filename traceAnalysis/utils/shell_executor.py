#!/usr/bin/env python3
"""
Shell脚本执行器模块

负责执行shell脚本，特别是analyze_trace_smart.sh脚本
"""

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional, Tuple, Callable


class ShellExecutor:
    """Shell脚本执行器"""
    
    def __init__(self):
        self.active_processes = {}
    
    def execute_smart_analysis(self, trace_path: Path, output_json: Optional[Path] = None, 
                             progress_callback: Optional[Callable[[str], None]] = None) -> Tuple[bool, str, str]:
        """
        执行 analyze_trace_smart.sh 脚本进行trace分析
        
        Args:
            trace_path: trace文件路径
            output_json: 输出JSON文件路径，如果为None则使用默认名称
            progress_callback: 进度回调函数，用于实时显示输出
            
        Returns:
            (success, stdout, stderr) 元组
        """
        # 获取脚本路径 (scripts/analyze/)
        project_root = Path(__file__).parent.parent.parent
        script_dir = project_root / "scripts" / "analyze"
        smart_script = script_dir / "analyze_trace_smart.sh"
        
        if not smart_script.exists():
            return False, "", f"找不到 analyze_trace_smart.sh 脚本: {smart_script}"
        
        # 准备命令参数
        cmd = ["bash", str(smart_script), str(trace_path)]
        if output_json:
            cmd.append(str(output_json))
        
        if progress_callback:
            progress_callback(f"🚀 启动智能分析脚本: {' '.join(cmd)}")
        
        try:
            # 启动进程，实时捕获输出
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding='utf-8',
                errors='replace',  # 用 � 替换无法解码的字符，而不是抛出异常
                bufsize=1,
                universal_newlines=True,
                cwd=str(project_root)
            )
            
            # 存储进程引用
            process_id = f"smart_analysis_{int(time.time())}"
            self.active_processes[process_id] = process
            
            # 实时读取输出
            stdout_lines = []
            stderr_lines = []
            
            def read_stdout():
                for line in iter(process.stdout.readline, ''):
                    line = line.rstrip()
                    if line:
                        stdout_lines.append(line)
                        if progress_callback:
                            progress_callback(line)
                process.stdout.close()
            
            def read_stderr():
                for line in iter(process.stderr.readline, ''):
                    line = line.rstrip()
                    if line:
                        stderr_lines.append(line)
                        if progress_callback:
                            progress_callback(f"⚠️ {line}")
                process.stderr.close()
            
            # 启动读取线程
            stdout_thread = threading.Thread(target=read_stdout)
            stderr_thread = threading.Thread(target=read_stderr)
            
            stdout_thread.start()
            stderr_thread.start()
            
            # 等待进程完成
            return_code = process.wait()
            
            # 等待读取线程完成
            stdout_thread.join()
            stderr_thread.join()
            
            # 清理进程引用
            if process_id in self.active_processes:
                del self.active_processes[process_id]
            
            # 合并输出
            stdout = '\n'.join(stdout_lines)
            stderr = '\n'.join(stderr_lines)
            
            success = return_code == 0
            
            if progress_callback:
                if success:
                    progress_callback("✅ 智能分析脚本执行完成")
                else:
                    progress_callback(f"❌ 智能分析脚本执行失败，返回码: {return_code}")
            
            return success, stdout, stderr
            
        except Exception as e:
            error_msg = f"执行智能分析脚本时出错: {e}"
            if progress_callback:
                progress_callback(f"❌ {error_msg}")
            return False, "", error_msg
    
    def execute_script(self, script_path: Path, args: list = None, 
                      working_dir: Optional[Path] = None,
                      progress_callback: Optional[Callable[[str], None]] = None) -> Tuple[bool, str, str]:
        """
        执行任意shell脚本
        
        Args:
            script_path: 脚本文件路径
            args: 脚本参数列表
            working_dir: 工作目录
            progress_callback: 进度回调函数
            
        Returns:
            (success, stdout, stderr) 元组
        """
        if not script_path.exists():
            return False, "", f"脚本文件不存在: {script_path}"
        
        # 准备命令
        cmd = ["bash", str(script_path)]
        if args:
            cmd.extend(args)
        
        # 设置工作目录
        cwd = str(working_dir) if working_dir else str(script_path.parent)
        
        if progress_callback:
            progress_callback(f"🚀 执行脚本: {' '.join(cmd)}")
        
        try:
            # 执行脚本
            result = subprocess.run(
                cmd,
                capture_output=True,
                encoding='utf-8',
                errors='replace',  # 用 � 替换无法解码的字符，而不是抛出异常
                cwd=cwd,
                timeout=300  # 5分钟超时
            )
            
            success = result.returncode == 0
            
            if progress_callback:
                if success:
                    progress_callback("✅ 脚本执行完成")
                else:
                    progress_callback(f"❌ 脚本执行失败，返回码: {result.returncode}")
            
            return success, result.stdout, result.stderr
            
        except subprocess.TimeoutExpired:
            error_msg = "脚本执行超时"
            if progress_callback:
                progress_callback(f"❌ {error_msg}")
            return False, "", error_msg
        except Exception as e:
            error_msg = f"执行脚本时出错: {e}"
            if progress_callback:
                progress_callback(f"❌ {error_msg}")
            return False, "", error_msg
    
    def check_smart_script_availability(self) -> Tuple[bool, str]:
        """
        检查 analyze_trace_smart.sh 脚本是否可用
        
        Returns:
            (available, message) 元组
        """
        project_root = Path(__file__).parent.parent.parent
        script_dir = project_root / "scripts" / "analyze"
        smart_script = script_dir / "analyze_trace_smart.sh"
        
        if not smart_script.exists():
            return False, f"找不到 analyze_trace_smart.sh 脚本: {smart_script}"
        
        if not os.access(smart_script, os.X_OK):
            return False, f"analyze_trace_smart.sh 脚本没有执行权限: {smart_script}"
        
        # 检查依赖的脚本
        enhanced_script = script_dir / "analyze_trace_enhanced.sh"
        safe_script = script_dir / "analyze_trace_safe.sh"
        
        missing_scripts = []
        if not enhanced_script.exists():
            missing_scripts.append("analyze_trace_enhanced.sh")
        if not safe_script.exists():
            missing_scripts.append("analyze_trace_safe.sh")
        
        if missing_scripts:
            return False, f"缺少依赖脚本: {', '.join(missing_scripts)}"
        
        return True, "analyze_trace_smart.sh 脚本可用"
    
    def cleanup(self):
        """清理所有活跃进程"""
        for process_id, process in list(self.active_processes.items()):
            try:
                if process.poll() is None:  # 进程还在运行
                    process.terminate()
                    process.wait(timeout=5)
            except:
                pass
            finally:
                if process_id in self.active_processes:
                    del self.active_processes[process_id]
