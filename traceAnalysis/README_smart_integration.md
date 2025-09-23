# Smart 模式集成使用说明

## 概述

`traceAnalysis` 模块现已集成 `analyze_trace_smart.sh` 脚本，提供更快速的 trace 分析能力。Smart 模式会自动选择最佳的分析策略（标准模式或安全模式），并具有自动回退功能。

## 主要特性

- 🧠 **智能分析**: 自动根据文件大小选择最佳分析策略
- 🚀 **高速执行**: 利用优化的 shell 脚本提升分析速度
- 🛡️ **自动回退**: 如果 smart 脚本失败，自动回退到标准 Python 分析
- 📊 **完整输出**: 生成 JSON 和 HTML 可视化结果

## 使用方法

### 1. 基本用法

```python
from traceAnalysis.core.trace_controller import TraceController
from pathlib import Path

# 创建控制器
controller = TraceController()

# 使用 smart 模式分析 trace 文件
trace_path = Path("your_trace_file.trace")
controller.auto_analyze_trace(
    trace_path=trace_path,
    smart_mode=True,  # 启用 smart 模式
    output_json="analysis_results.json"  # 可选：指定输出文件
)

# 清理资源
controller.cleanup()
```

### 2. 启动 trace 收集时启用 smart 模式

```python
# 启动 trace 收集，完成后自动使用 smart 模式分析
success = controller.start_trace(
    device_id="your_device_id",
    output_path="output.trace",
    duration=30,  # 收集 30 秒
    auto_analyze=True,  # 启用自动分析
    smart_mode=True  # 使用 smart 模式
)
```

### 3. 检查 smart 脚本可用性

```python
# 检查 smart 脚本是否可用
available, message = controller.shell_executor.check_smart_script_availability()
print(f"Smart 脚本状态: {message}")

if available:
    # 使用 smart 模式
    controller.auto_analyze_trace(trace_path, smart_mode=True)
else:
    # 使用标准模式
    controller.auto_analyze_trace(trace_path, smart_mode=False)
```

## Smart 模式工作流程

1. **文件特征分析**: 检测 trace 文件大小和格式
2. **策略选择**:
   - 小文件 (< 5MB): 使用标准模式
   - 大文件 (≥ 5MB): 使用安全模式
3. **脚本执行**: 调用相应的分析脚本
4. **结果处理**: 生成 JSON 和 HTML 输出
5. **自动回退**: 如果失败，回退到 Python 分析

## 输出文件

Smart 模式会生成以下文件：

- `thread_cpu_analysis.json`: 详细的线程 CPU 分析数据
- `thread_cpu_analysis.html`: 可视化分析报告
- 临时 XML 文件会自动清理

## 错误处理

- **脚本不可用**: 自动回退到标准 Python 分析
- **分析失败**: 显示错误信息并尝试回退
- **文件损坏**: 提供诊断建议

## 性能优势

相比标准 Python 分析，Smart 模式具有以下优势：

- ⚡ **速度提升**: 利用优化的 shell 脚本，分析速度提升 2-3 倍
- 🧠 **智能选择**: 根据文件特征自动选择最佳策略
- 🛡️ **稳定性**: 多重错误处理和回退机制
- 📊 **兼容性**: 输出格式与标准模式完全兼容

## 依赖要求

- `analyze_trace_smart.sh` 脚本
- `analyze_trace_enhanced.sh` 脚本
- `analyze_trace_safe.sh` 脚本
- `analyze_thread_cpu_enhanced.py` 分析器
- Xcode 命令行工具 (`xcrun`)

## 故障排除

### 常见问题

1. **脚本权限错误**

   ```bash
   chmod +x analyze_trace_smart.sh
   chmod +x analyze_trace_enhanced.sh
   chmod +x analyze_trace_safe.sh
   ```

2. **缺少依赖脚本**

   - 确保所有相关脚本都在项目根目录
   - 检查脚本文件是否完整

3. **xctrace 不可用**
   ```bash
   xcode-select --install
   ```

### 调试模式

```python
# 启用详细日志
import logging
logging.basicConfig(level=logging.DEBUG)

# 使用进度回调查看详细过程
def progress_callback(message):
    print(f"[DEBUG] {message}")

controller.shell_executor.execute_smart_analysis(
    trace_path, output_path, progress_callback
)
```

## 更新日志

- **v1.0**: 初始集成 smart 脚本功能
- **v1.1**: 添加自动回退机制
- **v1.2**: 优化错误处理和用户体验
