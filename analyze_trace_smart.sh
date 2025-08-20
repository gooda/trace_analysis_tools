#!/bin/bash
# 智能版 iOS Trace 文件分析脚本
# 自动选择最佳分析策略
# 用法: ./analyze_trace_smart.sh [trace_file] [output_json]

set -e

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 默认参数
TRACE_FILE=${1:-"tp_all.trace"}
OUTPUT_JSON=${2:-"thread_cpu_analysis.json"}

echo "🧠 智能版 iOS Trace 文件分析器"
echo "================================"
echo "输入文件: $TRACE_FILE"
echo "输出文件: $OUTPUT_JSON"
echo ""

# 检查输入文件
if [ ! -d "$TRACE_FILE" ] && [ ! -f "$TRACE_FILE" ]; then
    echo "❌ 错误: 找不到文件或目录 '$TRACE_FILE'"
    echo "请确保文件存在，或者指定正确的路径"
    exit 1
fi

# 检查 xcrun 是否可用
if ! command -v xcrun &> /dev/null; then
    echo "❌ 错误: 找不到 xcrun 命令"
    echo "请确保已安装 Xcode 命令行工具"
    exit 1
fi

# 分析文件特征
echo "🔍 分析文件特征..."
if [ -d "$TRACE_FILE" ]; then
    echo "📁 检测到目录格式"
    FILE_SIZE=$(du -sh "$TRACE_FILE" | cut -f1)
    echo "📊 目录大小: $FILE_SIZE"
    
    # 检查 form.template 大小
    if [ -f "$TRACE_FILE/form.template" ]; then
        TEMPLATE_SIZE=$(du -h "$TRACE_FILE/form.template" | cut -f1)
        echo "📄 form.template 大小: $TEMPLATE_SIZE"
        
        # 根据大小选择策略
        if [[ "$TEMPLATE_SIZE" == *"M"* ]]; then
            # 提取数字部分进行比较
            SIZE_NUM=$(echo "$TEMPLATE_SIZE" | sed 's/[^0-9.]//g')
            if (( $(echo "$SIZE_NUM > 5" | bc -l) )); then
                echo "⚠️  检测到大文件，使用安全模式"
                ANALYSIS_MODE="safe"
            else
                echo "✅ 文件大小适中，使用标准模式"
                ANALYSIS_MODE="standard"
            fi
        else
            echo "✅ 文件大小适中，使用标准模式"
            ANALYSIS_MODE="standard"
        fi
    else
        echo "⚠️  无法确定文件大小，使用安全模式"
        ANALYSIS_MODE="safe"
    fi
else
    echo "📄 检测到文件格式"
    if [[ "$TRACE_FILE" == *.trace ]]; then
        echo "✅ 标准 .trace 文件，使用标准模式"
        ANALYSIS_MODE="standard"
    else
        echo "⚠️  未知文件格式，使用安全模式"
        ANALYSIS_MODE="safe"
    fi
fi

echo ""
echo "🎯 选择分析模式: $ANALYSIS_MODE"
echo ""

# 根据模式选择分析脚本
case "$ANALYSIS_MODE" in
    "standard")
        echo "🚀 使用标准分析模式..."
        if [ -f "$SCRIPT_DIR/analyze_trace_enhanced.sh" ]; then
            "$SCRIPT_DIR/analyze_trace_enhanced.sh" "$TRACE_FILE" "$OUTPUT_JSON"
        else
            echo "❌ 错误: 找不到标准分析脚本"
            exit 1
        fi
        ;;
    "safe")
        echo "🛡️  使用安全分析模式..."
        if [ -f "$SCRIPT_DIR/analyze_trace_safe.sh" ]; then
            "$SCRIPT_DIR/analyze_trace_safe.sh" "$TRACE_FILE" "$OUTPUT_JSON"
        else
            echo "❌ 错误: 找不到安全分析脚本"
            exit 1
        fi
        ;;
    *)
        echo "❌ 错误: 未知的分析模式"
        exit 1
        ;;
esac

echo ""
echo "🎉 智能分析完成！"
echo "📊 结果文件: $OUTPUT_JSON"

# 检查是否生成了 HTML 文件
if [ -f "thread_cpu_analysis.html" ]; then
    echo "📈 可视化文件: thread_cpu_analysis.html"
fi

# 显示文件大小
if [ -f "$OUTPUT_JSON" ]; then
    SIZE=$(du -h "$OUTPUT_JSON" | cut -f1)
    echo "📁 JSON 文件大小: $SIZE"
fi

echo ""
echo "💡 智能分析建议:"
if [ "$ANALYSIS_MODE" = "safe" ]; then
    echo "🛡️  使用了安全模式，适合大文件或复杂 trace 文件"
    echo "💡  如果分析成功，下次可以尝试标准模式以获得更快速度"
else
    echo "🚀  使用了标准模式，分析速度较快"
    echo "💡  如果遇到段错误，下次会自动使用安全模式"
fi

echo ""
echo "🔍 快速查询命令:"
echo "   python3 query_results.py $OUTPUT_JSON --summary  # 显示摘要"
echo "   python3 query_results.py $OUTPUT_JSON --top 10   # 显示前10个线程"
echo "   python3 query_results.py $OUTPUT_JSON --process  # 显示进程摘要"
echo "   python3 query_results.py $OUTPUT_JSON --search \"关键词\"  # 搜索线程"
