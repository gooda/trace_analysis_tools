# 🔍 iOS Trace 文件分析工具集

## 📁 目录结构

```
trace_analysis_tools/
├── README.md                           # 本说明文档
├── README_使用说明.md                  # 详细使用说明（中文）
├── analyze_trace_smart.sh             # 🧠 智能分析脚本（推荐）
├── analyze_trace_safe.sh              # 🛡️ 安全分析脚本
├── analyze_trace_enhanced.sh          # 🚀 增强分析脚本
├── analyze_trace.sh                   # 📋 基础分析脚本
├── analyze_thread_cpu_enhanced.py     # 🔍 核心分析器
├── analyze_output_trace.py            # 🎯 多功能分析器
├── xctrace_controller_v2.py           # 📱 iOS设备控制器
├── traceAnalysis/                     # 🏗️ 模块化分析框架
└── query_results.py                   # 🔎 结果查询工具
```

## 🚀 快速开始

### 从项目根目录使用（推荐）

```bash
# 1. 分析 trace 文件
./analyze_trace tp_all.trace

# 2. 查询分析结果
./query_trace thread_cpu_analysis.json --summary
./query_trace thread_cpu_analysis.json --top 10
```

### 直接使用工具

```bash
# 进入工具目录
cd trace_analysis_tools

# 智能分析
./analyze_trace_smart.sh tp_all.trace

# 查询结果
python3 query_results.py thread_cpu_analysis.json --summary
```

## 🎯 脚本选择指南

| 脚本                        | 适用场景                | 特点                 |
| --------------------------- | ----------------------- | -------------------- |
| `analyze_trace_smart.sh`    | **🎯 通用场景（推荐）** | 自动选择最佳策略     |
| `analyze_trace_safe.sh`     | **🛡️ 大文件或复杂文件** | 稳定性高，处理能力强 |
| `analyze_trace_enhanced.sh` | **🚀 中小型文件**       | 速度快，功能完整     |
| `analyze_trace.sh`          | **📋 基础需求**         | 简单直接             |

## 🔧 核心功能

### 1. 智能分析

- 自动检测文件特征
- 智能选择分析策略
- 多重错误处理机制

### 2. 多格式支持

- `.trace` 文件
- 目录格式
- 自动格式识别

### 3. 丰富输出

- JSON 结构化数据
- HTML 可视化报告
- 控制台详细分析

### 4. 快速查询

- 摘要信息
- 线程排名
- 关键词搜索
- 进程分析
- 结果过滤导出

## 📊 输出文件

| 文件                       | 格式 | 用途                 |
| -------------------------- | ---- | -------------------- |
| `thread_cpu_analysis.json` | JSON | 结构化数据，程序处理 |
| `thread_cpu_analysis.html` | HTML | 可视化报告，图表展示 |

## 💡 使用技巧

### 1. 批量分析

```bash
# 分析多个文件
for file in *.trace; do
    ./analyze_trace "$file" "${file%.trace}_analysis.json"
done
```

### 2. 结果过滤

```bash
# 导出前20个线程
./query_trace thread_cpu_analysis.json --export top20.json --top-n 20

# 导出包含关键词的线程
./query_trace thread_cpu_analysis.json --export audio.json --keyword "audio"
```

### 3. 快速查看

```bash
# 使用 jq 查看 JSON
cat thread_cpu_analysis.json | jq '.summary'
cat thread_cpu_analysis.json | jq '.thread_stats | keys'
```

## 🔍 故障排除

### 常见问题

1. **段错误 (Segmentation fault)**

   - 使用 `analyze_trace_safe.sh`
   - 检查系统内存
   - 尝试重启 Xcode

2. **导出失败**

   - 检查 trace 文件完整性
   - 确认 Xcode 命令行工具已安装
   - 尝试分段导出

3. **权限问题**
   - 给脚本添加执行权限：`chmod +x *.sh`
   - 检查文件所有者

### 调试模式

```bash
# 启用详细日志
./analyze_trace_safe.sh tp_all.trace 2>&1 | tee analysis.log

# 检查中间文件
ls -la time_profile_*.xml
```

## 📚 相关文档

- [README\_使用说明.md](README_使用说明.md) - 详细使用说明（中文）
- [Apple Instruments 文档](https://developer.apple.com/documentation/xcode/instruments)
- [xcrun xctrace 命令参考](https://developer.apple.com/documentation/xcode/command-line-tools)

## 🤝 贡献

如果您在使用过程中遇到问题或有改进建议，请：

1. 检查故障排除部分
2. 查看日志文件
3. 提供具体的错误信息和文件示例

---

**🎉 享受分析 iOS 性能数据的乐趣！**
