#!/usr/bin/env python3
"""
TraceAnalysis - XCTrace 分析工具包

一个用于iOS设备trace数据收集和分析的Python工具包
"""

from .core.trace_controller import TraceController
from .core.constants import Constants

__version__ = "1.0.0"
__author__ = "TraceAnalysis Team"

__all__ = [
    'TraceController',
    'Constants'
]
