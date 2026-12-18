"""标准化图表输出：净值对比图 + 水下回撤图（中文字体自适应）。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import pandas as pd

from quant_lab import config


def _setup_font():
    for f in ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "WenQuanYi Micro Hei", "DejaVu Sans"]:
        if any(f.lower() in x.name.lower() for x in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = f
            break
    plt.rcParams["axes.unicode_minus"] = False


def _equity_dict(curves: dict) -> dict:
    return {name: eq / eq.iloc[0] for name, eq in curves.items()}


def plot_equity_curves(curves: dict, filepath: str = None) -> str:
    """curves: {name: equity Series}。输出归一化净值对比图。"""
    _setup_font()
    filepath = filepath or f"{config.REPORTS_DIR}/equity_curve.png"
    fig, ax = plt.subplots(figsize=(12, 6))
    for name, norm in _equity_dict(curves).items():
        ax.plot(norm.index, norm.values, label=name, linewidth=1.2)
    ax.set_title("策略 vs 基准归一化净值对比")
    ax.set_ylabel("归一化净值")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(filepath, dpi=300)
    plt.close(fig)
    return filepath


def plot_drawdown_curves(curves: dict, filepath: str = None) -> str:
    """curves: {name: equity Series}。输出水下回撤对比曲线。"""
    _setup_font()
    filepath = filepath or f"{config.REPORTS_DIR}/drawdown_curve.png"
    fig, ax = plt.subplots(figsize=(12, 5))
    for name, eq in curves.items():
        dd = eq / eq.cummax() - 1.0
        ax.plot(dd.index, dd.values, label=name, linewidth=1.0)
    ax.set_title("水下回撤对比曲线")
    ax.set_ylabel("回撤比例")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(filepath, dpi=300)
    plt.close(fig)
    return filepath
