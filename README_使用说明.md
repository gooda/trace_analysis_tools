# 🔍 iOS Trace 文件线程 CPU 时间分析工具

## 📋 功能概述

这是一个完整的 iOS Instruments trace 文件分析工具，可以：

- 从 `.trace` 文件中提取 `time_profile` 数据
- 分析线程 CPU 使用情况
- 生成 JSON 格式的分析结果
- 创建 HTML 可视化报告
- 支持快速查询和过滤

## 🚀 快速开始

### 方法 1: 一键式分析（推荐）

```bash
# 给脚本执行权限
chmod +x analyze_trace.sh

# 分析默认文件 (tp_all.trace)
./analyze_trace.sh

# 分析指定文件
./analyze_trace.sh your_trace_file.trace

# 指定输出文件名
./analyze_trace.sh your_trace_file.trace custom_output.json
```

### 方法 2: 分步分析

```bash
# 步骤 1: 导出 time_profile 数据
xcrun xctrace export --input tp_all.trace --xpath '//table[@schema="time-profile"]' --output time_profile_simple.xml

# 步骤 2: 分析数据
python3 analyze_thread_cpu_enhanced.py
```

## 📁 文件说明

| 文件名                           | 用途            | 说明                       |
| -------------------------------- | --------------- | -------------------------- |
| `analyze_trace.sh`               | 一键式分析脚本  | 自动完成整个分析流程       |
| `analyze_thread_cpu_enhanced.py` | 增强版分析器    | 支持 JSON + HTML 输出      |
| `query_results.py`               | 结果查询工具    | 快速查询和过滤分析结果     |
| `thread_cpu_analysis.json`       | JSON 结果文件   | 包含完整的分析数据         |
| `thread_cpu_analysis.html`       | HTML 可视化文件 | 包含图表和表格的可视化报告 |

## 🔧 详细使用方法

### 1. 一键式分析脚本

```bash
# 基本用法
./analyze_trace.sh

# 分析指定文件
./analyze_trace.sh my_app.trace

# 自定义输出文件名
./analyze_trace.sh my_app.trace my_analysis.json
```

**脚本功能**:

- 自动检查输入文件
- 使用 `xcrun xctrace export` 导出数据
- 调用 Python 分析器
- 显示分析进度和结果
- 提供使用提示

### 2. 增强版分析器

```bash
# 基本分析
python3 analyze_thread_cpu_enhanced.py

# 分析指定文件
python3 analyze_thread_cpu_enhanced.py time_profile_simple.xml
```

**输出文件**:

- `thread_cpu_analysis.json`: 结构化数据
- `thread_cpu_analysis.html`: 可视化报告

### 3. 结果查询工具

```bash
# 显示摘要信息
python3 query_results.py thread_cpu_analysis.json --summary

# 显示前10个线程
python3 query_results.py thread_cpu_analysis.json --top 10

# 搜索特定线程
python3 query_results.py thread_cpu_analysis.json --search "DTServiceHub"

# 显示进程摘要
python3 query_results.py thread_cpu_analysis.json --process

# 导出过滤结果
python3 query_results.py thread_cpu_analysis.json --export filtered.json --keyword "audio"
python3 query_results.py thread_cpu_analysis.json --export top20.json --top-n 20
```

## 📊 输出格式

### JSON 文件结构

```json
{
  "summary": {
    "total_samples": 168,
    "total_time": 0.000168,
    "thread_count": 49
  },
  "thread_stats": {
    "线程名 (进程名)": {
      "total_time": 0.000014,
      "sample_count": 14,
      "process_name": "进程名",
      "cores_used": [0, 1, 2, 3],
      "top_functions": {
        "函数名": 调用次数
      }
    }
  }
}
```

### HTML 可视化内容

- 📊 摘要卡片（总样本数、总时间、线程数）
- 📈 线程 CPU 时间分布图（柱状图）
- 🥧 线程样本数分布图（环形图）
- 📋 详细线程统计表格

## 💡 使用技巧

### 1. 快速查看结果

```bash
# 使用 jq 格式化显示
cat thread_cpu_analysis.json | jq '.'

# 查看摘要
cat thread_cpu_analysis.json | jq '.summary'

# 查看所有线程名
cat thread_cpu_analysis.json | jq '.thread_stats | keys'

# 查看特定线程信息
cat thread_cpu_analysis.json | jq '.thread_stats["DTServiceHub 0xcfe6c5 (DTServiceHub)"]'
```

### 2. 批量分析

```bash
# 分析多个 trace 文件
for file in *.trace; do
    echo "分析文件: $file"
    ./analyze_trace.sh "$file" "${file%.trace}_analysis.json"
done
```

### 3. 结果过滤

```bash
# 只保留前20个线程
python3 query_results.py thread_cpu_analysis.json --export top20.json --top-n 20

# 只保留包含特定关键词的线程
python3 query_results.py thread_cpu_analysis.json --export audio_threads.json --keyword "audio"
```

## 🔍 故障排除

### 常见问题

1. **找不到 xcrun 命令**

   ```bash
   # 安装 Xcode 命令行工具
   xcode-select --install
   ```

2. **Python 模块缺失**

   ```bash
   # 安装依赖
   pip3 install logzero
   ```

3. **权限问题**

   ```bash
   # 给脚本执行权限
   chmod +x analyze_trace.sh
   ```

4. **文件不存在**
   ```bash
   # 检查文件路径
   ls -la *.trace
   ls -la time_profile_simple.xml
   ```

### 调试模式

```bash
# 启用详细日志
python3 analyze_thread_cpu_enhanced.py 2>&1 | tee analysis.log

# 检查中间文件
ls -la time_profile_simple.xml
head -20 time_profile_simple.xml
```

## 📈 性能优化

### 大文件处理

```bash
# 对于大型 trace 文件，可以分段分析
xcrun xctrace export --input large_file.trace --xpath '//table[@schema="time-profile"]' --output time_profile_part1.xml --start-time 0 --end-time 1000

xcrun xctrace export --input large_file.trace --xpath '//table[@schema="time-profile"]' --output time_profile_part2.xml --start-time 1000 --end-time 2000
```

### 内存优化

- 分析器使用流式解析，内存占用较低
- 对于超大文件，建议分段处理

## 🤝 贡献和反馈

如果您在使用过程中遇到问题或有改进建议，请：

1. 检查故障排除部分
2. 查看日志文件
3. 提供具体的错误信息和文件示例

## 📚 相关资源

- [Apple Instruments 文档](https://developer.apple.com/documentation/xcode/instruments)
- [xcrun xctrace 命令参考](https://developer.apple.com/documentation/xcode/command-line-tools)
- [Chart.js 图表库](https://www.chartjs.org/)

---

**🎉 享受分析 iOS 性能数据的乐趣！**
