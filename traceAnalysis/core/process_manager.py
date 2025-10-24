#!/usr/bin/env python3
"""
进程管理模块

负责xctrace进程的启动、停止、监控和管理
"""

import os
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .constants import Constants


class ProcessManager:
    """进程管理器"""
    
    def __init__(self):
        self.active_processes: Dict[str, subprocess.Popen] = {}
        self.stop_timers: Dict[str, threading.Timer] = {}
    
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
    
    def find_running_xctrace_processes(self, device_id: Optional[str] = None) -> List[Dict[str, str]]:
        """查找正在运行的xctrace进程"""
        try:
            # 使用ps + grep查找xctrace record进程，避免pgrep的编码问题
            code, out, err = self.run_cmd(["ps", "aux"], timeout=10)
            
            if code != 0 or not out.strip():
                return []
            
            processes = []
            lines = out.strip().split('\n')
            
            for line in lines:
                if 'xctrace record' in line and 'grep' not in line:
                    # 解析ps aux的输出格式
                    # USER PID %CPU %MEM VSZ RSS TTY STAT START TIME COMMAND
                    parts = line.split(None, 10)  # 分割成最多11部分
                    if len(parts) >= 11:
                        proc_pid = parts[1]
                        command = parts[10]
                        
                        # 解析命令行参数以提取设备ID
                        proc_device_id = None
                        if '--device' in command:
                            try:
                                cmd_parts = command.split()
                                device_idx = cmd_parts.index('--device')
                                if device_idx + 1 < len(cmd_parts):
                                    proc_device_id = cmd_parts[device_idx + 1].strip('"')
                            except (ValueError, IndexError):
                                pass
                        
                        # 如果指定了device_id，只返回匹配的进程
                        if device_id is None or proc_device_id == device_id:
                            processes.append({
                                'pid': proc_pid,
                                'device_id': proc_device_id or 'unknown',
                                'command': command
                            })
            
            return processes
            
        except Exception as e:
            print(f"⚠️ 查找xctrace进程时出错: {e}")
            return []
    
    def start_trace_process(self, cmd: List[str], device_id: str, auto_analyze: bool = False, analyze_process: str = "auto", smart_mode: bool = False) -> Optional[subprocess.Popen]:
        """启动trace进程"""
        try:
            # 启动xctrace进程，捕获并实时显示输出
            print(f"\n📋 执行命令: {' '.join(cmd)}\n")
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,    # ✅ 捕获标准输出
                stderr=subprocess.STDOUT,  # ✅ 合并 stderr 到 stdout
                encoding='utf-8',
                errors='replace',
                bufsize=1  # 行缓冲，确保实时输出
            )
            
            self.active_processes[device_id] = proc
            
            # 保存分析参数
            if auto_analyze:
                setattr(proc, '_auto_analyze', True)
                setattr(proc, '_analyze_process', analyze_process)
                setattr(proc, '_smart_mode', smart_mode)
            
            # 启动线程实时读取并显示输出
            def read_output():
                try:
                    for line in proc.stdout:
                        if line:
                            print(line.rstrip())
                except Exception as e:
                    print(f"⚠️ 读取输出异常: {e}")
            
            import threading
            output_thread = threading.Thread(target=read_output, daemon=True)
            output_thread.start()
            
            return proc
            
        except Exception as e:
            print(f"❌ 启动trace进程失败: {e}")
            return None
    
    def setup_auto_stop_timer(self, device_id: str, output_path: str, duration: int, stop_callback) -> threading.Timer:
        """设置自动停止定时器"""
        def auto_stop():
            print(f"\n⏰ {duration}秒倒计时结束，正在自动停止trace收集...")
            stop_callback(device_id, output_path)
        
        timer = threading.Timer(duration, auto_stop)
        timer.start()
        self.stop_timers[device_id] = timer
        return timer
    
    def stop_trace_process(self, device_id: str) -> bool:
        """停止指定设备的trace进程"""
        if device_id not in self.active_processes:
            return False
        
        proc = self.active_processes[device_id]
        
        # 取消定时器
        if device_id in self.stop_timers:
            self.stop_timers[device_id].cancel()
            del self.stop_timers[device_id]
        
        try:
            # 发送SIGINT信号优雅停止
            proc.send_signal(signal.SIGINT)
            
            # 等待进程结束
            try:
                stdout, stderr = proc.communicate(timeout=Constants.STOP_TIMEOUT)
                del self.active_processes[device_id]
                return True
            except subprocess.TimeoutExpired:
                print("⚠️ 等待trace停止超时，强制终止进程...")
                proc.kill()
                proc.wait()
                del self.active_processes[device_id]
                return True
                
        except Exception as e:
            print(f"❌ 停止trace进程时出错: {e}")
            return False
    
    def stop_system_xctrace_processes(self, device_id: Optional[str] = None) -> bool:
        """停止系统中的xctrace进程"""
        running_processes = self.find_running_xctrace_processes(device_id)
        
        if not running_processes:
            if device_id:
                print(f"⚠️ 没有找到设备 {device_id} 的活跃trace收集进程")
            else:
                print("⚠️ 没有找到活跃的trace收集进程")
            return False
        
        print(f"🔍 找到 {len(running_processes)} 个正在运行的xctrace进程:")
        for proc in running_processes:
            print(f"  📍 PID: {proc['pid']}, 设备: {proc['device_id']}")
        
        # 停止找到的进程
        success = True
        for proc in running_processes:
            try:
                pid = int(proc['pid'])
                print(f"🛑 正在停止PID {pid} 的trace收集...")
                
                # 发送SIGINT信号优雅停止
                os.kill(pid, signal.SIGINT)
                
                # 等待进程结束
                for _ in range(Constants.STOP_TIMEOUT):
                    try:
                        # 检查进程是否还在运行
                        os.kill(pid, 0)  # 发送信号0检查进程是否存在
                        time.sleep(1)
                    except OSError:
                        # 进程已经结束
                        print(f"✅ PID {pid} 的trace收集已成功停止")
                        break
                else:
                    # 超时，强制终止
                    print(f"⚠️ PID {pid} 停止超时，强制终止...")
                    try:
                        os.kill(pid, signal.SIGKILL)
                        print(f"✅ PID {pid} 已被强制终止")
                    except OSError:
                        print(f"⚠️ 无法终止PID {pid}")
                        success = False
                
            except (ValueError, OSError) as e:
                print(f"❌ 停止PID {proc['pid']} 时出错: {e}")
                success = False
        
        return success
    
    def check_and_cleanup_dead_processes(self):
        """检查并清理已死亡的进程"""
        dead_devices = []
        for device_id, proc in self.active_processes.items():
            if proc.poll() is not None:
                # 进程已经结束
                dead_devices.append(device_id)
        
        # 清理已死亡的进程
        for device_id in dead_devices:
            print(f"🧹 清理已结束的进程: {device_id}")
            del self.active_processes[device_id]
            # 也清理对应的定时器
            if device_id in self.stop_timers:
                self.stop_timers[device_id].cancel()
                del self.stop_timers[device_id]
        
        return len(dead_devices) > 0
    
    def cleanup(self):
        """清理所有资源"""
        # 停止所有定时器
        for timer in self.stop_timers.values():
            timer.cancel()
        self.stop_timers.clear()
        
        # 停止所有活跃进程
        for device_id in list(self.active_processes.keys()):
            self.stop_trace_process(device_id)
