#!/usr/bin/env python3
"""
XCTrace 分析工具常量定义

包含所有配置常量、超时设置、schema定义等
"""

class Constants:
    """常量类"""
    # 超时设置
    DEFAULT_TIMEOUT = 60
    EXPORT_TIMEOUT = 300
    STOP_TIMEOUT = 600
    MAX_RETRIES = 3
    RETRY_DELAY = 2
    
    # 文件验证相关
    REQUIRED_TRACE_FILES = ['form.template', 'open.creq']
    REQUIRED_TRACE_DIRS = ['corespace', 'instrument_data', 'symbols']
    
    # Schema相关
    USEFUL_SCHEMAS = [
        'time-profile',      # 核心：线程CPU采样数据（最重要！）
        'time-sample',       # 时间采样数据（备用）
        'thread-info',       # 线程基本信息
        'process-info',      # 进程信息
        'cpu-state',         # CPU状态信息
        'cpu-narrative',     # CPU叙述信息
        'thread-state-trace', # 线程状态跟踪
        'sampler',           # 采样器数据
        'time-profiler',     # 时间分析器
        'cpu-profiler'       # CPU分析器
    ]
    
    # 高可靠性schema（通常不会导出失败）
    RELIABLE_SCHEMAS = [
        'time-profile',
        'time-sample',
        'activity-monitor-process-live',
        'activity-monitor-process-ledger',
        'sysmon-process',
        'sysmon-system'
    ]
    
    # 超快速模式：只导出最核心的schema
    ULTRA_FAST_SCHEMAS = [
        'time-profile'  # 只导出最重要的CPU采样数据
    ]
    
    # 容易失败的schema（可能包含损坏数据）
    PROBLEMATIC_SCHEMAS = [
        'process-info',      # 经常遇到内部错误
        'thread-info',       # 经常遇到内部错误
        'kdebug',           # 内核调试信息，可能不稳定
        'kdebug-strings'    # 内核调试字符串，可能不稳定
    ]
    
    SCHEMA_KEYWORDS = ['cpu', 'time', 'thread', 'profile', 'sample']
    LARGE_SCHEMAS = ['time-profile', 'time-sample']
    
    # 进程和线程字段
    PROCESS_FIELDS = ['process', 'process-name', 'processName', 'proc', 'thread']
    THREAD_FIELDS = ['thread', 'thread-name', 'threadName', 'thread-id', 'tid']
    PID_FIELDS = ['pid', 'process-id', 'processId']
    CPU_FIELDS = ['weight', 'duration-on-core', 'cputime', 'cpu-time', 'duration', 'time-on-core', 'core-time']
    
    # 系统进程过滤
    SYSTEM_PROCESSES = ['kernel_task', 'launchd']
    
    # 时间转换
    NS_PER_MS = 1_000_000
    NS_PER_S = 1_000_000_000
    
    # 清理相关
    AUTO_CLEANUP_TEMP_FILES = True  # 是否自动清理临时文件
    KEEP_TEMP_ON_ERROR = True      # 错误时是否保留临时文件用于调试
