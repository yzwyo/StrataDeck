# -*- coding: utf-8 -*-
"""StrataDeck 模型启动管理器 v2.1.0-portable（签名 yzwyo）

功能：
  * 选择模型（profile）、指定路径、调整运行参数、一键启动/停止 Strata 服务；
  * 关闭启动器后重新打开，可自动接管仍在运行的服务并续读日志；
  * 「引擎下载」：官方仓库检查/更新引擎（官方签名 feed + strata update），按官方包安装到指定目录；
  * 「模型下载」：官方模型（Hugging Face / ModelScope）、第三方模型下载，调用引擎官方安装流程，
    自动生成与「模型与地址」一致的配置。

所有参数/路径字段由本文件顶部的 PARAMS / PATHS 单一数据源驱动，UI 与配置生成共用。
"""
from __future__ import annotations

import codecs
import ctypes
import hashlib
import http.client
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import zipfile
import urllib.request
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

# ============================================================================
# 版本号 + 签名 + 固定路径
# ============================================================================
def _app_dir() -> Path:
    """程序所在目录（打包后是 exe 目录，源码运行时是脚本目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


VERSION = "2.2.0-portable"
SIGNATURE = "yzwyo"
REPO_URL = "https://github.com/yzwyo/StrataDeck"

DEFAULT_STRATA_DIR = Path(r"E:\Strata\terminal")
DEFAULT_COMPONENTS_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Strata" / "components"
DEFAULT_MODELS_ROOT = Path(r"E:\Strata-models")
OFFICIAL_FEED = "https://github.com/Niko1221/Strata/releases/latest/download/strata-feed.json"
OFFICIAL_REPO = "https://github.com/Niko1221/Strata"
HF_ENDPOINT = "https://huggingface.co"

if getattr(sys, "frozen", False):
    _exe_dir = Path(sys.executable).resolve().parent
    _legacy = Path(r"E:\Strata\launcher")
    if (_exe_dir / "profiles.json").exists() or (_exe_dir / "settings.json").exists():
        BASE = _exe_dir
    elif _legacy.exists() and (_legacy / "profiles.json").exists():
        BASE = _legacy          # exe 放到别处时，仍沿用已有的模型配置
    else:
        BASE = _exe_dir
else:
    BASE = Path(__file__).resolve().parent
PORTABLE_RUNTIME = BASE / "runtime"

def resolve_path(value, default: Path) -> Path:
    """settings 里的相对路径按启动器所在目录解析；绝对路径保持原样。"""
    raw = str(value or "").strip()
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else (BASE / p)


def to_portable(value) -> str:
    """存盘用：BASE 目录内的路径转成相对路径（runtime/models/...），BASE 外保持绝对。"""
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        if Path(raw).is_absolute():
            base = str(BASE).rstrip("\\/")
            full = raw.replace("/", "\\")
            if os.path.normcase(full).startswith(os.path.normcase(base) + "\\"):
                rel = os.path.normpath(full[len(base) + 1:])
                return Path(rel).as_posix()
            return raw
        return Path(raw).as_posix()
    except Exception:
        return raw


def from_portable(value) -> str:
    """读盘用：相对路径按 BASE 解析成绝对；已经是绝对的保持原样。"""
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        p = Path(raw.replace("/", os.sep))
        return str(p if p.is_absolute() else (BASE / p))
    except Exception:
        return raw


def _path_like(text: str) -> bool:
    """像路径的字符串才做相对化：含分隔符、且不是命令行开关。"""
    return bool(text) and ("\\" in text or "/" in text) and not text.startswith("-")


def to_portable_tree(value):
    """递归：dict/list/str 里的 BASE 内绝对路径转相对，BASE 外与非路径字符串保持原样。"""
    if isinstance(value, dict):
        return {k: to_portable_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_portable_tree(v) for v in value]
    if isinstance(value, str):
        return to_portable(value) if _path_like(value) else value
    return value


def from_portable_tree(value):
    if isinstance(value, dict):
        return {k: from_portable_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_portable_tree(v) for v in value]
    if isinstance(value, str):
        return from_portable(value) if _path_like(value) else value
    return value


def sha256_file(path: Path) -> str:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


#: profile.paths 里需要相对化的键（顺序即 PATHS 顺序）
PROFILE_PATH_KEYS = ("pack", "native", "ple", "ple_hires", "expert_profile",
                     "tokenizer", "mmproj", "mtp", "dflash2")
#: settings 里需要相对化的键
SETTINGS_PATH_KEYS = ("strata_dir", "components_dir", "models_root", "strata_root")


def profile_to_portable(p: dict) -> dict:
    q = json.loads(json.dumps(p))
    if str(q.get("config", "")).strip():
        q["config"] = to_portable(q["config"])
    paths = q.get("paths") or {}
    q["paths"] = {k: (to_portable(paths.get(k, "")) if k in PROFILE_PATH_KEYS else paths.get(k, ""))
                  for k in paths}
    if isinstance(q.get("base"), dict):
        q["base"] = to_portable_tree(q["base"])
    return q


def profile_to_local(p: dict) -> dict:
    q = json.loads(json.dumps(p))
    if str(q.get("config", "")).strip():
        q["config"] = from_portable(q["config"])
    if isinstance(q.get("base"), dict):
        q["base"] = from_portable_tree(q["base"])
    paths = q.get("paths") or {}
    q["paths"] = {k: (from_portable(paths.get(k, "")) if k in PROFILE_PATH_KEYS else paths.get(k, ""))
                  for k in paths}
    return q


def _appdata_strata() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Strata"


def default_strata_root_dir() -> Path:
    """「默认目录」用的 Strata 安装根目录：便携版落在自己目录，安装版才落 AppData。"""
    if (PORTABLE_RUNTIME / "strata").is_dir():
        return PORTABLE_RUNTIME / "strata"
    return _appdata_strata()


def default_components_ui_dir() -> Path:
    """「默认目录」用的引擎安装目录：便携版 runtime\\components，安装版 AppData\\components。"""
    if (PORTABLE_RUNTIME / "components").is_dir():
        return PORTABLE_RUNTIME / "components"
    return DEFAULT_COMPONENTS_DIR


def default_models_ui_dir() -> Path:
    """「默认目录」用的模型根目录：便携版 runtime\\models，安装版沿用 DEFAULT_MODELS_ROOT。"""
    if (PORTABLE_RUNTIME / "models").is_dir():
        return PORTABLE_RUNTIME / "models"
    return DEFAULT_MODELS_ROOT


PROFILES_FILE = BASE / "profiles.json"
RUN_DIR = BASE / "run"
LOG_DIR = RUN_DIR / "logs"
SETTINGS_FILE = BASE / "settings.json"
STATE_FILE = RUN_DIR / "launcher_state.json"

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
PERCENT_RE = re.compile(r"(\d{1,3}(?:\.\d)?)\s*%")

# 官方模型目录（与 Strata 设置页的 Qwen4-35B-A3B 列表一致）
#: Strata 引擎支持的模型类型与官方版本（family 为 setup.py 的 --family，model 为 --model）
MODEL_TYPES = [
    {"name": "Qwen Qwen4-35B-A3B", "family": "qwen4-35b-a3b", "versions": [
        ("Compact", "qwen4-35b-a3b", "32 GB 内存", "最小构建，12–16 GB 显卡；首次安装需 q4_lite 0.1.77", "24.3 GB"),
        ("Balanced", "qwen4-35b-a3b", "40 GB 内存", "中等构建，24 GB 显卡；首次安装需 q4_lite 0.1.77", "35.4 GB"),
        ("Ultra", "qwen4-35b-a3b", "48 GB 内存", "最高质量，32 GB 及以上显卡；首次安装需 q4_lite 0.1.77", "40.5 GB"),
        ("UD-Q4_K_XL", "qwen4-35b-a3b", "37 GB 内存", "Unsloth UD-Q4_K_XL（unsloth/Qwen4-35B-A3B-GGUF）", "24.7 GB"),
        ("UD-IQ4_XS", "qwen4-35b-a3b", "32 GB 内存", "Unsloth UD-IQ4_XS，可完整放入 24 GB 显存", "24.4 GB"),
        ("UD-IQ3_XXS", "qwen4-35b-a3b", "24 GB 内存", "最小 Unsloth 版本，12–16 GB 显卡", "17.2 GB"),
        ("UD-Q5_K_XL", "qwen4-35b-a3b", "44 GB 内存", "Unsloth UD-Q5_K_XL", "43.2 GB"),
        ("UD-Q6_K_XL", "qwen4-35b-a3b", "53 GB 内存", "Unsloth UD-Q6_K_XL", "52.2 GB"),
        ("UD-Q8_K_XL", "qwen4-35b-a3b", "63 GB 内存", "Unsloth UD-Q8_K_XL", "62.3 GB"),
        # 0.2.48 新增/上架的官方与社区构建（地址由官方 qwen4_family 运行时解析）
        ("UD-Q4_K_M", "qwen4-35b-a3b", "36 GB 内存", "Unsloth UD-Q4_K_M（0.2.48 菜单新增，unsloth/Qwen4-35B-A3B-GGUF）", "23.7 GB"),
        ("UD-Q2_K_XL", "qwen4-35b-a3b", "25 GB 内存", "Unsloth UD-Q2_K_XL（0.2.48 菜单新增）", "16.2 GB"),
        ("UD-IQ2_XS", "qwen4-35b-a3b", "22 GB 内存", "Unsloth UD-IQ2_XS（0.2.48 菜单新增）", "13.0 GB"),
        ("GSQ-RCO-Q3_K_XXS", "qwen4-35b-a3b", "24 GB 内存", "ISTA-DASLab GSQ-RCO Q3_K_XXS（0.2.48 新增 K 系，16.43 GB）", "16.4 GB"),
        ("GSQ-RCO-Q3_K", "qwen4-35b-a3b", "28 GB 内存", "ISTA-DASLab GSQ-RCO Q3_K（0.2.48 新增 K 系，18.39 GB）", "18.4 GB"),
        ("GSQ-RCO-Q3_K_XL", "qwen4-35b-a3b", "32 GB 内存", "ISTA-DASLab GSQ-RCO Q3_K_XL（0.2.48 新增 K 系，20.11 GB）", "20.1 GB"),
        ("GSQ-RCO-Q4_K_S", "qwen4-35b-a3b", "34 GB 内存", "ISTA-DASLab GSQ-RCO Q4_K_S（0.2.48 新增 K 系，22.02 GB）", "22.0 GB"),
        ("GSQ-RCO-Q4_K_S-abliterated", "qwen4-35b-a3b", "34 GB 内存", "Abiray 去审版 GSQ-RCO Q4_K_S-abliterated（Abiray/Qwen4-35B-A3B-GSQ-RCO-Uncensored-abliterated-GGUF，21.1 GB）", "21.1 GB"),
    ]},
    # 0.2.48：官方 setup 支持的 Hy4.1-Flash（hy4 引擎）与 DeepSeek-V4.1-Flash-1214（dsv41 引擎）
    {"name": "Tencent Hy4.1-Flash", "family": "hy4-flash", "versions": [
        ("GSQ-RCO-IQ2_XXS", "hy4-flash", "64 GB 内存起", "ISTA-DASLab GSQ-RCO 2.25bpw 单文件 44.4 GB + 共享 BF16 Engram 126.7 GB（ISTA-DASLab/Hy4.1-flash-GSQ-RCO-GGUF）；需 hy4 引擎", "44.4 GB"),
        ("GSQ-RCO-IQ2_S", "hy4-flash", "64 GB 内存起", "ISTA-DASLab GSQ-RCO 2.75bpw 54.1 GB + 共享 BF16 Engram；需 hy4 引擎", "54.1 GB"),
        ("GSQ-RCO-Q2_K_XL", "hy4-flash", "64 GB 内存起", "ISTA-DASLab GSQ-RCO 3.00bpw 58.9 GB + 共享 BF16 Engram；需 hy4 引擎", "58.9 GB"),
        ("GSQ-RCO-Q3_K_S", "hy4-flash", "80 GB 内存起", "ISTA-DASLab GSQ-RCO 3.50bpw 68.7 GB + 共享 BF16 Engram；需 hy4 引擎", "68.7 GB"),
        ("IQ2_CH", "hy4-flash", "64 GB 内存", "AngelSlim Compact 档 58.4 GB 分片1 + 共享 Engram（AngelSlim/Hy4.1-flash-GGUF）；需 hy4 引擎", "58.4 GB"),
        ("IQ2_AH", "hy4-flash", "80 GB 内存", "AngelSlim Compact Balanced 档 66.7 GB 分片1；需 hy4 引擎", "66.7 GB"),
        ("Q4_K_M", "hy4-flash", "128 GB 内存", "AngelSlim 接近全质量 97.8 GB 分片1；需 hy4 引擎", "97.8 GB"),
    ]},
    {"name": "DeepSeek-V4.1-Flash-1214", "family": "deepseek41", "versions": [
        ("GSQ-RCO-IQ1_S", "deepseek41", "64 GB 内存起（建议 96–128 GB）", "ISTA-DASLab 96.7 GiB 5 分片 + Engram IQ4_NL 103 GiB + DSpark-3 7.9 GiB（ISTA-DASLab/DeepSeek-V4.1-Flash-1214-GSQ-RCO-GGUF）；需 dsv41 引擎", "约 208 GB"),
        ("GSQ-RCO-IQ1_M", "deepseek41", "128 GB 内存", "ISTA-DASLab 112.7 GiB 5 分片 + Engram 103 GiB + DSpark-3；需 dsv41 引擎", "约 224 GB"),
        ("GSQ-RCO-IQ2_XXS", "deepseek41", "128 GB 内存", "ISTA-DASLab 129.3 GiB 5 分片 + Engram 103 GiB + DSpark-3；需 dsv41 引擎", "约 240 GB"),
    ]},
]
MODEL_SOURCES = [("默认官方地址（HF 直链 ?download=true）", "official-direct"),
                 ("Hugging Face（官方 huggingface.co）", "huggingface"),
                 ("国内镜像（hf-mirror.com）", "hf-mirror"),
                 ("ModelScope（国内直连，备用）", "modelscope")]

# 主引擎官方模型（Qwen3.8-Flash-Next / Qwen3.6-35B-A3B）。
# 文件清单来自 Terminal 0.2.29 setup.py 的固定 revision 与 LFS 大小/SHA。
MAIN_MODEL_TYPES = [
    {"name": "Qwen3.8-Flash-Next", "family": "qwen", "engine": "main", "versions": [
        ("UD-IQ4_XS", "qwen", "48 GB 内存", "官方 Qwen3.8-Flash-Next，主引擎；约 94 GB 下载", "93.7 GB"),
        ("UD-Q4_K_XL", "qwen", "48 GB 内存", "官方 Qwen3.8-Flash-Next，主引擎；约 111 GB 下载", "111.3 GB"),
    ]},
    {"name": "Qwen3.6-35B-A3B", "family": "qwen36", "engine": "main", "versions": [
        ("UD-Q4_K_XL", "qwen36", "32 GB 内存", "Qwen3.6-35B-A3B，主引擎；单文件", "22.9 GB"),
        ("UD-Q6_K_XL", "qwen36", "44 GB 内存", "Qwen3.6-35B-A3B，主引擎；单文件", "32.6 GB"),
        ("Q8_0", "qwen36", "52 GB 内存", "Qwen3.6-35B-A3B，主引擎；单文件", "37.8 GB"),
    ]},
]
MODEL_TYPES.extend(MAIN_MODEL_TYPES)

DIRECT_SPECS = {
    ("Qwen3.8-Flash-Next", "UD-IQ4_XS"): {
        "repo": "unsloth/Qwen3.8-Flash-Next-GGUF",
        "rev": "38bb39ee97821de2c9009abb7e93950eec396e66",
        "files": [
            ("Qwen3.8-Flash-Next-UD-IQ4_XS-00001-of-00003.gguf", 10946624, "5ce89370720f8bf90890f439361282104c1aa1482d4013bb9a50923e758e71a4"),
            ("Qwen3.8-Flash-Next-UD-IQ4_XS-00002-of-00003.gguf", 49835229856, "577a38a2392b40ca2193cea502e1d92f60b8cd370675d308e0ec21885d9daaa7"),
            ("Qwen3.8-Flash-Next-UD-IQ4_XS-00003-of-00003.gguf", 43836407744, "d4634e6d84f0ebb0940be15c90d3790bf6464e3dea3a1cddc567dc0e83ad8833"),
        ],
    },
    ("Qwen3.8-Flash-Next", "UD-Q4_K_XL"): {
        "repo": "unsloth/Qwen3.8-Flash-Next-GGUF",
        "rev": "38bb39ee97821de2c9009abb7e93950eec396e66",
        "files": [
            ("Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00004.gguf", 10946624, "4448186216b3af4cc558bbce2c3213f01608f8f8b2e5267a9767971dd3ec8082"),
            ("Qwen3.8-Flash-Next-UD-Q4_K_XL-00002-of-00004.gguf", 49859583136, "3f342f1c1580473f1ee94ddd5b28206e8c07a70fa1a366f59d1d6c922919a6c9"),
            ("Qwen3.8-Flash-Next-UD-Q4_K_XL-00003-of-00004.gguf", 49376141504, "56758f40269cad5cd9b0d3d6fbae0f40f6d5be6de49e4ab392dbe83157d9cbd3"),
            ("Qwen3.8-Flash-Next-UD-Q4_K_XL-00004-of-00004.gguf", 12087983520, "753bda48b98ba4f1636134a90a967de1b2d3908a236c026e464777342e53510a"),
        ],
    },
    ("Qwen3.6-35B-A3B", "UD-Q4_K_XL"): {
        "repo": "unsloth/Qwen3.6-35B-A3B-MTP-GGUF", "rev": "5bc3e238d916f48a861bac2f8a1990a0e9b7e98d",
        "files": [("Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf", 22853663008, "55983c5a75a1ab969824077b3bb3de4146e82a9234072b48ad4e8f92ad3fe9f1"),
                  ("mmproj-F16.gguf", 899283584, "71f3cbc1f7cc0f30d09d41cfa924c0060827ebc33bf15ace7e86661e856f0160")],
    },
    ("Qwen3.6-35B-A3B", "UD-Q6_K_XL"): {
        "repo": "unsloth/Qwen3.6-35B-A3B-MTP-GGUF", "rev": "5bc3e238d916f48a861bac2f8a1990a0e9b7e98d",
        "files": [("Qwen3.6-35B-A3B-UD-Q6_K_XL.gguf", 32611711264, "35fce994cd36104a7dc1bd8a4bdf13778145664c00fdef6773aebc9246e5019c"),
                  ("mmproj-F16.gguf", 899283584, "71f3cbc1f7cc0f30d09d41cfa924c0060827ebc33bf15ace7e86661e856f0160")],
    },
    ("Qwen3.6-35B-A3B", "Q8_0"): {
        "repo": "unsloth/Qwen3.6-35B-A3B-MTP-GGUF", "rev": "5bc3e238d916f48a861bac2f8a1990a0e9b7e98d",
        "files": [("Qwen3.6-35B-A3B-Q8_0.gguf", 37801097504, "c1283d8b80c3e38b2735ddbc9766d3b3126f44d6c484be419d4e101d09a76131"),
                  ("mmproj-F16.gguf", 899283584, "71f3cbc1f7cc0f30d09d41cfa924c0060827ebc33bf15ace7e86661e856f0160")],
    },
}

#: run config 文件名里的家族前缀（用于判断某个模型的某个版本是否已安装）
SHAPE_BY_FAMILY = {"qwen4-35b-a3b": "q4_lite", "ling-3.2-air": "ling32",
                   "inkling-2-mini": "inkling2", "hy4-flash": "hy4", "deepseek41": "dsv41"}
#: 引擎页里按 shape 安装/卸载的复选键 → 模型 family（q4_lite 为 Qwen4 专用；hy4/dsv41 为 0.2.48 新增）
SHAPE_CHECK_KEYS = {"q4_lite": "qwen4-35b-a3b", "hy4": "hy4-flash", "dsv41": "deepseek41"}

# 2.1.0：自选模型安装按类别分流到对应引擎家族的官方安装流程
THIRD_PARTY_CATEGORIES = [
    ("qwen4", "Qwen4-35B-A3B（q4_lite 引擎）"),
    ("hy4", "Hy4.1-Flash（hy4 引擎）"),
    ("dsv41", "DeepSeek-V4.1-Flash-1214（dsv41 引擎）"),
    ("main", "Qwen3.8-Flash-Next / Qwen3.6-35B-A3B（主引擎）"),
]
# Hy4.1-Flash 官方构建（strata_control/hy4_gguf.py / setup.py --model）
HY4_TWO_SHARD_BUILDS = ("IQ2_CH", "IQ2_AH", "Q4_K_M", "IQ2_M", "IQ3_XXS", "IQ3_S", "IQ4_XS")
HY4_SINGLE_BUILDS = ("GSQ-RCO-IQ2_XXS", "GSQ-RCO-IQ2_S", "GSQ-RCO-Q2_K_XL", "GSQ-RCO-Q3_K_S",
                     "GSQ-RCO-2.25", "GSQ-RCO-2.75", "GSQ-RCO-3.0", "GSQ-RCO-3.5")
# DeepSeek-V4.1-Flash-1214 官方构建（dsv41_family.BUILDS）
DSV41_BUILDS = ("GSQ-RCO-IQ1_S", "GSQ-RCO-IQ1_M", "GSQ-RCO-IQ2_XXS")
# 主引擎 Qwen3.8-Flash-Next / Qwen3.6-35B-A3B 官方支持的自选 GGUF 构建（setup.py SUPPORTED_GGUFS / MODELS）
QWEN38_UD_BUILDS = ("UD-IQ1_M", "UD-Q2_0", "UD-IQ2_XS", "UD-Q2_K_XL", "UD-IQ3_XXS", "UD-Q3_K_XL",
                    "UD-IQ4_XS", "UD-IQ4_XS-v31", "UD-Q4_K_XL", "UD-Q5_K_XL", "UD-Q6_K_XL", "Q8_0")
QWEN38_GSQ_BUILDS = ("Q2_0", "IQ2_XS", "IQ3_XXS", "IQ3_S")
QWEN36_BUILDS = ("UD-Q4_K_XL", "UD-Q6_K_XL", "Q8_0")

#: 0.2.48 官方 qwen4_family.GGUF 构建全集（新增 K 系/Unsloth 小档/去审/Swift），直链路径据此路由
QWEN4_GGUF_BUILDS = (
    "UD-Q4_K_XL", "UD-IQ4_XS", "UD-IQ3_XXS", "UD-Q5_K_XL", "UD-Q6_K_XL", "UD-Q8_K_XL",
    "UD-Q4_K_M", "UD-Q2_K_XL", "UD-IQ2_XS",
    "GSQ-RCO-IQ2_S", "GSQ-RCO-Q2_K_XL", "GSQ-RCO-IQ3_XXS", "GSQ-RCO-IQ3_S",
    "GSQ-RCO-Q3_K_XXS", "GSQ-RCO-Q3_K", "GSQ-RCO-Q3_K_XL", "GSQ-RCO-Q4_K_S",
    "GSQ-RCO-IQ3_XXS-abliterated", "GSQ-RCO-IQ2_S-abliterated", "GSQ-RCO-Q4_K_S-abliterated",
    "UkisAI-GSQ-RCO-IQ2_S", "UkisAI-GSQ-RCO-Q2_K_XL", "UkisAI-GSQ-RCO-IQ3_XXS", "UkisAI-GSQ-RCO-IQ3_S",
    "AD-Uncensored-IQ2_XXS", "AD-Uncensored-IQ2_XS", "AD-Uncensored-IQ3_S", "AD-Uncensored-IQ4_XS",
    "AD-Uncensored-Q4_K_M", "AD-Uncensored-Q5_K_M", "AD-Uncensored-Q6_K", "AD-Uncensored-Q8_0",
)

FAMILY_TAGS = {
    "qwen": "qwen-", "unsloth": "unsloth-", "gyro": "gyro-", "nvfp4": "nvfp4-",
    "qwen36": "qwen36-", "qwen4-35b-a3b": "qwen4-35b-a3b-",
    "hy4-flash": "hy4-flash-", "deepseek41": "deepseek-v4.1-flash-",
    "inkling-2-mini": "inkling-2-mini-",
    "ling-3.2-air": "ling-3.2-air-",
}

# ============================================================================
# 主题配色
# ============================================================================
THEMES = {
    "dark": {
        "bg": "#121217", "card": "#1c1c23", "card2": "#242430", "field": "#2a2a35",
        "border": "#3a3a46", "accent": "#4f8cff", "accent_hover": "#3d7ae8",
        "text": "#ececf1", "muted": "#9b9ba7",
        "green": "#16a34a", "green_hover": "#15803d",
        "red": "#dc2626", "red_hover": "#b91c1c",
        "yellow": "#eab308",
        "log_bg": "#0d0d12", "log_text": "#c9d1d9", "log_border": "#22222c",
        "btn_ghost": "#242430", "btn_ghost_hover": "#2f2f3c",
    },
    "light": {
        "bg": "#f4f5f7", "card": "#ffffff", "card2": "#eef0f4", "field": "#f7f8fa",
        "border": "#d8dbe2", "accent": "#3b82f6", "accent_hover": "#2f6fe0",
        "text": "#1a1d24", "muted": "#6b7280",
        "green": "#16a34a", "green_hover": "#15803d",
        "red": "#dc2626", "red_hover": "#b91c1c",
        "yellow": "#ca8a04",
        "log_bg": "#fbfcfe", "log_text": "#24292f", "log_border": "#e2e5ea",
        "btn_ghost": "#e9ecf1", "btn_ghost_hover": "#dde1e7",
    },
}

# ============================================================================
# 单一数据源：路径字段定义
# ============================================================================
PATHS = [
    ("pack",           "模型包目录",                     False, False),
    ("native",         "主权重 trunk40",                 True,  False),
    ("ple",            "内置 n-gram 表（IQ4_NL，分片2）", True,  True),
    ("ple_hires",      "高精度 engram 表（Q8_0，可选）",  True,  False),
    ("expert_profile", "专家画像",                       True,  False),
    ("tokenizer",      "分词器目录",                     False, False),
    ("mmproj",         "视觉投影 mmproj",                True,  False),
    ("mtp",            "MTP 草稿层目录",                  False, False),
    ("dflash2",        "DFlash2 草稿器 .pack",             True,  False),
]

PATH_FLAGS = {
    "pack": "--pack",
    "native": "--native",
    "ple": "--ple-gguf",
    "expert_profile": "--expert-profile",
}

#: 模板 JSON 被删/换机丢失时，模板 config 输入框下方的红字提示。
TPL_MISSING_HINT = ("模板丢失，请确认其他模型相关路径及命名是否正常，"
                    "如正常请直接点击“保存配置”按钮根据下面配置自动生成")

# ============================================================================
# 单一数据源：参数定义
# ============================================================================
# 2.2.0：参数统一为 10 元组：
#   (key, label, hint, kind, choices, flag, cfg_key, group, adv, mode)
#   kind  : int / num（数值输入）| combo（下拉）| combo_edit（可下拉可手输）
#   group : PARAM_GROUPS 的键（界面按组显示）
#   adv   : False=常用（默认显示）；True=高级（打开「高级参数」开关后才显示）
#   mode  : "" 自动（有 flag 写引擎参数 args，有 cfg_key 写顶层配置键）
#           arg / user（args+user_args）/ cfg / cfg_int / cfg_num / cfg_bool / cfg_list
#           flag_switch / neg_switch / resident_experts / hy4_drafting / env / env_bool
#           vision_max / vision_min / sampling / mcp / special
PARAM_GROUPS = {
    "basic": "基础",
    "ctx": "上下文 / KV",
    "mem": "显存 / 内存",
    "draft": "草稿 / 投机",
    "vision": "视觉",
    "gpu": "多卡 / 分层",
    "serve": "服务 / 接口",
    "think": "思考 / 采样",
    "cache": "缓存 / 性能",
    "tools": "工具（MCP）",
}
SW_DEFAULT = "auto"          # 自动/引擎默认占位（逻辑上 auto 与留空等价）
UNSET_WORDS = ("", "auto", "默认", "默认（不写）")


def _P(key, label, hint, kind="combo", choices=None, flag="", cfg_key="",
       group="basic", adv=False, mode=""):
    return (key, label, hint, kind, choices, flag, cfg_key, group, adv, mode)


def _shared_serve_adv() -> list:
    """各家族共用的服务 / 采样 / 思考 / 工具（MCP）高级参数（顶层 run config 键，官方 serve 读取）。"""
    return [
        _P("max_tokens", "输出上限 token", "请求未带 max_tokens 时的默认输出上限（顶层 max_tokens）",
           "int", None, "", "max_tokens", "serve", True, "cfg_int"),
        _P("lazy_load", "延迟加载", "on=启动时不加载模型，首次请求才加载",
           "combo", [SW_DEFAULT, "on", "off"], "", "lazy_load", "serve", True, "cfg_bool"),
        _P("idle_unload_s", "空闲卸载（秒）", "多久无请求后卸载模型；留空/0 不卸载",
           "num", None, "", "idle_unload_s", "serve", True, "cfg_num"),
        _P("engine_silence_s", "引擎无响应超时（秒）", "引擎多久无输出视为卡死（官方默认 300）",
           "int", None, "", "engine_silence_s", "serve", True, "cfg_int"),
        _P("api_monitor", "请求记录 api_monitor", "on=内存保留最近 100 次请求的提示与回答（/api-monitor）",
           "combo", [SW_DEFAULT, "on", "off"], "", "api_monitor", "serve", True, "cfg_bool"),
        _P("aliases", "模型别名", "逗号分隔：客户端可用的其它模型名",
           "combo_edit", ["auto"], "", "aliases", "serve", True, "cfg_list"),
        _P("max_queue", "最大排队数", "槽位全忙时最多排队多少个请求（0–4096，官方 --max-queue）",
           "int", None, "", "max_queue", "serve", True, "cfg_int"),
        _P("queue_timeout", "排队超时（秒）", "排队等待首个引擎响应的时间上限（需先填最大排队数）",
           "num", None, "", "queue_timeout", "serve", True, "cfg_num"),
        _P("reasoning_budget_tokens", "思考预算 token", "每个请求的思考上限（0 或留空 = 不限）",
           "int", None, "", "reasoning_budget_tokens", "think", True, "cfg_int"),
        _P("effort_position", "推理强度位置", "end=把非默认推理强度放到末尾系统轮，改档可复用缓存",
           "combo", [SW_DEFAULT, "start", "end"], "", "effort_position", "think", True, "cfg"),
        _P("anthropic_thinking", "Anthropic 思考", "model=按模型默认思考；on_request=仅请求要求时思考",
           "combo", [SW_DEFAULT, "model", "on_request"], "", "anthropic_thinking", "think", True, "cfg"),
        _P("fit_max_tokens", "裁剪超长输出上限", "on=输出上限超出剩余上下文时自动缩短（默认 on）；off=返回 400",
           "combo", [SW_DEFAULT, "on", "off"], "", "fit_max_tokens", "think", True, "cfg_bool"),
        _P("temperature", "温度 Temperature", "未指定采样温度时的默认值（留空=模型默认）",
           "combo_edit", ["auto", "0.6", "0.7", "1.0"], "", "temperature", "think", True, "sampling"),
        _P("top_p", "Top-P", "核采样阈值（0–1，留空=模型默认）",
           "combo_edit", ["auto", "0.9", "0.95", "1.0"], "", "top_p", "think", True, "sampling"),
        _P("top_k", "Top-K", "只从概率最高的 K 个 token 采样（1–64）",
           "int", None, "", "top_k", "think", True, "sampling"),
        _P("min_p", "Min-P", "相对最高概率的最低保留阈值（0–1）",
           "combo_edit", ["auto", "0.0", "0.05", "0.1"], "", "min_p", "think", True, "sampling"),
        _P("mcp_timeout_s", "MCP 工具超时（秒）", "单次 MCP 工具调用超时（官方默认 60）",
           "int", None, "", "timeout_s", "tools", True, "mcp"),
        _P("mcp_max_rounds", "MCP 最大轮数", "一次回答里最多连续调用几轮工具（官方默认 8）",
           "int", None, "", "max_rounds", "tools", True, "mcp"),
        _P("mcp_max_result_chars", "MCP 结果字符上限", "单条工具结果最多保留多少字符（官方默认 20000）",
           "int", None, "", "max_result_chars", "tools", True, "mcp"),
    ]


PARAMS = [
    # ---- 常用参数（不开高级参数时只显示这些，保持简单明了） ----
    _P("port",              "端口",            "服务监听端口", "int", None, "", "port", "basic"),
    _P("max_context",       "最大上下文",      "上下文窗口上限（支持 128K–512K/1M）",
       "int", None, "--max-context", "", "ctx"),
    _P("prefill",           "预填充长度",      "auto=终端按显存自动选块；填数字=固定（写入 user_args，防止被终端改写）",
       "combo_edit", ["auto", "2048", "4096", "8192", "16384"], "--prefill", "", "ctx", False, "special"),
    _P("kv",                "KV 量化",         "Qwen4 支持 int8/fp16/fp8/k8v4/q4_0（q8_0 为旧档保留）",
       "combo", ["int8", "fp16", "fp8", "k8v4", "q4_0", "q8_0"], "--kv", "", "ctx"),
    _P("kv_resident",       "KV 常驻",         "常驻 KV cache 层数（--kv-resident）；auto=由引擎/终端决定",
       "int", None, "--kv-resident", "", "ctx", False),
    _P("drafting",          "草稿器（MTP/DFlash2）", "off=关闭；mtp=MTP 草稿层；dflash2=DFlash2 草稿器",
       "combo", ["off", "mtp", "dflash2"], "", "drafting", "draft", False, "special"),
    _P("spec",              "DFlash2 草稿深度", "DFlash2 投机窗口（--spec，写入 user_args）；auto 或留空由终端决定（12GB 卡实跑 6，推荐 6）；MTP 模式无效",
       "int", None, "", "", "draft", False, "special"),
    _P("effort",            "推理强度",        "xhigh > high > low > off", "combo", ["xhigh", "high", "low", "off"], "", "effort", "think", False),
    _P("vision",            "视觉",            "off=关闭；on（GPU 动态）=弹性 GPU 视觉（12GB 可用）；on（CPU）=CPU 读图",
       "combo", ["off", "on（GPU 动态）", "on（CPU）"], "", "", "vision", False, "special"),
    _P("parallel",          "并发请求数",      "同时处理的请求数（auto=按显卡算，通常 1；多并发会占用更多 KV/槽位显存）",
       "int", None, "", "parallel", "serve", False, "cfg_int"),
    _P("expert_cache",      "专家缓存",        "auto=按显存自动；off=关闭；也可填显存专家槽位数（--expert-cache）",
       "combo_edit", ["auto", "off"], "--expert-cache", "", "mem", False),
    _P("vram_reserve_mib",  "预留显存 MiB",    "留给其他程序的显存 MiB（--vram-reserve-mib）",
       "int", None, "--vram-reserve-mib", "", "mem", False),
    _P("resident_headroom", "RAM 余量 GiB",    "专家进内存的 RAM 余量，越低越多（默认 3 最优）",
       "int", None, "", "", "mem", False, "special"),
    _P("gpu",               "GPU 编号",        "多卡时指定 GPU 索引", "int", None, "", "gpu", "mem", False, "special"),
    _P("gpus_asked",        "多 GPU 询问",     "是否让启动器/终端按可用显存自动选择多卡",
       "combo", ["on", "off"], "", "gpus_asked", "mem", False, "special"),
    _P("mtp_spec",          "MTP 草稿深度",    "MTP 一次预测的 token 数（默认 3 最优，越大接受率越低；仅 MTP 草稿器生效）",
       "int", None, "", "", "draft", False, "special"),
    _P("thinking",          "思考模式",        "on=高思考，off=关闭（与推理强度重叠）", "combo", ["on", "off"], "", "thinking", "think", False),
    _P("engram",            "engram 表",       "builtin=内置 IQ4_NL 表；q8_0=高精度表（需在路径页填表文件）",
       "combo", ["builtin（内置 IQ4_NL）", "q8_0（高精度）"], "", "", "ctx", False, "special"),
    _P("memory_guard",      "内存守卫",        "Terminal 自动内存 guard", "combo", ["off", "on"], "", "memory_guard", "serve", False, "special"),
    # ---- 高级参数（打开「高级参数」开关后才显示；auto/留空=不写进配置、沿用官方模板） ----
    _P("kv_grow",           "KV 弹性增长",     "on=KV 按实际到达的 token 增长，省出的显存给专家缓存（仅单卡 + 专家画像生效）",
       "combo", [SW_DEFAULT, "on", "off"], "--kv-grow", "", "ctx", True, "flag_switch"),
    _P("vram_elastic",      "弹性显存分段",    "on=专家缓存分段持有，可在请求间借出显存（POST /v1/vram）",
       "combo", [SW_DEFAULT, "on", "off"], "", "vram_elastic", "mem", True, "cfg_bool"),
    _P("vram_segment_mib",  "弹性分段 MiB",    "弹性显存分段大小（引擎默认 512，至少 64）",
       "int", None, "", "vram_segment_mib", "mem", True, "cfg_int"),
    _P("pool_workers",      "CPU 专家池线程",  "CPU 专家池线程数（--pool-workers，默认按物理核自动）",
       "int", None, "--pool-workers", "", "mem", True, "arg"),
    _P("pool_affinity",     "CPU 池选核策略",  "all / auto / p-cores / measure（--pool-affinity，默认 auto）",
       "combo", ["auto", "all", "p-cores", "measure"], "--pool-affinity", "", "mem", True, "arg"),
    _P("mmap_experts",      "专家用 mmap",     "on=专家缓存改用文件映射（不常驻内存 arena）",
       "combo", [SW_DEFAULT, "on", "off"], "--mmap-experts", "", "mem", True, "flag_switch"),
    _P("gpu_order",         "GPU 排序",        "auto=按速度重排；as_given=保持配置顺序（多卡分层时）",
       "combo", ["auto", "as_given"], "", "gpu_order", "gpu", True, "cfg"),
    _P("layer_split",       "分层切分",        "多卡分层：auto 或递增切分点（如 18 或 16,32）",
       "combo_edit", ["auto", "18", "16,32"], "", "layer_split", "gpu", True, "cfg"),
    _P("split_skip_if_fits", "放得下就单卡",   "on=模型能装进一张卡时只跑单卡",
       "combo", [SW_DEFAULT, "on", "off"], "", "split_skip_if_fits", "gpu", True, "cfg_bool"),
    _P("draft_conf",        "DFlash2 置信阈值", "DFlash2 窗口提前结束阈值（--draft-conf，写入 user_args）；auto=按显卡自动（官方 0.35）",
       "combo_edit", ["auto", "0.35", "0.5", "0.7", "0.8"], "--draft-conf", "", "draft", True, "user"),
    _P("spec_min_p",        "MTP 置信阈值",    "MTP 多猜一个 token 所需置信度（--spec-min-p，官方常见 0.5）",
       "combo_edit", ["auto", "0.5", "0.3", "0.7"], "--spec-min-p", "", "draft", True, "user"),
    _P("spec_long_ctx",     "长文单步阈值",    "提示词超过 N token 时每次只猜 1 个（--spec-long-ctx，0=关）",
       "int", None, "--spec-long-ctx", "", "draft", True, "user"),
    _P("mtp_q4",            "MTP 4-bit 投影",  "all / proj / head：MTP 投影层用 4-bit 省显存（--mtp-q4）",
       "combo", [SW_DEFAULT, "all", "proj", "head"], "--mtp-q4", "", "draft", True, "user"),
    _P("mtp_hnorm",         "MTP 归一化",      "pooled=四流共用一次 RMS（默认）；stream=每流一次（--mtp-hnorm）",
       "combo", [SW_DEFAULT, "pooled", "stream"], "--mtp-hnorm", "", "draft", True, "user"),
    _P("mtp_window",        "MTP 窗口上限",    "MTP 窗口最多覆盖多少 token（--mtp-window）",
       "int", None, "--mtp-window", "", "draft", True, "user"),
    _P("suffix_draft",      "后缀重复草稿",    "从上下文里重复出现的后缀草拟（--suffix-draft N，0=只用 MTP）",
       "int", None, "--suffix-draft", "", "draft", True, "user"),
    _P("lookup_max_t",      "提示词查找窗口",  "按提示词里重复片段草拟的最大窗口（--lookup-max-t，≤16，0=关）",
       "int", None, "--lookup-max-t", "", "draft", True, "user"),
    _P("batch_mtp",         "并发也跑 MTP",    "on=多请求并发时每个槽位也各自验证 MTP 草稿（--batch-mtp）",
       "combo", [SW_DEFAULT, "on", "off"], "--batch-mtp", "", "draft", True, "flag_switch"),
    _P("vision_max_tokens", "视觉最大 token",  "每张图片最多编码成多少 token（vision.max_tokens，默认 1024）",
       "int", None, "", "max_tokens", "vision", True, "vision_max"),
    _P("vision_min_tokens", "视觉最小 token",  "每张图片最少编码成多少 token（vision.min_tokens）",
       "int", None, "", "min_tokens", "vision", True, "vision_min"),
    _P("prompt_cache",      "提示词缓存份数",  "保留多少份对话检查点（--prompt-cache，官方默认 6）",
       "int", None, "--prompt-cache", "", "cache", True, "user"),
    _P("prompt_cache_every", "检查点间隔 token", "每隔多少新 token 也存一份检查点（--prompt-cache-every，0=关）",
       "int", None, "--prompt-cache-every", "", "cache", True, "user"),
    _P("prompt_cache_spread", "分散提示词检查点", "on=检查点从对话末尾往回分散保留（--prompt-cache-spread）",
       "combo", [SW_DEFAULT, "on", "off"], "--prompt-cache-spread", "", "cache", True, "flag_switch"),
    _P("conversation_cache_mib", "对话停泊缓存 MiB", "驻留内存的对话缓存预算（--conversation-cache-mib，0=关）",
       "int", None, "--conversation-cache-mib", "", "cache", True, "user"),
    _P("conversation_cache_slots", "对话停泊槽数", "最多停泊多少段对话（--conversation-cache-slots，默认 4）",
       "int", None, "--conversation-cache-slots", "", "cache", True, "user"),
    _P("deterministic",     "确定性输出",      "on=同一提示与设置每次答案一致（--deterministic，略慢约 3%）",
       "combo", [SW_DEFAULT, "on", "off"], "--deterministic", "", "cache", True, "flag_switch"),
] + _shared_serve_adv()

# 1.8.3：运行参数按模型家族切换（Qwen4 保持原表；Hy4.1 / DeepSeek / 主引擎按官方源码确认的选项列出）
PARAMS_HY4 = [
    # ---- 常用 ----
    _P("port",             "端口",       "服务监听端口", "int", None, "", "port", "basic"),
    _P("max_context",      "最大上下文", "Hy4.1-Flash 上下文窗口（--context）；官方默认 131072（128K）",
       "int", None, "--context", "", "ctx"),
    _P("kv",               "KV 量化",    "int8 → --kv q8_0；fp16 → --kv f16；auto=引擎默认（fp16）",
       "combo", ["auto", "int8", "fp16"], "--kv", "", "ctx"),
    _P("kv_resident",      "KV 常驻",    "常驻显存/内存的 KV token 数（--kv-resident）；auto=由终端按显存自动",
       "int", None, "--kv-resident", "", "ctx"),
    _P("parallel",         "并发请求数", "同时处理的请求数（配置键 parallel，官方默认 1）",
       "int", None, "", "parallel", "serve", False, "cfg_int"),
    _P("vision_mode",      "视觉设备",   "视觉编码器位置（--vision-mode）：auto / cpu / gpu；仅模板含视觉投影时生效（官方 <22GB 默认 cpu）",
       "combo", ["auto", "cpu", "gpu"], "", "vision_mode", "vision", False, "special"),
    _P("reasoning_effort", "推理强度",   "auto / none / low / high / max；2 档构建只接受 high/none，AngelSlim 4 档还支持 low/max",
       "combo", ["auto", "none", "low", "high", "max"], "", "reasoning_effort", "think", False, "cfg"),
    # ---- 高级 ----
    _P("expert_vram",      "GPU 专家预算 GiB", "显卡上放多少专家（--expert-vram；auto=按显存自动）",
       "num", None, "--expert-vram", "", "mem", True, "arg"),
    _P("resident_experts", "专家分驻显存/内存", "on=专家分驻显存与内存（--resident-experts）；off=不分驻（--no-resident-experts）",
       "combo", [SW_DEFAULT, "on", "off"], "", "", "mem", True, "resident_experts"),
    _P("hy4_drafting",     "草稿器开关", "off=关闭草稿器（--draft off）；on=启用内置 DFly/MTP 草稿",
       "combo", [SW_DEFAULT, "on", "off"], "", "drafting", "draft", True, "hy4_drafting"),
    _P("draft_tokens",     "草稿 token 数", "每次验证的草稿数（--draft-tokens；MTP 1–7，DFly 1–5，默认 3）",
       "int", None, "--draft-tokens", "", "draft", True, "arg"),
    _P("draft_window",     "草稿窗口策略", "草稿窗口结束方式（--draft-window，默认 confidence）",
       "combo", [SW_DEFAULT, "confidence"], "--draft-window", "", "draft", True, "arg"),
    _P("pool_workers",     "CPU 专家线程", "CPU 专家工作线程数（STRATA_HY4_FLASH_CPU_WORKERS，0=按物理核自动）",
       "int", None, "STRATA_HY4_FLASH_CPU_WORKERS", "", "mem", True, "env"),
    _P("prefill_chunk",    "预填充块 token", "预填充每块 token 数（STRATA_HY4_FLASH_PREFILL_CHUNK：auto/512/1024/2048/4096）",
       "combo_edit", ["auto", "512", "1024", "2048", "4096"], "STRATA_HY4_FLASH_PREFILL_CHUNK", "", "ctx", True, "env"),
    _P("prefill_borrow",   "预填充借用显存", "on=预填充可借用专家池显存（1）；off=禁用（0）",
       "combo", [SW_DEFAULT, "on", "off"], "STRATA_HY4_FLASH_PREFILL_BORROW", "", "ctx", True, "env_bool"),
    _P("engram_io",        "Engram 读取方式", "mmap=走页缓存（默认）；direct=直接 I/O，不占页缓存",
       "combo", [SW_DEFAULT, "mmap", "direct"], "STRATA_HY4_FLASH_ENGRAM_IO", "", "cache", True, "env"),
    _P("session_cache_max_gib", "会话缓存 GiB", "会话缓存总上限（--session-cache-max-gib，0=关）",
       "num", None, "--session-cache-max-gib", "", "cache", True, "arg"),
    _P("session_cache_slots", "会话缓存槽位", "最多缓存多少段会话（--session-cache-slots）",
       "int", None, "--session-cache-slots", "", "cache", True, "arg"),
] + _shared_serve_adv()

PARAMS_DSV41 = [
    # ---- 常用 ----
    _P("port",             "端口",       "服务监听端口", "int", None, "", "port", "basic"),
    _P("max_context",      "最大上下文", "DeepSeek-V4.1 上下文窗口（--max-context）；官方默认 131072，最高 1M",
       "int", None, "--max-context", "", "ctx"),
    _P("parallel",         "并发请求数", "同时处理的请求数（--parallel，1–8）；官方默认 1",
       "int", None, "--parallel", "", "serve"),
    _P("vision_mode",      "视觉设备",   "视觉编码器位置（--vision-mode，auto/cpu/gpu；默认按显存：<22GB→cpu，≥24GB/UMA→gpu）；仅模板含 --mmproj 时生效",
       "combo", ["auto", "cpu", "gpu"], "", "vision_mode", "vision", False, "special"),
    _P("dspark",           "草稿器（DSpark-3）", "auto=启用（默认，7.92 GiB 自适应回退）；off=关闭",
       "combo", ["auto", "off"], "", "drafting", "draft", False, "special"),
    _P("reasoning_effort", "推理强度",   "auto / none / low / medium / high / max（默认 high）",
       "combo", ["auto", "none", "low", "medium", "high", "max"], "", "reasoning_effort", "think", False, "cfg"),
    # ---- 高级 ----
    _P("vision_resident",  "视觉常驻显存", "on=视觉编码器常驻显存（--vision-resident）；auto/off=懒加载弹性视觉（默认 0 MiB 常驻）",
       "combo", [SW_DEFAULT, "on", "off"], "--vision-resident", "", "vision", True, "flag_switch"),
    _P("gpus",             "多 GPU 列表", "多卡时指定参与的 GPU 索引，如 0,1（--gpus）",
       "combo_edit", ["0,1"], "--gpus", "", "gpu", True, "arg"),
] + _shared_serve_adv()

# 2.0.1：主引擎（Qwen3.8-Flash-Next / Qwen3.6）自己的参数表——官方 args 是 --native/--max-context/
# --prefill/--kv/--mtp 值参数；不写 --mtp 即默认 Drafting Auto。KV 官方合法值 fp32/fp16/fp8/fp4。
PARAMS_MAIN = [
    # ---- 常用 ----
    _P("port",        "端口",       "服务监听端口", "int", None, "", "port", "basic"),
    _P("max_context", "最大上下文", "上下文窗口（--max-context）；官方默认 131072（128K）",
       "int", None, "--max-context", "", "ctx"),
    _P("prefill",     "预填充长度", "官方默认 auto；数字会固定预填充块（--prefill，写入配置）",
       "combo_edit", ["auto", "2048", "4096", "8192", "16384"], "--prefill", "", "ctx"),
    _P("kv",          "KV 量化",    "Flash-Next / Qwen3.6 支持 fp32 / fp16 / fp8 / fp4（auto=引擎默认）",
       "combo", ["auto", "fp32", "fp16", "fp8", "fp4"], "--kv", "", "ctx", False, "arg"),
    _P("parallel",    "并发请求数", "同时处理的请求数（配置键 parallel）；官方默认 1",
       "int", None, "", "parallel", "serve", False, "cfg_int"),
    # ---- 高级 ----
    _P("mtp",         "MTP 草稿层", "off=关闭 MTP 草稿层（省约 1GB 显存，略慢）；on=启用（默认）；auto=按引擎默认",
       "combo", [SW_DEFAULT, "on", "off"], "", "mtp", "draft", True, "cfg_bool"),
    _P("drafting",    "草稿器选择", "auto=自动（DFlash2 或 MTP）；mtp / dflash2 / off",
       "combo", ["auto", "mtp", "dflash2", "off"], "", "drafting", "draft", True, "cfg"),
    _P("spec",        "草稿深度（--spec）", "投机验证窗口大小（写入 user_args）；auto=引擎默认",
       "int", None, "--spec", "", "draft", True, "user"),
    _P("draft_conf",  "DFlash2 置信阈值", "DFlash2 窗口提前结束阈值（--draft-conf，写入 user_args）；auto=自动",
       "combo_edit", ["auto", "0.35", "0.5", "0.7", "0.8"], "--draft-conf", "", "draft", True, "user"),
    _P("batch_mtp",   "并发也跑 MTP", "on=多请求并发时每个槽位也验证 MTP 草稿（--batch-mtp）",
       "combo", [SW_DEFAULT, "on", "off"], "--batch-mtp", "", "draft", True, "flag_switch"),
    _P("kv_resident", "KV 常驻", "常驻 KV cache 的 token 数（--kv-resident）",
       "int", None, "--kv-resident", "", "ctx", True, "arg"),
    _P("vram_reserve_mib", "预留显存 MiB", "留给其他程序的显存（--vram-reserve-mib）",
       "int", None, "--vram-reserve-mib", "", "mem", True, "arg"),
    _P("expert_cache", "专家缓存", "auto=自动；off=关闭；或填专家槽位数（--expert-cache）",
       "combo_edit", ["auto", "off"], "--expert-cache", "", "mem", True, "arg"),
    _P("pool_workers", "CPU 专家池线程", "CPU 专家池线程数（--pool-workers）",
       "int", None, "--pool-workers", "", "mem", True, "arg"),
    _P("layer_split", "分层切分", "多卡分层：auto 或递增切分点（如 18 或 16,32）",
       "combo_edit", ["auto", "18", "16,32"], "", "layer_split", "gpu", True, "cfg"),
    _P("gpu_order",   "GPU 排序", "auto=按速度重排；as_given=保持配置顺序",
       "combo", ["auto", "as_given"], "", "gpu_order", "gpu", True, "cfg"),
    _P("split_skip_if_fits", "放得下就单卡", "on=模型能装进一张卡时只跑单卡",
       "combo", [SW_DEFAULT, "on", "off"], "", "split_skip_if_fits", "gpu", True, "cfg_bool"),
    _P("vram_elastic", "弹性显存分段", "on=专家缓存分段持有，可在请求间借出显存",
       "combo", [SW_DEFAULT, "on", "off"], "", "vram_elastic", "mem", True, "cfg_bool"),
    _P("vram_segment_mib", "弹性分段 MiB", "弹性显存分段大小（引擎默认 512）",
       "int", None, "", "vram_segment_mib", "mem", True, "cfg_int"),
    _P("prompt_cache_spread", "分散提示词检查点", "on=检查点从对话末尾往回分散保留（--prompt-cache-spread）",
       "combo", [SW_DEFAULT, "on", "off"], "--prompt-cache-spread", "", "cache", True, "flag_switch"),
    _P("vision_max_tokens", "视觉最大 token", "每张图片最多编码成多少 token（vision.max_tokens，默认 1024）",
       "int", None, "", "max_tokens", "vision", True, "vision_max"),
    _P("vision_min_tokens", "视觉最小 token", "每张图片最少编码成多少 token（vision.min_tokens）",
       "int", None, "", "min_tokens", "vision", True, "vision_min"),
] + _shared_serve_adv()

# 鼠标悬浮在参数项上时，窗口底部显示的提示（“官方默认：xxx   说明”）
PARAM_TIPS = {
    "qwen4": {
        "port": "官方默认：8080    本地服务监听端口（http://127.0.0.1:端口，OpenAI 兼容 /v1）",
        "prefill": "官方默认：auto    0.2.47+ 终端按显存自动选预填块（12GB 卡实跑 8192）；填数字会写进 user_args 固定住，不再被终端改写",
        "max_context": "参考：262144（Qwen4 训练上限 256K）    上下文窗口上限；越大 KV 缓存越占显存/内存，256K 需配合 kv-resident / KV 量化",
        "spec": "官方推荐：6    DFlash2 投机窗口（--spec，写入 user_args），窗口越大单步草稿越多但接受率下降；MTP 模式无效",
        "vram_reserve_mib": "常用：512（12GB 卡 WDDM 安全线 960）    留给其他程序的显存 MiB；余量过低时驱动可能把显存换页到内存导致掉速",
        "resident_headroom": "启动器默认：3    专家进内存的 RAM 余量 GiB；越低越多专家常驻内存，过低则启动时 RAM 不足会回退 experts via mmap",
        "kv_resident": "常用：16384    KV 常驻（--kv-resident）token 数，超出部分流式存放；按显存和上下文长度调整",
        "kv": "常用：int8    官方 Qwen4 支持 int8 / fp16 / fp8 / k8v4 / q4_0（q8_0 为旧档）；q4_0 最省显存但有损，换档建议实测",
        "expert_cache": "官方默认：auto    专家缓存策略；auto 由引擎按显存自动决定，off 关闭，或填显存专家槽位数 (--expert-cache)",
        "drafting": "常用：dflash2（DFlash2 块草稿）或 mtp（MTP 草稿层）；auto 由终端决定，off 关闭草稿器",
        "mtp_spec": "官方推荐：3    MTP 一次预测的 token 数（越大接受率越低）；对 Qwen4 写入 run 配置 qwen4_mtp_spec，DFlash2 模式无效",
        "effort": "官方默认：high    推理强度：xhigh > high > low > off（off 立即回答，high 更会思考）",
        "thinking": "官方默认：on    on=高思考（等同 effort high），off=关闭思考（与推理强度重叠）",
        "vision": "默认：on（CPU）    off 关闭；on（GPU 动态）=0.2.48 弹性 GPU 视觉（12GB 卡临时挪专家做完立即释放）；on（CPU）=CPU 读图",
        "engram": "官方默认：builtin（内置 IQ4_NL 表，即分片2 Q4_K_XL 共享表）    q8_0 为高精度表（需在路径页填表文件）",
        "memory_guard": "默认：关闭（填了 RAM 余量时）    Terminal 0.2.29 的 Windows 自动内存 guard；与“RAM 余量”同时开启会互相覆盖",
        "gpu": "默认：0    多卡时指定主 GPU 索引",
        "gpus_asked": "默认：on    是否允许启动器/终端按可用显存自动选择多卡",
        "parallel": "官方默认：自动（按显卡算，12GB 约 1，24GB 约 3，最多 8）    同时处理的请求数；多并发会占用更多 KV/槽位显存",
        "draft_conf": "官方默认：auto（按显卡自动，官方 0.35）    auto/留空=不写，由终端按显卡决定；填数值写入 user_args，置信度低于它时提前结束 DFlash2 窗口",
        "spec_min_p": "MTP 扩展窗口所需置信度（--spec-min-p，官方 setup 常写 0.5）；MTP 模式专用",
        "spec_long_ctx": "提示词达到 N token 后每次只猜 1 个（--spec-long-ctx）；长文想稳可填，0=关闭",
        "mtp_q4": "MTP 投影/头用 4-bit 省显存（--mtp-q4）；head/all 需要 draft_vocab.bin",
        "mtp_hnorm": "MTP 隐藏状态归一化方式（--mtp-hnorm，默认 pooled）；不懂别改",
        "mtp_window": "MTP 窗口上限 token（--mtp-window），默认按 --spec；长文可用来压低窗口",
        "batch_mtp": "多请求并发时每槽位也验 MTP（--batch-mtp），需要足够显存，且 --batch 槽位 >1 才有意义",
        "suffix_draft": "后缀重复草拟（--suffix-draft，默认 3，0=只用 MTP）；文本重复多时有效",
        "lookup_max_t": "提示词查找草拟最大窗口（--lookup-max-t，默认 12，0=关）",
        "kv_grow": "KV 弹性增长（--kv-grow）：KV 只按实际到达 token 占显存；仅单卡 + --expert-profile 有效",
        "vram_elastic": "弹性显存分段（vram_elastic）：配合 POST /v1/vram 在请求间借出显存",
        "pool_workers": "CPU 专家池线程数（--pool-workers）；0=按物理核自动",
        "pool_affinity": "CPU 池选核定大小策略（--pool-affinity）；一般保持默认",
        "mmap_experts": "专家改用文件映射（--mmap-experts）；默认优先常驻内存 arena",
        "layer_split": "多卡分层切分（配置键 layer_split）：auto 或递增切分点（如 18 或 16,32）",
        "gpu_order": "多卡顺序（配置键 gpu_order）：auto 按速度排，as_given 保持配置顺序",
        "split_skip_if_fits": "模型能装进一张卡时只跑单卡（split_skip_if_fits）",
        "vision_max_tokens": "每张图最多多少视觉 token（vision.max_tokens，默认 1024）；小字/表格可调到 1600–2048（更吃显存）",
        "vision_min_tokens": "每张图最少多少视觉 token（vision.min_tokens）；手填才写进 vision 段",
        "max_tokens": "顶层 max_tokens：请求不传输出上限时的默认上限；也影响 /v1/models 的 limit.output",
        "temperature": "采样温度（sampling.temperature）：请求不带时用它，0=贪心；不写用模型卡默认（思考 1.0 / 非思考 0.7）",
        "top_p": "核采样（sampling.top_p，0–1）；不写用模型卡默认",
        "top_k": "只从最高概率的 K 个 token 采样（sampling.top_k，1–64）",
        "min_p": "相对最高概率的最低保留阈值（sampling.min_p，0–1）",
        "prompt_cache": "保留多少份对话检查点（--prompt-cache，默认 6，0=每次重读）",
        "prompt_cache_every": "每隔多少新 token 存一份检查点（--prompt-cache-every，默认 16384，0=关）",
        "prompt_cache_spread": "检查点从对话末尾往回分散保留（--prompt-cache-spread），改写历史后少重读",
        "conversation_cache_mib": "驻留内存的对话缓存预算 MiB（--conversation-cache-mib，0=关）",
        "conversation_cache_slots": "最多停泊多少段对话（--conversation-cache-slots，默认 4）",
        "deterministic": "同提示同设置每次答案一致（--deterministic），解码约慢 3%",
        "reasoning_budget_tokens": "每个请求思考上限 token（顶层 reasoning_budget_tokens，0/空=不限）",
        "effort_position": "推理强度放哪（effort_position）：end 放末尾系统轮，改档可复用缓存",
        "anthropic_thinking": "Anthropic 请求未要求思考时：model 按模型默认，on_request 不思考",
        "fit_max_tokens": "输出上限超出剩余上下文时自动缩短（fit_max_tokens，默认 on）",
        "lazy_load": "启动时不加载模型，首次请求才加载（lazy_load）",
        "idle_unload_s": "多久无请求后卸载模型（idle_unload_s，秒；0=不卸载）",
        "engine_silence_s": "引擎多久无输出判卡死（engine_silence_s，默认 300 秒）",
        "api_monitor": "保留最近 100 次请求的提示与回答供 /api-monitor 查看（api_monitor）",
        "aliases": "客户端可用的其它模型名（aliases，逗号分隔）",
        "max_queue": "槽位全满后最多排队请求数（max_queue，0–4096）；超出的返回 429",
        "queue_timeout": "排队等待首个引擎响应上限秒数（queue_timeout，需配最大排队数）",
        "mcp_timeout_s": "单次 MCP 工具调用超时秒（mcp.timeout_s，默认 60）",
        "mcp_max_rounds": "一次回答最多连续工具轮数（mcp.max_rounds，默认 8）",
        "mcp_max_result_chars": "单条工具结果最多保留字符数（mcp.max_result_chars，默认 20000）",
    },
    "hy4": {
        "port": "官方默认：8080    本地服务监听端口",
        "max_context": "官方默认：131072（128K）    Hy4.1-Flash 上下文窗口（--context）；越大 KV 占用越多",
        "kv": "官方默认：fp16    KV 精度：int8 → --kv q8_0，fp16 → --kv f16（fp16 只有引擎支持 kv_q8 时才写 flag）",
        "kv_resident": "官方默认：自动    常驻显存/内存的 KV token 数（--kv-resident）；留空由终端按显存与上下文计算",
        "parallel": "官方默认：1    同时处理的请求数（配置键 parallel，serve 自动加 --parallel）",
        "vision_mode": "官方默认：按显存自动（<22GB 用 cpu，≥24GB / UMA 用 gpu）    视觉编码器运行位置（--vision-mode）；需模板含 --vision-shard",
        "reasoning_effort": "官方默认：high    推理强度 none / low / high / max；2 档构建只接受 high/none，AngelSlim 4 档还支持 low/max",
        "expert_vram": "GPU 上给专家留多少 GiB（--expert-vram）；留空由引擎按可用显存自动",
        "resident_experts": "专家分驻显存与内存（--resident-experts / --no-resident-experts）；低内存设备用 on",
        "hy4_drafting": "草稿器开关（配置键 drafting）：off=关闭；on=启用内置 DFly2.1/MTP 草稿",
        "draft_tokens": "每次验证的草稿 token 数（--draft-tokens；MTP 1–7，DFly 1–5，默认 3）",
        "draft_window": "草稿窗口结束策略（--draft-window，默认 confidence）",
        "pool_workers": "CPU 专家线程数（STRATA_HY4_FLASH_CPU_WORKERS，写入 run config env；0=自动）",
        "prefill_chunk": "预填充每块 token 数（STRATA_HY4_FLASH_PREFILL_CHUNK）；留空按硬件自动",
        "prefill_borrow": "预填充借用专家池显存（STRATA_HY4_FLASH_PREFILL_BORROW：1 允许 / 0 禁止）",
        "engram_io": "Engram 表读取方式（STRATA_HY4_FLASH_ENGRAM_IO：mmap=页缓存 / direct=直接 I/O）",
        "session_cache_max_gib": "会话缓存总上限 GiB（--session-cache-max-gib，0=关）",
        "session_cache_slots": "最多缓存多少段会话（--session-cache-slots）",
        "max_tokens": "顶层 max_tokens：请求不传输出上限时的默认上限",
        "temperature": "采样温度（sampling.temperature）：不写用模型卡默认（Hy4 默认 0.9）",
        "top_p": "核采样（sampling.top_p，0–1）",
        "top_k": "只从最高概率的 K 个 token 采样（sampling.top_k，1–64，-1=不限制）",
        "min_p": "相对最高概率的最低保留阈值（sampling.min_p，0–1）",
        "mcp_timeout_s": "单次 MCP 工具调用超时秒（mcp.timeout_s，默认 60）",
        "mcp_max_rounds": "一次回答最多连续工具轮数（mcp.max_rounds，默认 8）",
        "mcp_max_result_chars": "单条工具结果最多保留字符数（mcp.max_result_chars，默认 20000）",
        "reasoning_budget_tokens": "每个请求思考上限 token（顶层 reasoning_budget_tokens，0/空=不限）",
        "effort_position": "推理强度放哪（effort_position）：end 放末尾系统轮",
        "anthropic_thinking": "Anthropic 请求未要求思考时：model 按模型默认，on_request 不思考",
        "fit_max_tokens": "输出上限超出剩余上下文时自动缩短（fit_max_tokens，默认 on）",
        "lazy_load": "启动时不加载模型，首次请求才加载（lazy_load）",
        "idle_unload_s": "多久无请求后卸载模型（idle_unload_s，秒；0=不卸载）",
        "engine_silence_s": "引擎多久无输出判卡死（engine_silence_s，默认 300 秒）",
        "api_monitor": "保留最近 100 次请求记录供 /api-monitor 查看（api_monitor）",
        "aliases": "客户端可用的其它模型名（aliases，逗号分隔）",
        "max_queue": "槽位全满后最多排队请求数（max_queue，0–4096）",
        "queue_timeout": "排队等待首个引擎响应上限秒数（queue_timeout，需配最大排队数）",
    },
    "dsv41": {
        "port": "官方默认：8080    本地服务监听端口",
        "max_context": "官方默认：131072（128K，最高 1M）    DeepSeek-V4.1 上下文窗口（--max-context）",
        "parallel": "官方默认：1    同时处理的请求数（--parallel，1–8）；多会话并发时设大",
        "vision_mode": "官方默认：按显存自动（<22GB 用 cpu，≥24GB / UMA 用 gpu）    视觉编码器位置（--vision-mode）；需模板含 --mmproj",
        "dspark": "官方默认：auto    DSpark-3 MoE 草稿器（7.92 GiB，自适应回退）；off 关闭草稿器只跑主模型",
        "reasoning_effort": "官方默认：high    推理强度 none / low / medium / high / max",
        "vision_resident": "on=视觉编码器常驻显存（--vision-resident）；默认懒加载弹性视觉（0 MiB 常驻）",
        "max_tokens": "顶层 max_tokens：请求不传输出上限时的默认上限",
        "temperature": "采样温度（sampling.temperature）：不写用模型卡默认（DeepSeek 默认 1.0）",
        "top_p": "核采样（sampling.top_p，0–1）；DeepSeek 默认 1.0",
        "top_k": "只从最高概率的 K 个 token 采样（sampling.top_k，1–64）",
        "min_p": "相对最高概率的最低保留阈值（sampling.min_p，0–1）",
        "mcp_timeout_s": "单次 MCP 工具调用超时秒（mcp.timeout_s，默认 60）",
        "mcp_max_rounds": "一次回答最多连续工具轮数（mcp.max_rounds，默认 8）",
        "mcp_max_result_chars": "单条工具结果最多保留字符数（mcp.max_result_chars，默认 20000）",
        "reasoning_budget_tokens": "每个请求思考上限 token（顶层 reasoning_budget_tokens，0/空=不限）",
        "effort_position": "推理强度放哪（effort_position）：end 放末尾系统轮",
        "anthropic_thinking": "Anthropic 请求未要求思考时：model 按模型默认，on_request 不思考",
        "fit_max_tokens": "输出上限超出剩余上下文时自动缩短（fit_max_tokens，默认 on）",
        "lazy_load": "启动时不加载模型，首次请求才加载（lazy_load）",
        "idle_unload_s": "多久无请求后卸载模型（idle_unload_s，秒；0=不卸载）",
        "engine_silence_s": "引擎多久无输出判卡死（engine_silence_s，默认 300 秒）",
        "api_monitor": "保留最近 100 次请求记录供 /api-monitor 查看（api_monitor）",
        "aliases": "客户端可用的其它模型名（aliases，逗号分隔）",
        "max_queue": "槽位全满后最多排队请求数（max_queue，0–4096）",
        "queue_timeout": "排队等待首个引擎响应上限秒数（queue_timeout，需配最大排队数）",
    },
    "main": {
        "port": "官方默认：8080    本地服务监听端口",
        "max_context": "官方默认：131072（128K）    上下文窗口（--max-context）；Flash-Next 训练上限 262144",
        "prefill": "官方默认：auto    官方 setup 写 --prefill auto；填数字会固定预填充块大小（2048–16384）",
        "kv": "官方合法值：fp32 / fp16 / fp8 / fp4    不写 --kv 时由引擎使用默认精度；fp4 最省显存",
        "parallel": "官方默认：1    同时处理的请求数（配置键 parallel）；并发会占用更多 KV 显存",
        "mtp": "官方默认：开启    off 关闭 MTP 草稿层（省约 1GB 显存，略慢）",
        "drafting": "官方默认：auto    auto/mtp/dflash2/off；dflash2 需有对应草稿器",
        "spec": "投机验证窗口（--spec，写入 user_args）；越大单步草稿越多但接受率下降",
        "draft_conf": "DFlash2 窗口提前结束阈值（--draft-conf，写入 user_args；官方默认 0.35）",
        "batch_mtp": "多请求并发时每槽位也验 MTP 草稿（--batch-mtp）",
        "kv_resident": "KV 常驻 token 数（--kv-resident），超出部分流式存放",
        "vram_reserve_mib": "留给其他程序的显存 MiB（--vram-reserve-mib）",
        "expert_cache": "专家缓存：auto / off / 槽位数（--expert-cache）",
        "pool_workers": "CPU 专家池线程数（--pool-workers）",
        "layer_split": "多卡分层切分（配置键 layer_split）：auto 或递增切分点",
        "gpu_order": "多卡顺序（gpu_order）：auto / as_given",
        "split_skip_if_fits": "模型能装进一张卡时只跑单卡（split_skip_if_fits）",
        "vram_elastic": "弹性显存分段（vram_elastic），可在请求间借出显存",
        "prompt_cache_spread": "检查点从对话末尾往回分散保留（--prompt-cache-spread）",
        "vision_max_tokens": "每张图最多多少视觉 token（vision.max_tokens，默认 1024）",
        "vision_min_tokens": "每张图最少多少视觉 token（vision.min_tokens）",
        "max_tokens": "顶层 max_tokens：请求不传输出上限时的默认上限",
        "temperature": "采样温度（sampling.temperature），不写用模型卡默认",
        "top_p": "核采样（sampling.top_p，0–1），不写用模型卡默认",
        "top_k": "只从最高概率的 K 个 token 采样（sampling.top_k，1–64）",
        "min_p": "相对最高概率的最低保留阈值（sampling.min_p，0–1）",
        "mcp_timeout_s": "单次 MCP 工具调用超时秒（mcp.timeout_s，默认 60）",
        "mcp_max_rounds": "一次回答最多连续工具轮数（mcp.max_rounds，默认 8）",
        "mcp_max_result_chars": "单条工具结果最多保留字符数（mcp.max_result_chars，默认 20000）",
        "reasoning_budget_tokens": "每个请求思考上限 token（顶层 reasoning_budget_tokens，0/空=不限）",
        "effort_position": "推理强度放哪（effort_position）：end 放末尾系统轮",
        "anthropic_thinking": "Anthropic 请求未要求思考时：model 按模型默认，on_request 不思考",
        "fit_max_tokens": "输出上限超出剩余上下文时自动缩短（fit_max_tokens，默认 on）",
        "lazy_load": "启动时不加载模型，首次请求才加载（lazy_load）",
        "idle_unload_s": "多久无请求后卸载模型（idle_unload_s，秒；0=不卸载）",
        "engine_silence_s": "引擎多久无输出判卡死（engine_silence_s，默认 300 秒）",
        "api_monitor": "保留最近 100 次请求记录供 /api-monitor 查看（api_monitor）",
        "aliases": "客户端可用的其它模型名（aliases，逗号分隔）",
        "max_queue": "槽位全满后最多排队请求数（max_queue，0–4096）",
        "queue_timeout": "排队等待首个引擎响应上限秒数（queue_timeout，需配最大排队数）",
    },
}


def param_tip(family: str, key: str, fallback: str = "") -> str:
    tips = PARAM_TIPS.get(family or "qwen4") or {}
    if key in tips:
        return tips[key]
    return PARAM_TIPS["qwen4"].get(key) or fallback

PARAM_SETS = {"qwen4": PARAMS, "hy4": PARAMS_HY4, "dsv41": PARAMS_DSV41, "main": PARAMS_MAIN}
PARAM_KEYS = [p[0] for p in PARAMS]

# 2.0.1：「新建」按官方模板骨架生成非 Qwen4 家族的空白配置（结构与官方 setup.py / *_flash.config()
# 生成的一致：exe 用 component 引用、args 预置必填 flag 的空占位，路径由用户在路径页填写后写回）。
# 缺省键官方 serve 都有兜底：主引擎不写 --mtp 即 Drafting Auto；hy4 缺 header_fingerprint/lib_dirs 不校验；
# dsv41 的 dspark 侧车自动发现。没有对应引擎时可以照常生成模板，仅启动会失败。
OFFICIAL_BLANK_TEMPLATES = {
    "hy4": {
        "exe": "component:strata-hy4", "cwd": "", "arch": "hy4-flash", "backend": "cuda",
        "model_name": "hy4-flash-custom", "tokenizer": "",
        "auto_args": ["--native", "", "--pack", "", "--context", "131072"],
        "user_args": [],
        "args": ["--native", "", "--pack", "", "--context", "131072"],
        "env": {}, "kv": "fp16", "gpu": [0], "parallel": 1, "mtp": False,
        "mtp_resident_bytes": 0, "drafting": "dfly", "split_engine": "off", "port": 8080,
    },
    "dsv41": {
        "exe": "component:strata-dsv41", "cwd": "",
        "args": ["--model", "", "--max-context", "32768", "--eos", "1", "--dspark", "auto"],
        "tokenizer": "", "model_name": "deepseek-v4.1-flash-custom", "arch": "deepseek41",
        "port": 8080, "drafting": "auto", "family": "deepseek41",
        "sampling": {"temperature": 1.0, "top_p": 1.0},
    },
    "main": {
        "exe": "component:strata-engine", "cwd": "",
        "args": ["--native", "", "--max-context", "32768", "--prefill", "auto"],
        "tokenizer": "", "model_name": "qwen3.8-flash-next-custom", "port": 8080,
    },
}
MAX_CONTEXT_PRESETS = ["32K", "64K", "128K", "256K", "512K", "1M"]
VISION_GPU_LABEL = "on（GPU 动态）"
VISION_CPU_LABEL = "on（CPU）"
VISION_MAX_TOKENS = 1024


def _family_of_cfg(cfg: dict) -> str:
    """从 run 配置判断模型家族：qwen4（q4_lite）/ hy4（Hy4.1-Flash）/ dsv41（DeepSeek-V4.1）/ main。"""
    if not isinstance(cfg, dict):
        return "qwen4"
    fam = str(cfg.get("base_family") or cfg.get("family") or "").strip().lower()
    arch = str(cfg.get("arch") or "").strip().lower()
    exe = str(cfg.get("exe") or "").strip().lower().replace("\\", "/")
    name = str(cfg.get("model_name") or "").strip().lower()
    if fam in ("deepseek41", "deepseek-v4.1-flash-1214") or arch == "deepseek41" or "dsv41" in exe \
            or name.startswith("deepseek-v4.1") or name.startswith("dsv41"):
        return "dsv41"
    if fam in ("hy4-flash", "hy4") or arch in ("hy4-flash", "hy4flash") or "strata-hy4" in exe \
            or name.startswith("hy4-flash") or name.startswith("hy4"):
        return "hy4"
    if "qwen4" in arch or "q4-lite" in exe or "qwen4" in fam or name.startswith("qwen4"):
        return "qwen4"
    return "main"


def profile_family(profile: dict) -> str:
    if isinstance(profile.get("base"), dict):
        return _family_of_cfg(profile["base"])
    fam = str(profile.get("family") or "").strip().lower()
    if fam in PARAM_SETS:
        return fam
    nm = str(profile.get("name") or "").lower()
    if "hy4" in nm:
        return "hy4"
    if "deepseek" in nm or "dsv41" in nm:
        return "dsv41"
    return "qwen4"


def family_param_defs(family: str) -> list:
    return PARAM_SETS.get(family or "qwen4", PARAMS)


def family_display(family: str) -> str:
    return {
        "qwen4": "Qwen4-35B-A3B（q4_lite 引擎）",
        "hy4": "Tencent Hy4.1-Flash（hy4 引擎）",
        "dsv41": "DeepSeek-V4.1-Flash-1214（dsv41 引擎）",
        "main": "主引擎（Qwen3.8 / Qwen3.6）",
    }.get(family or "qwen4", family or "")


# 2.0：模型与地址页的路径字段也按家族切换（key, 标签, 是否文件, 是否 engram 候选下拉）
PATHS_HY4 = [
    ("native",    "主权重 GGUF（--native）",        True,  False),
    ("pack",      "模型包目录（--pack）",           False, False),
    ("engram",    "共享 Engram 表（--engram）",      True,  False),
    ("mmproj",    "视觉投影 mmproj（--vision-shard）", True, False),
    ("draft",     "DFly2.1 草稿器（--draft-model）", True,  False),
    ("tokenizer", "分词器目录",                      False, False),
]
PATHS_DSV41 = [
    ("native",    "主权重 GGUF（--model）",         True,  False),
    ("engram",    "Engram 表（--engram）",          True,  False),
    ("mmproj",    "视觉投影 mmproj（--mmproj）",     True,  False),
    ("draft",     "DSpark-3 草稿器（--dspark-gguf）", True,  False),
    ("tokenizer", "分词器目录",                      False, False),
]
PATHS_MAIN = [
    ("native",    "主权重 GGUF",                    True,  False),
    ("ple",       "第二分片 / PLE 表",               True,  True),
    ("mmproj",    "视觉投影 mmproj",                 True,  False),
    ("mtp",       "MTP 草稿层目录",                  False, False),
    ("tokenizer", "分词器目录",                      False, False),
]
PATH_SETS = {"qwen4": PATHS, "hy4": PATHS_HY4, "dsv41": PATHS_DSV41, "main": PATHS_MAIN}


def family_path_defs(family: str) -> list:
    return PATH_SETS.get(family or "qwen4", PATHS)


def detect_gpu_env() -> dict:
    """2.0.1：检测当前显卡环境，决定下载哪个引擎包。

    NVIDIA：nvidia-smi 取显卡名/驱动/compute cap；驱动 >=580 才能跑 CUDA 13 运行库，
    否则选 cuda12 包（驱动 >=525）。检测不到 nvidia-smi 时按 WMI 显卡名判断 AMD（hip）/Intel（sycl）。
    返回 {"vendor", "name", "driver", "backend", "variant"}；完全识别不出时 backend 为空（回落默认）。
    """
    env = {"vendor": "", "name": "", "driver": "", "backend": "", "variant": ""}
    import shutil as _shutil
    smi = _shutil.which("nvidia-smi")
    if not smi and Path("C:/Windows/System32/nvidia-smi.exe").is_file():
        smi = "C:/Windows/System32/nvidia-smi.exe"
    if smi:
        try:
            out = subprocess.run([str(smi), "--query-gpu=name,driver_version,compute_cap",
                                  "--format=csv,noheader"], capture_output=True, text=True,
                                 errors="replace", timeout=15)
            line = (out.stdout or "").strip().splitlines()[0] if (out.stdout or "").strip() else ""
            parts = [x.strip() for x in line.split(",")]
            if len(parts) >= 2 and parts[0]:
                env["vendor"] = "nvidia"
                env["backend"] = "cuda"
                env["name"] = parts[0]
                env["driver"] = parts[1] if len(parts) > 1 else ""
                try:
                    major = int(str(env["driver"]).split(".")[0])
                except ValueError:
                    major = 0
                env["variant"] = "cuda13" if major >= 580 else ("cuda12" if major >= 525 else "")
                if len(parts) > 2:
                    env["sm"] = "sm_" + parts[2].replace(".", "_")
                return env
        except (OSError, subprocess.SubprocessError, IndexError):
            pass
    # 回落：WMI 读显卡名（经 Get-CimInstance）
    ps_cmd = "(Get-CimInstance Win32_VideoController | Select-Object -First 1).Name"
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd],
                             capture_output=True, text=True, errors="replace", timeout=20)
        name = (out.stdout or "").strip()
        low = name.lower()
        if name:
            env["name"] = name
            if "radeon" in low or "amd" in low:
                env["vendor"] = "amd"; env["backend"] = "hip"
            elif "arc" in low or ("intel" in low and ("iris" in low or "graphics" in low)):
                env["vendor"] = "intel"; env["backend"] = "sycl"
            elif "nvidia" in low or "geforce" in low:
                env["vendor"] = "nvidia"; env["backend"] = "cuda"; env["variant"] = "cuda13"
    except (OSError, subprocess.SubprocessError):
        pass
    return env

#: 旧机器遗留的 engram 目录；便携版实际扫描 models_root（见 scan_engram_candidates）
ENGRAM_SCAN_ROOTS = [
    Path(r"E:\huggingface\hub"),
    Path(r"E:\Strata-data\models"),
    Path(r"E:\Strata-models"),
]
ENGRAM_SCAN_DEPTH = 5          # 相对 models_root 的深度上限（PLE 分片在第 4 层）
ENGRAM_SCAN_PRUNE = {"prepared", "dflash2", ".git", "__pycache__"}
VISION_MAX_TOKENS = 1024
VISION_FLAGS = ("--vision", "--vision-device", "--vision-max-pixels")


def find_strata_vision_exe(extra_root: Path | None = None) -> str | None:
    """定位视觉读取器 strata-vision.exe，找不到返回 None。

    搜索顺序：调用方给的组件根 → STRATA_COMPONENTS_DIR → 便携版 BASE\runtime\components
    → 普通安装 %LOCALAPPDATA%\Strata\components。多版本并存时取版本最高者（1.4.2 规则）。"""
    roots = []
    for base in (Path(extra_root) if extra_root else None,
                 Path(os.environ["STRATA_COMPONENTS_DIR"]) if os.environ.get("STRATA_COMPONENTS_DIR") else None,
                 BASE / "runtime" / "components",
                 Path.home() / "AppData" / "Local" / "Strata" / "components"):
        if base is None:
            continue
        shapes = Path(base) / "shapes"
        if shapes not in roots:
            roots.append(shapes)
    for root in roots:
        if not root.exists():
            continue
        try:
            candidates = list(root.rglob("strata-vision.exe"))
        except OSError:
            continue
        if candidates:
            # 同一个 shapes 目录可能同时有 0.1.75.1 与 0.1.77；取版本最高的读取器，
            # 避免 run config 写死旧 exe（server 虽会纠正，但配置不应留旧路径）。
            candidates.sort(key=lambda p: version_key(p.parent.name), reverse=True)
            return str(candidates[0])
    return None


def strip_vision_flags(args: list) -> list:
    out, i = [], 0
    while i < len(args):
        a = str(args[i])
        if a in VISION_FLAGS:
            if i + 1 < len(args) and not str(args[i + 1]).startswith("--"):
                i += 1
            i += 1
            continue
        out.append(args[i])
        i += 1
    return out


def _walk_engram(root: Path) -> list[str]:
    """限深、剪枝地找 engram 表与 PLE 分片，避免在 160 GB 模型树上全量 rglob。"""
    hits, stack = [], [(root, 0)]
    while stack:
        cur, depth = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if depth < ENGRAM_SCAN_DEPTH and e.name.lower() not in ENGRAM_SCAN_PRUNE:
                                stack.append((Path(e.path), depth + 1))
                            continue
                        name = e.name.lower()
                        if not name.endswith(".gguf"):
                            continue
                        if "engram" in name or name.endswith("00002-of-00002.gguf"):
                            hits.append(e.path)
                    except OSError:
                        continue
        except OSError:
            continue
    return hits


def mtp_ready(path) -> bool:
    """MTP 草稿层是否可用：Q8_0 rt 布局是 dense.bin，BF16 安装出来是 tensors/ 目录。"""
    try:
        d = Path(path)
    except (TypeError, ValueError):
        return False
    if not d.is_dir():
        return False
    return (d / "dense.bin").is_file() or (d / "tensors").is_dir()


def scan_engram_candidates(extra_roots=None) -> list[str]:
    """扫描 engram 候选：优先调用方给的 models_root，再叠加旧目录（存在才扫）。"""
    roots: list[Path] = []
    for r in [*(extra_roots or []), *ENGRAM_SCAN_ROOTS]:
        p = Path(r)
        if p not in roots:
            roots.append(p)
    found, seen = [], set()
    for root in roots:
        if not root.is_dir():
            continue
        for s in _walk_engram(root):
            if s not in seen:
                seen.add(s)
                found.append(s)
    found.sort()
    return found


# ============================================================================
# 默认配置
# ============================================================================
_UD_PLE = r"E:\huggingface\hub\models--unsloth--Qwen4-35B-A3B-GGUF\snapshots\6b94cc330b7c7dad0baf05766125191a48269cd8\UD-IQ4_XS\Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf"
_UD_HIRES = r"E:\huggingface\hub\models--unsloth--Qwen4-35B-A3B-GGUF\snapshots\6b94cc330b7c7dad0baf05766125191a48269cd8\engram\Qwen4-35B-A3B-engram-Q8_0.gguf"
_MMPROJ = r"E:\huggingface\hub\models--unsloth--Qwen4-35B-A3B-GGUF\snapshots\6b94cc330b7c7dad0baf05766125191a48269cd8\mmproj-F16.gguf"

_BASE_PARAMS = {
    "port": 8080, "prefill": "auto", "vram_reserve_mib": "512", "kv": "int8",
    "spec": "2", "max_context": "131072", "kv_resident": "16384",
    "expert_cache": "auto", "drafting": "mtp", "effort": "high", "thinking": "on",
    "resident_headroom": "3", "mtp_spec": "3", "memory_guard": "off", "gpu": "0",
    "gpus_asked": "on", "vision": "on", "engram": "builtin（内置 IQ4_NL）",
    "base_model": "UD-IQ4_XS", "model_name": "qwen4-35b-a3b-ud-iq4_xs",
}

QWEN4_BASE_MODELS = [
    "UD-IQ4_XS", "UD-IQ3_XXS", "UD-Q4_K_XL", "UD-Q5_K_XL", "UD-Q6_K_XL", "UD-Q8_K_XL",
    "GSQ-RCO-IQ2_S", "GSQ-RCO-IQ3_XXS", "GSQ-RCO-IQ3_S",
]

DEFAULT_PROFILES = [
    {
        "name": "AD-IQ4_XS (Uncensored)（示例）",
        "config": r"E:\Strata\terminal\strata-qwen4-35b-a3b-custom-ad-iq4-xs.json",
        "paths": {
            "pack": r"E:\Strata-data\packs\qwen4-35b-a3b-custom-ad-iq4-xs",
            "native": r"E:\Strata-data\models\qwen4-35b-a3b\prepared\AD-IQ4_XS\trunk40-AD-IQ4_XS.gguf",
            "ple": _UD_PLE,
            "ple_hires": _UD_HIRES,
            "expert_profile": r"E:\Strata-data\models\qwen4-35b-a3b\prepared\AD-IQ4_XS\expert-profile-40x256.bin",
            "tokenizer": r"E:\Strata-data\packs\qwen4-35b-a3b-custom-ad-iq4-xs\tokenizer",
            "mmproj": _MMPROJ,
            "mtp": "",
        },
        "params": dict(_BASE_PARAMS),
    },
    {
        "name": "UD-IQ4_XS（示例）",
        "config": r"E:\Strata\terminal\strata-qwen4-35b-a3b-ud-iq4_xs.json",
        "paths": {
            "pack": r"E:\Strata-data\packs\qwen4-35b-a3b-ud-iq4_xs",
            "native": r"E:\Strata-data\models\qwen4-35b-a3b\prepared\UD-IQ4_XS\trunk40-UD-IQ4_XS.gguf",
            "ple": _UD_PLE,
            "ple_hires": _UD_HIRES,
            "expert_profile": r"E:\Strata-data\models\qwen4-35b-a3b\prepared\UD-IQ4_XS\expert-profile-40x256.bin",
            "tokenizer": r"E:\Strata-data\packs\qwen4-35b-a3b-ud-iq4_xs\tokenizer",
            "mmproj": _MMPROJ,
            "mtp": "",
        },
        "params": dict(_BASE_PARAMS),
    },
]


# ============================================================================
# 配置读写
# ============================================================================
def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
        except Exception:
            pass
    return {}


def save_settings(s: dict) -> None:
    out = dict(s)
    for k in SETTINGS_PATH_KEYS:
        if str(out.get(k, "")).strip():
            out[k] = to_portable(out[k])
    SETTINGS_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")


def load_profiles() -> list[dict]:
    if PROFILES_FILE.exists():
        try:
            data = json.loads(PROFILES_FILE.read_text(encoding="utf-8-sig"))
            if isinstance(data.get("profiles"), list) and data["profiles"]:
                return [profile_to_local(p) for p in data["profiles"]]
        except Exception:
            pass
    return [json.loads(json.dumps(p)) for p in DEFAULT_PROFILES]


def save_profiles(profiles: list[dict]) -> None:
    tmp = PROFILES_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"profiles": [profile_to_portable(p) for p in profiles]},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, PROFILES_FILE)


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_state(s: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def clear_state() -> None:
    try:
        STATE_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def set_flag(args: list, flag: str, value: str) -> None:
    """在 args 里设置 flag 的值；已有则改值，没有则追加（含 flag 位于末尾的情况）。"""
    for i in range(len(args) - 1):
        if args[i] == flag:
            args[i + 1] = value
            return
    if args and args[-1] == flag:
        args.append(value)
        return
    args.append(flag)
    args.append(value)


def fmt_ctx(v) -> str:
    s = str(v).strip()
    try:
        n = int(s)
    except ValueError:
        return s
    if n >= 1048576 and n % 1048576 == 0:
        return f"{n // 1048576}M"
    if n >= 1024 and n % 1024 == 0:
        return f"{n // 1024}K"
    return s


def parse_ctx(v) -> str:
    s = str(v).strip().lower()
    m = re.match(r"^(\d+)\s*([km]?)$", s)
    if m:
        n = int(m.group(1))
        suf = m.group(2)
        if suf == "k":
            n *= 1024
        elif suf == "m":
            n *= 1048576
        return str(n)
    return s


def human_size(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "-"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit in ("GB", "TB") else f"{n:.0f} {unit}"
        n /= 1024
    return "-"


def version_key(v: str) -> tuple:
    parts = re.findall(r"\d+", str(v))
    return tuple(int(p) for p in parts) or (0,)


def network_word(text: str) -> bool:
    t = (text or "").lower()
    return any(w in t for w in (
        "did not answer", "timed out", "timeout", "network", "connect", "unreachable",
        "offline", "ssl", "temporary failure", "getaddrinfo", "10054", "10060", "403", "404", "502", "503",
    ))


# ============================================================================
# 进程 / 端口 / HTTP
# ============================================================================
def pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def port_open(port, host: str = "127.0.0.1", timeout: float = 0.6) -> bool:
    try:
        port = int(port)
    except (TypeError, ValueError):
        return False
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def http_get(port, path: str = "/v1/models", timeout: float = 1.6):
    """本机 HTTP 探测（绕过系统代理）。返回 (body_text, json_or_none, status)；失败返回 (None, None, None)。"""
    try:
        conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout)
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read(65536)
        text = body.decode("utf-8", errors="replace")
        try:
            data = json.loads(text)
        except Exception:
            data = None
        conn.close()
        return text, data, resp.status
    except Exception:
        return None, None, None


def find_pid_on_port(port) -> int | None:
    try:
        port = int(port)
    except (TypeError, ValueError):
        return None
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=8,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return None
    needle = f":{port}"
    for line in (out.stdout or "").splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        if parts[0].upper() != "TCP":
            continue
        if not parts[1].endswith(needle):
            continue
        if parts[3].upper() != "LISTENING":
            continue
        try:
            return int(parts[4])
        except ValueError:
            continue
    return None


def kill_tree(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    try:
        done = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=20,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return done.returncode == 0
    except Exception:
        return False


#: ModelScope 只对浏览器 UA 正常响应（非浏览器 UA 会一直挂起），其余源沿用启动器标识
UA_DEFAULT = "StrataDeck/2.2.0"
UA_BROWSER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")


def ua_for(source: str) -> str:
    return UA_BROWSER if source == "modelscope" else UA_DEFAULT


def _part_real_bytes(part: Path) -> int:
    """`.part` 的真实已下载字节：有 meta 取分段之和（预分配文件的长度不可信），否则取文件长度。"""
    part = Path(part)
    meta = part.with_name(part.name + ".json")
    if meta.is_file():
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
            segs = d.get("segments") or []
            if segs:
                return int(sum(segs))
        except Exception:
            pass
    try:
        return part.stat().st_size if part.exists() else 0
    except OSError:
        return 0


def http_download(url: str, dest: Path, progress=None, cancel: threading.Event | None = None,
                  retries: int = 3, sha256: str | None = None, ua: str | None = None) -> Path:
    """支持断点续传的单文件下载（官方地址直连；.part 完成后改名）。"""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    if dest.is_file() and dest.stat().st_size > 0:
        good = True
        if sha256:
            h = hashlib.sha256()
            with open(dest, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            good = h.hexdigest().lower() == sha256.lower()
        if good:
            if progress:
                progress(dest.stat().st_size, dest.stat().st_size)
            return dest
    attempt = 0
    while True:
        try:
            have = _part_real_bytes(part)
            # 预分配的 .part 长度大于真实字节：截到真实位置，避免 Range 越界被服务端当整文件返回
            try:
                if part.exists() and part.stat().st_size > have:
                    with open(part, "r+b") as _f:
                        _f.truncate(have)
            except OSError:
                pass
            headers = {"User-Agent": ua or UA_DEFAULT, "Accept": "*/*"}
            if have:
                headers["Range"] = f"bytes={have}-"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                length = resp.headers.get("Content-Length")
                total = int(length) + have if length is not None else None
                if resp.status == 200 and have:
                    have = 0  # 服务端不支持 Range，从头写
                mode = "ab" if have else "wb"
                with open(part, mode) as f:
                    done = have
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise DownloadCancelled("cancelled")
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                        done += len(chunk)
                        if progress:
                            progress(done, total)
            if sha256:
                h = hashlib.sha256()
                with open(part, "rb") as f:
                    for chunk in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(chunk)
                if h.hexdigest().lower() != sha256.lower():
                    part.unlink(missing_ok=True)
                    raise RuntimeError("SHA-256 校验失败，已删除不完整文件")
            os.replace(part, dest)
            return dest
        except Exception as exc:
            attempt += 1
            if cancel is not None and cancel.is_set():
                raise
            if attempt > retries:
                raise exc
            time.sleep(min(2 * attempt, 6))


class DownloadCancelled(RuntimeError):
    pass


def _probe_remote(url: str, timeout: float = 30, ua: str | None = None):
    """返回 (总字节数或 None, 是否支持 Range)。"""
    req = urllib.request.Request(url, headers={"User-Agent": ua or UA_DEFAULT,
                                               "Range": "bytes=0-0", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = resp.status
        cr = resp.headers.get("Content-Range") or ""
        length = resp.headers.get("Content-Length")
        if status == 206 and "/" in cr:
            try:
                return int(cr.rsplit("/", 1)[1]), True
            except ValueError:
                return None, True
        try:
            return (int(length) if length is not None else None), False
        except ValueError:
            return None, False


def concurrent_download(url: str, dest: Path, progress=None, cancel: threading.Event | None = None,
                        segments: int = 4, retries: int = 3, sha256: str | None = None,
                        ua: str | None = None) -> Path:
    """多线程分段并发下载（Range 请求，断点续传，每段独立续传偏移）。

    progress(done, total) 为聚合进度；cancel 置位后保留已下载分段，下次继续。
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size > 0:
        good = True
        if sha256:
            h = hashlib.sha256()
            with open(dest, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            good = h.hexdigest().lower() == sha256.lower()
        if good:
            if progress:
                progress(dest.stat().st_size, dest.stat().st_size)
            return dest
    if int(segments) <= 1:
        # 单流：不做 Range 探测（部分镜像对 0-0 探测会挂起），直接顺序下载
        return http_download(url, dest, progress=progress, cancel=cancel, retries=retries,
                             sha256=sha256, ua=ua)
    try:
        total, ranges = _probe_remote(url, ua=ua)
    except Exception:
        total, ranges = None, False
    if cancel is not None and cancel.is_set():
        raise DownloadCancelled("cancelled")
    if not ranges or not total or total < 8 * 1024 * 1024:
        return http_download(url, dest, progress=progress, cancel=cancel, retries=retries,
                             sha256=sha256, ua=ua)

    part = dest.with_name(dest.name + ".part")
    meta_path = dest.with_name(dest.name + ".part.json")
    seg_count = max(1, min(int(segments), 8))
    chunk = total // seg_count
    plan = []
    for i in range(seg_count):
        start = i * chunk
        end = total - 1 if i == seg_count - 1 else (i + 1) * chunk - 1
        plan.append((start, end))

    meta = {}
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        meta = {}
    if not (meta.get("total") == total and isinstance(meta.get("segments"), list)
            and len(meta["segments"]) == seg_count):
        meta = {"total": total, "segments": [0] * seg_count}
    seg_done = [int(max(0, min(int(v), plan[i][1] - plan[i][0] + 1))) for i, v in enumerate(meta["segments"])]

    if not part.exists() or part.stat().st_size != total:
        with open(part, "wb") as f:
            f.truncate(total)

    lock = threading.Lock()
    last_meta = [0.0]

    def save_meta(force: bool = False):
        now = time.time()
        if not force and now - last_meta[0] < 2.0:
            return
        last_meta[0] = now
        try:
            tmp = meta_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"total": total, "segments": list(seg_done)}), encoding="utf-8")
            os.replace(tmp, meta_path)
        except OSError:
            pass

    def report():
        done = sum(seg_done)
        if progress:
            progress(done, total)

    def worker(idx: int):
        start, end = plan[idx]
        length = end - start + 1
        attempt = 0
        while seg_done[idx] < length:
            if cancel is not None and cancel.is_set():
                save_meta(force=True)
                return
            pos = start + seg_done[idx]
            try:
                req = urllib.request.Request(url, headers={
                    "User-Agent": ua or UA_DEFAULT, "Accept": "*/*",
                    "Range": f"bytes={pos}-{end}"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if resp.status != 206:
                        raise RuntimeError("服务器未按 Range 返回")
                    with open(part, "r+b") as f:
                        f.seek(pos)
                        while seg_done[idx] < length:
                            if cancel is not None and cancel.is_set():
                                raise DownloadCancelled("cancelled")
                            buf = resp.read(1024 * 1024)
                            if not buf:
                                break
                            f.write(buf)
                            with lock:
                                seg_done[idx] += len(buf)
                                save_meta()
                                report()
                attempt = 0
                if seg_done[idx] < length:
                    raise RuntimeError("连接提前结束")
            except DownloadCancelled:
                save_meta(force=True)
                return
            except Exception as exc:
                attempt += 1
                if attempt > retries:
                    raise RuntimeError(f"分段 {idx + 1} 下载失败：{exc}")
                time.sleep(min(2 * attempt, 6))

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(seg_count)]
    for t in threads:
        t.start()
    try:
        for t in threads:
            while t.is_alive():
                if cancel is not None and cancel.is_set():
                    raise DownloadCancelled("cancelled")
                t.join(0.2)
    except DownloadCancelled:
        save_meta(force=True)
        raise
    except Exception:
        save_meta(force=True)
        raise
    if any(t.is_alive() for t in threads):
        raise RuntimeError("下载线程未结束")
    with lock:
        save_meta(force=True)
        report()
    if part.stat().st_size != total:
        raise RuntimeError("下载文件大小不一致")
    if sha256:
        h = hashlib.sha256()
        with open(part, "rb") as f:
            for chunkb in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunkb)
        if h.hexdigest().lower() != sha256.lower():
            part.unlink(missing_ok=True)
            meta_path.unlink(missing_ok=True)
            raise RuntimeError("SHA-256 校验失败，已删除不完整文件")
    os.replace(part, dest)
    meta_path.unlink(missing_ok=True)
    return dest


def _probe_or_cancel(url: str, timeout: float, ua, stop: "threading.Event"):
    """探测远端大小，但取消信号优先：探测在后台线程里跑，主线程轮询取消。"""
    box = {}

    def work():
        try:
            box["r"] = _probe_remote(url, timeout=timeout, ua=ua)
        except Exception as exc:      # 探测失败由调用方按“未知大小”处理
            box["e"] = exc

    t = threading.Thread(target=work, daemon=True)
    t.start()
    end = time.time() + timeout + 1
    while t.is_alive():
        if stop is not None and stop.is_set():
            raise DownloadCancelled("cancelled")
        if time.time() > end:
            break
        t.join(0.1)
    if stop is not None and stop.is_set():
        raise DownloadCancelled("cancelled")
    if "e" in box:
        raise box["e"]
    return box.get("r", (None, False))


def parallel_download_files(items: list, progress=None, cancel: threading.Event | None = None,
                            file_workers: int = 3, segments: int = 4,
                            sha256s: list | None = None, ua: str | None = None) -> list:
    """多个文件并发下载；每个文件内部再分段并发。items = [(url, dest)]。"""
    if not items:
        return []
    # 取消信号要在“探测阶段”就生效：原来先串行探测 4 个文件（每个最多 20 s），
    # 这段时间点取消毫无反应，探测完还照样开始下，最后以 SSL 错误收场。
    stop = cancel if cancel is not None else threading.Event()
    totals = [0] * len(items)
    for i, (url, _dest) in enumerate(items):
        if stop.is_set():
            raise DownloadCancelled("cancelled")
        try:
            total, _ranges = _probe_or_cancel(url, 15, ua, stop)
            totals[i] = int(total or 0)
        except Exception:
            totals[i] = 0
    done = [0] * len(items)
    lock = threading.Lock()

    def report():
        if progress:
            with lock:
                progress(sum(done), sum(totals) if sum(totals) else 0)

    def one(idx: int, url: str, dest: Path, sha: str | None):
        def p(d, _t):
            with lock:
                done[idx] = d
            report()
        seg = segments
        meta = Path(dest).with_name(Path(dest).name + ".part.json")
        if meta.is_file():
            try:
                seg = int(json.loads(meta.read_text(encoding="utf-8")).get("seg_count") or segments)
            except Exception:
                seg = segments
        concurrent_download(url, dest, progress=p, cancel=cancel, segments=seg,
                            sha256=sha, ua=ua)
        with lock:
            done[idx] = totals[idx] or dest.stat().st_size
        report()

    from concurrent.futures import ThreadPoolExecutor
    # 取消要“立刻生效”：共用同一个取消信号，任一文件中止后其余文件也停，且不再等待它们下完
    results = []
    pool = ThreadPoolExecutor(max_workers=max(1, min(file_workers, len(items))))
    try:
        futures = [pool.submit(one, i, url, dest, (sha256s[i] if sha256s else None))
                   for i, (url, dest) in enumerate(items)]
        for f in futures:
            if stop.is_set():
                raise DownloadCancelled("cancelled")
            try:
                results.append(f.result())
            except BaseException:
                stop.set()
                for other in futures:
                    other.cancel()
                raise
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if stop.is_set():
        raise DownloadCancelled("cancelled")
    return results


def stream_cmd(cmd: list, cwd: Path, on_line=None, env: dict | None = None,
               cancel: threading.Event | None = None, timeout: float | None = None,
               on_proc=None) -> int:
    """运行外部命令并逐行回调；取消时立刻结束进程树（不等待下一行输出）。"""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(
            cmd, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=flags,
        )
    except Exception as exc:
        if on_line:
            on_line(f"[启动失败] {exc}\n")
        return -1
    if on_proc:
        try:
            on_proc(proc)
        except Exception:
            pass
    lines: queue.Queue = queue.Queue()

    def reader():
        try:
            for line in proc.stdout or []:
                lines.put(line)
        except Exception:
            pass
        finally:
            lines.put(None)

    threading.Thread(target=reader, daemon=True).start()
    started = time.time()
    cancelled = False
    try:
        while True:
            if cancel is not None and cancel.is_set() and not cancelled:
                cancelled = True
                kill_tree(proc.pid)
            if timeout and time.time() - started > timeout:
                kill_tree(proc.pid)
                if on_line:
                    on_line("[超时] 已结束命令\n")
                return 124
            try:
                line = lines.get(timeout=0.2)
            except queue.Empty:
                if proc.poll() is not None:
                    break
                continue
            if line is None:
                break
            if on_line:
                on_line(line)
            if cancel is not None and cancel.is_set() and not cancelled:
                cancelled = True
                kill_tree(proc.pid)
        if cancel is not None and cancel.is_set():
            return 130
        return proc.wait()
    finally:
        try:
            if proc.stdout:
                proc.stdout.close()
        except Exception:
            pass


class LogTailer(threading.Thread):
    """轮询日志文件增量，解码后放入 UI 队列（关闭启动器后文件仍由子进程写入）。"""

    def __init__(self, path: Path, out_q: queue.Queue, preload: int = 200):
        super().__init__(daemon=True)
        self.path = Path(path)
        self.out_q = out_q
        self.offset = 0
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._stop = threading.Event()
        self._preload = preload

    def stop(self):
        self._stop.set()

    def run(self):
        if self._preload and self.path.exists():
            try:
                with open(self.path, "rb") as f:
                    data = f.read()
                text = data.decode("utf-8", errors="replace")
                lines = ANSI_RE.sub("", text).splitlines()
                tail = "\n".join(lines[-self._preload:])
                if tail:
                    self.out_q.put(tail + ("\n" if not tail.endswith("\n") else ""))
            except OSError:
                pass
        while not self._stop.is_set():
            try:
                if not self.path.exists():
                    time.sleep(0.3)
                    continue
                size = self.path.stat().st_size
                if size < self.offset:
                    self.offset = 0
                    self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
                if size > self.offset:
                    with open(self.path, "rb") as f:
                        f.seek(self.offset)
                        data = f.read(size - self.offset)
                    self.offset = size
                    text = self.decoder.decode(data)
                    if text:
                        self.out_q.put(ANSI_RE.sub("", text))
            except OSError:
                pass
            time.sleep(0.3)


# ============================================================================
# DFlash2 草稿器 .pack：本地发现（1.8.2）
# ============================================================================
def find_dflash2_pack(native: str = "", prefer: str = "") -> Path | None:
    """在默认位置查找可用的 DFlash2 .pack（只查本地，不下载）。

    顺序：<BASE>/runtime/models/dflash2，再是 native 模型文件向上第 2~4 层父目录下的 dflash2/。
    prefer 为文件名前缀偏好（如 qwen4-35b-a3b）；找不到前缀匹配时退回任意含 dflash2 的 .pack。
    """
    cands: list[Path] = [BASE / "runtime" / "models" / "dflash2"]
    try:
        if native:
            nat = Path(from_portable(str(native)))
            for up in (2, 3, 4):
                if len(nat.parents) > up:
                    cands.append(nat.parents[up] / "dflash2")
    except Exception:
        pass
    pref = (prefer or "").strip().lower()
    for d in cands:
        try:
            if not d.is_dir():
                continue
            packs = sorted(p for p in d.glob("*.pack") if p.is_file())
        except OSError:
            continue
        if not packs:
            continue
        if pref:
            hit = [p for p in packs if p.name.lower().startswith(pref)]
            if hit:
                return hit[0]
        hit = [p for p in packs if "dflash2" in p.name.lower()]
        return (hit or packs)[0]
    return None


# ============================================================================
# 生成运行配置
# ============================================================================
def _list_remove_flag(items: list, flag: str) -> list:
    """返回去掉 flag（及其值）后的新列表；只用于启动器自己管理的 user_args 标志。"""
    out, i = [], 0
    while i < len(items):
        if str(items[i]) == flag:
            i += 2 if i + 1 < len(items) and not str(items[i + 1]).startswith("--") else 1
            continue
        out.append(str(items[i]))
        i += 1
    return out


def _apply_flag_with_user(args: list, user_args: list, flag: str, value) -> None:
    """2.0.1：set_flag 写 args 的同时，若模板 user_args 已含该 flag（安装时用户显式选过），同步其值。

    serve 启动时会 user_args.capture(cfg) + user_args.merge(args, user_args)：merge 用 user_args 里
    同 flag 的组整体替换 args 的组。只改 args 不改 user_args 会被安装时的旧显式值覆盖回去。
    user_args 没有该 flag（属于 auto_args）时不动 user_args——args 与 args_written 一致，capture 不会动它。
    """
    set_flag(args, flag, value)
    if any(str(x) == flag for x in user_args):
        updated = _list_remove_flag(user_args, flag)
        user_args.clear()
        user_args.extend(updated)
        user_args.extend([flag, str(value)])


def _is_unset_val(v) -> bool:
    return str(v if v is not None else "").strip() in UNSET_WORDS


def _to_int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _to_num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def _strip_bare(items: list, flags) -> list:
    fs = {flags} if isinstance(flags, str) else set(flags)
    return [str(x) for x in items if str(x) not in fs]


def _set_user_flag(args: list, user_args: list, flag: str, value: str) -> None:
    """2.2.0：参数显式写入 args 与 user_args（Terminal 合并 user_args 时保留用户值）。"""
    args[:] = _list_remove_flag(args, flag)
    user_args[:] = _list_remove_flag(user_args, flag)
    args.extend([flag, str(value)])
    user_args.extend([flag, str(value)])


def _clear_param(cfg: dict, args: list, user_args: list, pdef) -> None:
    """2.2.0：参数被清空时，把启动器写入过的值从配置/参数里撤掉（恢复模板默认）。"""
    _key, _l, _h, _k, _c, flag, cfg_key, _g, _a, mode = pdef
    if mode in ("arg", "user"):
        if flag:
            args[:] = _list_remove_flag(args, flag)
            user_args[:] = _list_remove_flag(user_args, flag)
    elif mode == "flag_switch":
        if flag:
            args[:] = _strip_bare(args, flag)
            user_args[:] = _strip_bare(user_args, flag)
    elif mode == "neg_switch":
        if flag:
            args[:] = _strip_bare(args, flag)
    elif mode == "resident_experts":
        args[:] = _strip_bare(args, ("--resident-experts", "--no-resident-experts"))
    elif mode == "hy4_drafting":
        cfg.pop("drafting", None)
    elif mode in ("cfg", "cfg_int", "cfg_num", "cfg_bool", "cfg_list"):
        if cfg_key:
            cfg.pop(cfg_key, None)
    elif mode == "sampling":
        s = cfg.get("sampling")
        if isinstance(s, dict):
            s.pop(cfg_key or _key, None)
            if not s:
                cfg.pop("sampling", None)
    elif mode in ("vision_max", "vision_min"):
        vs = cfg.get("vision")
        if isinstance(vs, dict) and cfg_key:
            vs.pop(cfg_key, None)
    elif mode == "mcp":
        m = cfg.get("mcp")
        if isinstance(m, dict) and cfg_key:
            m.pop(cfg_key, None)
            if not m:
                cfg.pop("mcp", None)
    elif mode in ("env", "env_bool"):
        ev = cfg.get("env")
        if isinstance(ev, dict) and flag:
            ev.pop(flag, None)
            if not ev:
                cfg.pop("env", None)


def _apply_managed_param(cfg: dict, args: list, user_args: list, pdef, raw: str, present: bool) -> None:
    """2.2.0：按参数定义的 mode 写入 run config / 引擎 args / env。"""
    key, _l, _h, kind, _c, flag, cfg_key, _g, _a, mode = pdef
    if not mode:
        mode = "arg" if flag else ("cfg" if cfg_key else "")
    if _is_unset_val(raw):
        if present:
            _clear_param(cfg, args, user_args, pdef)
        return
    v = str(raw).strip()
    if mode == "arg":
        if flag:
            _apply_flag_with_user(args, user_args, flag, v)
    elif mode == "user":
        if flag:
            _set_user_flag(args, user_args, flag, v)
    elif mode == "cfg":
        if cfg_key:
            cfg[cfg_key] = v
    elif mode == "cfg_int":
        n = _to_int(v)
        if cfg_key and n is not None:
            cfg[cfg_key] = n
    elif mode == "cfg_num":
        n = _to_num(v)
        if cfg_key and n is not None:
            cfg[cfg_key] = n
    elif mode == "cfg_bool":
        if cfg_key:
            low = v.lower()
            if low in ("on", "yes", "1", "true"):
                cfg[cfg_key] = True
            elif low in ("off", "no", "0", "false"):
                cfg[cfg_key] = False
    elif mode == "cfg_list":
        if cfg_key:
            items = [x.strip() for x in re.split(r"[,，;；]", v) if x.strip()]
            if items:
                cfg[cfg_key] = items
    elif mode == "sampling":
        sub = cfg_key or key
        if kind == "int":
            val = _to_int(v)
        else:
            val = _to_num(v)
        if val is None:
            return
        s = cfg.get("sampling")
        if not isinstance(s, dict):
            s = {}
            cfg["sampling"] = s
        s[sub] = val
    elif mode in ("vision_max", "vision_min"):
        vs = cfg.get("vision")
        n = _to_int(v)
        if isinstance(vs, dict) and n is not None and n > 0:
            vs[cfg_key] = n
    elif mode == "mcp":
        n = _to_int(v)
        if cfg_key and n is not None and n > 0:
            m = cfg.get("mcp")
            if not isinstance(m, dict):
                m = {}
                cfg["mcp"] = m
            m[cfg_key] = n
    elif mode in ("env", "env_bool"):
        if not flag:
            return
        val = v
        if mode == "env_bool":
            low = v.lower()
            val = "1" if low in ("on", "yes", "1", "true") else (
                "0" if low in ("off", "no", "0", "false") else "")
        if not val:
            return
        ev = cfg.get("env")
        if not isinstance(ev, dict):
            ev = {}
            cfg["env"] = ev
        ev[flag] = val
    elif mode == "flag_switch":
        if not flag:
            return
        low = v.lower()
        args[:] = _strip_bare(args, flag)
        user_args[:] = _strip_bare(user_args, flag)
        if low in ("on", "yes", "1", "true"):
            args.append(flag)
    elif mode == "neg_switch":
        if not flag:
            return
        low = v.lower()
        args[:] = _strip_bare(args, flag)
        if low in ("off", "no", "0", "false"):
            args.append(flag)
    elif mode == "resident_experts":
        low = v.lower()
        args[:] = _strip_bare(args, ("--resident-experts", "--no-resident-experts"))
        if low in ("on", "yes", "1", "true"):
            args.append("--resident-experts")
        elif low in ("off", "no", "0", "false"):
            args.append("--no-resident-experts")
    elif mode == "hy4_drafting":
        low = v.lower()
        if low in ("off", "no", "0", "false"):
            cfg["drafting"] = "off"
        elif low in ("on", "yes", "1", "true", "auto", "dfly"):
            cfg["drafting"] = "dfly"


def _read_param_from_cfg(cfg: dict, args: list, pdef):
    """2.2.0：从 run config / args 反解一个参数值（用于导入模板）；无则返回 None。"""
    key, _l, _h, kind, _c, flag, cfg_key, _g, _a, mode = pdef
    if not mode:
        mode = "arg" if flag else ("cfg" if cfg_key else "")
    if mode == "special":
        return None
    if mode in ("arg", "user"):
        return extract_flag(args, flag) if flag else None
    if mode == "flag_switch":
        return "on" if flag and flag in args else None
    if mode == "neg_switch":
        return "off" if flag and flag in args else None
    if mode == "resident_experts":
        if "--resident-experts" in args:
            return "on"
        if "--no-resident-experts" in args:
            return "off"
        return None
    if mode == "hy4_drafting":
        d = str(cfg.get("drafting") or "").strip().lower()
        if d == "off":
            return "off"
        if d:
            return "on"
        return None
    if mode in ("cfg_int", "cfg_num"):
        v = cfg.get(cfg_key)
        return str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    if mode == "cfg_bool":
        v = cfg.get(cfg_key)
        return ("on" if v else "off") if isinstance(v, bool) else None
    if mode == "cfg_list":
        v = cfg.get(cfg_key)
        return ", ".join(str(x) for x in v) if isinstance(v, list) and v else None
    if mode == "cfg":
        v = cfg.get(cfg_key)
        return str(v) if v not in (None, "") else None
    if mode == "sampling":
        s = cfg.get("sampling")
        v = s.get(cfg_key or key) if isinstance(s, dict) else None
        return str(v) if v is not None else None
    if mode in ("vision_max", "vision_min"):
        vs = cfg.get("vision")
        v = vs.get(cfg_key) if isinstance(vs, dict) else None
        return str(v) if v is not None else None
    if mode == "mcp":
        m = cfg.get("mcp")
        v = m.get(cfg_key) if isinstance(m, dict) else None
        return str(v) if v is not None else None
    if mode == "env":
        ev = cfg.get("env")
        v = ev.get(flag) if isinstance(ev, dict) else None
        return str(v) if v not in (None, "") else None
    if mode == "env_bool":
        ev = cfg.get("env")
        v = ev.get(flag) if isinstance(ev, dict) else None
        if v is None:
            return None
        low = str(v).strip().lower()
        return "on" if low in ("1", "on", "true", "yes") else (
            "off" if low in ("0", "off", "false", "no") else None)
    return None


def _read_adv_params(cfg: dict, args: list, family: str, params: dict, skip=()) -> None:
    skip = set(skip or ()) | set(params.keys())
    for pdef in family_param_defs(family):
        key = pdef[0]
        if key in skip:
            continue
        val = _read_param_from_cfg(cfg, args, pdef)
        if val not in (None, ""):
            params[key] = str(val)


def _build_run_config_other(profile: dict, cfg: dict, family: str, engine_log: Path | None) -> dict:
    """1.8.3：非 Qwen4 家族（hy4 / dsv41 / 主引擎）只覆盖该家族参数表里列出的参数，其余完全沿用模板。"""
    args = list(cfg.get("args") or [])
    # 2.0.1：官方 hy4 模板带 user_args（用户安装时显式选的 flag，serve merge 会覆盖 args 同 flag 值）。
    user_args = [str(x) for x in (cfg.get("user_args") or []) if str(x).strip()]
    params = profile.get("params", {}) or {}
    paths = {k: from_portable(v) for k, v in (profile.get("paths") or {}).items()}
    # 2.0：路径字段按家族写回对应引擎参数（只写模板实际使用的 flag）
    path_flags = {
        "hy4": (("native", "--native"), ("pack", "--pack"), ("engram", "--engram"),
                ("mmproj", "--vision-shard"), ("draft", "--draft-model")),
        "dsv41": (("native", "--model"), ("engram", "--engram"), ("mmproj", "--mmproj"),
                  ("draft", "--dspark-gguf")),
        "main": (("native", "--native"), ("ple", "--ple-gguf")),
    }.get(family, ())
    # 2.0.1：官方模板把 companion 路径同时记在 config 键里（dsv41_engram / dsv41_dspark / dsv41_mmproj /
    # hy4_engram）；serve 的图片模块（pictures.py）读键优先于 args，必须双写保持一致。
    key_mirror = {("dsv41", "engram"): "dsv41_engram", ("dsv41", "draft"): "dsv41_dspark",
                  ("dsv41", "mmproj"): "dsv41_mmproj", ("hy4", "engram"): "hy4_engram"}
    for pkey, flag in path_flags:
        v = (paths.get(pkey) or "").strip()
        if not v:
            continue
        if flag in ("--vision-shard", "--mmproj", "--draft-model", "--dspark-gguf") and family not in ("hy4", "dsv41"):
            if flag in args:                       # main 等家族的可选件：模板里有才改，不凭空追加
                _apply_flag_with_user(args, user_args, flag, v)
        else:
            # hy4/dsv41 的 companion flag 是该家族引擎的标准 flag（官方 config() 都会写），追加安全；
            # 也让「新建的骨架模板」填了路径就能生效（骨架 args 不预置可选件占位）。
            _apply_flag_with_user(args, user_args, flag, v)
        mkey = key_mirror.get((family, pkey))
        if mkey and mkey in cfg:
            cfg[mkey] = v
    if (paths.get("tokenizer") or "").strip():
        cfg["tokenizer"] = paths["tokenizer"].strip()
    for pdef in family_param_defs(family):
        key, _label, _hint, _kind, _choices, flag, cfg_key, _group, _adv, mode = pdef
        raw = str(params.get(key, "")).strip()
        present = key in params
        # 2.2.0：视觉设备 auto/清空 = 撤掉启动器写入的 --vision-mode 与 cfg 键，回到引擎默认
        if key == "vision_mode":
            vlow = raw.strip().lower()
            if vlow in ("", "auto"):
                if present or vlow == "auto":
                    args[:] = _list_remove_flag(args, "--vision-mode")
                    user_args[:] = _list_remove_flag(user_args, "--vision-mode")
                    cfg.pop("vision_mode", None)
                    cfg.pop("dsv41_vision_device", None)
                continue
            v = raw
            if family == "hy4":
                if "--vision-shard" in args or "--vision" in args:
                    _apply_flag_with_user(args, user_args, "--vision-mode", v)
                    cfg["vision_mode"] = v
            elif family == "dsv41":
                if "--mmproj" in args or "dsv41_mmproj" in cfg or "--vision-mode" in args:
                    _apply_flag_with_user(args, user_args, "--vision-mode", v)
                if "--mmproj" in args or "dsv41_mmproj" in cfg:
                    cfg["dsv41_vision_device"] = v
            continue
        # 2.2.0：Hy4 KV（auto/清空 = 撤掉 flag 与语义键，fp16 引擎默认）
        if key == "kv" and family == "hy4":
            kv_sem = raw.strip().lower()
            if kv_sem in ("", "auto"):
                if present or kv_sem == "auto":
                    args[:] = _list_remove_flag(args, "--kv")
                    user_args[:] = _list_remove_flag(user_args, "--kv")
                    cfg.pop("kv", None)
                continue
            if kv_sem in ("int8", "fp16"):
                cfg["kv"] = kv_sem
            if "--kv" in args:
                _apply_flag_with_user(args, user_args, "--kv",
                                      {"int8": "q8_0", "fp16": "f16"}.get(kv_sem, kv_sem))
            elif kv_sem == "int8":
                _apply_flag_with_user(args, user_args, "--kv", "q8_0")
            continue
        # 2.2.0：Hy4 KV 常驻（auto/清空 = 撤掉 --kv-resident 与 cfg 键）
        if key == "kv_resident" and family == "hy4":
            if raw.strip().lower() in ("", "auto"):
                if present or raw.strip().lower() == "auto":
                    args[:] = _list_remove_flag(args, "--kv-resident")
                    user_args[:] = _list_remove_flag(user_args, "--kv-resident")
                    cfg.pop("kv_resident", None)
                continue
            _apply_flag_with_user(args, user_args, "--kv-resident", raw)
            try:
                cfg["kv_resident"] = int(raw)
            except ValueError:
                pass
            continue
        if not raw and (not mode or mode == "special"):
            continue
        if not raw and not present:
            continue
        if key == "max_context":
            v = parse_ctx(raw) if raw else ""
        else:
            v = raw
        if key == "port":
            try:
                cfg["port"] = int(v)
            except ValueError:
                cfg["port"] = 8080
            continue
        if key == "dspark":
            # DeepSeek DSpark-3 草稿器：off 时由 dsv41_kind 剥掉 --dspark-gguf 并强制 --dspark off；
            # auto 恢复启用（模板原本带 --dspark-gguf 的话把开关值改为 auto）。
            v_low = str(v).strip().lower()
            if v_low in ("auto", "off"):
                cfg["drafting"] = v_low
                if "--dspark" in args:
                    _apply_flag_with_user(args, user_args, "--dspark", v_low)
                elif v_low == "auto" and ("--dspark-gguf" in args or "dsv41_dspark" in cfg):
                    args += ["--dspark", "auto"]
            continue
        if key == "parallel" and not flag:
            # 主引擎 / Hy4 并发写配置键 parallel（整数），不是 CLI flag；清空时删键。
            if v and not _is_unset_val(v):
                try:
                    cfg["parallel"] = int(v)
                except ValueError:
                    pass
            elif present:
                cfg.pop("parallel", None)
            continue
        if mode == "special":
            continue
        if mode:
            # 2.2.0：新增高级参数统一按 mode 写入（args/user_args/cfg/env/vision/sampling/mcp）
            _apply_managed_param(cfg, args, user_args, pdef, raw, present)
            continue
        if flag:
            _apply_flag_with_user(args, user_args, flag, v)
        elif cfg_key:
            cfg[cfg_key] = v
    cfg["args"] = args
    cfg["args_written"] = list(args)
    if user_args:
        cfg["user_args"] = user_args
    else:
        cfg.pop("user_args", None)
    if engine_log is not None:
        cfg["log"] = str(engine_log)
    try:
        cfg["port"] = int(params.get("port", cfg.get("port", 8080)))
    except (ValueError, TypeError):
        pass
    return cfg


def build_run_config(profile: dict, engine_log: Path | None = None, cwd: Path | None = None) -> dict:
    # profiles.json 里存的是相对路径；这里统一还原成绝对，避免依赖调用方/CWD。
    cfg_path = Path(from_portable(profile["config"]))
    if isinstance(profile.get("base"), dict):          # 1.8.0：整份快照优先（模板丢了也能生成 run 配置）
        template = from_portable_tree(profile["base"])
    elif cfg_path.is_file():
        template = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    else:
        raise FileNotFoundError(f"模板与 profile.base 都不存在：{cfg_path}")
    cfg = json.loads(json.dumps(template))
    family = _family_of_cfg(template)
    if family != "qwen4":
        # 1.8.3：Hy4.1-Flash / DeepSeek-V4.1 / 主引擎模板按各自参数表覆盖，不写任何 Qwen4 专用键
        return _build_run_config_other(profile, cfg, family, engine_log)

    params = profile.get("params", {})
    if str(params.get("model_name", "")).strip():
        cfg["model_name"] = str(params["model_name"]).strip()
    if str(params.get("base_model", "")).strip():
        cfg["base_model"] = str(params["base_model"]).strip()
    if cwd is not None:
        cfg["cwd"] = str(cwd)
    # 旧版 Control 的 build_of_model_name() 只认官方量化名，custom 名会让 MTP 静默关闭，
    # 所以 2026-12-06 曾把 AD 的 model_name 改成 UD-IQ4_XS。0.2.29 / q4_lite 0.1.77
    # 已能识别 custom 名并正常加载 MTP（实测 draft layer loaded），这里不再覆盖，
    # 保留 API 模型名 qwen4-35b-a3b-custom-ad-iq4-xs。
    args = list(cfg.get("args") or [])
    paths = {k: from_portable(v) for k, v in (profile.get("paths") or {}).items()}
    params = profile.get("params", {})
    # 1.8.3：Terminal 0.2.47+ 只把 user_args 里的 --prefill / --spec 当成「用户显式指定」，
    # 写在 args 里会被按显卡默认值改写（--prefill 4096 -> auto；--spec -> 自动窗口）。
    # 启动器管理的这两个标志统一放进 user_args，其余 user_args（模板自带）原样保留。
    user_args = [str(x) for x in (cfg.get("user_args") or []) if str(x).strip()]

    for key, flag in PATH_FLAGS.items():
        v = (paths.get(key) or "").strip()
        if v:
            set_flag(args, flag, v)
    if (paths.get("native") or "").strip() and "--native-dense-gguf" in args:
        set_flag(args, "--native-dense-gguf", paths["native"].strip())
    if (paths.get("tokenizer") or "").strip():
        cfg["tokenizer"] = paths["tokenizer"].strip()

    engram_mode = str(params.get("engram", "builtin")).strip().lower()
    ple_hires = (paths.get("ple_hires") or "").strip()
    if ("q8_0" in engram_mode) and ple_hires and Path(ple_hires).is_file():
        set_flag(args, "--ple-gguf", ple_hires)

    _qwen4_special = {"port", "prefill", "spec", "mtp_spec", "engram", "vision",
                      "vision_max_tokens", "vision_min_tokens", "drafting",
                      "memory_guard", "gpus_asked", "gpu", "resident_headroom"}
    for pdef in PARAMS:
        key, _label, _hint, _kind, _choices, flag, cfg_key, _group, _adv, mode = pdef
        if key in _qwen4_special:
            continue                                  # 单独处理（user_args / vision / 布尔转换等）
        raw = str(params.get(key, "")).strip()
        present = key in params
        if mode:
            # 2.2.0：并行 / 高级参数按 mode 写入（清空时撤掉启动器写入的值）
            _apply_managed_param(cfg, args, user_args, pdef, raw, present)
            continue
        if not raw:
            continue
        if flag:
            set_flag(args, flag, raw)
        elif cfg_key and cfg_key != "port":
            cfg[cfg_key] = raw
    # 预填充：auto = 终端/引擎按显存自动选块；数字 = 固定块大小（进 user_args，终端不再改写）
    pf = str(params.get("prefill", "")).strip()
    user_args = _list_remove_flag(user_args, "--prefill")
    if pf:
        if pf.lower() == "auto" or not pf.isdigit() or int(pf) <= 0:
            # 非法手输（非数字/0）按 auto 处理，避免把坏值写进引擎参数
            set_flag(args, "--prefill", "auto")
        else:
            set_flag(args, "--prefill", pf)
            user_args += ["--prefill", pf]
    # JSON booleans/ints for the fields the engine reads as such.
    if "memory_guard" in params:
        cfg["memory_guard"] = str(params.get("memory_guard", "off")).strip().lower() in ("on", "yes", "1", "true")
    if "gpus_asked" in params:
        cfg["gpus_asked"] = str(params.get("gpus_asked", "on")).strip().lower() in ("on", "yes", "1", "true")
    try:
        if str(params.get("gpu", "")).strip():
            cfg["gpu"] = int(str(params["gpu"]).strip())
    except ValueError:
        cfg["gpu"] = 0

    mmproj = (paths.get("mmproj") or "").strip()
    vis_low = str(params.get("vision", "off")).strip().lower()
    vision_on = vis_low in ("on", "yes", "1", "true", "cpu", "gpu",
                            "on（cpu）", "on(cpu)", "on（gpu 动态）", "on(gpu 动态)", "on(gpu)")
    vision_gpu = vis_low in ("gpu", "on（gpu 动态）", "on(gpu 动态)", "on(gpu)")
    if vision_on and mmproj and Path(mmproj).is_file():
        vexe = find_strata_vision_exe()
        if vexe:
            # 1.8.3：on（GPU 动态）→ vision.gpu=True，Terminal 0.2.48 会自动启用弹性 GPU 视觉
            # （12GB 卡临时挪专家→GPU 编码→立刻释放，0 MiB 常驻）；on/on（CPU）→ 维持 CPU 读图。
            # 2.2.0：视觉最大/最小 token 可由高级参数覆盖（默认 1024）。
            _vt = _to_int(str(params.get("vision_max_tokens", "")).strip())
            _vmin = _to_int(str(params.get("vision_min_tokens", "")).strip())
            _vsec = {
                "exe": vexe,
                "mmproj": mmproj,
                "model": (paths.get("native") or "").strip(),
                "gpu": bool(vision_gpu),
                "max_tokens": _vt if _vt and _vt > 0 else VISION_MAX_TOKENS,
            }
            if _vmin and _vmin > 0:
                _vsec["min_tokens"] = _vmin
            cfg["vision"] = _vsec
            if "--vision" not in args:
                args.append("--vision")
        else:
            cfg.pop("vision", None)
            args = strip_vision_flags(args)   # 找不到读取器就彻底关掉，不留“有 flag 无段”的半开状态
    else:
        cfg.pop("vision", None)
        args = strip_vision_flags(args)

    # 启动器显式给了 RAM 余量时，关闭 Terminal 0.2.29 的 Windows 自动内存 guard。
    # 否则它会把 31 GB 机器强制按 20%（7 GiB）留空，覆盖 STRATA_RESIDENT_HEADROOM_GIB。
    if str(params.get("resident_headroom", "")).strip() and str(params.get("memory_guard", "off")).strip().lower() not in ("on", "yes", "1", "true"):
        cfg["memory_guard"] = False

    drafting_mode = str(params.get("drafting", "off")).strip().lower()
    df2_pack = (paths.get("dflash2") or "").strip()
    if drafting_mode == "dflash2" and not (df2_pack and Path(df2_pack).is_file()):
        # 1.8.2：路径为空/失效时自动扫描默认位置（runtime/models/dflash2 等），不让用户手填失败
        fam_hint = str(cfg.get("base_family") or cfg.get("model_name") or "").strip().lower()
        prefer = "qwen4-35b-a3b" if ("qwen4" in fam_hint or not fam_hint) else ""
        auto = find_dflash2_pack(paths.get("native", ""), prefer)
        if auto is not None:
            df2_pack = str(auto)
            paths["dflash2"] = df2_pack
            try:
                profile.setdefault("paths", {})["dflash2"] = to_portable(df2_pack)
            except Exception:
                pass
    mtp_dir = (paths.get("mtp") or "").strip()
    if not mtp_dir:
        native_p = (paths.get("native") or "").strip()
        mtp_dir = str(Path(native_p).parent / "mtp-rt") if native_p else ""
    mtp_rt = Path(mtp_dir) if mtp_dir else None
    df2_ok = bool(df2_pack) and Path(df2_pack).is_file()
    if drafting_mode == "dflash2" and df2_ok:
        # Terminal 0.2.34 的 qwen4_kind.draft_layer_off() 把 "mtp": false 或 qwen4_mtp_mode=="off" 当成
        # 「关闭草稿器」，会把 DFlash2 参数整段剥掉退化成 plain；DFlash2 必须不带这三个键。
        # 另外 server 的 Qwen4 专用 DFlash2 分支只在 args 带 --draft-model 时才走（--spec 6 / --draft-conf 0.35 /
        # --draft-tap block-input）；旧代码把这些键写成 off/false 且不写 --draft-model，会被当成 custom pack 走 Flash-Next
        # 通用分支（conf 0.8）或被剥掉。
        cfg.pop("qwen4_mtp", None)
        cfg.pop("qwen4_mtp_mode", None)
        cfg.pop("mtp", None)
        cfg["drafting"] = "dflash2"
        cfg["draft_model"] = df2_pack
        set_flag(args, "--draft-model", df2_pack)
        set_flag(args, "--draft-tap", "block-input")
        # 「DFlash2 草稿深度」= params.spec：留空/0（或 <2）自动用 6；填有效数字（如 8）原样传给引擎 --spec。
        # 1.8.3：同时写入 user_args，否则 Terminal 的 drafting.apply 会用自己算的默认窗口覆盖它。
        dspec = str(params.get("spec", "")).strip()
        dspec_val = str(int(dspec)) if dspec.isdigit() and int(dspec) >= 2 else "6"
        set_flag(args, "--spec", dspec_val)
        user_args = _list_remove_flag(user_args, "--spec") + ["--spec", dspec_val]
    elif drafting_mode == "off" or not mtp_rt or not mtp_ready(mtp_rt):
        cfg.pop("qwen4_mtp", None)
        cfg.pop("draft_model", None)
        cfg["qwen4_mtp_mode"] = "off"
        cfg["mtp"] = False
        cfg["drafting"] = "off"
        user_args = _list_remove_flag(user_args, "--spec")
    else:
        cfg["qwen4_mtp"] = str(mtp_rt)
        cfg["qwen4_mtp_mode"] = "auto"
        cfg["drafting"] = "mtp"
        cfg["mtp"] = True
        msp = str(params.get("mtp_spec", "")).strip()
        if msp.isdigit():
            cfg["qwen4_mtp_spec"] = int(msp)
        user_args = _list_remove_flag(user_args, "--spec")

    cfg["args"] = args
    cfg["args_written"] = list(args)
    if user_args:
        cfg["user_args"] = user_args
    else:
        cfg.pop("user_args", None)
    try:
        cfg["port"] = int(params.get("port", 8080))
    except (ValueError, TypeError):
        cfg["port"] = 8080
    if engine_log is not None:
        cfg["log"] = str(engine_log)
    return cfg


def make_base_template(profile: dict) -> dict:
    """A new Qwen4 template when no source JSON exists (new profile / deleted template)."""
    p = profile.get("params", {})
    paths = {k: from_portable(v) for k, v in (profile.get("paths") or {}).items()}
    model_name = str(p.get("model_name") or "qwen4-35b-a3b-ud-iq4_xs").strip()
    base_model = str(p.get("base_model") or "UD-IQ4_XS").strip() or "UD-IQ4_XS"
    builtins = {"qwen4-35b-a3b-" + b.lower() for b in QWEN4_BASE_MODELS}
    custom = model_name not in builtins
    return {
        "exe": "component:strata-q4-lite",
        "args": ["--native-dense-gguf", ""],
        "cwd": "",
        "tokenizer": str(paths.get("tokenizer") or ""),
        "model_name": model_name,
        "arch": "qwen4exp_q4_lite",
        "log": "",
        "lib_dirs": [],
        "port": int(p.get("port", 8080) or 8080),
        "drafting": str(p.get("drafting", "mtp") or "mtp"),
        "effort": str(p.get("effort", "high") or "high"),
        "thinking": str(p.get("thinking", "on") or "on"),
        "ui_thinking_written": "on",
        "gpu": int(p.get("gpu", 0) or 0),
        "gpus_asked": str(p.get("gpus_asked", "on")).lower() in ("on", "yes", "1", "true"),
        "memory_guard": str(p.get("memory_guard", "off")).lower() in ("on", "yes", "1", "true"),
        "shape_title": "Qwen Qwen4-35B-A3B",
        "custom": custom,
        "display_name": str(profile.get("name") or ""),
        "base_family": "qwen4-35b-a3b",
        "base_model": base_model,
    }


def extract_flag(args: list, flag: str) -> str:
    for i in range(len(args) - 1):
        if args[i] == flag:
            return str(args[i + 1])
    return ""


def _profile_from_config_other(cfg: dict, cfg_path: Path, display_name: str, family: str) -> dict:
    """1.8.3：Hy4.1-Flash / DeepSeek-V4.1 / 主引擎的 run config 反解成通用 profile。"""
    args = list(cfg.get("args") or [])
    paths = {k: "" for k, _l, _f, _e in PATHS}
    paths["pack"] = extract_flag(args, "--pack")
    paths["native"] = (extract_flag(args, "--native") or extract_flag(args, "--model")
                       or extract_flag(args, "--gguf") or str(cfg.get("model") or cfg.get("native") or ""))
    paths["ple"] = extract_flag(args, "--ple-gguf")
    # companion 路径：args flag 优先，回落到官方 config 键（dsv41_engram / dsv41_dspark / dsv41_mmproj / hy4_engram）
    paths["engram"] = (extract_flag(args, "--engram") or str(cfg.get("dsv41_engram")
                       or cfg.get("hy4_engram") or "")).strip()
    paths["draft"] = (extract_flag(args, "--draft-model") or extract_flag(args, "--dspark-gguf")
                      or str(cfg.get("dsv41_dspark") or "")).strip()
    paths["tokenizer"] = str(cfg.get("tokenizer") or "")
    paths["mmproj"] = str((cfg.get("vision") or {}).get("mmproj") or extract_flag(args, "--mmproj")
                          or extract_flag(args, "--vision-shard") or cfg.get("dsv41_mmproj") or "")
    params = {"port": int(cfg.get("port") or 8080)}
    if family == "hy4":
        ctx = extract_flag(args, "--context")
        if ctx:
            params["max_context"] = ctx
        kvv = extract_flag(args, "--kv")
        params["kv"] = "int8" if kvv in ("q8_0", "q8") else "fp16"
        kres = extract_flag(args, "--kv-resident") or cfg.get("kv_resident")
        if kres not in (None, "", 0, "0"):
            params["kv_resident"] = str(kres)
        vmode = extract_flag(args, "--vision-mode") or cfg.get("vision_mode")
        if vmode in ("cpu", "gpu"):
            params["vision_mode"] = vmode
        eff = cfg.get("reasoning_effort")
        if eff:
            params["reasoning_effort"] = str(eff)
    elif family == "dsv41":
        ctx = extract_flag(args, "--max-context")
        if ctx:
            params["max_context"] = ctx
        par = extract_flag(args, "--parallel") or cfg.get("parallel")
        if par:
            params["parallel"] = str(par)
        vmode = extract_flag(args, "--vision-mode") or cfg.get("dsv41_vision_device")
        if vmode in ("cpu", "gpu"):
            params["vision_mode"] = vmode
        dr = str(cfg.get("drafting") or "").strip().lower()
        if dr in ("auto", "off"):
            params["dspark"] = dr
        else:
            dsp = str(extract_flag(args, "--dspark") or "").lower()
            if dsp in ("auto", "off"):
                params["dspark"] = dsp
        eff = cfg.get("reasoning_effort")
        if eff:
            params["reasoning_effort"] = str(eff)
    else:
        ctx = extract_flag(args, "--max-context") or extract_flag(args, "--context")
        if ctx:
            params["max_context"] = ctx
        pf = extract_flag(args, "--prefill")
        if pf:
            params["prefill"] = pf
        kvv = extract_flag(args, "--kv")
        if kvv:
            params["kv"] = kvv
        par = cfg.get("parallel") or extract_flag(args, "--parallel")
        if par:
            params["parallel"] = str(par)
    params["base_model"] = str(cfg.get("base_model") or cfg.get("hy4_gguf_build") or cfg.get("model_name") or "")
    params["model_name"] = str(cfg.get("model_name") or "")
    # 2.2.0：把高级 / 新增参数也反解出来（args / cfg / env / vision / sampling / mcp）
    _read_adv_params(cfg, args, family, params)
    return {
        "name": display_name or str(cfg.get("display_name") or cfg.get("model_name") or cfg_path.stem),
        "config": str(cfg_path),
        "family": family,
        "paths": paths,
        "params": params,
        "base": to_portable_tree(cfg),
        "base_hash": sha256_file(Path(cfg_path)),
    }


def profile_from_config(cfg_path: Path, display_name: str) -> dict:
    """把引擎生成的 run config 反解成启动器 profile（与「模型与地址」字段一一对应）。"""
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8-sig"))
    family = _family_of_cfg(cfg)
    if family != "qwen4":
        return _profile_from_config_other(cfg, Path(cfg_path), display_name, family)
    args = list(cfg.get("args") or [])
    vision = cfg.get("vision") or {}
    paths = {
        "pack": extract_flag(args, "--pack"),
        "native": extract_flag(args, "--native") or str(cfg.get("native") or ""),
        "ple": extract_flag(args, "--ple-gguf"),
        "ple_hires": str(cfg.get("ple_hires") or ""),
        "expert_profile": extract_flag(args, "--expert-profile"),
        "tokenizer": str(cfg.get("tokenizer") or ""),
        "mmproj": str(vision.get("mmproj") or ""),
        "mtp": str(cfg.get("qwen4_mtp") or ""),
        "dflash2": str(cfg.get("draft_model") or ((cfg.get("dflash2") or {}).get("pack") if isinstance(cfg.get("dflash2"), dict) else "") or ""),
    }
    if not paths["mmproj"]:
        own = Path(str(cfg.get("own_gguf_dir") or ""))
        cand = own / "mmproj-F16.gguf" if own else None
        if cand and cand.is_file():
            paths["mmproj"] = str(cand)
    params = dict(_BASE_PARAMS)
    params["port"] = int(cfg.get("port") or 8080)
    for key, flag in (("prefill", "--prefill"), ("max_context", "--max-context"), ("spec", "--spec"),
                      ("vram_reserve_mib", "--vram-reserve-mib"), ("kv_resident", "--kv-resident"),
                      ("kv", "--kv"), ("expert_cache", "--expert-cache")):
        v = extract_flag(args, flag)
        if v:
            params[key] = v
    if str(cfg.get("drafting") or "").strip().lower() == "dflash2":
        params["drafting"] = "dflash2"
    else:
        params["drafting"] = "mtp" if cfg.get("qwen4_mtp") else "off"
    if cfg.get("effort"):
        params["effort"] = str(cfg["effort"])
    if cfg.get("thinking"):
        params["thinking"] = str(cfg["thinking"])
    if cfg.get("qwen4_mtp_spec"):
        params["mtp_spec"] = str(cfg["qwen4_mtp_spec"])
    params["vision"] = (VISION_GPU_LABEL if vision.get("gpu") is True else VISION_CPU_LABEL) if vision else "off"
    params["engram"] = "builtin（内置 IQ4_NL）"
    if paths["ple_hires"]:
        params["engram"] = "q8_0（高精度）"
    if not paths["mtp"] and paths["native"]:
        parent = Path(paths["native"]).parent
        for name in ("mtp-rt", "mtp-bf16"):
            cand = parent / name
            if mtp_ready(cand):
                paths["mtp"] = str(cand)
                break
    if not paths["dflash2"]:
        # 安装时 setup 已把 DFlash2 .pack 放进 models\dflash2；按 family 前缀自动填上。
        fam = str(cfg.get("base_family") or cfg.get("model_name") or "").strip()
        if fam.startswith("qwen4-35b-a3b-custom"):
            fam = "qwen4-35b-a3b"
        cands: list[Path] = [BASE / "runtime" / "models" / "dflash2"]
        if paths["native"]:
            nat = Path(paths["native"])
            for up in (3, 2, 4):
                if len(nat.parents) > up:
                    cands.append(nat.parents[up] / "dflash2")
        for df2_dir in cands:
            if not df2_dir or not df2_dir.is_dir():
                continue
            packs = sorted(p for p in df2_dir.glob("*.pack") if p.is_file())
            if fam:
                hit = [p for p in packs if p.name.startswith(fam)]
                packs = hit or packs
            if packs:
                paths["dflash2"] = str(packs[0])
                break
    if paths["mtp"] and mtp_ready(paths["mtp"]) and params["drafting"] == "off":
        params["drafting"] = "mtp"
    params["base_model"] = str(cfg.get("base_model") or "UD-IQ4_XS")
    params["model_name"] = str(cfg.get("model_name") or "")
    # 2.2.0：反解新增高级参数（并行 / 草稿细节 / 服务 / 采样 / 视觉 token / 缓存 / MCP）
    _read_adv_params(cfg, args, "qwen4", params)
    return {
        "name": display_name or str(cfg.get("display_name") or cfg.get("model_name") or Path(cfg_path).stem),
        "config": str(cfg_path),
        "family": "qwen4",
        "paths": paths,
        "params": params,
        # 整份模板快照（路径已相对化）：以后模板新增的键/路径不必再改 profile 结构
        "base": to_portable_tree(cfg),
        "base_hash": sha256_file(Path(cfg_path)),
    }


def sync_profile_from_template(profile: dict) -> bool:
    """模板自上次吸收后被外部改过（或首次迁移）时，以模板为准刷新 profile。
    返回是否发生了吸收。"""
    cfg_path = Path(from_portable(profile.get("config") or ""))
    if not cfg_path.is_file():
        return False
    digest = sha256_file(cfg_path)
    if isinstance(profile.get("base"), dict) and profile.get("base_hash") and digest == profile["base_hash"]:
        return False
    fresh = profile_from_config(cfg_path, profile.get("name") or "")
    # 路径以模板为准（安装/外部工具改的）；参数保留界面里的值，避免迁移时把用户调好的参数冲掉
    profile["paths"] = fresh["paths"]
    profile["base"] = fresh["base"]
    profile["base_hash"] = fresh["base_hash"]
    return True


# ============================================================================
# 主窗口
# ============================================================================
class StrataLauncher:
    def __init__(self, root: ctk.CTk):
        self.root = root
        # 标题栏/任务栏图标与 exe 内嵌图标统一（此前没设置，标题栏显示的是 Tk 默认图标）
        try:
            ico = _app_dir() / "icon_launcher.ico"
            if ico.is_file():
                self.root.iconbitmap(str(ico))
                self.root.iconbitmap(default=str(ico))
        except Exception:
            pass
        self.profiles = load_profiles()
        self.settings = load_settings()
        self.strata_dir = resolve_path(self.settings.get("strata_dir"), DEFAULT_STRATA_DIR)
        self.components_dir = resolve_path(self.settings.get("components_dir"), DEFAULT_COMPONENTS_DIR)
        self.models_root = resolve_path(self.settings.get("models_root"), DEFAULT_MODELS_ROOT)
        # 便携版：runtime 下的 Terminal/components/models 优先，且完全不依赖旧机器绝对路径
        _pt = PORTABLE_RUNTIME / "strata" / "terminal"
        if not (_pt / "strata.py").is_file():
            _pt = PORTABLE_RUNTIME / "strata" / "terminal"
        if not (_pt / "strata.py").is_file():
            _pt = PORTABLE_RUNTIME / "terminal"
        if (_pt / "strata.py").is_file():
            self.strata_dir = _pt
            self.settings["strata_dir"] = "runtime/strata/terminal"
        _pc = PORTABLE_RUNTIME / "components"
        if _pc.is_dir():
            self.components_dir = _pc
            self.settings["components_dir"] = "runtime/components"
        _pm = PORTABLE_RUNTIME / "models"
        if _pm.is_dir():
            self.models_root = _pm
            self.settings["models_root"] = "runtime/models"
        if PORTABLE_RUNTIME.is_dir():
            self.settings["strata_root"] = "runtime/strata" if (PORTABLE_RUNTIME / "strata").is_dir() else "runtime"

        self.proc: subprocess.Popen | None = None
        self.pid: int | None = None
        self.attached = False
        self.log_q: queue.Queue = queue.Queue()
        self.running = False
        self.current_port: int | None = None
        self.mode = self.settings.get("theme", "dark")
        if self.mode not in THEMES:
            self.mode = "dark"
        self.c = THEMES[self.mode]
        self.state: dict = {}
        self.tailer: LogTailer | None = None
        self._log_fh = None
        self._op_cancel: threading.Event | None = None
        self._op_proc: subprocess.Popen | None = None
        self._pause_requested = False
        self._paused = False
        self._paused_kind: str | None = None
        self._install_running = False
        self._restart = None
        self._op_started = 0.0
        self._op_cleanup_targets: list = []
        self._op_cleanup_scan: list = []
        self._cancel_cleanup_pending = False
        self._cleanup_active = False
        self._suppress_progress = False
        self.busy = False
        self.engine_entries: list[dict] = []
        self.engine_reported: dict = {}
        self.update_info: dict = {}
        self.engine_status_text = "尚未检查官方引擎更新"
        self.engine_current_text = "正在读取已安装引擎…"
        self.engine_check_text = "官方仓库：github.com/Niko1221/Strata"
        self.model_status_text = "「安装所选模型」会先下载（进度条），完成后自动安装"
        self.install_targets: list[dict] = []
        self._version_meta: dict[str, dict] = {}
        self._version_display: dict[str, str] = {}
        self._download_snapshot: list[tuple[str, Path]] = []
        self.last_model_folder: Path | None = None
        self.last_model_config: Path | None = None

        self.name_var = tk.StringVar()
        self.config_var = tk.StringVar()
        self.base_model_var = tk.StringVar(value="UD-IQ4_XS")
        self.model_name_var = tk.StringVar(value="qwen4-35b-a3b-ud-iq4_xs")
        self.path_vars: dict[str, tk.StringVar] = {}
        self.param_vars: dict[str, tk.StringVar] = {}
        self.open_browser = tk.BooleanVar(value=True)

        self.engine_install_dir_var = tk.StringVar(value=str(self.components_dir))
        self.model_type_var = tk.StringVar(value="Qwen Qwen4-35B-A3B")
        self.version_var = tk.StringVar(value="UD-IQ4_XS")
        self.model_source_var = tk.StringVar(value=MODEL_SOURCES[0][0])
        self.models_root_var = tk.StringVar(value=str(self.models_root))
        _root_hint = self.settings.get("strata_root") or str(default_strata_root_dir())
        _root_path = resolve_path(_root_hint, default_strata_root_dir())
        self.strata_root_var = tk.StringVar(value=str(_root_path))
        self.third_name_var = tk.StringVar()
        self.third_folder_var = tk.StringVar()
        self.third_family_var = tk.StringVar(value=THIRD_PARTY_CATEGORIES[0][1])
        self._third_party_shard1: Path | None = None
        self._third_party_shard_note = ""

        self._fonts()
        self._build_ui()
        self._refresh_profile_list()
        self._rebuild_versions(reset=False)
        self._update_engine_labels()
        self._update_model_status()
        self._append(f"StrataDeck 模型启动管理器  v{VERSION}   签名：{SIGNATURE}\n")
        self._append("就绪。选择模型 → 点「启动」，日志会实时显示在这里。\n\n")

        self._alive = True
        self.root.after(100, self._drain_log)
        self.root.after(300, self._monitor)
        self.root.after(250, self._restore_runtime)
        self.root.after(1200, lambda: threading.Thread(target=self._engine_probe_worker, daemon=True).start())
        self.root.after(1800, self._startup_engine_check)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------- 字体 ----------
    def _fonts(self):
        fam = "Microsoft YaHei UI"
        self.f_title = ctk.CTkFont(family=fam, size=20, weight="bold")
        self.f_sub = ctk.CTkFont(family=fam, size=12)
        self.f_label = ctk.CTkFont(family=fam, size=12)
        self.f_small = ctk.CTkFont(family=fam, size=11)
        self.f_btn = ctk.CTkFont(family=fam, size=13, weight="bold")
        self.f_mono = ctk.CTkFont(family="Consolas", size=11)

    # ---------- 构建 UI ----------
    def _build_ui(self):
        c = self.c
        ctk.set_appearance_mode(self.mode)
        self.root.title(f"StrataDeck 模型启动管理器 v{VERSION} · {SIGNATURE}")
        self.root.geometry("1120x920")
        self.root.minsize(1120, 860)
        self.root.configure(fg_color=c["bg"])

        header = ctk.CTkFrame(self.root, fg_color=c["card"], corner_radius=14)
        header.pack(fill="x", padx=18, pady=(18, 8))
        head_in = ctk.CTkFrame(header, fg_color="transparent")
        head_in.pack(fill="x", padx=10, pady=14)

        title_box = ctk.CTkFrame(head_in, fg_color="transparent")
        title_box.pack(side="left", anchor="w")
        ctk.CTkLabel(title_box, text="StrataDeck 模型启动管理器", font=self.f_title,
                     text_color=c["text"]).pack(anchor="w")
        ctk.CTkLabel(title_box, text=f"选择模型 · 指定路径 · 调参 · 一键启动本地推理服务   v{VERSION} · 签名 {SIGNATURE}",
                     font=self.f_sub, text_color=c["muted"]).pack(anchor="w", pady=(2, 0))

        ctrl = ctk.CTkFrame(head_in, fg_color="transparent")
        ctrl.pack(side="right", anchor="e")
        ctk.CTkLabel(ctrl, text="模型", font=self.f_label, text_color=c["muted"]).pack(side="left", padx=(0, 8))
        self.profile_cb = ctk.CTkOptionMenu(
            ctrl, values=[""], width=186, height=34, corner_radius=8,
            font=self.f_label, fg_color=c["field"], button_color=c["accent"],
            button_hover_color=c["accent_hover"], text_color=c["text"],
            command=lambda _: self._load_selected(),
        )
        self.profile_cb.pack(side="left", padx=(0, 10))
        ctk.CTkButton(ctrl, text="新建", width=58, height=34, corner_radius=8,
                      fg_color=c["btn_ghost"], hover_color=c["btn_ghost_hover"], text_color=c["text"],
                      font=self.f_small, command=self._new_profile).pack(side="left", padx=3)
        ctk.CTkButton(ctrl, text="删除", width=58, height=34, corner_radius=8,
                      fg_color=c["btn_ghost"], hover_color=c["btn_ghost_hover"], text_color=c["text"],
                      font=self.f_small, command=self._del_profile).pack(side="left", padx=3)
        ctk.CTkButton(ctrl, text="保存配置", width=78, height=34, corner_radius=8,
                      fg_color=c["accent"], hover_color=c["accent_hover"], text_color="#ffffff",
                      font=self.f_small, command=self._save).pack(side="left", padx=(3, 6))
        ctk.CTkCheckBox(ctrl, text="启动后打开浏览器", variable=self.open_browser,
                        font=self.f_small, text_color=c["text"], fg_color=c["accent"],
                        hover_color=c["accent_hover"], border_color=c["border"],
                        checkbox_width=20, checkbox_height=20).pack(side="left", padx=(4, 0))

        self.tabview = ctk.CTkTabview(
            self.root, fg_color=c["card"], corner_radius=14,
            segmented_button_fg_color=c["card2"],
            segmented_button_selected_color=c["accent"],
            segmented_button_selected_hover_color=c["accent_hover"],
            segmented_button_unselected_color=c["card2"],
            segmented_button_unselected_hover_color=c["btn_ghost_hover"],
            text_color=c["text"], text_color_disabled=c["muted"],
            command=self._on_tab_changed)
        self.tabview.pack(fill="both", expand=True, padx=18, pady=8)
        self._build_tab_paths(self.tabview.add("  模型与地址  "))
        self._build_tab_params(self.tabview.add("  运行参数  "))
        self._build_tab_engine(self.tabview.add("  引擎下载  "))
        self._build_tab_models(self.tabview.add("  模型下载  "))

        footer = ctk.CTkFrame(self.root, fg_color=c["card"], corner_radius=14)
        footer.pack(fill="x", padx=18, pady=(8, 18))
        foot_in = ctk.CTkFrame(footer, fg_color="transparent")
        foot_in.pack(fill="x", padx=16, pady=(14, 8))

        self.start_btn = ctk.CTkButton(foot_in, text="▶  启动", width=140, height=42,
                                       corner_radius=10, fg_color=c["green"], hover_color=c["green_hover"],
                                       text_color="#ffffff", font=self.f_btn, command=self._start)
        self.start_btn.pack(side="left", padx=(0, 8))
        self.stop_btn = ctk.CTkButton(foot_in, text="■  停止", width=140, height=42,
                                      corner_radius=10, fg_color=c["red"], hover_color=c["red_hover"],
                                      text_color="#ffffff", font=self.f_btn, command=self._stop,
                                      state="disabled")
        self.stop_btn.pack(side="left", padx=(0, 14))

        # 状态区固定与按钮同高，避免 ● 和“就绪”相对 42px 按钮出现基线偏移。
        # 状态区高度跟随底栏（fill="y"）：● 与「就绪」和 42px 按钮同基线；
        # 宽度随文字伸缩，不设固定宽，避免「运行中 · 端口 8080」或下载进度被裁掉。
        status_box = ctk.CTkFrame(foot_in, fg_color="transparent")
        status_box.pack(side="left", fill="y")
        self.status_dot = ctk.CTkLabel(status_box, text="●",
                                       font=ctk.CTkFont(family="Microsoft YaHei UI", size=14),
                                       text_color=c["muted"])
        self.status_dot.pack(side="left")
        self.status_var = tk.StringVar(value="就绪")
        ctk.CTkLabel(status_box, textvariable=self.status_var, font=self.f_label,
                     text_color=c["muted"]).pack(side="left", padx=(6, 0))
        self.footer_cancel_btn = ctk.CTkButton(foot_in, text="取消下载/安装", width=124, height=30,
                                               corner_radius=8, fg_color=c["red"], hover_color=c["red_hover"],
                                               text_color="#ffffff", font=self.f_small,
                                               command=self._cancel_operation)
        self.footer_pause_btn = ctk.CTkButton(foot_in, text="暂停", width=92, height=30,
                                              corner_radius=8, fg_color=c["green"], hover_color=c["green_hover"],
                                              text_color="#ffffff", font=self.f_small,
                                              command=self._pause_operation)
        # 只在有下载/安装任务时显示（见 _set_busy）

        theme_box = ctk.CTkFrame(foot_in, fg_color="transparent")
        theme_box.pack(side="right")
        self.theme_btns = {}
        for label, mode in (("深色", "dark"), ("浅色", "light")):
            btn = ctk.CTkButton(theme_box, text=label, width=54, height=30, corner_radius=8,
                                font=self.f_small,
                                fg_color=c["accent"] if mode == self.mode else c["btn_ghost"],
                                hover_color=c["accent_hover"] if mode == self.mode else c["btn_ghost_hover"],
                                text_color="#ffffff" if mode == self.mode else c["text"],
                                command=lambda m=mode: self._apply_theme(m))
            btn.pack(side="left", padx=(4, 0))
            self.theme_btns[mode] = btn

        ctk.CTkLabel(footer, text="运行日志", font=self.f_small, text_color=c["muted"],
                     anchor="w").pack(anchor="w", padx=16, pady=(0, 6))
        self.log_box = ctk.CTkTextbox(footer, height=180, fg_color=c["log_bg"], text_color=c["log_text"],
                                      corner_radius=10, border_width=1, border_color=c["log_border"],
                                      font=self.f_mono, wrap="none")
        self.log_box.pack(fill="x", padx=16, pady=(0, 6))
        self.log_box.configure(state="disabled")

        ctk.CTkLabel(footer, text=REPO_URL, font=self.f_small,
                     text_color=c["muted"], anchor="center").pack(anchor="center", pady=(0, 12))

    def _entry(self, master, var, placeholder=""):
        c = self.c
        return ctk.CTkEntry(master, textvariable=var, height=34, corner_radius=8,
                            fg_color=c["field"], border_color=c["border"], text_color=c["text"],
                            font=self.f_label, placeholder_text=placeholder)

    def _ghost_btn(self, master, text, command, width=110, height=30):
        c = self.c
        return ctk.CTkButton(master, text=text, width=width, height=height, corner_radius=8,
                             fg_color=c["btn_ghost"], hover_color=c["btn_ghost_hover"],
                             text_color=c["text"], font=self.f_small, command=command)

    def _browse_btn(self, master, is_config=False, key=None):
        def cmd():
            if is_config:
                self._browse_config()
            else:
                self._browse_path(key)
        return self._ghost_btn(master, "浏览…", cmd, width=64, height=34)

    def _build_tab_paths(self, parent):
        c = self.c
        wrap = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=10, pady=12)

        strata_row = ctk.CTkFrame(wrap, fg_color="transparent")
        strata_row.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(strata_row, text="已有 Strata 程序目录", width=120, anchor="e", font=self.f_label,
                     text_color=c["muted"]).pack(side="left", padx=(0, 12))
        self.strata_var = tk.StringVar(value=str(self.strata_dir))
        self._entry(strata_row, self.strata_var).pack(side="left", fill="x", expand=True)

        def browse_strata():
            p = filedialog.askdirectory(title="选择 Strata 安装目录（含 serve/、.venv/ 的目录）",
                                        initialdir=str(self.strata_dir))
            if p:
                self.strata_var.set(p)

        self._ghost_btn(strata_row, "浏览…", browse_strata, width=64, height=34).pack(side="left", padx=(8, 0))
        ctk.CTkLabel(wrap,
                     text="仅用于指定已安装好的 Strata 程序目录（含 strata.py 与 .venv）。",
                     font=self.f_small, text_color=c["muted"], anchor="w",
                     justify="left", wraplength=820).pack(anchor="w", padx=(132, 0), pady=(2, 8))

        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(head, text="配置名称", width=120, anchor="e", font=self.f_label,
                     text_color=c["muted"]).grid(row=0, column=0, sticky="e", padx=(0, 12), pady=6)
        self.name_entry = self._entry(head, self.name_var)
        self.name_entry.grid(row=0, column=1, sticky="we", pady=6)

        ctk.CTkLabel(head, text="模板 config", width=120, anchor="e", font=self.f_label,
                     text_color=c["muted"]).grid(row=1, column=0, sticky="e", padx=(0, 12), pady=6)
        cfg_box = ctk.CTkFrame(head, fg_color="transparent")
        cfg_box.grid(row=1, column=1, sticky="we", pady=6)
        cfg_row = ctk.CTkFrame(cfg_box, fg_color="transparent")
        cfg_row.pack(fill="x")
        self.config_entry = self._entry(cfg_row, self.config_var)
        self.config_entry.pack(side="left", fill="x", expand=True)
        self._browse_btn(cfg_row, is_config=True).pack(side="left", padx=(8, 0))
        self.tpl_hint = ctk.CTkLabel(cfg_box, text="", font=self.f_small,
                                     text_color=c["red"], anchor="w", justify="left", wraplength=760)
        self.tpl_hint.pack(anchor="w", pady=(4, 0))
        self.tpl_hint.pack_forget()

        self.paths_family_lb = ctk.CTkLabel(wrap, text="", font=self.f_small, text_color=c["accent"],
                                            anchor="w", justify="left")
        self.paths_family_lb.pack(anchor="w", padx=(132, 0), pady=(0, 2))

        ctk.CTkLabel(head, text="base_model", width=120, anchor="e", font=self.f_label,
                     text_color=c["muted"]).grid(row=2, column=0, sticky="e", padx=(0, 12), pady=6)
        self.base_model_combo = ctk.CTkComboBox(
            head, variable=self.base_model_var, values=QWEN4_BASE_MODELS, height=34,
            corner_radius=8, font=self.f_label, fg_color=c["field"], border_color=c["border"],
            button_color=c["accent"], button_hover_color=c["accent_hover"], text_color=c["text"],
            dropdown_fg_color=c["field"], dropdown_text_color=c["text"],
            dropdown_hover_color=c["btn_ghost_hover"])
        self.base_model_combo.grid(row=2, column=1, sticky="we", pady=6)

        ctk.CTkLabel(head, text="模型标识", width=120, anchor="e", font=self.f_label,
                     text_color=c["muted"]).grid(row=3, column=0, sticky="e", padx=(0, 12), pady=6)
        self.model_name_entry = self._entry(head, self.model_name_var)
        self.model_name_entry.grid(row=3, column=1, sticky="we", pady=6)
        self.base_model_hint = ctk.CTkLabel(wrap, text="base_model 必须对应 Qwen4 已知构建；手填不在下拉列表的值可能导致 MTP 不可用。",
                                            font=self.f_small, text_color=c["muted"], anchor="w", justify="left",
                                            wraplength=820)
        self.base_model_hint.pack(anchor="w", padx=(132, 0), pady=(0, 8))
        head.columnconfigure(1, weight=1)

        ctk.CTkLabel(wrap, text="模型文件路径", font=self.f_label, text_color=c["accent"],
                     anchor="w").pack(anchor="w", pady=(14, 6))
        ctk.CTkFrame(wrap, fg_color=c["border"], height=1, corner_radius=0).pack(fill="x")

        self.paths_body = ctk.CTkFrame(wrap, fg_color="transparent")
        self.paths_body.pack(fill="both", expand=True, pady=(8, 0))
        self.paths_body.columnconfigure(1, weight=1)

        self.scan_row = ctk.CTkFrame(wrap, fg_color="transparent")
        self.scan_row.pack(fill="x", pady=(6, 0))
        ctk.CTkLabel(self.scan_row, text="", width=120, font=self.f_label,
                     text_color=c["muted"]).pack(side="left")
        self.scan_hint = ctk.CTkLabel(self.scan_row, text="", font=self.f_small, text_color=c["muted"], anchor="w")
        self.scan_hint.pack(side="left", fill="x", expand=True)
        self._ghost_btn(self.scan_row, "扫描 engram 表", self._refresh_engram_candidates, width=120, height=28).pack(side="right")

        self._paths_family = ""
        self._path_defs = list(PATHS)
        self.ple_combo = None
        self.dflash2_fetch_btn = None
        self._render_paths_for_family("qwen4")

    def _render_paths_for_family(self, family: str):
        """2.0：模型与地址页按模型家族重建路径字段（Qwen4 原 9 项；Hy4.1 / DeepSeek / 主引擎各自适用项）。"""
        if not hasattr(self, "paths_body"):
            return
        family = family if family in PATH_SETS else "qwen4"
        if family == getattr(self, "_paths_family", "") and getattr(self, "path_vars", None):
            return
        c = self.c
        for w in list(self.paths_body.winfo_children()):
            w.destroy()
        self.path_vars = {}
        self.ple_combo = None
        self.dflash2_fetch_btn = None
        defs = family_path_defs(family)
        self._path_defs = defs
        self._paths_family = family
        if hasattr(self, "paths_family_lb"):
            self.paths_family_lb.configure(text=f"当前模型家族：{family_display(family)}")
        if hasattr(self, "base_model_combo"):
            self.base_model_combo.configure(values=QWEN4_BASE_MODELS if family == "qwen4" else [])
        if hasattr(self, "base_model_hint"):
            self.base_model_hint.configure(
                text="base_model 必须对应 Qwen4 已知构建；手填不在下拉列表的值可能导致 MTP 不可用。" if family == "qwen4"
                else "base_model / 模型标识 来自官方 run 配置（一般不用改）；切换上方模型会自动切回对应家族的字段。")
        for r, (key, label, is_file, is_engram) in enumerate(defs):
            ctk.CTkLabel(self.paths_body, text=label, width=120, anchor="e", font=self.f_label,
                         text_color=c["muted"]).grid(row=r, column=0, sticky="e", padx=(0, 12), pady=5)
            row = ctk.CTkFrame(self.paths_body, fg_color="transparent")
            row.grid(row=r, column=1, sticky="we", pady=5)
            var = tk.StringVar()
            self.path_vars[key] = var
            if is_engram:
                self.ple_combo = ctk.CTkComboBox(
                    row, variable=var, values=[], height=34, corner_radius=8,
                    font=self.f_label, fg_color=c["field"], border_color=c["border"],
                    button_color=c["accent"], button_hover_color=c["accent_hover"],
                    text_color=c["text"], dropdown_fg_color=c["field"],
                    dropdown_text_color=c["text"], dropdown_hover_color=c["btn_ghost_hover"])
                self.ple_combo.pack(side="left", fill="x", expand=True)
            else:
                self._entry(row, var).pack(side="left", fill="x", expand=True)
            self._browse_btn(row, key=key).pack(side="left", padx=(8, 0))
            if key == "dflash2":
                self.dflash2_fetch_btn = self._ghost_btn(row, "获取 DFlash2", self._fetch_dflash2,
                                                       width=96, height=34)
                self.dflash2_fetch_btn.pack(side="left", padx=(6, 0))
        if hasattr(self, "scan_row"):
            if family == "qwen4":
                self.scan_row.pack(fill="x", pady=(6, 0))
            else:
                self.scan_row.pack_forget()

    def _sync_drafter_fields(self):
        """2.2.0：Qwen4 按草稿器模式互斥启用/置灰两个草稿深度：
        dflash2 → 只启用「DFlash2 草稿深度」；mtp → 只启用「MTP 草稿深度」；auto/off → 两个都置灰。
        1.8.2：切到 dflash2 且 .pack 路径为空/不存在时，自动扫描默认位置（runtime\\models\\dflash2）填入。"""
        if getattr(self, "_params_family", "qwen4") != "qwen4":
            return
        var = getattr(self, "param_vars", {}).get("drafting")
        if var is None:
            return
        try:
            mode = str(var.get() or "").strip().lower()
            spec_ent = getattr(self, "spec_entry", None)
            mtp_ent = getattr(self, "mtp_spec_entry", None)
            for ent, enabled in ((spec_ent, mode == "dflash2"), (mtp_ent, mode == "mtp")):
                if ent is None:
                    continue
                try:
                    ent.configure(state="normal" if enabled else "disabled",
                                  text_color=self.c["text"] if enabled else self.c["muted"])
                except Exception:
                    pass
            if mode == "dflash2":
                pv = getattr(self, "path_vars", {}).get("dflash2")
                if pv is not None:
                    cur = (pv.get() or "").strip()
                    cur_ok = bool(cur) and Path(from_portable(cur)).is_file()
                    if not cur_ok:
                        nat_v = getattr(self, "path_vars", {}).get("native")
                        nat = (nat_v.get() or "").strip() if nat_v is not None else ""
                        auto = find_dflash2_pack(nat, "qwen4-35b-a3b")
                        if auto is not None:
                            pv.set(str(auto))
                            self._append(f"[DFlash2] 自动找到草稿器并填入路径：{auto}\n")
        except Exception:
            pass

    def _build_tab_params(self, parent):
        c = self.c
        wrap = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=10, pady=12)

        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(head, text="运行参数（留空或 auto 均沿用模板/引擎默认值）", font=self.f_label,
                     text_color=c["accent"], anchor="w").pack(side="left")
        # 2.2.0：高级参数开关——关闭只显示常用参数，打开显示该家族全部参数；状态记在 settings.json
        self.adv_var = tk.StringVar(value="on" if self.settings.get("show_adv") else "off")
        self.adv_switch = ctk.CTkSwitch(head, text="高级参数", variable=self.adv_var,
                                        onvalue="on", offvalue="off", font=self.f_small,
                                        text_color=c["text"], progress_color=c["accent"],
                                        fg_color=c["border"], button_color=c["text"],
                                        command=self._toggle_adv_params)
        self.adv_switch.pack(side="right")
        self.adv_count_lb = ctk.CTkLabel(head, text="", font=self.f_small, text_color=c["muted"], anchor="e")
        self.adv_count_lb.pack(side="right", padx=(0, 10))
        ctk.CTkFrame(wrap, fg_color=c["border"], height=1, corner_radius=0).pack(fill="x")

        self.params_family_lb = ctk.CTkLabel(wrap, text="", font=self.f_small,
                                             text_color=c["muted"], anchor="w", justify="left")
        self.params_family_lb.pack(anchor="w", pady=(6, 0))

        grid = ctk.CTkFrame(wrap, fg_color="transparent")
        grid.pack(fill="both", expand=True, pady=(6, 0))
        self.params_left = ctk.CTkFrame(grid, fg_color=c["card2"], corner_radius=10)
        self.params_left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.params_right = ctk.CTkFrame(grid, fg_color=c["card2"], corner_radius=10)
        self.params_right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        grid.columnconfigure(0, weight=1, uniform="params_col")
        grid.columnconfigure(1, weight=1, uniform="params_col")
        self._params_family = ""
        self._param_defs = list(PARAMS)
        self._adv_widgets = []
        self._param_map = {}
        self._render_params_for_family("qwen4")

    def _toggle_adv_params(self):
        """2.2.0：显示/隐藏高级参数行（不重建控件，保留已填的值）。"""
        show = (self.adv_var.get() == "on")
        self.settings["show_adv"] = bool(show)
        try:
            save_settings(self.settings)
        except Exception:
            pass
        self._adv_shown = show
        for w, kw in getattr(self, "_adv_widgets", []):
            try:
                if show:
                    w.pack(**kw)
                else:
                    w.pack_forget()
            except Exception:
                pass
        self._show_tip("")

    def _show_tip(self, text: str):
        """2.0.1：鼠标悬浮参数项时，在窗口底部中央显示浮窗提示（样式同 BasaltDeck）。"""
        try:
            c = self.c
            if not hasattr(self, "tip_label") or self.tip_label is None:
                self.tip_label = ctk.CTkLabel(
                    self.root, text="", font=self.f_small, text_color=c["muted"],
                    fg_color=c["card2"], corner_radius=6, padx=12, pady=5,
                    justify="left", wraplength=900)
            if text:
                self.tip_label.configure(text=text)
                self.tip_label.place(relx=0.5, rely=0.988, anchor="s")
                self.tip_label.lift()
            else:
                self.tip_label.place_forget()
        except Exception:
            pass

    def _bind_tip(self, widgets, text: str):
        for w in widgets:
            if w is None:
                continue
            try:
                w.bind("<Enter>", lambda e, t=text: self._show_tip(t))
                w.bind("<Leave>", lambda e: self._show_tip(""))
            except Exception:
                pass

    def _render_params_for_family(self, family: str):
        """1.8.3/2.2.0：按模型家族重建运行参数控件（常用优先显示；高级参数随开关展开）。"""
        if not hasattr(self, "params_left") or not hasattr(self, "params_right"):
            return
        family = family if family in PARAM_SETS else "qwen4"
        if family == getattr(self, "_params_family", "") and getattr(self, "param_vars", None):
            return
        c = self.c
        self._show_tip("")
        for frame in (self.params_left, self.params_right):
            for w in list(frame.winfo_children()):
                w.destroy()
        self.param_vars = {}
        self.mtp_spec_entry = None
        self.spec_entry = None
        defs = family_param_defs(family)
        self._param_defs = defs
        self._param_map = {p[0]: p for p in defs}
        self._params_family = family
        self._adv_widgets = []
        show_adv = (self.adv_var.get() == "on") if hasattr(self, "adv_var") else bool(self.settings.get("show_adv"))
        self._adv_shown = show_adv
        n_common = sum(1 for p in defs if not p[8])
        n_adv = len(defs) - n_common
        if hasattr(self, "adv_count_lb"):
            self.adv_count_lb.configure(text=f"常用 {n_common} 项 · 高级 {n_adv} 项")
        if hasattr(self, "params_family_lb"):
            extra = "" if family == "qwen4" else "；未列出的项沿用官方模板"
            self.params_family_lb.configure(
                text=f"当前模型家族：{family_display(family)} · 默认显示常用 {n_common} 项，"
                     f"打开“高级参数”可看全部 {len(defs)} 项（切换上方模型自动切换{extra}）")

        num_kinds = ("int", "num")
        opt_kinds = ("combo", "combo_edit")

        def _make_row(parent_frame, p, is_adv):
            key, label, hint, kind, choices, _flag, _cfg, _group, _a, _mode = p
            tip = param_tip(family, key, hint)
            row = ctk.CTkFrame(parent_frame, fg_color="transparent")
            lb = ctk.CTkLabel(row, text=label, width=118, anchor="w", font=self.f_label,
                              text_color=c["text"])
            lb.pack(side="left")
            var = tk.StringVar()
            self.param_vars[key] = var
            if kind in num_kinds:
                if key == "max_context":
                    widget = ctk.CTkComboBox(row, variable=var, values=MAX_CONTEXT_PRESETS, width=120, height=34,
                                             corner_radius=8, font=self.f_label, fg_color=c["field"],
                                             border_color=c["border"], button_color=c["accent"],
                                             button_hover_color=c["accent_hover"], text_color=c["text"],
                                             dropdown_fg_color=c["field"], dropdown_text_color=c["text"],
                                             dropdown_hover_color=c["btn_ghost_hover"])
                    widget.pack(side="left", padx=(0, 8))
                else:
                    widget = self._entry(row, var)
                    widget.pack(side="left", padx=(0, 8))
                    if key == "mtp_spec":
                        self.mtp_spec_entry = widget
                    elif key == "spec" and family == "qwen4":
                        self.spec_entry = widget
                # 行内说明截断（完整说明在底部悬浮提示里），避免把两列撑出窗口
                shown_hint = hint if len(hint) <= 26 else hint[:24] + "…"
                hint_lb = ctk.CTkLabel(row, text=shown_hint, font=self.f_small, text_color=c["muted"])
                hint_lb.pack(side="left")
                self._bind_tip((row, lb, widget, hint_lb), tip)
            else:
                if kind == "combo_edit":
                    # 可编辑下拉：可选预设，也可直接手输自定义值
                    widget = ctk.CTkComboBox(row, variable=var, values=list(choices or [""]), width=140, height=34,
                                             corner_radius=8, font=self.f_label, fg_color=c["field"],
                                             border_color=c["border"], button_color=c["accent"],
                                             button_hover_color=c["accent_hover"], text_color=c["text"],
                                             dropdown_fg_color=c["field"], dropdown_text_color=c["text"],
                                             dropdown_hover_color=c["btn_ghost_hover"])
                    widget.pack(side="left")
                else:
                    widget = ctk.CTkOptionMenu(row, variable=var, values=list(choices or []), width=140, height=34,
                                               corner_radius=8, font=self.f_label, fg_color=c["field"],
                                               button_color=c["accent"], button_hover_color=c["accent_hover"],
                                               text_color=c["text"])
                    widget.pack(side="left")
                self._bind_tip((row, lb, widget), tip)
            kw = dict(fill="x", padx=14, pady=2)
            if is_adv:
                if show_adv:
                    row.pack(**kw)
                self._adv_widgets.append((row, kw))
            else:
                row.pack(**kw)

        def _group_label(parent_frame, text, color_key, is_adv):
            lab = ctk.CTkLabel(parent_frame, text=text, font=self.f_small,
                               text_color=c[color_key], anchor="w")
            kw = dict(fill="x", padx=14, pady=(4, 0))
            if is_adv:
                if show_adv:
                    lab.pack(**kw)
                self._adv_widgets.append((lab, kw))
            else:
                lab.pack(**kw)

        for col_frame, col_title, kinds in ((self.params_left, "数值参数", num_kinds),
                                            (self.params_right, "选项参数", opt_kinds)):
            ctk.CTkLabel(col_frame, text=col_title, font=self.f_small, text_color=c["muted"],
                         anchor="w").pack(anchor="w", padx=14, pady=(6, 0))
            col_defs = [p for p in defs if p[3] in kinds]
            for is_adv in (False, True):
                items = [p for p in col_defs if bool(p[8]) == is_adv]
                if not items:
                    continue
                if is_adv:
                    _group_label(col_frame, "高级参数", "accent", True)
                last_group = None
                for p in items:
                    g = PARAM_GROUPS.get(p[7], p[7] or "其它")
                    if g != last_group:
                        _group_label(col_frame, g, "muted", is_adv)
                        last_group = g
                    _make_row(col_frame, p, is_adv)
        if "drafting" in self.param_vars:
            self.param_vars["drafting"].trace_add("write", lambda *_: self._sync_drafter_fields())
        self._sync_drafter_fields()

    # ---------- 引擎下载页 ----------
    def _build_tab_engine(self, parent):
        c = self.c
        wrap = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=10, pady=12)

        ctk.CTkLabel(wrap, text="引擎更新（官方仓库 · 官方签名包）", font=self.f_label,
                     text_color=c["accent"], anchor="w").pack(anchor="w", pady=(0, 6))
        ctk.CTkFrame(wrap, fg_color=c["border"], height=1, corner_radius=0).pack(fill="x")

        card = ctk.CTkFrame(wrap, fg_color=c["card2"], corner_radius=10)
        card.pack(fill="x", pady=(10, 12))
        self.engine_current_lb = ctk.CTkLabel(card, text=self.engine_current_text, font=self.f_label,
                                             text_color=c["text"], anchor="w")
        self.engine_current_lb.pack(anchor="w", padx=14, pady=(12, 2))
        self.engine_status_lb = ctk.CTkLabel(card, text=self.engine_status_text, font=self.f_label,
                                             text_color=c["muted"], anchor="w", wraplength=840, justify="left")
        self.engine_status_lb.pack(anchor="w", padx=14, pady=2)
        self.engine_check_lb = ctk.CTkLabel(card, text=self.engine_check_text, font=self.f_small,
                                            text_color=c["muted"], anchor="w", wraplength=840, justify="left")
        self.engine_check_lb.pack(anchor="w", padx=14, pady=(2, 6))
        ctk.CTkLabel(card,
                     text="引擎按模型选择：q4_lite → Qwen4-35B-A3B；hy4 → Hy4.1-Flash；dsv41 → DeepSeek-V4.1-Flash-1214；主引擎 → Qwen3.8-Flash-Next / Qwen3.6-35B-A3B",
                     font=self.f_small, text_color=c["muted"], anchor="w", justify="left",
                     wraplength=840).pack(anchor="w", padx=14, pady=(0, 6))

        choices = ctk.CTkFrame(card, fg_color="transparent")
        choices.pack(fill="x", padx=14, pady=(0, 4))
        self.update_vars = {}
        self.update_checks = {}
        for idx, (key, label) in enumerate((("engine", "引擎"), ("q4_lite", "q4_lite"), ("hy4", "hy4（Hy4.1-Flash）"),
                                            ("dsv41", "dsv41（DeepSeek-V4.1）"), ("control", "Control"), ("terminal", "Terminal 程序"))):
            var = tk.BooleanVar(value=False)
            cb = ctk.CTkCheckBox(choices, text=label + "（未检查）", variable=var,
                                 font=self.f_small, checkbox_width=18, checkbox_height=18,
                                 corner_radius=4, border_width=2, text_color=c["muted"],
                                 fg_color=c["accent"], hover_color=c["accent_hover"],
                                 command=self._refresh_update_button)
            cb.grid(row=idx // 3, column=idx % 3, sticky="w", padx=(0, 18), pady=3)
            self.update_vars[key] = var
            self.update_checks[key] = cb

        btns = ctk.CTkFrame(card, fg_color="transparent")
        btns.pack(fill="x", padx=14, pady=(0, 12))
        self.engine_refresh_btn = ctk.CTkButton(btns, text="刷新检查", width=110, height=34, corner_radius=8,
                                                fg_color=c["btn_ghost"], hover_color=c["btn_ghost_hover"],
                                                text_color=c["text"], font=self.f_small,
                                                command=lambda: self._start_engine_check(manual=True))
        self.engine_refresh_btn.pack(side="left", padx=(0, 8))
        self.engine_update_btn = ctk.CTkButton(btns, text="更新/安装选中项", width=130, height=34, corner_radius=8,
                                               fg_color=c["accent"], hover_color=c["accent_hover"],
                                               text_color="#ffffff", font=self.f_small,
                                               command=self._install_selected_updates, state="disabled")
        self.engine_update_btn.pack(side="left", padx=(0, 8))
        self.engine_uninstall_btn = ctk.CTkButton(btns, text="卸载", width=76, height=34, corner_radius=8,
                                                  fg_color=c["red"], hover_color=c["red_hover"],
                                                  text_color="#ffffff", font=self.f_small,
                                                  command=self._uninstall_selected_components, state="disabled")
        self.engine_uninstall_btn.pack(side="left", padx=(0, 8))
        # 环境修复（换显卡后重装引擎）：与检查更新/更新安装/卸载同一行
        ctk.CTkButton(btns, text="环境修复（换显卡后重装引擎）", width=200, height=34, corner_radius=8,
                      fg_color=c["btn_ghost"], hover_color=c["btn_ghost_hover"], text_color=c["text"],
                      font=self.f_small, command=self._env_repair).pack(side="left")

        ctk.CTkLabel(wrap, text="Strata 安装（程序）", font=self.f_label,
                     text_color=c["accent"], anchor="w").pack(anchor="w", pady=(4, 6))
        ctk.CTkFrame(wrap, fg_color=c["border"], height=1, corner_radius=0).pack(fill="x")

        root_row = ctk.CTkFrame(wrap, fg_color="transparent")
        root_row.pack(fill="x", pady=(10, 4))
        ctk.CTkLabel(root_row, text="Strata 安装根目录", width=120, anchor="e", font=self.f_label,
                     text_color=c["muted"]).pack(side="left", padx=(0, 12))
        self._entry(root_row, self.strata_root_var).pack(side="left", fill="x", expand=True)

        def browse_strata_root():
            p = filedialog.askdirectory(title="选择 Strata 安装根目录",
                                        initialdir=str(self.strata_root_var.get() or ""))
            if p:
                self.strata_root_var.set(p)

        def default_strata_root():
            self.strata_root_var.set(str(default_strata_root_dir()))

        self._ghost_btn(root_row, "浏览…", browse_strata_root, width=64, height=34).pack(side="left", padx=(8, 0))
        self._ghost_btn(root_row, "默认目录", default_strata_root, width=84, height=34).pack(side="left", padx=(8, 0))

        prog = ctk.CTkFrame(wrap, fg_color="transparent")
        prog.pack(fill="x", pady=(4, 4))
        ctk.CTkLabel(prog, text="Strata 程序目录（只读）", width=120, anchor="e", font=self.f_label,
                     text_color=c["muted"]).pack(side="left", padx=(0, 12))
        prog_entry = self._entry(prog, self.strata_var)
        prog_entry.configure(state="disabled")
        prog_entry.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(prog, text="（安装后自动填入）", font=self.f_small,
                     text_color=c["muted"]).pack(side="left", padx=(8, 0))

        strata_btns = ctk.CTkFrame(wrap, fg_color="transparent")
        strata_btns.pack(fill="x", pady=(6, 4))
        ctk.CTkLabel(strata_btns, text="", width=120).pack(side="left")
        self.strata_archive_btn = ctk.CTkButton(strata_btns, text="选择 Strata 安装包…", width=190, height=34,
                                                corner_radius=8, fg_color=c["btn_ghost"],
                                                hover_color=c["btn_ghost_hover"], text_color=c["text"],
                                                font=self.f_small, command=self._pick_strata_archive)
        self.strata_archive_btn.pack(side="left", padx=(0, 8))
        self.strata_download_btn = ctk.CTkButton(strata_btns, text="从官方仓库下载安装", width=180, height=34,
                                                 corner_radius=8, fg_color=c["green"],
                                                 hover_color=c["green_hover"], text_color="#ffffff",
                                                 font=self.f_small, command=self._download_strata_installer)
        self.strata_download_btn.pack(side="left")

        ctk.CTkLabel(wrap,
                     text="Strata 安装包为官方 Terminal zip（含 bin\\strata.cmd、python\\python.exe、strata.py）；"
                          "下载安装使用官方 install.ps1，自动校验签名并解压到上面的根目录。",
                     font=self.f_small, text_color=c["muted"], anchor="w", justify="left",
                     wraplength=860).pack(anchor="w", padx=(132, 0), pady=(2, 8))

        ctk.CTkLabel(wrap, text="引擎安装（装好 Strata 后）", font=self.f_label,
                     text_color=c["accent"], anchor="w").pack(anchor="w", pady=(4, 6))
        ctk.CTkFrame(wrap, fg_color=c["border"], height=1, corner_radius=0).pack(fill="x")

        inst = ctk.CTkFrame(wrap, fg_color="transparent")
        inst.pack(fill="x", pady=(10, 4))
        ctk.CTkLabel(inst, text="引擎安装目录", width=120, anchor="e", font=self.f_label,
                     text_color=c["muted"]).pack(side="left", padx=(0, 12))
        self._entry(inst, self.engine_install_dir_var).pack(side="left", fill="x", expand=True)

        def browse_engine_dir():
            p = filedialog.askdirectory(title="选择引擎安装目录", initialdir=str(self.components_dir))
            if p:
                self.engine_install_dir_var.set(p)

        self._ghost_btn(inst, "浏览…", browse_engine_dir, width=64, height=34).pack(side="left", padx=(8, 0))
        self._ghost_btn(inst, "默认目录", self._reset_components_dir, width=84, height=34).pack(side="left", padx=(8, 0))

        inst_btns = ctk.CTkFrame(wrap, fg_color="transparent")
        inst_btns.pack(fill="x", pady=(6, 4))
        ctk.CTkLabel(inst_btns, text="", width=120).pack(side="left")
        ctk.CTkButton(inst_btns, text="选择官方引擎包安装…", width=170, height=34, corner_radius=8,
                      fg_color=c["btn_ghost"], hover_color=c["btn_ghost_hover"], text_color=c["text"],
                      font=self.f_small, command=self._pick_engine_package).pack(side="left", padx=(0, 8))
        self.engine_dl_choice = ctk.CTkComboBox(
            inst_btns, values=["q4_lite（Qwen4 专用）", "hy4（Hy4.1-Flash 专用）", "dsv41（DeepSeek-V4.1 专用）", "主引擎（Qwen3.8/3.6）"],
            width=190, height=34, corner_radius=8, font=self.f_small,
            fg_color=c["field"], border_color=c["border"], button_color=c["accent"],
            button_hover_color=c["accent_hover"], text_color=c["text"],
            dropdown_fg_color=c["field"], dropdown_text_color=c["text"],
            dropdown_hover_color=c["btn_ghost_hover"])
        self.engine_dl_choice.set("q4_lite（Qwen4 专用）")
        self.engine_dl_choice.pack(side="left", padx=(0, 8))
        ctk.CTkButton(inst_btns, text="下载并安装所选引擎", width=180, height=34, corner_radius=8,
                      fg_color=c["accent"], hover_color=c["accent_hover"], text_color="#ffffff",
                      font=self.f_small, command=self._download_engine_from_repo).pack(side="left")

        ctk.CTkLabel(wrap,
                     text=f"引擎是独立组件，默认在 {default_components_ui_dir()}；"
                          "安装使用官方签名包（strata components install-file）。",
                     font=self.f_small, text_color=c["muted"], anchor="w", justify="left",
                     wraplength=860).pack(anchor="w", padx=(132, 0), pady=(2, 6))

        self.engine_pbar = ctk.CTkProgressBar(wrap, height=10, corner_radius=6,
                                              progress_color=c["accent"], fg_color=c["card2"])
        self.engine_pbar.set(0)
        self.engine_pbar.pack(fill="x", pady=(14, 0))

    # ---------- 模型下载页 ----------
    def _build_tab_models(self, parent):
        c = self.c
        wrap = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=10, pady=12)

        ctk.CTkLabel(wrap, text="官方模型（Strata 引擎支持的模型）", font=self.f_label,
                     text_color=c["accent"], anchor="w").pack(anchor="w", pady=(0, 6))
        ctk.CTkFrame(wrap, fg_color=c["border"], height=1, corner_radius=0).pack(fill="x")

        # 模型类型
        top = ctk.CTkFrame(wrap, fg_color="transparent")
        top.pack(fill="x", pady=(10, 2))
        ctk.CTkLabel(top, text="模型", width=100, anchor="e", font=self.f_label,
                     text_color=c["muted"]).pack(side="left", padx=(0, 12))
        self.model_cb = ctk.CTkOptionMenu(
            top, variable=self.model_type_var, values=[m["name"] for m in MODEL_TYPES],
            width=260, height=34, corner_radius=8, font=self.f_label, fg_color=c["field"],
            button_color=c["accent"], button_hover_color=c["accent_hover"], text_color=c["text"],
            command=lambda _: self._rebuild_versions(reset=True))
        self.model_cb.pack(side="left")
        ctk.CTkLabel(top, text="Strata 引擎支持的不同模型", font=self.f_small,
                     text_color=c["muted"]).pack(side="left", padx=(12, 0))

        # 版本
        ver_row = ctk.CTkFrame(wrap, fg_color="transparent")
        ver_row.pack(fill="x", pady=(6, 2))
        ctk.CTkLabel(ver_row, text="版本", width=100, anchor="e", font=self.f_label,
                     text_color=c["muted"]).pack(side="left", padx=(0, 12))
        self.version_cb = ctk.CTkOptionMenu(
            ver_row, variable=self.version_var, values=[""],
            width=330, height=34, corner_radius=8, font=self.f_label, fg_color=c["field"],
            button_color=c["accent"], button_hover_color=c["accent_hover"], text_color=c["text"],
            command=lambda _: self._on_version_change())
        self.version_cb.pack(side="left", padx=(0, 12))
        self.version_tag_lb = ctk.CTkLabel(ver_row, text="", font=self.f_small,
                                            text_color=c["green"], anchor="w")
        self.version_tag_lb.pack(side="left")

        # 安装在版本下面
        inst_row = ctk.CTkFrame(wrap, fg_color="transparent")
        inst_row.pack(fill="x", pady=(6, 4))
        ctk.CTkLabel(inst_row, text="", width=100).pack(side="left")
        self.model_install_btn = ctk.CTkButton(inst_row, text="安装所选模型", width=150, height=34,
                                               corner_radius=8, fg_color=c["green"],
                                               hover_color=c["green_hover"], text_color="#ffffff",
                                               font=self.f_small, command=self._install_selected_model)
        self.model_install_btn.pack(side="left", padx=(0, 10))
        self.model_info_lb = ctk.CTkLabel(inst_row, text="", font=self.f_small, text_color=c["muted"],
                                          anchor="w", justify="left", wraplength=680)
        self.model_info_lb.pack(side="left", fill="x", expand=True)

        # 下载来源 + 下载按钮（按钮紧跟来源）
        dl_row = ctk.CTkFrame(wrap, fg_color="transparent")
        dl_row.pack(fill="x", pady=(6, 4))
        ctk.CTkLabel(dl_row, text="下载来源", width=100, anchor="e", font=self.f_label,
                     text_color=c["muted"]).pack(side="left", padx=(0, 12))
        self.source_cb = ctk.CTkOptionMenu(
            dl_row, variable=self.model_source_var, values=[s[0] for s in MODEL_SOURCES],
            width=330, height=34, corner_radius=8, font=self.f_label, fg_color=c["field"],
            button_color=c["accent"], button_hover_color=c["accent_hover"], text_color=c["text"])
        self.source_cb.pack(side="left", padx=(0, 10))
        self.model_download_btn = ctk.CTkButton(dl_row, text="下载官方模型", width=140, height=34,
                                                corner_radius=8, fg_color=c["accent"],
                                                hover_color=c["accent_hover"], text_color="#ffffff",
                                                font=self.f_small, command=self._download_official_model)
        self.model_download_btn.pack(side="left", padx=(0, 8))
        ctk.CTkLabel(dl_row, text="仅下载不安装", font=self.f_small,
                     text_color=c["muted"]).pack(side="left", padx=(0, 10))
        self.model_cancel_btn = ctk.CTkButton(dl_row, text="取消", width=72, height=34, corner_radius=8,
                                              fg_color=c["red"], hover_color=c["red_hover"],
                                              text_color="#ffffff", font=self.f_small,
                                              command=self._cancel_operation, state="disabled")
        self.model_cancel_btn.pack(side="left", padx=(0, 6))
        self.model_pause_btn = ctk.CTkButton(dl_row, text="暂停", width=84, height=34, corner_radius=8,
                                             fg_color=c["btn_ghost"], hover_color=c["btn_ghost_hover"],
                                             text_color=c["text"], font=self.f_small,
                                             command=self._pause_operation, state="disabled")
        self.model_pause_btn.pack(side="left")

        # 保存文件夹
        root_row = ctk.CTkFrame(wrap, fg_color="transparent")
        root_row.pack(fill="x", pady=4)
        ctk.CTkLabel(root_row, text="模型保存文件夹", width=100, anchor="e", font=self.f_label,
                     text_color=c["muted"]).pack(side="left", padx=(0, 12))
        self._entry(root_row, self.models_root_var).pack(side="left", fill="x", expand=True)

        def browse_models_root():
            p = filedialog.askdirectory(title="选择模型保存文件夹", initialdir=str(self.models_root))
            if p:
                self.models_root_var.set(p)
                self._rebuild_versions(reset=False)

        self._ghost_btn(root_row, "选择…", browse_models_root, width=64, height=34).pack(side="left", padx=(8, 0))

        self.model_status_lb = ctk.CTkLabel(wrap, text=self.model_status_text, font=self.f_small,
                                            text_color=c["muted"], anchor="w", justify="left", wraplength=860)
        self.model_status_lb.pack(anchor="w", padx=(112, 0), pady=(6, 4))
        self.model_pbar = ctk.CTkProgressBar(wrap, height=10, corner_radius=6,
                                             progress_color=c["accent"], fg_color=c["card2"])
        self.model_pbar.set(0)
        self.model_pbar.pack(fill="x", pady=(0, 14))

        # 第三方模型
        ctk.CTkLabel(wrap, text="第三方模型（网址与保存文件夹自填）", font=self.f_label,
                     text_color=c["accent"], anchor="w").pack(anchor="w", pady=(4, 6))
        ctk.CTkFrame(wrap, fg_color=c["border"], height=1, corner_radius=0).pack(fill="x")

        third = ctk.CTkFrame(wrap, fg_color="transparent")
        third.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(third, text="模型名称", width=100, anchor="e", font=self.f_label,
                     text_color=c["muted"]).grid(row=0, column=0, sticky="e", padx=(0, 12), pady=5)
        self._entry(third, self.third_name_var, "例如 My-Model-Q4_K_M").grid(row=0, column=1, sticky="we", pady=5)
        ctk.CTkLabel(third, text="保存文件夹", width=100, anchor="e", font=self.f_label,
                     text_color=c["muted"]).grid(row=1, column=0, sticky="e", padx=(0, 12), pady=5)
        folder_row = ctk.CTkFrame(third, fg_color="transparent")
        folder_row.grid(row=1, column=1, sticky="we", pady=5)
        self._entry(folder_row, self.third_folder_var, "留空则使用 模型保存文件夹/模型名称").pack(side="left", fill="x", expand=True)

        def browse_third_folder():
            p = filedialog.askdirectory(title="选择第三方模型保存文件夹", initialdir=str(self.models_root))
            if p:
                self.third_folder_var.set(p)

        self._ghost_btn(folder_row, "选择…", browse_third_folder, width=64, height=34).pack(side="left", padx=(8, 0))

        ctk.CTkLabel(third, text="下载网址", width=100, anchor="ne", font=self.f_label,
                     text_color=c["muted"]).grid(row=2, column=0, sticky="ne", padx=(0, 12), pady=5)
        self.third_url_box = ctk.CTkTextbox(third, height=96, corner_radius=8, fg_color=c["field"],
                                            border_width=1, border_color=c["border"], text_color=c["text"],
                                            font=self.f_small, wrap="none")
        self.third_url_box.grid(row=2, column=1, sticky="we", pady=5)
        third.columnconfigure(1, weight=1)

        ctk.CTkLabel(wrap, text="每行一个下载地址；支持 .gguf 直链，也支持 Hugging Face 仓库页（会自动展开仓库内的 GGUF 文件）。",
                     font=self.f_small, text_color=c["muted"], anchor="w", wraplength=860).pack(anchor="w", padx=(112, 0), pady=(2, 0))

        self.third_status_text = "第三方模型：选择模型类别后点「安装自选模型」（分片一起步；缺引擎会提示先安装对应引擎）"
        self.third_status_lb = ctk.CTkLabel(wrap, text=self.third_status_text, font=self.f_small,
                                            text_color=c["muted"], anchor="w", justify="left", wraplength=860)
        self.third_status_lb.pack(anchor="w", padx=(112, 0), pady=(4, 4))
        self.third_pbar = ctk.CTkProgressBar(wrap, height=10, corner_radius=6,
                                             progress_color=c["accent"], fg_color=c["card2"])
        self.third_pbar.set(0)
        self.third_pbar.pack(fill="x", pady=(0, 8))

        third_btns = ctk.CTkFrame(wrap, fg_color="transparent")
        third_btns.pack(fill="x", pady=(2, 2))
        ctk.CTkLabel(third_btns, text="", width=100).pack(side="left")
        self.third_download_btn = ctk.CTkButton(third_btns, text="下载第三方模型", width=150, height=34,
                                                corner_radius=8, fg_color=c["accent"],
                                                hover_color=c["accent_hover"], text_color="#ffffff",
                                                font=self.f_small, command=self._download_third_party)
        self.third_download_btn.pack(side="left", padx=(0, 8))
        self.third_cancel_btn = ctk.CTkButton(third_btns, text="取消", width=72, height=34, corner_radius=8,
                                              fg_color=c["red"], hover_color=c["red_hover"],
                                              text_color="#ffffff", font=self.f_small,
                                              command=self._cancel_operation, state="disabled")
        self.third_cancel_btn.pack(side="left", padx=(0, 6))
        self.third_pause_btn = ctk.CTkButton(third_btns, text="暂停", width=84, height=34, corner_radius=8,
                                             fg_color=c["btn_ghost"], hover_color=c["btn_ghost_hover"],
                                             text_color=c["text"], font=self.f_small,
                                             command=self._pause_operation, state="disabled")
        self.third_pause_btn.pack(side="left")

        third_inst_row = ctk.CTkFrame(wrap, fg_color="transparent")
        third_inst_row.pack(fill="x", pady=(2, 4))
        ctk.CTkLabel(third_inst_row, text="模型类别", width=100, anchor="w",
                     font=self.f_small, text_color=c["muted"]).pack(side="left")
        cur_cat = self.third_family_var.get() if hasattr(self, "third_family_var") else THIRD_PARTY_CATEGORIES[0][1]
        labels = [c[1] for c in THIRD_PARTY_CATEGORIES]
        if cur_cat not in labels:
            cur_cat = labels[0]
        self.third_family_var.set(cur_cat)
        self.third_family_cb = ctk.CTkOptionMenu(
            third_inst_row, variable=self.third_family_var, values=labels, width=310, height=34,
            corner_radius=8, font=self.f_small, fg_color=c["field"], button_color=c["accent"],
            button_hover_color=c["accent_hover"], text_color=c["text"],
            dropdown_fg_color=c["field"], dropdown_text_color=c["text"],
            dropdown_hover_color=c["btn_ghost_hover"])
        self.third_family_cb.pack(side="left", padx=(0, 10))
        self.third_install_btn = ctk.CTkButton(third_inst_row, text="安装自选模型", width=150, height=34,
                                               corner_radius=8, fg_color=c["green"],
                                               hover_color=c["green_hover"], text_color="#ffffff",
                                               font=self.f_small, command=self._open_model_picker)
        self.third_install_btn.pack(side="left")
        ctk.CTkLabel(wrap,
                     text="先选模型类别，再点「安装自选模型」：会先检查对应引擎是否已安装，再调用该引擎家族的官方安装流程"
                          "（Qwen4 分片一 + 共享分片二 PLE 偏好；Hy4.1 分片一/单文件 + 共享 Engram；"
                          "DeepSeek 五分片 + Engram/DSpark/视觉；主引擎 Qwen3.8/3.6 分片或单文件）。",
                     font=self.f_small, text_color=c["muted"], anchor="w", justify="left",
                     wraplength=860).pack(anchor="w", padx=(112, 0), pady=(0, 4))

    def _on_tab_changed(self):
        try:
            if "模型下载" in self.tabview.get():
                self._rebuild_versions(reset=False)
        except Exception:
            pass

    # ---------- 主题切换 ----------
    def _on_theme_seg(self, value: str):
        self._apply_theme("dark" if value == "深色" else "light")

    def _apply_theme(self, mode: str):
        if mode == self.mode:
            return
        self.mode = mode
        self.c = THEMES[mode]
        ctk.set_appearance_mode(mode)

        selected = self.profile_cb.get()
        log_text = self.log_box.get("1.0", "end")
        tab = self.tabview.get()
        open_b = self.open_browser.get()
        running, port = self.running, self.current_port

        try:
            self._collect()
        except Exception:
            pass
        strata_dir_ui = self.strata_var.get().strip()
        comp_ui = self.engine_install_dir_var.get().strip()
        root_ui = self.models_root_var.get().strip()
        strata_root_ui = self.strata_root_var.get().strip()
        model_type_ui = self.model_type_var.get()
        version_ui = self._current_version_meta().get("model", "")
        source_ui = self.model_source_var.get()
        third_name_ui = self.third_name_var.get()
        third_folder_ui = self.third_folder_var.get()
        third_family_ui = self.third_family_var.get() if hasattr(self, "third_family_var") else THIRD_PARTY_CATEGORIES[0][1]
        third_status_ui = getattr(self, "third_status_text", "")

        for child in self.root.winfo_children():
            child.destroy()
        self._build_ui()
        self.open_browser.set(open_b)
        self.strata_var.set(strata_dir_ui)
        self.engine_install_dir_var.set(comp_ui)
        self.models_root_var.set(root_ui)
        if strata_root_ui:
            self.strata_root_var.set(strata_root_ui)
        self.model_type_var.set(model_type_ui)
        self.model_source_var.set(source_ui)
        self.third_name_var.set(third_name_ui)
        self.third_folder_var.set(third_folder_ui)
        if third_family_ui:
            self.third_family_var.set(third_family_ui)
        if third_status_ui:
            self.third_status_text = third_status_ui
        if log_text.strip():
            self._append(log_text.rstrip("\n"))
        self._refresh_profile_list()
        if selected:
            self.profile_cb.set(selected)
            self._load_selected()
        self.tabview.set(tab or "  模型与地址  ")
        self._rebuild_versions(reset=True)
        if version_ui:
            for disp, meta in self._version_meta.items():
                if meta.get("model") == version_ui:
                    self.version_var.set(disp)
                    self.version_cb.set(disp)
                    self._on_version_change()
                    break
        self._update_engine_labels()
        self._update_model_status()
        if running and port:
            self._set_running(True, port)
        else:
            self._set_idle()

    def _set_idle(self):
        self.running = False
        self.status_var.set("就绪")
        self.status_dot.configure(text_color=self.c["muted"])
        if hasattr(self, "start_btn"):
            self.start_btn.configure(state="normal", text="▶  启动")
        if hasattr(self, "stop_btn"):
            self.stop_btn.configure(state="disabled")

    # ---------- 模型列表 ----------
    def _refresh_profile_list(self):
        cur = self.profile_cb.get()
        names = [p.get("name", "未命名") for p in self.profiles]
        self.profile_cb.configure(values=names)
        if names:
            saved = (self.settings.get("selected_profile") or "").strip()
            pick = cur if cur in names else (saved if saved in names else names[0])
            self.profile_cb.set(pick)
            self._load_selected()

    def _refresh_engram_candidates(self):
        if "ple" not in getattr(self, "path_vars", {}):
            return                      # 非 Qwen4 家族没有 PLE 候选下拉
        cands = scan_engram_candidates([self.models_root, BASE / "runtime" / "models"])
        cur = (self.path_vars.get("ple", tk.StringVar()).get() or "").strip()
        if cur and cur not in cands:
            cands.insert(0, cur)
        if getattr(self, "ple_combo", None) is not None:
            try:
                self.ple_combo.configure(values=cands)
            except Exception:
                pass
        n = len(cands)
        if hasattr(self, "scan_hint"):
            self.scan_hint.configure(
                text=f"已扫描到 {n} 个 engram 表候选" if n else "未在磁盘上扫描到 engram 表，可手动填写或浏览")

    def _selected_index(self) -> int:
        name = self.profile_cb.get()
        for i, p in enumerate(self.profiles):
            if p.get("name") == name:
                return i
        return 0

    def _load_selected(self):
        if not self.profiles:
            return
        i = self._selected_index()
        if i < 0 or i >= len(self.profiles):
            return
        p = self.profiles[i]
        self.name_var.set(p.get("name", ""))
        cfg_now = str(p.get("config", "") or "").strip()
        if cfg_now and not Path(cfg_now).is_file():
            # 模板被删/换机丢路径：留空，交给「保存配置」按下面字段重新生成。
            self.config_var.set("")
            self._set_tpl_hint(TPL_MISSING_HINT)
        else:
            self.config_var.set(cfg_now)
            self._set_tpl_hint("")
        fam = profile_family(p)
        # 2.0：参数页与模型与地址页都随所选模型家族切换（Qwen4 / Hy4.1 / DeepSeek / 主引擎）
        if hasattr(self, "_render_params_for_family"):
            self._render_params_for_family(fam)
        if hasattr(self, "_render_paths_for_family"):
            self._render_paths_for_family(fam)
        pparams = p.get("params", {}) or {}
        if fam == "qwen4":
            self.base_model_var.set(pparams.get("base_model", "UD-IQ4_XS"))
            self.model_name_var.set(pparams.get("model_name", "qwen4-35b-a3b-ud-iq4_xs"))
        else:
            self.base_model_var.set(pparams.get("base_model", ""))
            self.model_name_var.set(pparams.get("model_name", ""))
        for k in self.path_vars:
            self.path_vars[k].set((p.get("paths", {}).get(k) or ""))
        pmap = getattr(self, "_param_map", {}) or {}
        for k in self.param_vars:
            default = _BASE_PARAMS.get(k, "") if fam == "qwen4" else ""
            val = pparams.get(k, default)
            if k == "max_context":
                val = fmt_ctx(val)
            elif k == "vision" and str(val).strip().lower() == "on":
                val = VISION_CPU_LABEL      # 旧配置的 on 语义 = CPU 读图，保持不变
            # 2.2.0：未填参数统一显示 auto（逻辑上 auto 与留空都=自动/引擎默认）
            if not str(val).strip():
                val = SW_DEFAULT
            self.param_vars[k].set(str(val))
        self._refresh_engram_candidates()
        self._sync_drafter_fields()

    def _collect(self) -> dict:
        if not self.profiles:
            self.profiles = [json.loads(json.dumps(DEFAULT_PROFILES[0]))]
        i = self._selected_index()
        p = self.profiles[i]
        name = self.name_var.get().strip() or p.get("name", "未命名")
        # 重名会让 _selected_index 永远命中第一条（改参数/删除作用到别人），这里自动加后缀。
        others = {str(q.get("name", "")) for j, q in enumerate(self.profiles) if j != i}
        if name in others:
            base, n = name, 2
            while f"{base} ({n})" in others:
                n += 1
            name = f"{base} ({n})"
            self.name_var.set(name)
        p["name"] = name
        cfg_ui = self.config_var.get().strip()
        # UI 留空只是“模板丢失”的提示态；不把 profiles.json 里记下的模板路径抹掉，
        # 否则用户不点保存直接关掉启动器就会永久丢失来源信息。
        if cfg_ui:
            p["config"] = cfg_ui
        fam = profile_family(p)
        # 2.0：只更新当前家族路径页上的字段，其它家族的键原样保留（切换模型不丢路径）
        paths = dict(p.get("paths") or {})
        for k, v in self.path_vars.items():
            paths[k] = v.get().strip()
        p["paths"] = paths
        # 1.8.3：只更新当前家族参数页上的字段，其它家族的键原样保留（切换模型不丢参数）
        params = dict(p.get("params") or {})
        _auto_value_keys = {"prefill", "drafting", "expert_cache", "dspark"}
        for k, v in self.param_vars.items():
            val = v.get().strip()
            if val == SW_DEFAULT:
                if k in _auto_value_keys:
                    # 对引擎而言 auto 是有效字面值（预填充/草稿器/专家缓存/DSpark）：按 auto 保存
                    params[k] = "auto"
                    continue
                val = ""
            # 2.2.0：参数为 auto 且原本没有记录时，不往 params 里塞空键（保留模板默认 / 清除语义）
            if val or k in params:
                params[k] = val
        if fam == "qwen4":
            params["base_model"] = self.base_model_var.get().strip() or "UD-IQ4_XS"
            params["model_name"] = self.model_name_var.get().strip()
            if not params["model_name"]:
                params["model_name"] = "qwen4-35b-a3b-" + params["base_model"].lower()
        else:
            bm = self.base_model_var.get().strip()
            mn = self.model_name_var.get().strip()
            if bm:
                params["base_model"] = bm
            if mn:
                params["model_name"] = mn
        if params.get("max_context"):
            params["max_context"] = parse_ctx(params["max_context"])
        try:
            params["port"] = int(params.get("port", "8080"))
        except (ValueError, TypeError):
            params["port"] = 8080
        p["params"] = params
        p["family"] = fam
        self.profiles[i] = p
        return p

    def _ask_new_family(self):
        """2.0.1：「新建」先选模型家族。返回 family（qwen4/hy4/dsv41/main）或 None（取消）。"""
        dlg = ctk.CTkToplevel(self.root)
        dlg.title("新建模型配置")
        dlg.geometry("460x250")
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.attributes("-topmost", True)
        c = self.c
        chosen = {"family": None}

        ctk.CTkLabel(dlg, text="要新建哪个模型家族的配置？", font=self.f_label,
                     text_color=c["text"]).pack(pady=(18, 4))
        ctk.CTkLabel(dlg, text="Hy4.1 / DeepSeek / 主引擎按官方模板骨架生成：填好路径即可用；\n未安装对应引擎也可以先生成，仅启动前需要先装引擎。",
                     font=self.f_small, text_color=c["muted"], justify="center").pack(pady=(0, 12))

        row = ctk.CTkFrame(dlg, fg_color="transparent")
        row.pack(pady=6)
        opts = [("qwen4", "Qwen4-35B-A3B"), ("hy4", "Hy4.1-Flash"),
                ("dsv41", "DeepSeek-V4.1"), ("main", "Qwen3.6 / 3.8\n（主引擎）")]
        def pick(fam):
            chosen["family"] = fam
            dlg.destroy()
        for fam, label in opts:
            ctk.CTkButton(row, text=label, width=100, height=56, corner_radius=8,
                          font=self.f_label, fg_color=c["card2"], border_width=1,
                          border_color=c["border"], hover_color=c["btn_ghost_hover"],
                          text_color=c["text"], command=lambda f=fam: pick(f)).pack(side="left", padx=6)
        ctk.CTkButton(dlg, text="取消", width=90, height=30, corner_radius=8, font=self.f_small,
                      fg_color="transparent", border_width=1, border_color=c["border"],
                      hover_color=c["btn_ghost_hover"], text_color=c["muted"],
                      command=dlg.destroy).pack(pady=8)
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        self.root.wait_window(dlg)
        return chosen["family"]

    def _unique_profile_name(self, base: str) -> str:
        """2.0.1：新档案名去重（连续新建不再都叫「新模型」导致下拉选错）。"""
        names = {str(x.get("name") or "") for x in self.profiles}
        if base not in names:
            return base
        i = 2
        while f"{base} {i}" in names:
            i += 1
        return f"{base} {i}"

    def _new_profile(self):
        self._collect()
        family = self._ask_new_family()
        if family is None:
            return
        if family == "qwen4":
            newp = {
                "name": self._unique_profile_name("新模型"),
                "config": "",
                "paths": {k: "" for k, _l, _f, _e in PATHS},
                "params": dict(_BASE_PARAMS),
            }
            newp["params"].update({
                "base_model": "UD-IQ4_XS",
                "model_name": "qwen4-35b-a3b-ud-iq4_xs",
            })
        else:
            # 2.0.1：按官方模板骨架生成（exe 用 component 引用；没有对应引擎也允许生成，仅弹窗提示）
            tpl = json.loads(json.dumps(OFFICIAL_BLANK_TEMPLATES[family]))
            tpl["cwd"] = str(self.strata_dir)
            newp = {
                "name": self._unique_profile_name("新模型"),
                "config": "",
                "family": family,
                "paths": {k: "" for k, _l, _f, _e in PATHS},
                "params": {"port": str(tpl.get("port", 8080))},
                "base": tpl,
                "base_hash": "",
            }
            if family == "hy4":
                newp["params"]["max_context"] = "131072"
                engine_ok, engine_label, guide = (self._shape_engine_ready("hy4-flash"),
                                                  "hy4（Hy4.1-Flash）", "「引擎下载」页安装 hy4 引擎，再到「模型下载」页安装 Hy4.1-Flash 模型")
            elif family == "dsv41":
                newp["params"]["max_context"] = "32768"
                engine_ok, engine_label, guide = (self._shape_engine_ready("deepseek41"),
                                                  "dsv41（DeepSeek-V4.1）", "「引擎下载」页安装 dsv41 引擎，再到「模型下载」页安装 DeepSeek-V4.1-Flash-1214 模型")
            else:
                newp["params"]["max_context"] = "32768"
                engine_ok, engine_label, guide = (self._main_engine_ready(),
                                                  "主引擎（Qwen3.6 / 3.8）", "「引擎下载」页安装主引擎")
            if not engine_ok:
                messagebox.showwarning(
                    "对应引擎未安装",
                    f"{engine_label} 的引擎还没有安装。\n\n"
                    "模板已按官方结构生成，不影响填写与保存；\n"
                    f"启动前请先：{guide}。")
        self.profiles.append(newp)
        save_profiles(self.profiles)
        self.profile_cb.set(newp["name"])
        self._refresh_profile_list()
        self._load_selected()

    def _del_profile(self):
        if len(self.profiles) <= 1:
            messagebox.showwarning("提示", "至少保留一个模型配置")
            return
        i = self._selected_index()
        if messagebox.askyesno("确认", f"删除模型配置「{self.profiles[i].get('name', '')}」？"):
            del self.profiles[i]
            save_profiles(self.profiles)
            self._refresh_profile_list()

    # ---------- 浏览 ----------
    def _set_tpl_hint(self, msg: str = ""):
        """模板缺失红字提示：有文案就显示在模板输入框下方，空则隐藏。"""
        lbl = getattr(self, "tpl_hint", None)
        if lbl is None:
            return
        if msg:
            lbl.configure(text=msg)
            lbl.pack(anchor="w", pady=(4, 0))
        else:
            lbl.pack_forget()

    def _browse_config(self):
        p = filedialog.askopenfilename(title="选择模板 config JSON",
                                       initialdir=str(self.strata_dir),
                                       filetypes=[("JSON", "*.json"), ("所有文件", "*.*")])
        if p:
            self.config_var.set(p)
            self._set_tpl_hint("")

    def _browse_path(self, key: str):
        defs = getattr(self, "_path_defs", None) or PATHS
        info = {k: (l, f) for k, l, f, _e in defs}.get(key) or dict((k, (l, f)) for k, l, f, _e in PATHS)[key]
        label, is_file = info
        if is_file:
            p = filedialog.askopenfilename(title=f"选择 {label}",
                                           filetypes=[("模型/草稿器", "*.gguf *.gguf_file *.bin *.pack"), ("所有文件", "*.*")])
        else:
            p = filedialog.askdirectory(title=f"选择 {label}")
        if p:
            self.path_vars[key].set(p)

    # ---------- DFlash2 草稿器：本地发现 / 自动获取（1.8.2） ----------
    def _find_df2_for_profile(self, profile: dict) -> Path | None:
        p = profile.get("paths", {}) if isinstance(profile, dict) else {}
        return find_dflash2_pack(str(p.get("native") or ""), "qwen4-35b-a3b")

    def _fetch_dflash2(self, confirm: bool = True):
        """路径行「获取 DFlash2」按钮 / 启动缺 pack 时：本地有就直接填路径，没有则下载并打包。"""
        if getattr(self, "_df2_fetching", False):
            messagebox.showinfo("DFlash2", "DFlash2 草稿器正在获取中，进度见下方日志。")
            return
        profile = self._collect()
        local = self._find_df2_for_profile(profile)
        if local is not None:
            self.path_vars["dflash2"].set(str(local))
            profile.setdefault("paths", {})["dflash2"] = to_portable(str(local))
            save_profiles(self.profiles)
            self._append(f"[DFlash2] 已找到本地草稿器并填入路径：{local}\n")
            if confirm:
                messagebox.showinfo("DFlash2 已就绪",
                                    f"已找到本地 DFlash2 草稿器并填入路径：\n{local}\n\n"
                                    "在「运行参数」把草稿器选为 dflash2 即可使用。")
            return
        if confirm:
            if not messagebox.askyesno(
                    "获取 DFlash2 草稿器",
                    "本地未找到 DFlash2 草稿器（.pack）。\n\n"
                    "将从 Hugging Face（RadixArk/Qwen4-35B-A3B-Dflash2）下载约 0.8 GB，"
                    "并在 runtime\\models\\dflash2 生成约 223 MB 的 .pack。\n"
                    "耗时约数分钟到十几分钟，进度显示在下方日志。\n\n"
                    "是否开始下载？"):
                return
        python = self._python_exe()
        if python is None or not self._strata_py().is_file():
            messagebox.showerror("错误", "未找到 Strata 命令行（strata.py / Python 环境）。\n请先安装 Strata Terminal。")
            return
        run_json = None
        try:
            cand = RUN_DIR / f"{self._safe(profile.get('name', ''))}.json"
            if cand.is_file():
                run_json = cand
            else:
                cfg = build_run_config(profile)
                RUN_DIR.mkdir(exist_ok=True)
                cand.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
                run_json = cand
        except Exception as exc:
            self._append(f"[DFlash2] 生成临时运行配置失败，将由 Terminal 自动识别已装模型：{exc}\n")
        native_txt = str(profile.get("paths", {}).get("native") or "")
        self._df2_fetching = True
        btn = getattr(self, "dflash2_fetch_btn", None)
        if btn is not None:
            try:
                btn.configure(state="disabled")
            except Exception:
                pass
        self.log_q.put("\n=== 获取 DFlash2 草稿器（约 0.8 GB 下载 + 打包） ===\n")
        self.status_var.set("正在获取 DFlash2 草稿器…（进度见日志）")
        threading.Thread(target=self._dflash2_fetch_worker, args=(python, run_json, native_txt), daemon=True).start()

    def _dflash2_fetch_worker(self, python: Path, run_json, native_txt: str):
        try:
            env = self._cli_env()
            env["PYTHONPATH"] = str(self.strata_dir)
            env["PYTHONUTF8"] = "1"
            env.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
            cmd = [str(python), str(self._strata_py()), "drafting", "fetch",
                   "--mode", "dflash2", "--output", "human"]
            if run_json is not None and Path(run_json).is_file():
                cmd += ["--config", str(run_json)]
            self.log_q.put("命令：" + " ".join(f'"{c}"' if " " in c else c for c in cmd) + "\n")
            code = stream_cmd(cmd, self.strata_dir, on_line=lambda line: self.log_q.put(line),
                              env=env, timeout=6 * 3600,
                              on_proc=lambda p: setattr(self, "_df2_proc", p))
            pack = find_dflash2_pack(native_txt, "qwen4-35b-a3b") or find_dflash2_pack("", "qwen4-35b-a3b")
            if code == 0 and pack is not None:
                self.log_q.put(("dflash2_done", {"ok": True, "pack": str(pack)}))
            elif code != 0:
                self.log_q.put(("dflash2_done", {"ok": False,
                                                 "error": f"退出码 {code}；请检查网络/日志后重试（直连不通时已自动走 hf-mirror）"}))
            else:
                self.log_q.put(("dflash2_done", {"ok": False,
                                                 "error": "命令结束但未在 runtime\\models\\dflash2 找到 .pack"}))
        except Exception as exc:
            self.log_q.put(("dflash2_done", {"ok": False, "error": str(exc)}))

    def _finish_dflash2_fetch(self, info: dict):
        self._df2_fetching = False
        btn = getattr(self, "dflash2_fetch_btn", None)
        if btn is not None:
            try:
                btn.configure(state="normal")
            except Exception:
                pass
        if info.get("ok"):
            pack = str(info.get("pack") or "")
            self.path_vars["dflash2"].set(pack)
            profile = self._collect()
            profile.setdefault("paths", {})["dflash2"] = to_portable(pack)
            save_profiles(self.profiles)
            self.status_var.set("DFlash2 草稿器已就绪")
            self._append(f"[DFlash2] 获取完成：{pack}\n"
                         f"已填入「DFlash2 草稿器 .pack」路径；在「运行参数」选 dflash2 后启动即可。\n")
            messagebox.showinfo("DFlash2 已就绪",
                                f"DFlash2 草稿器已下载并打包：\n{pack}\n\n"
                                "路径已填入；在「运行参数」选择 dflash2 后点启动即可。")
        else:
            err = str(info.get("error") or "未知错误")
            self.status_var.set("DFlash2 获取失败")
            self._append(f"[DFlash2] 获取失败：{err}\n")
            messagebox.showerror("DFlash2 获取失败", f"获取 DFlash2 草稿器失败：\n{err}\n\n可查看日志，或稍后重试。")

    # ---------- 启动 / 停止 / 接管 ----------
    def _python_exe(self) -> Path | None:
        for cand in (self.strata_dir / "python" / "python.exe",
                     self.strata_dir / "python" / "bin" / "python3",
                     self.strata_dir / ".venv" / "Scripts" / "python.exe",
                     self.strata_dir / ".venv" / "bin" / "python"):
            if cand.is_file():
                return cand
        found = shutil.which("python") or shutil.which("python3")
        return Path(found) if found else None

    def _start(self):
        if self.running:
            messagebox.showinfo("提示", "服务已在运行（或已接管），请先停止。")
            return
        profile = self._collect()
        self._persist_strata_dir()
        self.settings["selected_profile"] = profile.get("name", "")
        save_settings(self.settings)
        save_profiles(self.profiles)

        cfg_path = profile.get("config", "").strip()
        if not cfg_path or not Path(cfg_path).is_file():
            # 模板缺失不在启动时暗地生成：留空 + 红字，让用户点「保存配置」按当前字段重建。
            alt = self.strata_dir / Path(cfg_path).name if cfg_path else None
            if alt is not None and alt.is_file():
                profile["config"] = str(alt)
                self.config_var.set(str(alt)) if hasattr(self, "config_var") else None
                self._set_tpl_hint("")
                save_profiles(self.profiles)
                self.log_q.put(f"[配置] 模板路径已修正：{cfg_path} → {alt}\n")
                cfg_path = str(alt)
            else:
                self.config_var.set("") if hasattr(self, "config_var") else None
                self._set_tpl_hint(TPL_MISSING_HINT)
                messagebox.showerror(
                    "模板丢失",
                    f"当前 profile 的模板 config 不存在：\n{cfg_path or '（空）'}\n\n"
                    f"请确认模型包目录、主权重和模型标识是否正常；\n"
                    f"如正常，直接点击「保存配置」，启动器会按当前配置重新生成模板。")
                return
        python = self._python_exe()
        server = self.strata_dir / "serve" / "server.py"
        if python is None:
            messagebox.showerror("错误", "未找到 Python 环境。\n请先在「引擎下载 → Strata 安装」安装 Strata Terminal，或指定已有程序目录。")
            return
        if not server.is_file():
            messagebox.showerror("错误", f"未找到服务入口：\n{server}")
            return
        port = profile.get("params", {}).get("port", 8080)
        if not isinstance(port, int):
            port = 8080

        if port_open(port):
            if not messagebox.askyesno("端口占用", f"端口 {port} 已被占用，可能已有服务在运行。\n仍要启动吗？"):
                return

        try:
            if sync_profile_from_template(profile):
                self._append("[模板] 检测到模板被外部修改，已按模板刷新 profile（路径/参数以模板为准）\n")
                save_profiles(self.profiles)
            cfg = build_run_config(profile, engine_log=LOG_DIR / f"{self._safe(profile['name'])}.engine.log", cwd=self.strata_dir)
        except Exception as e:
            messagebox.showerror("配置错误", f"生成配置失败：\n{e}")
            return

        # 2.0.1：启动前按家族校验必填路径（Terminal 对空 tokenizer 直接拒绝，提前给出明确提示）；
        # 非空但指向不存在的文件 → 警告确认后仍可启动（不静默失败）。
        fam = profile_family(profile)
        if fam != "qwen4":
            pp = profile.get("paths") or {}
            required = {"main": ("native", "tokenizer"),
                        "hy4": ("native", "pack", "tokenizer"),
                        "dsv41": ("native", "tokenizer")}.get(fam, ("native", "tokenizer"))
            labels = {"native": "主权重路径", "pack": "模型包目录", "tokenizer": "分词器目录",
                      "mmproj": "视觉投影 mmproj", "engram": "Engram 表", "draft": "草稿器", "ple": "第二分片 / PLE 表"}
            missing = [labels.get(k, k) for k in required if not (pp.get(k) or "").strip()]
            if missing:
                messagebox.showerror(
                    "配置未完成",
                    "以下必填路径为空，无法启动：\n- " + "\n- ".join(missing) +
                    "\n\n请在「模型与地址」页填写；或到「模型下载」页用官方安装（会自动生成这些路径）。")
                return
            bad = [f"{labels.get(k, k)}：{pp[k]}" for k, v in pp.items()
                   if (v or "").strip() and k in labels and not Path(from_portable(v)).exists()]
            if bad and not messagebox.askyesno(
                    "路径不存在",
                    "以下路径指向的文件/目录不存在（视觉等可选件会被引擎关闭）：\n- " +
                    "\n- ".join(bad) + "\n\n仍要启动吗？"):
                return

        want_df2 = str(profile.get("params", {}).get("drafting", "")).strip().lower() == "dflash2"
        if want_df2 and str(cfg.get("drafting") or "").strip().lower() == "dflash2":
            dm = str(cfg.get("draft_model") or "").strip()
            _pv = self.path_vars.get("dflash2")
            if dm and _pv is not None and not (_pv.get() or "").strip():
                _pv.set(dm)
                profile.setdefault("paths", {})["dflash2"] = to_portable(dm)
                save_profiles(self.profiles)
                self._append(f"[DFlash2] 自动找到草稿器并已填入路径：{dm}\n")

        if str(profile.get("params", {}).get("drafting", "")).strip().lower() == "mtp" and cfg.get("drafting") != "mtp":
            self._append(
                "[警告] 当前 profile 选择 MTP，但没有找到可用的草稿层（mtp-rt/dense.bin 或 mtp-bf16/tensors）。\n"
                "引擎会以 drafting=off 启动。请重新安装并启用 MTP，或把「MTP 草稿层目录」指向 mtp-rt。\n"
            )
        if want_df2 and cfg.get("drafting") != "dflash2":
            ans = messagebox.askyesnocancel(
                "缺少 DFlash2 草稿器",
                "当前配置选择了 DFlash2，但没有找到可用的 .pack。\n\n"
                "「是」：现在自动获取 DFlash2 草稿器（约 0.8 GB 下载，完成后自动填入路径，再点启动）\n"
                "「否」：本次按下述回退方式启动\n"
                "「取消」：不启动\n\n"
                f"预期位置：{BASE / 'runtime' / 'models' / 'dflash2'}（*.pack）\n"
                "也可点路径页「DFlash2 草稿器 .pack」右侧的「获取 DFlash2」按钮。")
            if ans is None:
                return
            if ans:
                self._fetch_dflash2(confirm=False)
                return
            self._append(
                "[警告] 当前 profile 选择 DFlash2，但没有找到可用的 .pack。\n"
                f"已按实际可用项启动：drafting={cfg.get('drafting')}。请把「DFlash2 草稿器 .pack」指向正确的 .pack 文件，"
                "或点该行右侧「获取 DFlash2」。\n"
            )
        if ("q8_0" in str(profile.get("params", {}).get("engram", "")).lower()
                and "--ple-gguf" not in (cfg.get("args") or [])):
            self._append(
                "[警告] 已选「高精度 engram（q8_0）」，但 engram 文件不存在或未填写，本次使用内置 IQ4_NL 表。\n"
            )

        RUN_DIR.mkdir(exist_ok=True)
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        run_json = RUN_DIR / f"{self._safe(profile['name'])}.json"
        run_json.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")

        console_log = LOG_DIR / f"{self._safe(profile['name'])}.console.log"
        cmd = [str(python), str(server), "--engine", "strata",
               "--config", str(run_json), "--port", str(port)]
        if self.open_browser.get():
            cmd.append("--open")

        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        hg = str(profile.get("params", {}).get("resident_headroom", "")).strip()
        if hg:
            env["STRATA_RESIDENT_HEADROOM_GIB"] = hg
            self._append(f"RAM 余量 headroom = {hg} GiB\n")
        comp = (self.engine_install_dir_var.get() or "").strip()
        if comp and Path(comp) != DEFAULT_COMPONENTS_DIR:
            env["STRATA_COMPONENTS_DIR"] = comp
            self._append(f"组件目录 STRATA_COMPONENTS_DIR = {comp}\n")

        self._append(f"\n=== 启动：{profile['name']}  (端口 {port}) ===\n")
        self._append("命令：" + " ".join(f'"{c}"' for c in cmd) + "\n")
        try:
            self._log_fh = open(console_log, "wb", buffering=0)
            self.proc = subprocess.Popen(
                cmd, cwd=str(self.strata_dir), env=env,
                stdin=subprocess.DEVNULL, stdout=self._log_fh, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as e:
            self._append(f"启动失败：{e}\n")
            messagebox.showerror("启动失败", str(e))
            try:
                if self._log_fh:
                    self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None
            return

        self.pid = self.proc.pid
        self.attached = False
        self.current_port = port
        self.state = {
            "pid": self.pid,
            "port": port,
            "profile": profile["name"],
            "started": time.time(),
            "run_config": str(run_json),
            "console_log": str(console_log),
            "strata_dir": str(self.strata_dir),
            "components_dir": comp,
        }
        save_state(self.state)
        self._clear_log()
        self._start_tailer(console_log, preload=0)
        self._set_running(True, port, starting=True)

    def _start_tailer(self, path: Path, preload: int = 200):
        if self.tailer:
            self.tailer.stop()
        self.tailer = LogTailer(path, self.log_q, preload=preload)
        self.tailer.start()

    def _restore_runtime(self):
        """启动器重开后：根据状态文件 + 端口探测接管仍在运行的服务，并续读日志。"""
        self.state = load_state()
        st = self.state or {}
        port = st.get("port") or (self.profiles[self._selected_index()].get("params", {}).get("port", 8080)
                                  if self.profiles else 8080)
        pid = st.get("pid") if isinstance(st.get("pid"), int) else None
        alive = pid_alive(pid) if pid else False
        up = port_open(port)
        if alive or up:
            if not alive:
                pid = find_pid_on_port(port) or pid
            self.pid = pid
            self.current_port = int(port)
            self.attached = True
            self.proc = None
            log_path = Path(st.get("console_log") or "")
            if not (log_path and log_path.exists()):
                try:
                    logs = sorted(LOG_DIR.glob("*.console.log"), key=lambda p: p.stat().st_mtime)
                    log_path = logs[-1] if logs else Path("")
                except OSError:
                    log_path = Path("")
            if log_path and log_path.exists():
                self._start_tailer(log_path, preload=200)
            body, data, status = http_get(port, "/v1/models", timeout=1.5)
            loaded = data is not None
            self._set_running(True, port, starting=not loaded)
            name = st.get("profile") or "未知配置"
            self._append(f"\n[已接管] 检测到 Strata 服务仍在运行（{name}，端口 {port}，PID {pid or '未知'}）。\n")
            if loaded:
                self._append("[已接管] 接口已就绪，日志从现在继续显示。\n")
            else:
                self._append("[已接管] 进程存在但接口尚未就绪，可能仍在加载模型。\n")
            return
        if st:
            self._append("[提示] 上次运行的服务已结束。\n")
            clear_state()
        self.state = {}
        if port_open(port):
            self.pid = find_pid_on_port(port)
            self.current_port = int(port)
            self.attached = True
            self._set_running(True, port, starting=True)
            try:
                logs = sorted(LOG_DIR.glob("*.console.log"), key=lambda p: p.stat().st_mtime)
                if logs:
                    self._start_tailer(logs[-1], preload=200)
            except OSError:
                pass
            self._append(f"[提示] 端口 {port} 有服务在监听，但未找到启动器记录，已标记为运行中。\n")
        else:
            self._set_idle()

    def _monitor(self):
        if not getattr(self, "_alive", True):
            return
        # 取消的收尾由 _settle_cancel 一次判定；这里不再重复触发
        if self.running and self.current_port:
            port = self.current_port
            pid = self.pid
            alive = pid_alive(pid) if pid else None
            up = port_open(port, timeout=0.4)
            if up:
                self._port_miss = 0
            if not up and alive is False:
                self._append("\n[进程已退出]\n")
                self._set_idle()
                clear_state()
                self.state = {}
                if self.tailer:
                    self.tailer.stop()
                try:
                    if self._log_fh:
                        self._log_fh.close()
                except Exception:
                    pass
                self._log_fh = None
            elif up:
                body, data, _ = http_get(port, "/v1/models", timeout=1.2) if self.running else (None, None, None)
                if data is not None:
                    self._mark_ready()
                elif self.status_var.get().startswith("启动中"):
                    self.status_var.set(f"启动中 · 端口 {port}")
                    self.status_dot.configure(text_color=self.c["yellow"])
            elif alive is None:
                # 接管时没有 PID，又探测不到端口：连续 10 次（约 20 s）无响应就回 idle，
                # 否则界面会永远停在「运行中」。
                self._port_miss = getattr(self, "_port_miss", 0) + 1
                if self._port_miss >= 10:
                    self._append("\n[服务无响应（端口关闭且无 PID），已回到未运行状态]\n")
                    self.attached = False
                    self.pid = None
                    self._set_idle()
                    clear_state()
                    self.state = {}
                    if self.tailer:
                        self.tailer.stop()
                    self._port_miss = 0
                elif self.status_var.get().startswith("运行中"):
                    self.status_var.set(f"启动中 · 端口 {port}")
                    self.status_dot.configure(text_color=self.c["yellow"])
            elif alive and self.status_var.get().startswith("运行中"):
                self.status_var.set(f"启动中 · 端口 {port}")
                self.status_dot.configure(text_color=self.c["yellow"])
        self.root.after(2000, self._monitor)

    def _mark_ready(self):
        if not self.current_port:
            return
        self.status_var.set(f"运行中 · 端口 {self.current_port}" + ("（已接管）" if self.attached else ""))
        self.status_dot.configure(text_color=self.c["green"])
        if hasattr(self, "start_btn"):
            self.start_btn.configure(state="disabled")
        if hasattr(self, "stop_btn"):
            self.stop_btn.configure(state="normal")

    def _stop(self, quiet: bool = False):
        if not self.running and not self.current_port:
            if not quiet:
                self._append("[没有运行中的进程]\n")
            return
        port = self.current_port
        pid = self.pid or (find_pid_on_port(port) if port else None)
        self._append("\n=== 正在停止… ===\n")
        ok = False
        if pid:
            ok = kill_tree(pid)
            if not ok:
                self._append(f"结束进程 {pid} 失败，可能已退出。\n")
        else:
            self._append("未找到服务进程 PID，无法停止。\n")
        deadline = time.time() + 6
        while time.time() < deadline:
            if not port or not port_open(port, timeout=0.3):
                break
            time.sleep(0.3)
        if port and port_open(port, timeout=0.3):
            self._append(f"端口 {port} 仍在监听，请手动检查。\n")
        self._set_idle()
        clear_state()
        self.state = {}
        self.attached = False
        self.pid = None
        self.current_port = port
        if self.tailer:
            self.tailer.stop()
        try:
            if self._log_fh:
                self._log_fh.close()
        except Exception:
            pass
        self._log_fh = None
        if not quiet:
            self._append("[已停止]\n")

    def _set_running(self, running: bool, port: int | None = None, starting: bool = False):
        self.running = running
        if running:
            if hasattr(self, "start_btn"):
                self.start_btn.configure(state="disabled")
            if hasattr(self, "stop_btn"):
                self.stop_btn.configure(state="normal")
            if starting:
                self.status_var.set(f"启动中 · 端口 {port}")
                self.status_dot.configure(text_color=self.c["yellow"])
            else:
                self.status_var.set(f"运行中 · 端口 {port}" + ("（已接管）" if self.attached else ""))
                self.status_dot.configure(text_color=self.c["green"])
        else:
            if hasattr(self, "start_btn"):
                self.start_btn.configure(state="normal")
            if hasattr(self, "stop_btn"):
                self.stop_btn.configure(state="disabled")
            self.status_var.set("已停止")
            self.status_dot.configure(text_color=self.c["yellow"])

    # ---------- 日志 ----------
    def _drain_log(self):
        if not getattr(self, "_alive", True):
            return
        try:
            for _ in range(200):
                item = self.log_q.get_nowait()
                try:
                    if isinstance(item, tuple):
                        kind = item[0]
                        if kind == "status":
                            self.status_var.set(item[1])
                            self.status_dot.configure(text_color=item[2] if len(item) > 2 else self.c["accent"])
                        elif kind == "engine":
                            self.update_info = item[1]
                            self._apply_engine_update(item[1], item[2] if len(item) > 2 else "")
                        elif kind == "engine_ready":
                            self._apply_engine_probe(item[1])
                        elif kind == "models_status":
                            self.model_status_text = item[1]
                            self._update_model_status()
                        elif kind == "engine_status":
                            self.engine_status_text = item[1]
                            self._update_engine_labels()
                        elif kind == "progress":
                            self._set_pbar(item[1], item[2], item[3] if len(item) > 3 else None)
                        elif kind == "pbar_start":
                            bar = self._pbar_for(item[1])
                            if bar is not None:
                                bar.stop()
                                bar.set(0)
                                bar.start()
                        elif kind == "pbar_stop":
                            bar = self._pbar_for(item[1])
                            if bar is not None:
                                bar.stop()
                                bar.set(item[2] if len(item) > 2 else 0.0)
                        elif kind == "third_status":
                            self.third_status_text = item[1]
                            self._update_model_status()
                        elif kind == "refresh_versions":
                            self._rebuild_versions(reset=False)
                        elif kind == "strata_adopted":
                            self.strata_var.set(item[1])
                            self.engine_status_text = f"Strata 程序已就位：{item[1]}"
                            self._append(f"[Strata 安装] 程序目录：{item[1]}\n")
                            self._update_engine_labels()
                            self._rebuild_versions(reset=False)
                            threading.Thread(target=self._engine_probe_worker, daemon=True).start()
                        elif kind == "engine_prompt":
                            if messagebox.askyesno(
                                    "所需引擎尚未安装",
                                    f"{item[1]} 需要的专用引擎还没有安装，或版本不匹配。\n\n"
                                    f"官方 GitHub 引擎源当前连接失败，继续会一直卡在引擎下载。\n\n"
                                    f"点击「确定」将取消本次下载/安装，并清除本次生成的文件。\n"
                                    f"点击「否」继续等待。"):
                                self._cancel_operation()
                        elif kind == "paused":
                            self._paused = True
                            self._paused_kind = item[1]
                            for name in ("model_pause_btn", "third_pause_btn"):
                                w = getattr(self, name, None)
                                if w is not None:
                                    w.configure(text="恢复下载", state="normal")
                            if hasattr(self, "model_install_btn"):
                                self.model_install_btn.configure(text="恢复下载", state="normal",
                                                                 command=self._pause_operation)
                            self.status_var.set("已暂停 · 点「恢复下载」继续")
                            self.status_dot.configure(text_color=self.c["yellow"])
                        elif kind == "install_done":
                            self._finish_model_install(item[1], item[2])
                        elif kind == "dflash2_done":
                            self._finish_dflash2_fetch(item[1])
                        elif kind == "restart_after_update":
                            self._maybe_restart_after_update()
                        elif kind == "busy":
                            self._set_busy(item[1], item[2] if len(item) > 2 else "")
                        elif kind == "msg":
                            messagebox.showinfo(item[1], item[2])
                        elif kind == "err":
                            messagebox.showerror(item[1], item[2])
                    else:
                        self._append(str(item))
                except Exception as exc:
                    self._append(f"[界面更新异常] {exc}\n")
        except queue.Empty:
            pass
        self.root.after(100, self._drain_log)

    def _append(self, text: str):
        text = ANSI_RE.sub("", text)
        if not hasattr(self, "log_box"):
            return
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text)
        # 控制日志体积，避免长时间运行后卡顿
        try:
            lines = int(self.log_box.index("end-1c").split(".")[0])
            if lines > 4000:
                self.log_box.delete("1.0", f"{lines - 3000}.0")
        except Exception:
            pass
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _clear_log(self):
        if hasattr(self, "log_box"):
            self.log_box.configure(state="normal")
            self.log_box.delete("1.0", "end")
            self.log_box.configure(state="disabled")

    @staticmethod
    def _safe(name: str) -> str:
        return re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "model"

    def _persist_strata_dir(self):
        sd = (self.strata_var.get() or "").strip()
        self.strata_dir = Path(sd) if sd else DEFAULT_STRATA_DIR
        self.settings["strata_dir"] = str(self.strata_dir)
        root = (self.strata_root_var.get() or "").strip()
        if root:
            self.settings["strata_root"] = root
        comp = (self.engine_install_dir_var.get() or "").strip()
        if comp:
            self.components_dir = Path(comp)
            self.settings["components_dir"] = comp
        root = (self.models_root_var.get() or "").strip()
        if root:
            self.models_root = Path(root)
            self.settings["models_root"] = root
        self.settings["theme"] = self.mode
        self.settings["selected_profile"] = self.name_var.get().strip()
        save_settings(self.settings)

    def _template_target(self, profile: dict) -> Path | None:
        cfg = str(profile.get("config", "")).strip()
        if cfg:
            # profiles.json 里存的是相对路径；这里统一按 BASE 还原，避免相对 CWD 解析。
            p = Path(from_portable(cfg))
            if p.parent.is_dir():
                return p
            # The old machine's folder is gone: keep the file name under the current terminal.
            return self.strata_dir / p.name
        pack = str((profile.get("paths") or {}).get("pack", "")).strip()
        if not pack:
            native = str((profile.get("paths") or {}).get("native", "")).strip()
            if not native:
                return None
            pack = native
        stem = "strata-" + Path(pack).name
        p = self.strata_dir / (stem + ".json")
        n = 1
        while p.exists():
            p = self.strata_dir / (stem + str(n) + ".json")
            n += 1
        return p

    def _sync_template(self, profile: dict) -> Path | None:
        """Create/refresh the template under Strata\\terminal from the current profile."""
        target = self._template_target(profile)
        if target is None:
            return None
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file():
            if profile_family(profile) != "qwen4" and isinstance(profile.get("base"), dict):
                # 1.8.3：非 Qwen4 模板丢失时用整份快照恢复，绝不生成 Qwen4 模板
                snap = from_portable_tree(profile["base"])
                target.write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
            else:
                target.write_text(json.dumps(make_base_template(profile), ensure_ascii=False, indent=1), encoding="utf-8")
        profile["config"] = str(target)
        cfg = build_run_config(profile, cwd=self.strata_dir)
        backup = target.with_name(target.name + ".bak")
        try:
            if target.is_file():
                shutil.copy2(target, backup)
        except OSError:
            pass
        target.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        profile["base"] = to_portable_tree(cfg)         # 1.8.0：快照与模板同步
        profile["base_hash"] = sha256_file(target)
        return target

    def _save(self):
        p = self._collect()
        if not self.config_var.get().strip():
            # 模板框为空（新建或模板丢失）：按模型包目录名重新生成，不沿用旧机器文件名。
            p["config"] = ""
        try:
            sync_profile_from_template(p)
            target = self._sync_template(p)
            if target is not None:
                self.config_var.set(str(target))
                self._set_tpl_hint("")
                self._append(f"[模板] 已同步：{target}\n")
            elif not str(p.get("config", "")).strip():
                self._set_tpl_hint(TPL_MISSING_HINT)
                messagebox.showerror("模板为空", "模板 config 为空时，请先填写“模型包目录”，再保存以生成模板。")
                return
        except Exception as e:
            messagebox.showerror("模板保存失败", f"无法生成或同步模板：\n{e}")
            return
        self._persist_strata_dir()
        save_profiles(self.profiles)
        self.profile_cb.set(p.get("name", ""))
        self._refresh_profile_list()
        self.status_var.set("配置已保存")
        self.status_dot.configure(text_color=self.c["accent"])

    def _on_close(self):
        self._alive = False          # 让 _drain_log / _monitor 不再重排 after，避免关窗后 Tcl 报错
        if self.running:
            if not messagebox.askyesno("退出", "服务仍在运行，退出前要停止它吗？\n（选「否」则保留服务并退出，下次打开会自动接管）"):
                try:
                    self._persist_strata_dir()
                except Exception:
                    pass
                self.root.destroy()
                return
            self._stop(quiet=True)
        try:
            self._persist_strata_dir()
        except Exception:
            pass
        self.root.destroy()

    # ========================================================================
    # 引擎：状态 / 检查 / 更新 / 安装
    # ========================================================================
    def _cli_env(self) -> dict:
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        # 便携版组件目录必须传给官方 CLI，否则 setup 会重新去 GitHub 下载引擎
        comp = str(self.components_dir or "").strip()
        if comp and Path(comp).is_dir() and Path(comp) != DEFAULT_COMPONENTS_DIR:
            env["STRATA_COMPONENTS_DIR"] = comp
        return env

    def _strata_py(self) -> Path:
        return self.strata_dir / "strata.py"

    def _setup_py(self) -> Path:
        return self.strata_dir / "setup.py"

    def _components_arg(self) -> list:
        comp = str(self.components_dir)
        if comp and Path(comp) != DEFAULT_COMPONENTS_DIR:
            return ["--components-dir", comp]
        return []

    def _engine_probe_worker(self):
        python = self._python_exe()
        if python is None or not self._strata_py().is_file():
            self.log_q.put(("engine_ready", {"ok": False, "error": "未找到 Strata 命令行（strata.py / .venv）"}))
            return
        cmd = [str(python), str(self._strata_py()), "components", "engines", "--output", "json"] + self._components_arg()
        try:
            done = subprocess.run(cmd, cwd=str(self.strata_dir), env=self._cli_env(), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=90,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            data = None
            for line in reversed((done.stdout or "").strip().splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    try:
                        data = json.loads(line)
                        break
                    except Exception:
                        continue
            if not data or not data.get("ok"):
                self.log_q.put(("engine_ready", {"ok": False, "error": (done.stdout or done.stderr or "未知错误")[-400:]}))
                return
            self.log_q.put(("engine_ready", {"ok": True, "data": data}))
        except Exception as exc:
            self.log_q.put(("engine_ready", {"ok": False, "error": str(exc)}))

    def _apply_engine_probe(self, info: dict):
        if not info.get("ok"):
            self.engine_current_text = f"读取引擎信息失败：{info.get('error', '')}"
            self._update_engine_labels()
            return
        data = info.get("data") or {}
        entries = []
        for fam in data.get("families") or []:
            for e in fam.get("engines") or []:
                entries.append(e)
        self.engine_entries = entries
        active = next((e for e in entries if e.get("active")), None) or (entries[0] if entries else None)
        self.engine_reported = active or {}
        if active:
            self.engine_current_text = (
                f"当前引擎：{active.get('version', '?')} · {active.get('backend', '?')}"
                f"{(' · ' + active.get('variant')) if active.get('variant') else ''}"
                f"    目录：{data.get('components_dir') or ''}"
            )
        else:
            self.engine_current_text = "当前引擎：未安装（可用下方官方引擎包安装）"
        # 2.0：多引擎并存时一并列出已装的模型专用引擎（q4_lite / hy4 / dsv41）
        try:
            shapes = []
            for _shape in ("q4_lite", "hy4", "dsv41"):
                _v = self._shape_engine_version(_shape)
                if _v:
                    shapes.append(f"{_shape} {_v}")
            if shapes:
                self.engine_current_text += "    | 已装模型引擎：" + "、".join(shapes)
        except Exception:
            pass
        if hasattr(self, "engine_install_dir_var") and not (self.engine_install_dir_var.get() or "").strip():
            self.engine_install_dir_var.set(data.get("components_dir") or str(self.components_dir))
        self._update_engine_labels()

    def _update_engine_labels(self):
        if hasattr(self, "engine_current_lb"):
            self.engine_current_lb.configure(text=self.engine_current_text)
        if hasattr(self, "engine_status_lb"):
            color = self.c["muted"]
            if self.update_info.get("status") in ("available", "install"):
                color = self.c["yellow"]
            elif self.update_info.get("status") == "current":
                color = self.c["green"]
            elif self.update_info.get("status") == "error":
                color = self.c["red"]
            self.engine_status_lb.configure(text=self.engine_status_text, text_color=color)
        if hasattr(self, "engine_check_lb"):
            self.engine_check_lb.configure(text=self.engine_check_text)
        self._refresh_update_choices(self.update_info)
        self._refresh_update_button()

    def _refresh_update_choices(self, info: dict):
        if not hasattr(self, "update_checks"):
            return
        choices = (info or {}).get("choices") or {}
        labels = {"engine": "引擎", "q4_lite": "q4_lite", "hy4": "hy4（Hy4.1-Flash）", "dsv41": "dsv41（DeepSeek-V4.1）",
                  "control": "Control", "terminal": "Terminal 程序"}
        for key, label in labels.items():
            cb = self.update_checks.get(key)
            var = self.update_vars.get(key)
            if cb is None or var is None:
                continue
            if key in SHAPE_CHECK_KEYS and key not in choices:
                installed = self._shape_engine_ready(SHAPE_CHECK_KEYS[key])
                ch = {"available": True, "text": "已安装（可更新）" if installed else "未安装（可从官方仓库安装）"}
            else:
                ch = choices.get(key) or {}
            available = bool(ch.get("available"))
            text = str(ch.get("text") or "无更新")
            if key == "control":
                low = text.lower()
                while low.startswith("control:") or low.startswith("control："):
                    sep = ":" if "control:" in low[:8] else "："
                    text = text.split(sep, 1)[1].strip()
                    low = text.lower()
            installed = {
                "engine": self._main_engine_ready,
                "q4_lite": lambda: self._shape_engine_ready("qwen4-35b-a3b"),
                "hy4": lambda: self._shape_engine_ready("hy4-flash"),
                "dsv41": lambda: self._shape_engine_ready("deepseek41"),
                "control": self._control_installed,
                "terminal": lambda: self._strata_py().is_file(),
            }.get(key, lambda: False)()
            # 已安装的组件即使无更新，也允许勾选用于“卸载”；
            # 未安装的引擎/Control 不自动勾选，避免一装 A 就自动勾 B。
            can_check = available or (installed and key in ("engine", "q4_lite", "hy4", "dsv41"))
            cb.configure(text=f"{label}：{text}",
                         state=("normal" if can_check and not self.busy else "disabled"),
                         text_color=self.c["text"] if can_check else self.c["muted"])
            if available and installed and key in ("engine", "control", "terminal"):
                var.set(True)
            elif not self.busy:
                var.set(False)
        self._refresh_uninstall_button()

    def _refresh_update_button(self):
        if not hasattr(self, "engine_update_btn"):
            return
        choices = (self.update_info or {}).get("choices") or {}
        any_selected = any(
            self.update_vars[k].get() and ((choices.get(k) or {}).get("available") or k in SHAPE_CHECK_KEYS)
            for k in self.update_vars
        )
        self.engine_update_btn.configure(state="normal" if any_selected and not self.busy else "disabled")
        self._refresh_uninstall_button()

    def _refresh_uninstall_button(self):
        if not hasattr(self, "engine_uninstall_btn"):
            return
        sel = {k: bool(v.get()) for k, v in self.update_vars.items()}
        can = (sel.get("engine") and self._main_engine_ready()) or any(
            sel.get(k) and self._shape_engine_ready(fam) for k, fam in SHAPE_CHECK_KEYS.items())
        self.engine_uninstall_btn.configure(state="normal" if can and not self.busy else "disabled")

    def _uninstall_selected_components(self):
        if self.busy:
            return
        sel = {k: bool(v.get()) for k, v in self.update_vars.items()}
        targets = []
        if sel.get("engine") and self._main_engine_ready():
            v = self._main_engine_version()
            if v:
                targets.append(("主引擎", v))
        for key, fam in SHAPE_CHECK_KEYS.items():
            if sel.get(key) and self._shape_engine_ready(fam):
                v = self._shape_engine_version(SHAPE_BY_FAMILY.get(fam, key))
                if v:
                    targets.append((key, v))
        if not targets:
            messagebox.showinfo("提示", "请先勾选已安装的主引擎 / q4_lite / hy4 / dsv41。")
            return
        if sel.get("control") or sel.get("terminal"):
            messagebox.showinfo("提示", "Control/Terminal 暂不提供启动器内官方卸载；本次只处理引擎组件。")
        names = "、".join(f"{n} {v}" for n, v in targets)
        if not messagebox.askyesno(
                "确认卸载",
                f"将用官方 `strata components remove` 卸载：\n\n{names}\n\n"
                f"会停止正在运行的服务，并清理空目录；模型和配置不会删除。继续吗？"):
            return
        was_running = self.running
        if was_running:
            self._stop(quiet=True)
            time.sleep(0.8)
        self._set_busy(True, "正在卸载所选引擎…")
        threading.Thread(target=self._uninstall_components_worker,
                         args=(targets, was_running), daemon=True).start()

    def _uninstall_components_worker(self, targets: list, was_running: bool):
        cancel = threading.Event()
        self._op_cancel = cancel
        ok = True
        try:
            for label, version in targets:
                self.log_q.put(f"\n=== 官方卸载 {label} {version} ===\n")
                code = stream_cmd(
                    [str(self._python_exe()), str(self._strata_py()), "components", "remove", version,
                     "--components-dir", str(self.components_dir), "--output", "human"],
                    self.strata_dir, on_line=lambda s: self.log_q.put(s), env=self._cli_env(),
                    timeout=600, cancel=cancel,
                    on_proc=lambda p: setattr(self, "_op_proc", p))
                if code != 0:
                    ok = False
                    self.log_q.put(("engine_status", f"{label} {version} 卸载失败（退出码 {code}）"))
            self._clean_cancelled_update_artifacts()
            self.log_q.put(("engine_status", "所选引擎已卸载" if ok else "卸载未完全成功，详见日志"))
            self._engine_probe_worker()
            self._engine_check_worker(manual=True)
        except DownloadCancelled:
            self.log_q.put(("engine_status", "卸载已取消"))
        except Exception as exc:
            self.log_q.put(("engine_status", f"卸载失败：{exc}"))
            self.log_q.put(f"[错误] {exc}\n")
        finally:
            self._op_proc = None
            self._op_cancel = None
            self.log_q.put(("busy", False))
            if was_running:
                self.log_q.put(("restart_after_update",))
            self.log_q.put(("updates_finished",))

    def _install_selected_updates(self):
        if self.busy:
            return
        if self._python_exe() is None or not self._strata_py().is_file():
            messagebox.showerror("错误", "请先安装 Strata Terminal，或指定已有程序目录。")
            return
        raw_sel = {k: bool(v.get()) for k, v in self.update_vars.items()}
        choices = (self.update_info or {}).get("choices") or {}
        sel = {k: bool(v and ((choices.get(k) or {}).get("available") or k in SHAPE_CHECK_KEYS)) for k, v in raw_sel.items()}
        if not any(sel.values()):
            messagebox.showinfo("提示", "请至少勾选一个可更新的项目。")
            return
        if sel.get("terminal") and not (self.update_info.get("terminal") or {}).get("repo"):
            messagebox.showerror("无法更新 Terminal", "当前 Strata 不是 Git 检出，请用官方安装器更新程序。")
            return
        parts = []
        if sel.get("engine"):
            parts.append("引擎")
        if sel.get("q4_lite"):
            parts.append("q4_lite")
        if sel.get("hy4"):
            parts.append("hy4（Hy4.1-Flash 专用）")
        if sel.get("dsv41"):
            parts.append("dsv41（DeepSeek-V4.1 专用）")
        if sel.get("control"):
            parts.append("Control")
        if sel.get("terminal"):
            parts.append("Terminal 程序")
        if not messagebox.askyesno("确认更新", "将更新：\n\n" + "\n".join("• " + p for p in parts) +
                                   "\n\n更新前会停止正在运行的服务，完成后可重新启动。继续吗？"):
            return
        was_running = self.running
        if was_running:
            self._stop(quiet=True)
            time.sleep(0.8)
        self._set_busy(True, "正在更新/安装选中项…")
        self._restart = None
        threading.Thread(target=self._selected_update_worker, args=(was_running, sel), daemon=True).start()

    def _env_repair(self):
        """2.0.1：环境修复——换显卡/驱动后按实测显卡重装对应版本引擎。

        检测显卡（NVIDIA 按驱动选 cuda13/cuda12，AMD -> hip，Intel -> sycl），确认后重装：
        q4_lite（必装）、已安装的 hy4 / dsv41、已安装的主引擎。不影响模型文件。
        """
        if self.busy:
            messagebox.showinfo("提示", "有任务进行中，请等它完成后再执行环境修复。")
            return
        env = self._effective_gpu_env(refresh=True)
        vendor = env.get("vendor") or "未知"
        pretty = {"nvidia": "NVIDIA", "amd": "AMD", "intel": "Intel"}.get(vendor, vendor)
        variant_txt = {"cuda13": "CUDA 13", "cuda12": "CUDA 12"}.get(env.get("variant") or "", env.get("variant") or "默认")
        backend_txt = {"cuda": "CUDA (NVIDIA)", "hip": "HIP (AMD)", "sycl": "SYCL (Intel)", "metal": "Metal"}.get(
            env.get("backend") or "", env.get("backend") or "默认")
        targets = ["q4_lite（Qwen4 专用，必装）"]
        for key, fam in (("hy4", "hy4-flash"), ("dsv41", "deepseek41")):
            if self._shape_engine_ready(fam):
                targets.append(key + "（已安装，将按新环境重装）")
        if self._main_engine_ready():
            targets.append("主引擎（已安装，将按新环境重装）")
        msg = (f"检测结果：{env.get('name') or '未知显卡'}\n"
               f"厂商：{pretty}    驱动：{env.get('driver') or '未知'}\n"
               f"将使用引擎：{backend_txt}" + (f" / {variant_txt}" if variant_txt else "") + "\n\n"
               + "\n".join("· " + t for t in targets) + "\n\n"
               "模型文件不受影响；确认后从官方 feed 下载对应版本并安装（约 0.5-1.5 GB）。\n"
               "未安装的 hy4 / dsv41 不会被自动下载。")
        if not messagebox.askyesno("环境修复", msg):
            return
        self._set_busy(True, "正在按新显卡环境重装引擎…")
        self._restart = None
        threading.Thread(target=self._env_repair_worker, args=(env,), daemon=True).start()

    def _env_repair_worker(self, env: dict):
        ok = True
        try:
            self.log_q.put("\n=== 环境修复：按实测显卡重装引擎 ===\n")
            self.log_q.put(f"显卡：{env.get('name') or '未知'} -> backend={env.get('backend') or 'cuda'} variant={env.get('variant') or '默认'}\n")
            for shape, fam in (("q4_lite", "qwen4-35b-a3b"), ("hy4", "hy4-flash"), ("dsv41", "deepseek41")):
                if shape != "q4_lite" and not self._shape_engine_ready(fam):
                    continue                       # 只重装已装过的 shape 引擎
                self.log_q.put(f"\n--- 重装 {shape} ---\n")
                code = self._install_shape_in_worker(shape, threading.Event())
                if code != 0:
                    ok = False
                    self.log_q.put(("engine_status", f"{shape} 重装失败（退出码 {code}）"))
            if self._main_engine_ready():
                self.log_q.put("\n--- 重装主引擎 ---\n")
                # _download_engine_worker 是独立 worker（失败只记日志、无返回值），成败看日志
                self._download_engine_worker("engine", "main")
        except Exception as e:                     # noqa: BLE001
            ok = False
            self.log_q.put(f"[环境修复] 出错：{e}\n")
        finally:
            self.log_q.put("\n=== 环境修复完成 ===\n" if ok else "\n=== 环境修复完成（有失败项，见日志）===\n")
            self.log_q.put(("engine_status", "环境修复完成" if ok else "环境修复完成（有失败项）"))
            self._set_busy(False, "")

    def _install_shape_in_worker(self, shape: str, cancel: threading.Event) -> int:
        """在“更新/安装选中项”线程里同步安装一个 shape 引擎（q4_lite / hy4 / dsv41），供单选和混选共用。"""
        feed = self._fetch_feed()
        node = feed.get("shape_engines") or {}
        shapes = node.get("packages") if isinstance(node, dict) else node
        env = self._effective_gpu_env()
        backend = env.get("backend") or "cuda"
        variant = env.get("variant") or ""
        self.log_q.put(f"[{shape}] 显卡环境：{env.get('name') or '未知'} -> backend={backend} variant={variant or '默认'}\n")
        entry = self._pick_feed_entry_for_env([e for e in (shapes or []) if e.get("shape") == shape], env)
        if not entry:
            self.log_q.put(("engine_status", f"官方 feed 中没有匹配的 {shape} 包"))
            return 1
        url = entry.get("url") or ""
        if url and not url.startswith(("http://", "https://")):
            url = urllib.parse.urljoin(OFFICIAL_FEED, url)
        self.log_q.put(f"[{shape}] 官方地址：{url}\n")
        work = RUN_DIR / "downloads"; work.mkdir(parents=True, exist_ok=True)
        dest = work / Path(urllib.parse.urlparse(url).path).name
        total = int(entry.get("size") or 0)
        def progress(done, tot):
            pct = (done / tot) * 0.8 if tot else 0.0
            self.log_q.put(("progress", "engine", pct,
                            f"{shape}：{human_size(done)} / {human_size(tot or total)}"))
        concurrent_download(url, dest, progress=progress, cancel=cancel, segments=4, retries=3,
                            sha256=entry.get("sha256") or None)
        if cancel.is_set():
            raise DownloadCancelled("cancelled")
        self.log_q.put(f"[{shape}] 下载完成：{dest}\n正在安装…\n")
        code = stream_cmd(
            [str(self._python_exe()), str(self._strata_py()), "components", "install-file", str(dest),
             "--components-dir", str(self.components_dir), "--output", "jsonl"],
            self.strata_dir, on_line=lambda s: self.log_q.put(s), env=self._cli_env(),
            timeout=1800, cancel=cancel)
        self._clean_downloads()
        return code

    def _install_q4_lite_in_worker(self, cancel: threading.Event) -> int:
        return self._install_shape_in_worker("q4_lite", cancel)

    def _selected_update_worker(self, was_running: bool, sel: dict):
        cancel = threading.Event()
        self._op_cancel = cancel
        ok = True
        try:
            if sel.get("terminal"):
                repo = self.strata_dir.parent
                git = shutil.which("git")
                if not git:
                    raise RuntimeError("未找到 git，无法更新 Terminal 程序")
                self.log_q.put("\n=== 更新 Terminal 程序（git pull --ff-only）===\n")
                code = stream_cmd([git, "-C", str(repo), "pull", "--ff-only"],
                                  repo, on_line=lambda s: self.log_q.put(s), env=self._cli_env(),
                                  timeout=1800, cancel=cancel,
                                  on_proc=lambda p: setattr(self, "_op_proc", p))
                if cancel.is_set():
                    raise DownloadCancelled("cancelled")
                if code != 0:
                    ok = False
                    self.log_q.put(("engine_status", f"Terminal 更新失败（git 退出码 {code}）"))
                else:
                    req = self.strata_dir / "requirements.txt"
                    if req.is_file():
                        self.log_q.put("\n=== 更新 Terminal 依赖 ===\n")
                        code = stream_cmd([str(self._python_exe()), "-m", "pip", "install", "-r", str(req)],
                                          self.strata_dir, on_line=lambda s: self.log_q.put(s),
                                          env=self._cli_env(), timeout=1800, cancel=cancel,
                                          on_proc=lambda p: setattr(self, "_op_proc", p))
                        if code != 0:
                            ok = False
                            self.log_q.put(("engine_status", f"Terminal 依赖更新失败（pip 退出码 {code}）"))
            for _skey, _sdesc in (("q4_lite", "q4_lite（Qwen4 专用）"), ("hy4", "hy4（Hy4.1-Flash 专用）"),
                                  ("dsv41", "dsv41（DeepSeek-V4.1 专用）")):
                if sel.get(_skey) and not cancel.is_set():
                    self.log_q.put(f"\n=== 安装/更新 {_sdesc} ===\n")
                    code = self._install_shape_in_worker(_skey, cancel)
                    if cancel.is_set():
                        raise DownloadCancelled("cancelled")
                    if code != 0:
                        ok = False
                        self.log_q.put(("engine_status", f"{_skey} 安装失败（退出码 {code}）"))
            if (sel.get("engine") or sel.get("control")) and not cancel.is_set():
                cmd = [str(self._python_exe()), str(self._strata_py()), "update", "--yes", "--output", "jsonl"] + self._components_arg()
                if not sel.get("engine"):
                    cmd.append("--no-engine")
                if not sel.get("control"):
                    cmd.append("--no-control")
                self.log_q.put("\n=== 更新组件：引擎=%s Control=%s ===\n" % (sel.get("engine"), sel.get("control")))
                code = stream_cmd(cmd, self.strata_dir, on_line=lambda s: self.log_q.put(s),
                                  env=self._cli_env(), timeout=3600, cancel=cancel,
                                  on_proc=lambda p: setattr(self, "_op_proc", p))
                if cancel.is_set():
                    raise DownloadCancelled("cancelled")
                if code != 0:
                    ok = False
                    self.log_q.put(("engine_status", f"组件更新失败（退出码 {code}）"))
            if cancel.is_set():
                raise DownloadCancelled("cancelled")
            self.log_q.put(("engine_status", "选中项更新完成，正在刷新版本信息…" if ok else "更新未完全成功，详见日志"))
            time.sleep(0.3)
            self._engine_probe_worker()
            self._engine_check_worker(manual=True)
        except DownloadCancelled:
            if self._pause_requested:
                self.log_q.put(("engine_status", "更新已暂停（保留 .part）"))
            else:
                self._clean_cancelled_update_artifacts()
                self._clean_downloads()
                self.log_q.put(("engine_status", "更新已取消，已清除本次下载缓存"))
        except Exception as exc:
            if cancel.is_set() and not self._pause_requested:
                self._clean_cancelled_update_artifacts()
            self.log_q.put(("engine_status", f"更新失败：{exc}"))
            self.log_q.put(f"[错误] {exc}\n")
        finally:
            self._op_proc = None
            self._op_cancel = None
            self.log_q.put(("busy", False))
            if was_running:
                self.log_q.put(("restart_after_update",))
            self.log_q.put(("updates_finished",))

    def _start_engine_check(self, manual: bool = True):
        if self.busy:
            return
        self._sync_component_dir_from_ui()
        self.engine_status_text = "正在连接官方仓库检查引擎更新…"
        self._update_engine_labels()
        threading.Thread(target=self._engine_check_worker, args=(manual,), daemon=True).start()

    def _startup_engine_check(self):
        if self.busy:
            return
        self._start_engine_check(manual=False)

    def _engine_check_worker(self, manual: bool):
        python = self._python_exe()
        if python is None or not self._strata_py().is_file():
            self.log_q.put(("engine", {"status": "error",
                                       "message": "未找到 Strata 命令行（需要 terminal/strata.py 与 .venv）"}))
            return
        # 不先做 HEAD 探测：官方 feed 走 GET（可能成功），HEAD 常被代理拦成 502；
        # 让 `strata update --check` 自己去官方源检查，失败再按网络错误重试。
        cmd = [str(python), str(self._strata_py()), "update", "--check", "--output", "json"] + self._components_arg()
        retries = 3
        attempt = 0
        last_msg = ""
        while True:
            try:
                done = subprocess.run(cmd, cwd=str(self.strata_dir), env=self._cli_env(), capture_output=True,
                                      text=True, encoding="utf-8", errors="replace", timeout=150,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                payload = None
                for line in reversed((done.stdout or "").strip().splitlines()):
                    line = line.strip()
                    if line.startswith("{"):
                        try:
                            payload = json.loads(line)
                            break
                        except Exception:
                            continue
                if payload and payload.get("ok"):
                    info = self._parse_update_payload(payload)
                    term = self._terminal_update_choice(payload)
                    info["terminal"] = term
                    info.setdefault("choices", {})["terminal"] = term
                    if term.get("available"):
                        info["status"] = "available"
                        info["updates"] = list(info.get("updates") or []) + [f"Terminal：{term.get('current') or '?'} → {term.get('latest')}"]
                        info["message"] = "发现可安装更新：" + "；".join(info["updates"])
                    self.log_q.put(("engine", info, ""))
                    return
                last_msg = ""
                if payload and payload.get("error"):
                    last_msg = str(payload["error"].get("message") or payload["error"])
                if not last_msg:
                    last_msg = (done.stderr or done.stdout or f"退出码 {done.returncode}").strip()[-500:]
            except Exception as exc:
                last_msg = str(exc)
            attempt += 1
            if attempt > retries or not network_word(last_msg):
                break
            self.log_q.put(f"检查更新连接失败：{last_msg[:200]}\n正在重连（{attempt}/{retries}）…\n")
            time.sleep(min(3 * attempt, 10))
        self.log_q.put(("engine", {"status": "error",
                                   "message": f"已重试 {retries} 次仍未连接官方仓库：{last_msg[:300]}"}))

    def _reach_official_repo(self, attempts: int = 4) -> tuple[bool, str]:
        """轻量连通性检查（遵循系统代理）。失败最多重连 3 次。"""
        url = "https://github.com/Niko1221/Strata/releases/latest"
        last = ""
        for i in range(attempts):
            try:
                req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "StrataDeck/2.2.0"})
                with urllib.request.urlopen(req, timeout=12):
                    return True, ""
            except Exception as exc:
                last = str(exc) or exc.__class__.__name__
                if i < attempts - 1:
                    self.log_q.put(f"[引擎更新] 连接官方仓库失败：{last[:160]}，正在重连（{i + 1}/{attempts - 1}）…\n")
                    time.sleep(min(3 * (i + 1), 8))
        return False, last

    def _parse_update_payload(self, payload: dict) -> dict:
        eng = payload.get("engine") or {}
        feed = payload.get("feed") or {}
        details, updates, choices = [], [], {}

        def consider(name: str, node: dict, installable: bool = True, key: str | None = None):
            if not isinstance(node, dict):
                return
            st = node.get("status") or "unknown"
            inst = node.get("installed")
            if isinstance(inst, dict):
                inst = inst.get("version")
            off = node.get("offered")
            if isinstance(off, dict):
                off = off.get("version") or off.get("label")
            size = int(node.get("download_bytes") or 0)
            note = node.get("note") or ""
            if st in ("available", "install") and off:
                line = f"{name}：{inst or '未安装'} → {off}" + (f"（{human_size(size)}）" if size else "")
                details.append(line)
                if installable:
                    updates.append(line)
                    if key:
                        ch = choices.setdefault(key, {"available": False, "text": ""})
                        ch["available"] = True
                        ch["text"] = (ch["text"] + "；" if ch["text"] else "") + line
            elif st == "current":
                details.append(f"{name}：已是最新（{inst or off or '?'}）")
                if key:
                    choices.setdefault(key, {"available": False, "text": f"已是最新（{inst or off or '?'}）"})
            elif note:
                if note.startswith("not installed"):
                    note = "未安装（当前只使用模型专属引擎）"
                details.append(f"{name}：{note}")
                if key:
                    choices.setdefault(key, {"available": False, "text": note})
            else:
                words = {"unknown-installed": "未记录安装版本", "not-used": "未启用",
                         "none-for-this-pc": "本机没有匹配包", "unknown": "未知"}
                details.append(f"{name}：{words.get(st, st)}")
                if key:
                    choices.setdefault(key, {"available": False, "text": words.get(st, st)})

        consider("主引擎", eng, key="engine_main")
        shapes = payload.get("shape_engines") or []
        if isinstance(shapes, dict):
            shapes = shapes.get("packages") or []
        for row in shapes:
            shape = row.get("shape") or row.get("component") or "shape"
            _sk = shape if shape in SHAPE_CHECK_KEYS else "engine_shape"
            consider(f"模型引擎 {shape}", row, key=_sk)
        if "engine_main" in choices:
            choices["engine"] = choices.pop("engine_main")
        # 主引擎未安装时，即使官方把它标成 not-used（因为已有 shape 引擎），
        # 也允许用户手动安装主引擎；不能把 q4_lite 的版本显示成主引擎的“已是最新”。
        if not self._main_engine_ready():
            off = eng.get("offered") if isinstance(eng, dict) else None
            if isinstance(off, dict):
                off = off.get("version") or off.get("label")
            if off:
                choices["engine"] = {"available": True, "text": f"未安装 → {off}"}
                line = f"主引擎：未安装 → {off}"
                if line not in updates:
                    updates.append(line)
        control = payload.get("control")
        if isinstance(control, dict):
            consider("Control", control, key="control")
        app = payload.get("app")
        if isinstance(app, dict):
            consider("桌面应用（需单独更新）", app, installable=False)

        # shape 引擎（q4_lite / hy4 / dsv41）未安装时，官方 update --check 不会返回 shape 行；补一个可安装项，
        # 让更新卡和摘要都能看到它。
        for _skey, _sshape, _sfamily, _slabel in (("q4_lite", "q4_lite", "qwen4-35b-a3b", "q4_lite"),
                                                  ("hy4", "hy4", "hy4-flash", "hy4"),
                                                  ("dsv41", "dsv41", "deepseek41", "dsv41")):
            if not self._shape_engine_ready(_sfamily):
                choices.setdefault(_skey, {"available": True, "text": "未安装（可从官方仓库安装）"})
                if _slabel not in " ".join(updates):
                    updates.append(f"{_slabel}：未安装（可从官方仓库安装）")
            elif _skey not in choices:
                _sv = self._shape_engine_version(_sshape)
                choices[_skey] = {"available": False, "text": f"已是最新（{_sv}）" if _sv else "已安装"}
        info = {
            "status": "available" if updates else "current",
            "installed": (eng.get("installed") or {}).get("version") if isinstance(eng.get("installed"), dict) else eng.get("installed"),
            "offered": (eng.get("offered") or {}).get("version") if isinstance(eng.get("offered"), dict) else eng.get("offered"),
            "download_bytes": sum(int((row.get("download_bytes") or 0)) for row in ([eng] + shapes + ([control] if isinstance(control, dict) else []))
                                  if isinstance(row, dict) and row.get("status") in ("available", "install")),
            "feed_sequence": feed.get("sequence"), "raw": payload, "details": details,
            "updates": updates, "choices": choices,
        }
        if updates:
            info["message"] = "发现可安装更新：" + "；".join(updates)
        elif details:
            info["message"] = "官方源检查完成：" + "；".join(d for d in details if "已是最新" in d or "主引擎" in d)
        else:
            info["message"] = "官方源检查完成，没有可用更新"
        return info

    def _terminal_version(self) -> str:
        python = self._python_exe()
        if python is None or not self._strata_py().is_file():
            return ""
        try:
            done = subprocess.run([str(python), str(self._strata_py()), "--version"],
                                  cwd=str(self.strata_dir), env=self._cli_env(), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=30,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            m = re.search(r"strata\s+(\d+(?:\.\d+)+)", (done.stdout or "") + (done.stderr or ""))
            return m.group(1) if m else ""
        except Exception:
            return ""

    def _terminal_update_choice(self, payload: dict) -> dict:
        current = self._terminal_version()
        app = payload.get("app") or {}
        latest = str(app.get("offered") or "").strip()
        repo = (self.strata_dir.parent / ".git").is_dir()
        if not repo:
            return {"available": False, "text": "非 Git 检出，请用 Strata 安装器更新",
                    "current": current, "latest": latest, "repo": False}
        if not latest:
            return {"available": False, "text": "未获取到版本", "current": current,
                    "latest": "", "repo": True}
        available = bool(current) and version_key(latest) > version_key(current)
        text = f"Terminal {current or '?'} → {latest}" if available else f"已是最新（{current or latest}）"
        return {"available": available, "text": text, "current": current, "latest": latest, "repo": True}

    def _apply_engine_update(self, info: dict, extra: str):
        self.update_info = info
        status = info.get("status")
        if status == "error":
            self.engine_status_text = info.get("message", "检查失败")
            self.engine_check_text = f"官方仓库：{OFFICIAL_REPO}"
        else:
            self.engine_status_text = info.get("message", "")
            seq = info.get("feed_sequence")
            self.engine_check_text = f"官方仓库：{OFFICIAL_REPO}    签名 feed 序号：{seq if seq is not None else '-'}"
        self._update_engine_labels()
        self._append(f"[引擎更新] {self.engine_status_text}\n")
        for line in info.get("details") or []:
            self._append(f"[引擎更新] {line}\n")
        if extra:
            self._append(extra)

    def _install_engine_update(self):
        if self.busy:
            return
        if self._python_exe() is None or not self._strata_py().is_file():
            messagebox.showerror("错误", "请先安装 Strata Terminal，或指定已有程序目录。")
            return
        if self.update_info.get("status") not in ("available", "install"):
            messagebox.showinfo("提示", "当前没有可安装的引擎更新，请先点「刷新检查」。")
            return
        if not messagebox.askyesno("确认更新",
                                   "将使用官方 `strata update` 从签名 feed 下载并安装引擎（Control 一并更新）。\n"
                                   "更新前会先停止正在运行的服务，完成后可自动重新启动。\n继续吗？"):
            return
        was_running = self.running
        if was_running:
            self._stop(quiet=True)
            time.sleep(0.8)
        self._set_busy(True, "正在下载并安装官方引擎更新…")
        threading.Thread(target=self._engine_update_worker, args=(was_running,), daemon=True).start()

    def _engine_update_worker(self, was_running: bool):
        cancel = threading.Event()
        self._op_cancel = cancel
        python = self._python_exe()
        cmd = [str(python), str(self._strata_py()), "update", "--yes", "--output", "jsonl"] + self._components_arg()
        try:
            code = stream_cmd(cmd, self.strata_dir, on_line=lambda s: self.log_q.put(s), env=self._cli_env(),
                              timeout=3600, cancel=cancel,
                              on_proc=lambda p: setattr(self, "_op_proc", p))
            if cancel.is_set():
                self.log_q.put(("engine_status", "组件更新已取消"))
                return
            ok = code == 0
            self.log_q.put(f"\n[引擎更新] 退出码 {code}\n")
            if ok:
                self.log_q.put(("engine_status", "引擎更新完成，正在刷新版本信息…"))
                time.sleep(0.5)
                self._engine_probe_worker()
                self._engine_check_worker(manual=True)
            else:
                self.log_q.put(("engine_status", f"引擎更新失败（退出码 {code}），旧版本仍可用"))
        finally:
            self._op_proc = None
            self._op_cancel = None
            self.log_q.put(("busy", False))
            if was_running:
                self.log_q.put(("restart_after_update",))

    def _maybe_restart_after_update(self):
        if messagebox.askyesno("更新完成", "引擎更新已结束。要重新启动刚才的模型服务吗？"):
            self._start()

    def _set_busy(self, busy: bool, text: str = ""):
        self.busy = busy
        if text:
            self.status_var.set(text)
            self.status_dot.configure(text_color=self.c["accent"])
        for name in ("engine_refresh_btn", "engine_update_btn", "model_download_btn",
                     "third_download_btn", "third_install_btn", "start_btn",
                     "strata_archive_btn", "strata_download_btn"):
            w = getattr(self, name, None)
            if w is not None:
                try:
                    if name == "start_btn":
                        w.configure(state="disabled" if (busy or self.running) else "normal")
                    else:
                        w.configure(state="disabled" if busy else "normal")
                except Exception:
                    pass
        for name in ("model_cancel_btn", "third_cancel_btn"):
            w = getattr(self, name, None)
            if w is not None:
                try:
                    w.configure(state="normal" if busy else "disabled")
                except Exception:
                    pass
        if hasattr(self, "model_install_btn"):
            try:
                if self._install_running:
                    if self._paused:
                        self.model_install_btn.configure(state="normal", text="恢复下载",
                                                         command=self._pause_operation)
                    elif busy:
                        self.model_install_btn.configure(state="normal", text="暂停",
                                                         command=self._pause_operation)
                    else:
                        self._install_running = False
                        self.model_install_btn.configure(state="normal", text="安装所选模型",
                                                         command=self._install_selected_model)
                else:
                    self.model_install_btn.configure(state="disabled" if busy else "normal",
                                                     text="安装所选模型",
                                                     command=self._install_selected_model)
            except Exception:
                pass
        for name in ("model_pause_btn", "third_pause_btn"):
            w = getattr(self, name, None)
            if w is not None:
                try:
                    if self._paused:
                        w.configure(state="normal", text="恢复下载")
                    elif busy:
                        w.configure(state="normal", text="暂停")
                    else:
                        w.configure(state="disabled", text="暂停")
                except Exception:
                    pass
        if hasattr(self, "footer_cancel_btn"):
            try:
                visible = bool(busy or self._paused)
                if visible and not self.footer_cancel_btn.winfo_manager():
                    self.footer_cancel_btn.pack(side="left", padx=(12, 0))
                    if self._restart is not None or self._paused:
                        self.footer_pause_btn.pack(side="left", padx=(6, 0))
                elif not visible and self.footer_cancel_btn.winfo_manager():
                    self.footer_cancel_btn.pack_forget()
                    self.footer_pause_btn.pack_forget()
                self.footer_pause_btn.configure(text="恢复下载" if self._paused else "暂停")
            except Exception:
                pass
        if not busy and not self._cancel_cleanup_pending:
            self._cleanup_active = False
        if not busy and self._cancel_cleanup_pending:
            self._cleanup_cancelled()
            self.model_status_text = "已取消，已清除本次生成的文件"
            self.third_status_text = "已取消，已清除本次生成的文件"
            self._update_model_status()
        if not busy:
            cur = self.status_var.get()
            if cur.startswith(("正在取消", "正在下载", "正在安装", "正在调用")):
                self.status_var.set("就绪")
                self.status_dot.configure(text_color=self.c["muted"])
        self._update_engine_labels()

    def _cancel_operation(self):
        self._install_running = False
        if hasattr(self, "model_install_btn"):
            try:
                self.model_install_btn.configure(text="安装所选模型", state="normal",
                                                 command=self._install_selected_model)
            except Exception:
                pass
        if self._paused and not self.busy:
            # 暂停后又点取消 = 真的放弃这次下载：清掉当前目录的分段
            folder = getattr(self, "_op_model_folder", None) or getattr(self, "last_model_folder", None)
            self._pause_requested = False
            self._paused = False
            self._restart = None
            if folder:
                self._clear_paused(folder)
                try:
                    self._purge_model_download(folder)
                except Exception:
                    pass
            if self._cleanup_active:
                self._cancel_cleanup_pending = True
                self._cleanup_cancelled()
            self._reset_pause_ui()
            if hasattr(self, "model_pbar"):
                self.model_pbar.stop(); self.model_pbar.set(0)
            if hasattr(self, "third_pbar"):
                self.third_pbar.stop(); self.third_pbar.set(0)
            self.model_status_text = "已取消"
            self._update_model_status()
            self._finish_cancel(getattr(self, "_op_seq", 0), folder)
            return
        if self._op_cancel:
            self._suppress_progress = True
            if self._cleanup_active:
                self._cancel_cleanup_pending = True
            self._pause_requested = False
            self._paused = False
            self._restart = None
            self._op_cancel.set()
            pid = getattr(self, "_op_proc", None)
            if pid is not None:
                try:
                    kill_tree(pid.pid)
                except Exception:
                    pass
            for name in ("model_pause_btn", "third_pause_btn"):
                w = getattr(self, name, None)
                if w is not None:
                    try:
                        w.configure(text="暂停", state="disabled")
                    except Exception:
                        pass
            self._cancel_token = getattr(self, "_op_seq", 0)
            self._cancel_done = None
            self._append("\n[已请求取消，正在结束进程…]\n")
            try:
                self.footer_cancel_btn.configure(state="disabled", text="正在取消…")
            except Exception:
                pass
            tok = self._cancel_token
            folder = getattr(self, "_op_model_folder", None) or getattr(self, "last_model_folder", None)
            if not folder:
                targets = [Path(x) for x, _ in getattr(self, "_op_cleanup_targets", [])]
                folder = targets[0] if targets else None
            if folder:
                try:
                    self._clear_paused(folder)
                    self._purge_model_download(folder)
                except Exception:
                    pass
            self.status_var.set("正在取消…")
            self.status_dot.configure(text_color=self.c["yellow"])
            # 判据只看真实结果：目录清掉了就立刻“取消完成”；没清掉才补一次，然后照样定状态
            self._settle_cancel(tok, folder)

    def _start_cleanup_tracking(self, targets, scans=()):
        # 每次新操作都换一个令牌：旧任务遗留的取消定时器不能作用于新任务
        self._op_seq = getattr(self, "_op_seq", 0) + 1
        self._cancel_token = None
        self._cancel_at = 0
        self._op_started = time.time()
        self._op_cleanup_targets = [(Path(p), Path(p).exists()) for p in targets]
        self._op_cleanup_scan = [Path(p) for p in scans]
        self._cancel_cleanup_pending = False
        self._cleanup_active = True
        self._suppress_progress = False

    def _mark_paused(self, folder: Path):
        """暂停：在模型目录里落一个标记，重启/后续取消都能认出“这是用户要留的”。"""
        try:
            folder = Path(folder)
            if folder.is_dir():
                (folder / ".paused.json").write_text('{"paused": true}', encoding="utf-8")
        except OSError:
            pass

    def _clear_paused(self, folder: Path):
        try:
            (Path(folder) / ".paused.json").unlink(missing_ok=True)
        except OSError:
            pass

    def _settle_cancel(self, token, folder=None):
        """取消的收尾判定：一次性。目录已清 -> 立即完成；目录还在 -> 补清一次后完成。
        不做“每 300 ms 再看一眼”的重复触发，也不会再触发第二次取消。"""
        if token != getattr(self, "_op_seq", 0):
            return
        if getattr(self, "_cancel_done", None) == token:
            return
        alive = bool(folder) and Path(folder).exists()
        if alive:
            try:
                self._purge_model_download(folder)
            except Exception:
                pass
            alive = Path(folder).exists()
        if alive:
            # 线程可能又写了几个字节：600 ms 后再看最后一次，然后无论结果都定状态
            try:
                self.root.after(600, lambda t=token, f=folder: self._finish_cancel(t, f))
                return
            except Exception:
                pass
        self._finish_cancel(token, folder)

    def _finish_cancel(self, token, folder=None):
        """取消完成：只执行一次；之后 worker 的取消分支不再重复清理与改状态。"""
        if token != getattr(self, "_op_seq", 0):
            return
        if getattr(self, "_cancel_done", None) == token:
            return
        self._cancel_done = token
        if folder:
            try:
                self._clear_paused(folder)
                self._purge_model_download(folder)
            except Exception:
                pass
        self._op_cancel = None
        self._cancel_at = 0
        self._cancel_token = None
        self._pause_requested = False
        self._paused = False
        self._restart = None
        self.busy = False
        for bar in ("model_pbar", "third_pbar"):
            try:
                w = getattr(self, bar, None)
                if w is not None:
                    w.stop(); w.set(0)
            except Exception:
                pass
        self.model_status_text = "已取消，已删除本次下载的文件"
        self.third_status_text = "已取消，已删除本次下载的文件"
        try:
            self._update_model_status()
        except Exception:
            pass
        try:
            self.status_var.set("已取消")
            self.status_dot.configure(text_color=self.c["yellow"])
        except Exception:
            pass
        for name in ("model_pause_btn", "third_pause_btn"):
            try:
                getattr(self, name).configure(text="暂停", state="disabled")
            except Exception:
                pass
        try:
            self.footer_cancel_btn.configure(state="normal", text="取消下载/安装")
            self.footer_cancel_btn.pack_forget()
            self.footer_pause_btn.pack_forget()
        except Exception:
            pass

    def _purge_model_download(self, folder):
        """取消：只清这一次操作绑定的目录。本次新建 → 整棵删；已存在 → 只删临时件并收空目录。
        绝不扫描其它模型目录，暂停中的目录（.paused.json）不受影响。"""
        folder = Path(folder)
        if not folder.exists():
            return
        existed = None
        for path, before in getattr(self, "_op_cleanup_targets", []):
            if Path(path) == folder:
                existed = before
                break
        if existed is False:
            shutil.rmtree(folder, ignore_errors=True)
            return
        for f in folder.rglob("*"):
            try:
                if not f.is_file():
                    continue
                name = f.name.lower()
                if name.endswith((".part", ".part.json", ".chunks", ".src", ".tmp", ".lock")):
                    f.unlink(missing_ok=True)
            except OSError:
                pass
        dirs = [d for d in folder.rglob("*") if d.is_dir()]
        for d in sorted(dirs, key=lambda x: len(x.parts), reverse=True):
            try:
                d.rmdir()
            except OSError:
                pass
        # 临时件删完后目录已空 -> 连目录一起删（“文件和文件夹都清掉”）
        try:
            if not any(f.is_file() for f in folder.rglob("*")):
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass

    def _cleanup_cancelled(self):
        if not self._cancel_cleanup_pending:
            return
        self._cancel_cleanup_pending = False
        self._cleanup_active = False
        started = self._op_started - 3
        for path, existed in self._op_cleanup_targets:
            try:
                if not path.exists():
                    continue
                if path.is_file():
                    if path.stat().st_mtime >= started:
                        path.unlink(missing_ok=True)
                    continue
                if not existed:
                    shutil.rmtree(path, ignore_errors=True)
                    continue
                if path.name.lower() == "terminal":
                    for child in path.iterdir():
                        try:
                            if child.is_dir() and child.stat().st_mtime >= started:
                                shutil.rmtree(child, ignore_errors=True)
                        except OSError:
                            pass
                for f in path.rglob("*"):
                    try:
                        if not f.is_file():
                            continue
                        name = f.name.lower()
                        if name.endswith(".part") or name.endswith(".part.json"):
                            f.unlink(missing_ok=True)
                        elif f.suffix.lower() in (".gguf", ".strata", ".tmp") and f.stat().st_mtime >= started:
                            f.unlink(missing_ok=True)
                    except OSError:
                        pass
            except OSError:
                pass
        for base in self._op_cleanup_scan:
            try:
                if not base.is_dir():
                    continue
                if base.name == self.strata_dir.name and base == self.strata_dir:
                    for cfg in base.glob("strata-*.json"):
                        if cfg.stat().st_mtime >= started:
                            cfg.unlink(missing_ok=True)
                    continue
                for child in base.iterdir():
                    if child.stat().st_mtime >= started:
                        if child.is_dir():
                            shutil.rmtree(child, ignore_errors=True)
                        else:
                            child.unlink(missing_ok=True)
            except OSError:
                pass

    def _pause_operation(self):
        if self._paused and not self.busy and self._restart:
            self._resume_operation()
            return
        if not self.busy or self._pause_requested:
            return
        self._pause_requested = True
        self.status_var.set("正在暂停…")
        self.status_dot.configure(text_color=self.c["yellow"])
        if self._op_cancel:
            self._op_cancel.set()
        proc = getattr(self, "_op_proc", None)
        if proc is not None:
            try:
                kill_tree(proc.pid)
            except Exception:
                pass
        folder = getattr(self, "_op_model_folder", None) or getattr(self, "last_model_folder", None)
        if folder:
            self._mark_paused(folder)

    def _resume_operation(self):
        if not self._paused or not self._restart:
            return
        kind, *args = self._restart
        self._paused = False
        self._pause_requested = False
        for name in ("model_pause_btn", "third_pause_btn"):
            w = getattr(self, name, None)
            if w is not None:
                w.configure(text="暂停")
        self._set_busy(True, "继续下载…")
        if kind == "official":
            threading.Thread(target=self._official_model_worker, args=tuple(args), daemon=True).start()
        elif kind == "official_direct":
            threading.Thread(target=self._direct_official_worker, args=tuple(args), daemon=True).start()
        elif kind == "third":
            threading.Thread(target=self._third_party_worker, args=tuple(args), daemon=True).start()
        elif kind == "engine_repo":
            threading.Thread(target=self._download_engine_worker, args=tuple(args), daemon=True).start()

    def _reset_pause_ui(self):
        self._paused = False
        self._pause_requested = False
        self._paused_kind = None
        self._restart = None
        for name in ("model_pause_btn", "third_pause_btn"):
            w = getattr(self, name, None)
            if w is not None:
                w.configure(text="暂停", state="disabled")

    def _pbar_for(self, which: str):
        return getattr(self, {"engine": "engine_pbar", "third": "third_pbar",
                              "model": "model_pbar"}.get(which, "model_pbar"), None)

    def _set_pbar(self, which: str, value: float, text: str | None = None):
        if getattr(self, "_suppress_progress", False) and which in ("model", "third") and value < 0.999:
            return
        bar = self._pbar_for(which)
        if bar is not None:
            try:
                bar.stop()
                bar.set(max(0.0, min(1.0, value)))
            except Exception:
                pass
        if text:
            if which == "engine":
                self.engine_status_text = text
                self._update_engine_labels()
            elif which == "third":
                self.third_status_text = text
                self._update_model_status()
            else:
                self.model_status_text = text
                self._update_model_status()

    def _reset_components_dir(self):
        target = default_components_ui_dir()
        self.engine_install_dir_var.set(str(target))
        self.components_dir = target
        self.settings["components_dir"] = str(target)
        save_settings(self.settings)
        threading.Thread(target=self._engine_probe_worker, daemon=True).start()

    def _sync_component_dir_from_ui(self):
        comp = (self.engine_install_dir_var.get() or "").strip()
        if comp:
            self.components_dir = Path(comp)

    def _pick_engine_package(self):
        if self.busy:
            return
        self._sync_component_dir_from_ui()
        p = filedialog.askopenfilename(
            title="选择官方引擎包（.zip / .tar.gz / .tar.xz）",
            initialdir=str(self.strata_dir),
            filetypes=[("官方引擎包", "*.zip *.tar.gz *.tar.xz"), ("所有文件", "*.*")])
        if not p:
            return
        self._install_engine_package(Path(p))

    def _install_engine_package(self, path: Path):
        self._sync_component_dir_from_ui()
        comp = (self.engine_install_dir_var.get() or "").strip()
        if not comp:
            messagebox.showerror("错误", "请先选择引擎安装目录。")
            return
        if self._python_exe() is None or not self._strata_py().is_file():
            messagebox.showerror("错误", "请先安装 Strata Terminal，或把「Strata 程序目录」指定到已有安装。\n"
                                       "引擎安装需要 Strata 提供的 components 命令。")
            return
        try:
            Path(comp).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("错误", f"无法创建安装目录：{exc}")
            return
        self._set_busy(True, f"正在安装官方引擎包：{path.name}")
        threading.Thread(target=self._install_engine_package_worker, args=(path, comp), daemon=True).start()

    def _install_engine_package_worker(self, path: Path, comp: str):
        cancel = threading.Event()
        self._op_cancel = cancel
        python = self._python_exe()
        cmd = [str(python), str(self._strata_py()), "components", "install-file", str(path),
               "--components-dir", comp, "--output", "jsonl"]
        self.log_q.put(f"\n=== 安装官方引擎包：{path.name} → {comp} ===\n")
        try:
            code = stream_cmd(cmd, self.strata_dir, on_line=lambda s: self.log_q.put(s), env=self._cli_env(),
                              timeout=1800, cancel=cancel,
                              on_proc=lambda p: setattr(self, "_op_proc", p))
            if cancel.is_set():
                self.log_q.put(("engine_status", "引擎包安装已取消"))
                return
            if code == 0:
                self.settings["components_dir"] = comp
                self.components_dir = Path(comp)
                save_settings(self.settings)
                self.log_q.put(("engine_status", f"引擎安装完成：{comp}"))
                self._engine_probe_worker()
            else:
                self.log_q.put(("engine_status", f"引擎安装失败（退出码 {code}）"))
        finally:
            self._op_proc = None
            self._op_cancel = None
            self.log_q.put(("busy", False))

    @staticmethod
    def _clean_downloads(keep_partial: bool = False):
        d = RUN_DIR / "downloads"
        if not d.is_dir():
            return
        for f in list(d.iterdir()):
            if keep_partial and (f.name.endswith(".part") or f.name.endswith(".part.json")):
                continue
            try:
                if f.is_dir():
                    shutil.rmtree(f, ignore_errors=True)
                else:
                    f.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            if not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass

    def _clean_cancelled_update_artifacts(self, comp_dir=None):
        """取消更新时清掉本次下载缓存和空目录；暂停时不要调用。"""
        comp = Path(comp_dir or self.components_dir)
        partial = comp / ".updates" / "partial"
        if partial.is_dir():
            for child in list(partial.iterdir()):
                try:
                    if child.is_dir():
                        shutil.rmtree(child, ignore_errors=True)
                    else:
                        child.unlink(missing_ok=True)
                except OSError:
                    pass
        # 只删空目录：不碰已安装的 engine/control/version
        for base in (comp / "shapes", comp / "engine", comp / "control"):
            if not base.is_dir():
                continue
            try:
                dirs = sorted([p for p in base.rglob("*") if p.is_dir()], key=lambda p: len(p.parts), reverse=True)
            except OSError:
                continue
            for d in dirs:
                try:
                    d.rmdir()          # 非空会抛 OSError，正好保留已安装内容
                except OSError:
                    pass
        for lock in (comp / ".updates" / "update.lock",):
            try:
                if lock.is_file() and lock.stat().st_size == 0:
                    lock.unlink(missing_ok=True)
            except OSError:
                pass

    def _detect_terminal(self, root: Path) -> Path | None:
        terminal = Path(root) / "terminal"
        cur = terminal / "current"
        if (cur / "strata.py").is_file():
            return cur
        try:
            cands = [d for d in terminal.iterdir() if d.is_dir() and (d / "strata.py").is_file()]
        except OSError:
            return None
        if not cands:
            return None
        cands.sort(key=lambda d: d.stat().st_mtime, reverse=True)
        return cands[0]

    def _adopt_strata_dir(self, path: Path):
        p = Path(path)
        self.strata_dir = p
        self.settings["strata_dir"] = str(p)
        save_settings(self.settings)
        self.log_q.put(("strata_adopted", str(p)))

    def _pick_strata_archive(self):
        if self.busy:
            return
        path_text = filedialog.askopenfilename(
            title="选择 Strata Terminal 安装包（官方 zip）",
            filetypes=[("Strata Terminal 安装包", "*.zip"), ("所有文件", "*.*")])
        if not path_text:
            return
        path = Path(path_text)
        if path.suffix.lower() != ".zip":
            messagebox.showerror("格式不支持", "Strata Terminal 安装包应为官方 .zip 文件。")
            return
        root = Path((self.strata_root_var.get() or "").strip()
                    or default_strata_root_dir())
        if not messagebox.askyesno(
                "确认安装 Strata",
                f"将从本地安装包安装 Strata Terminal：\n\n{path}\n\n"
                f"安装到：{root}\\terminal\n\n"
                f"安装后会自动填入「Strata 程序目录」。继续吗？"):
            return
        self._start_cleanup_tracking([root / "terminal"], [])
        self._set_busy(True, "正在解压安装 Strata Terminal…")
        self.engine_status_text = "正在安装 Strata Terminal…"
        self._update_engine_labels()
        if hasattr(self, "engine_pbar"):
            self.engine_pbar.stop(); self.engine_pbar.set(0)
        threading.Thread(target=self._strata_archive_worker, args=(path, root), daemon=True).start()

    def _strata_archive_worker(self, archive: Path, root: Path):
        cancel = threading.Event()
        self._op_cancel = cancel
        target = Path(root) / "terminal" / f"manual-{time.strftime('%Y%m%d-%H%M%S')}"
        try:
            with zipfile.ZipFile(archive) as z:
                names = [n.replace("\\", "/") for n in z.namelist()]
                prefix = ""
                if "bin/strata.cmd" not in names:
                    for n in names:
                        if n.endswith("/bin/strata.cmd"):
                            prefix = n[: -len("bin/strata.cmd")]
                            break
                required = [prefix + "bin/strata.cmd", prefix + "strata.py",
                            prefix + "setup.py", prefix + "python/python.exe"]
                missing = [r for r in required if r not in names]
                if missing:
                    raise RuntimeError(
                        "安装包不完整，缺少：" + "、".join(missing) +
                        "\n请使用官方 Terminal zip（含 bin/strata.cmd、python/python.exe、strata.py）。")
                target.parent.mkdir(parents=True, exist_ok=True)
                files = [n for n in z.namelist() if n.replace("\\", "/").startswith(prefix) and not n.endswith("/")]
                total = max(1, sum(z.getinfo(n).file_size for n in files))
                done = 0
                for i, n in enumerate(files, 1):
                    if cancel.is_set():
                        raise DownloadCancelled("cancelled")
                    rel = n.replace("\\", "/")[len(prefix):]
                    if not rel:
                        continue
                    dest = target / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(n) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out, 1024 * 1024)
                    done += z.getinfo(n).file_size
                    pct = min(0.98, done / total)
                    self.log_q.put(("progress", "engine", pct,
                                    f"解压 Strata：{i}/{len(files)} 个文件"))
            self._adopt_strata_dir(target)
            self.log_q.put(("progress", "engine", 1.0, "Strata Terminal 安装完成"))
            self.log_q.put(("engine_status", f"Strata 安装完成：{target}"))
            self.log_q.put(("msg", "安装完成",
                            f"Strata Terminal 已安装到：\n{target}\n\n"
                            f"程序目录已自动填入。现在可以安装引擎、下载模型并启动。"))
        except DownloadCancelled:
            shutil.rmtree(target, ignore_errors=True)
            self.log_q.put(("progress", "engine", 0.0, "已取消"))
            self.log_q.put(("engine_status", "Strata 安装已取消"))
        except Exception as exc:
            shutil.rmtree(target, ignore_errors=True)
            self.log_q.put(("progress", "engine", 0.0, "安装失败"))
            self.log_q.put(("engine_status", f"Strata 安装失败：{exc}"))
            self.log_q.put(f"[错误] {exc}\n")
        finally:
            self._op_proc = None
            self._op_cancel = None
            self.log_q.put(("busy", False))

    def _download_strata_installer(self):
        if self.busy:
            return
        root = Path((self.strata_root_var.get() or "").strip()
                    or default_strata_root_dir())
        if not messagebox.askyesno(
                "从官方仓库安装 Strata",
                f"将从 GitHub 官方 Releases 下载 install.ps1，并安装最新 Terminal 到：\n\n{root}\n\n"
                f"安装器会校验签名，安装后自动填入程序目录。需要能访问 github.com。继续吗？"):
            return
        self._start_cleanup_tracking([root / "terminal"], [])
        self._set_busy(True, "正在下载官方 Strata 安装器…")
        self.engine_status_text = "正在下载官方 Strata 安装器…"
        self._update_engine_labels()
        if hasattr(self, "engine_pbar"):
            self.engine_pbar.stop(); self.engine_pbar.set(0)
        threading.Thread(target=self._strata_installer_worker, args=(root,), daemon=True).start()

    def _strata_installer_worker(self, root: Path):
        cancel = threading.Event()
        self._op_cancel = cancel
        try:
            work = RUN_DIR / "downloads"
            work.mkdir(parents=True, exist_ok=True)
            script = work / "install.ps1"
            self.log_q.put("\n=== 官方 Strata Terminal 安装 ===\n")
            self.log_q.put(f"安装根目录：{root}\n")
            self.log_q.put("下载：https://github.com/Niko1221/Strata/releases/latest/download/install.ps1\n")

            def prog(done, total):
                pct = (done / total) * 0.2 if total else 0.05
                self.log_q.put(("progress", "engine", min(0.2, pct),
                                f"下载安装器：{human_size(done)} / {human_size(total)}"))

            concurrent_download("https://github.com/Niko1221/Strata/releases/latest/download/install.ps1",
                                script, progress=prog, cancel=cancel, segments=1, retries=2)
            if cancel.is_set():
                raise DownloadCancelled("cancelled")
            env = dict(os.environ)
            env["STRATA_DATA_DIR"] = str(root)
            env["STRATA_NO_PATH"] = "1"
            env["PYTHONUTF8"] = "1"
            ps = Path(os.environ.get("SystemRoot", r"C:/Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / ("power" + "shell.exe")
            cmd = [str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
            pct = {"v": 0.2}

            def on_line(line: str):
                self.log_q.put(line)
                if line.strip():
                    pct["v"] = min(0.9, pct["v"] + 0.02)
                    self.log_q.put(("progress", "engine", pct["v"], line.strip()[:160]))

            code = stream_cmd(cmd, RUN_DIR, on_line=on_line, env=env, cancel=cancel, timeout=3600,
                              on_proc=lambda p: setattr(self, "_op_proc", p))
            if cancel.is_set():
                raise DownloadCancelled("cancelled")
            if code != 0:
                self.log_q.put(("progress", "engine", 0.0, "官方安装器失败"))
                self.log_q.put(("engine_status", f"官方 Strata 安装器失败（退出码 {code}），详见日志"))
                return
            found = self._detect_terminal(root)
            if not found:
                self.log_q.put(("engine_status", "安装器结束，但未找到 terminal\\current，请检查安装根目录"))
                return
            self._adopt_strata_dir(found)
            self.log_q.put(("progress", "engine", 1.0, "Strata Terminal 安装完成"))
            self.log_q.put(("engine_status", f"Strata 安装完成：{found}"))
            self.log_q.put(("msg", "安装完成",
                            f"Strata Terminal 已安装到：\n{found}\n\n"
                            f"现在可以安装引擎、下载模型并启动。"))
        except DownloadCancelled:
            for inc in (Path(root) / "terminal").glob("*.incoming"):
                shutil.rmtree(inc, ignore_errors=True)
            self.log_q.put(("progress", "engine", 0.0, "已取消"))
            self.log_q.put(("engine_status", "Strata 安装已取消"))
        except Exception as exc:
            self.log_q.put(("progress", "engine", 0.0, "安装失败"))
            self.log_q.put(("engine_status", f"Strata 安装失败：{exc}"))
            self.log_q.put(f"[错误] {exc}\n")
        finally:
            self._op_proc = None
            self._op_cancel = None
            self._clean_downloads()
            self.log_q.put(("busy", False))

    def _download_engine_from_repo(self):
        if self.busy:
            return
        if self._python_exe() is None or not self._strata_py().is_file():
            messagebox.showerror("错误", "请先安装 Strata Terminal，或指定已有程序目录。\n"
                                       "下载安装引擎需要 Strata 提供的 components 命令。")
            return
        self._sync_component_dir_from_ui()
        comp = (self.engine_install_dir_var.get() or "").strip()
        if not comp:
            messagebox.showerror("错误", "请先选择引擎安装目录。")
            return
        if not messagebox.askyesno(
                "确认", "将从官方 GitHub 仓库读取签名 feed，下载与本机匹配的引擎包，\n"
                        "并用官方 `strata components install-file` 安装到：\n" + comp + "\n\n继续吗？"):
            return
        choice = self.engine_dl_choice.get() if hasattr(self, "engine_dl_choice") else ""
        if "主引擎" in choice:
            key = "main"
        elif "hy4" in choice.lower():
            key = "hy4"
        elif "dsv41" in choice.lower() or "deepseek" in choice.lower():
            key = "dsv41"
        else:
            key = "q4_lite"
        self._set_busy(True, "正在读取官方引擎清单…")
        self._restart = ("engine_repo", comp, key)
        threading.Thread(target=self._download_engine_worker, args=(comp, key), daemon=True).start()

    def _download_engine_worker(self, comp: str, key="q4_lite"):
        if key is True:
            key = "main"
        elif key is False:
            key = "q4_lite"
        main_only = key == "main"
        cancel = threading.Event()
        self._op_cancel = cancel
        try:
            feed = self._fetch_feed()

            def packages(node):
                if isinstance(node, dict):
                    return node.get("packages") or []
                return node if isinstance(node, list) else []

            entries = packages(feed.get("engine"))
            shapes = packages(feed.get("shape_engines"))
            env = self._effective_gpu_env()
            backend = env.get("backend") or "cuda"
            variant = env.get("variant") or ""
            self.log_q.put(f"显卡环境：{env.get('name') or '未知'} -> backend={backend} variant={variant or '默认'}\n")
            shape = ((self.engine_reported.get("family") or "").replace("shape:", "")) or "q4_lite"
            picks = []
            shape_labels = {"q4_lite": "q4_lite（Qwen4 专用）", "hy4": "hy4（Hy4.1-Flash 专用）", "dsv41": "dsv41（DeepSeek-V4.1 专用）"}
            if main_only:
                main = self._pick_feed_entry_for_env(entries, env)
                if main:
                    picks.append(("主引擎", main))
            else:
                shp = self._pick_feed_entry_for_env([e for e in shapes if e.get("shape") == key], env)
                if shp:
                    picks.append((shape_labels.get(key, key), shp))
            if not picks:
                self.log_q.put(("engine_status",
                                "官方 feed 中没有匹配的%s引擎包，已停止。" %
                                ("主引擎" if main_only else shape_labels.get(key, key))))
                return
            if not picks:
                self.log_q.put(("engine_status", "官方 feed 中没有与本机匹配的引擎包，已停止。"))
                return
            total = sum(int(p[1].get("size") or 0) for p in picks)
            done_bytes = 0
            self.log_q.put(f"\n=== 官方引擎下载（{len(picks)} 个包，共 {human_size(total)}）===\n")
            for label, entry in picks:
                if cancel.is_set():
                    if self._pause_requested:
                        self._paused = True
                        self.log_q.put(("paused", "engine_repo"))
                        self.log_q.put(("engine_status", "引擎下载已暂停"))
                    else:
                        self._restart = None
                        self._clean_cancelled_update_artifacts(comp)
                        self._clean_downloads()
                        self.log_q.put("[下载已取消]\n")
                        self.log_q.put(("engine_status", "引擎下载已取消，已清除本次下载缓存"))
                    return
                url = entry.get("url") or ""
                if url and not url.startswith(("http://", "https://")):
                    # feed 里的 shape 包常用相对文件名，必须以 feed URL 为 base 解析；
                    # 否则 urlopen 会报 unknown url type: strata-q4-lite-...tar.gz
                    url = urllib.parse.urljoin(OFFICIAL_FEED, url)
                self.log_q.put(f"[{label}] 官方地址：{url}\n")
                dest = RUN_DIR / "downloads" / Path(urllib.parse.urlparse(url).path).name
                base_done = done_bytes

                def progress(done, tot, _bd=base_done):
                    if tot:
                        overall = (_bd + done) / total if total else done / tot
                    else:
                        overall = 0
                    self.log_q.put(("progress", "engine", overall,
                                    f"下载{label} {human_size(_bd + done)} / {human_size(total)}"))

                concurrent_download(url, dest, progress=progress, cancel=cancel, segments=4, retries=3,
                                    sha256=entry.get("sha256") or None)
                done_bytes += int(entry.get("size") or dest.stat().st_size)
                self.log_q.put(f"[{label}] 下载完成：{dest}\n正在安装…\n")
                code = stream_cmd(
                    [str(self._python_exe()), str(self._strata_py()), "components", "install-file", str(dest),
                     "--components-dir", comp, "--output", "jsonl"],
                    self.strata_dir, on_line=lambda s: self.log_q.put(s), env=self._cli_env(), timeout=1800,
                    cancel=cancel)
                if cancel.is_set():
                    if self._pause_requested:
                        self._paused = True
                        self.log_q.put(("paused", "engine_repo"))
                        self.log_q.put(("engine_status", "引擎安装已暂停"))
                    else:
                        self._restart = None
                        self._clean_cancelled_update_artifacts(comp)
                        self._clean_downloads()
                        self.log_q.put(("engine_status", "引擎安装已取消，已清除本次下载缓存"))
                    return
                if code != 0:
                    self.log_q.put(("engine_status", f"{label} 安装失败（退出码 {code}）"))
                    return
            self.settings["components_dir"] = comp
            self.components_dir = Path(comp)
            save_settings(self.settings)
            self.log_q.put(("engine_status", f"官方引擎安装完成：{comp}"))
            self.log_q.put(("progress", "engine", 1.0, "引擎安装完成"))
            self._engine_probe_worker()
            self._engine_check_worker(manual=True)
        except DownloadCancelled:
            if self._pause_requested:
                self._paused = True
                self.log_q.put(("paused", "engine_repo"))
                self.log_q.put(("engine_status", "引擎下载已暂停"))
            else:
                self._restart = None
                self._clean_cancelled_update_artifacts(comp)
                self._clean_downloads()
                self.log_q.put(("engine_status", "引擎下载已取消，已清除本次下载缓存"))
        except Exception as exc:
            self.log_q.put(("engine_status", f"引擎下载/安装失败：{exc}"))
            self.log_q.put(f"[错误] {exc}\n")
        finally:
            if not self._paused:
                self._op_cancel = None
                self._restart = None
                self._clean_downloads()
            self.log_q.put(("busy", False))

    def _fetch_feed(self) -> dict:
        last = None
        for attempt in range(4):
            try:
                req = urllib.request.Request(OFFICIAL_FEED, headers={"User-Agent": "StrataDeck/2.2.0"})
                with urllib.request.urlopen(req, timeout=45) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except Exception as exc:
                last = exc
                if attempt < 3:
                    self.log_q.put(f"读取官方 feed 失败：{exc}，正在重连（{attempt + 1}/3）…\n")
                    time.sleep(min(3 * (attempt + 1), 10))
        raise RuntimeError(f"官方 feed 连接失败：{last}")

    @staticmethod
    def _pick_feed_entry(entries: list, backend: str, variant: str) -> dict | None:
        row = [e for e in entries if str(e.get("platform", "")).startswith("windows-x86_64")]
        if not row:
            return None
        same = [e for e in row if e.get("backend") == backend]
        if same:
            row = same
        # 同一版本常有 cuda12 / cuda13 两个包；优先 cuda13（本机 driver 580+ / sm_120），
        # 不能因为旧 installed 的 variant 是 cuda12 就继续选 cuda12。
        wanted = "cuda13" if any(e.get("variant") == "cuda13" for e in row) else (variant or "")
        v = [e for e in row if e.get("variant") == wanted]
        if v:
            row = v
        elif variant:
            v = [e for e in row if e.get("variant") == variant]
            if v:
                row = v
        else:
            for pref in ("cuda13", "cuda12"):
                v = [e for e in row if e.get("variant") == pref]
                if v:
                    row = v
                    break
        row.sort(key=lambda e: version_key(e.get("version", "0")), reverse=True)
        return row[0] if row else None

    def _pick_feed_entry_for_env(self, entries: list, env: dict) -> dict | None:
        """2.0.1：按 detect_gpu_env() 的实测环境选包——NVIDIA 按驱动选 cuda13/cuda12，
        AMD -> hip，Intel -> sycl；与 _pick_feed_entry 不同，不强制偏向 cuda13。"""
        backend = (env or {}).get("backend") or "cuda"
        variant = (env or {}).get("variant") or ""
        row = [e for e in entries if str(e.get("platform", "")).startswith("windows-x86_64")]
        if not row:
            return None
        same = [e for e in row if e.get("backend") == backend]
        if same:
            row = same
        if variant:
            v = [e for e in row if e.get("variant") == variant]
            if v:
                row = v
        elif backend == "cuda":
            for pref in ("cuda13", "cuda12"):
                v = [e for e in row if e.get("variant") == pref]
                if v:
                    row = v
                    break
        row.sort(key=lambda e: version_key(e.get("version", "0")), reverse=True)
        return row[0] if row else None

    def _effective_gpu_env(self, refresh: bool = False) -> dict:
        """实测显卡环境优先；检测不出（vendor 为空）回落到已装引擎上报的 backend/variant。"""
        env = None
        if not refresh:
            env = getattr(self, "_gpu_env_cache", None)
        if env is None:
            env = detect_gpu_env()
            self._gpu_env_cache = env
        if not env.get("vendor"):
            rep_backend = self.engine_reported.get("backend")
            rep_variant = self.engine_reported.get("variant")
            if rep_backend:
                env = dict(env, backend=rep_backend, variant=rep_variant or "")
        return env

    # ========================================================================
    # 模型：官方 / 第三方下载与安装
    # ========================================================================
    def _current_model_type(self) -> dict:
        name = self.model_type_var.get()
        return next((m for m in MODEL_TYPES if m["name"] == name), MODEL_TYPES[-1])

    def _current_version_meta(self) -> dict:
        disp = self.version_var.get()
        meta = self._version_meta.get(disp)
        if meta:
            return meta
        mt = self._current_model_type()
        ver, fam, mem, note, size = mt["versions"][0]
        return {"model": ver, "family": fam, "mem": mem, "note": note, "size": size, "model_type": mt["name"]}

    def _official_folder(self, model_type: str, meta: dict) -> Path:
        root = Path(self.models_root_var.get().strip() or self.models_root)
        fam = meta.get("family")
        if fam in ("hy4-flash", "deepseek41"):
            # 官方 setup 把 Hy4.1 / DeepSeek 的文件放在 <models-dir>/<family>/
            return root / fam
        if model_type == "Qwen3.8-Flash-Next":
            # 官方 run_tag：主引擎模型目录是 <tag><model>，这两个 UD 构建来自 Unsloth（tag=unsloth-）
            return root / f"unsloth-{self._safe(meta['model'])}"
        if model_type == "Qwen3.6-35B-A3B":
            return root / f"qwen36-{self._safe(meta['model'])}"
        return root / self._safe(model_type).replace(" ", "_") / self._safe(meta["model"])

    def _scan_download_dirs(self):
        dirs = []
        root = Path(self.models_root_var.get().strip() or self.models_root)
        try:
            for p in root.iterdir():
                if not p.is_dir():
                    continue
                dirs.append((p.name.lower(), p))
                try:
                    for c in p.iterdir():
                        if c.is_dir():
                            dirs.append((c.name.lower(), c))
                except OSError:
                    pass
        except OSError:
            pass
        self._download_snapshot = dirs

    @staticmethod
    def _dir_has_model(d: Path) -> bool:
        try:
            if any(d.glob("*.gguf")) or any(d.glob("*.strata")):
                return True
            for c in d.iterdir():
                if c.is_dir() and (any(c.glob("*.gguf")) or any(c.glob("*.strata"))):
                    return True
        except OSError:
            pass
        return False

    def _profile_has_model_files(self, profile: dict) -> bool:
        """只有 pack/native 实际存在才算已安装；配置文件名/模板不算。"""
        paths = profile.get("paths") or {}
        pack = Path(str(paths.get("pack") or ""))
        native = Path(str(paths.get("native") or ""))
        if profile_family(profile) != "qwen4":
            # Hy4.1 / DeepSeek：主权重（或 pack 目录）存在即视为已安装
            try:
                if native and native.is_file():
                    return True
                if pack and pack.is_dir() and any(pack.iterdir()):
                    return True
            except OSError:
                pass
            return False
        if not pack.is_dir():
            return False
        if not (pack / "index.txt").is_file() or not (pack / "dense.bin").is_file():
            return False
        if not native.is_file():
            return False
        return True

    def _version_installed(self, meta: dict) -> bool:
        model = meta["model"].lower()
        tag = FAMILY_TAGS.get(meta["family"], "")
        # 主引擎 Qwen3.8-Flash-Next 的 Unsloth UD 构建官方 run_tag 是 unsloth-<版本>，
        # 配置文件不含 "qwen-"；补上对应标签，修「已安装」识别不到的问题。
        tags = [tag] if tag else []
        if meta["family"] == "qwen":
            tags += ["unsloth-", "qwen3.8", "flash-next"]
        model_variants = {model, model.replace("-", "_")}
        for p in self.profiles:
            if not self._profile_has_model_files(p):
                continue
            cfg_name = Path(str(p.get("config") or "")).name.lower()
            if cfg_name:
                if tags and not any(t and t in cfg_name for t in tags):
                    continue
                if any(v in cfg_name for v in model_variants):
                    return True
            elif model in str(p.get("name", "")).lower():
                return True
        # 不能扫 strata_dir 下的模板 json，它们不代表模型文件存在
        return False

    @staticmethod
    def _norm_dir_name(s: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", str(s).lower())

    def _version_downloaded(self, meta: dict) -> bool:
        """只有当前模型类型自己的官方目录（或同名子目录）里真有模型文件才算已下载。
        修复：以前只按版本名子串匹配，Qwen4 的 UD-IQ4_XS 目录会让 Qwen3.8-Flash-Next / UD-IQ4_XS 误报已下载。"""
        mt = self._current_model_type()["name"]
        folder = self._official_folder(mt, meta)
        if folder.is_dir() and self._dir_has_model(folder):
            return True
        want_norm = self._norm_dir_name(folder.name)
        want_parent = self._norm_dir_name(folder.parent.name)
        for _name, d in self._download_snapshot:
            if not self._dir_has_model(d):
                continue
            if self._norm_dir_name(d.name) == want_norm:
                return True
            if (self._norm_dir_name(d.parent.name) == want_parent
                    and self._norm_dir_name(d.name) == want_norm):
                return True
        return False

    def _version_state(self, meta: dict) -> str:
        if self._version_installed(meta):
            return "已安装"
        if self._version_downloaded(meta):
            return "已下载"
        return ""

    def _rebuild_versions(self, reset: bool = False):
        if not hasattr(self, "version_cb"):
            return
        self._scan_download_dirs()
        mt = self._current_model_type()
        current = self.version_var.get()
        values, mapping = [], {}
        for ver, fam, mem, note, size in mt["versions"]:
            meta = {"model": ver, "family": fam, "mem": mem, "note": note, "size": size,
                    "model_type": mt["name"]}
            state = self._version_state(meta)
            disp = f"{ver} · {size}" + (f" · {state}" if state else "")
            values.append(disp)
            mapping[disp] = meta
        self._version_meta = mapping
        self.version_cb.configure(values=values)
        cur_raw = current.split(" · ")[0].strip() if current else ""
        if not reset and current in values:
            pick = current
        else:
            cur_ver = self._current_version_meta().get("model") if current in mapping else cur_raw
            match = [v for v in values if mapping[v].get("model") == cur_ver]
            installed = [v for v in values if "已安装" in v]
            downloaded = [v for v in values if "已下载" in v]
            pick = (match or installed or downloaded or values)[0]
        self.version_var.set(pick)
        self.version_cb.set(pick)
        self._on_version_change()

    def _on_version_change(self):
        meta = self._current_version_meta()
        state = self._version_state(meta)
        folder = self._official_folder(meta["model_type"], meta)
        if hasattr(self, "model_info_lb"):
            self.model_info_lb.configure(text=f"{meta['mem']} · {meta['note']} · 保存到 {folder}")
        if hasattr(self, "version_tag_lb"):
            self.version_tag_lb.configure(text=state, text_color=self.c["green"] if state else self.c["muted"])
        self._update_model_status()

    def _update_model_status(self):
        if hasattr(self, "model_status_lb"):
            self.model_status_lb.configure(text=self.model_status_text)
        if hasattr(self, "third_status_lb"):
            self.third_status_lb.configure(text=getattr(self, "third_status_text", ""))

    def _download_official_model(self):
        self._run_official_setup("download")

    def _install_selected_model(self):
        if self.busy:
            return
        meta = self._current_version_meta()
        mt = self._current_model_type()["name"]
        if not self._engine_ready_for_family(meta["family"]):
            messagebox.showerror(
                "无法安装",
                "无法安装：请先安装引擎，或者使用第三方模型下载。\n\n"
                f"当前模型需要：{self._engine_label_for_family(meta['family'])}\n"
                "可先在「引擎下载」页安装对应引擎，或改用「下载官方模型」只下载文件。")
            return
        state = self._version_state(meta)
        folder = self._official_folder(mt, meta)
        extra = ("该版本已安装，将继续执行官方安装流程（可用于修复/更新配置）。" if state == "已安装"
                 else "该版本已在下载目录中，安装会校验并准备文件。" if state == "已下载"
                 else "本地尚未下载，安装时会先下载所需文件。")
        ok = messagebox.askyesno(
            "确认安装模型",
            f"确认安装以下模型版本？\n\n"
            f"模型：{mt}\n"
            f"版本：{meta['model']}\n"
            f"推理家族：{meta['family']}\n"
            f"内存需求：{meta['mem']}\n"
            f"保存位置：{folder}\n\n"
            f"{extra}\n\n"
            f"点击「是」后开始调用 Strata 官方安装流程。")
        if not ok:
            return
        self._run_official_setup("install")

    def _quick_feed_reachable(self, timeout: float = 8) -> tuple[bool, str]:
        try:
            req = urllib.request.Request("https://github.com/Niko1221/Strata/releases/latest",
                                         method="HEAD", headers={"User-Agent": "StrataDeck/2.2.0"})
            with urllib.request.urlopen(req, timeout=timeout):
                return True, ""
        except Exception as exc:
            return False, str(exc) or exc.__class__.__name__

    def _shape_engine_ready(self, family: str) -> bool:
        shape = SHAPE_BY_FAMILY.get(family)
        if not shape:
            return True
        base = Path(self.components_dir) / "shapes" / shape / "engine"
        try:
            return base.is_dir() and any(d.is_dir() for d in base.iterdir())
        except OSError:
            return False

    def _shape_engine_version(self, shape: str) -> str:
        base = Path(self.components_dir) / "shapes" / shape / "engine"
        try:
            names = [d.name for d in base.iterdir() if d.is_dir()]
        except OSError:
            return ""
        if not names:
            return ""
        names.sort(key=version_key, reverse=True)
        return names[0].split("-")[0]

    def _q4_lite_version(self) -> str:
        return self._shape_engine_version("q4_lite")

    def _control_installed(self) -> bool:
        base = Path(self.components_dir) / "control"
        try:
            return base.is_dir() and any(d.is_dir() for d in base.iterdir())
        except OSError:
            return False

    def _main_engine_version(self) -> str:
        base = Path(self.components_dir) / "engine"
        try:
            names = [d.name for d in base.iterdir() if d.is_dir()]
        except OSError:
            return ""
        if not names:
            return ""
        names.sort(key=version_key, reverse=True)
        return names[0].split("-")[0]

    def _main_engine_ready(self) -> bool:
        folder = Path(self.components_dir) / "engine"
        try:
            return folder.is_dir() and any(
                (d / "strata.exe").is_file() for d in folder.iterdir() if d.is_dir())
        except OSError:
            return False

    @staticmethod
    def _engine_label_for_family(family: str) -> str:
        if family == "qwen4-35b-a3b":
            return "q4_lite（Qwen4 专用）"
        if family == "hy4-flash":
            return "hy4（Hy4.1-Flash 专用）"
        if family == "deepseek41":
            return "dsv41（DeepSeek-V4.1 专用）"
        if family in ("qwen", "qwen36"):
            return "主引擎（Qwen3.8/3.6）"
        return "对应引擎"

    def _engine_ready_for_family(self, family: str) -> bool:
        if family == "qwen4-35b-a3b":
            return self._shape_engine_ready(family)
        if family in ("qwen", "qwen36"):
            return self._main_engine_ready()
        if family in SHAPE_BY_FAMILY:
            return self._shape_engine_ready(family)
        return True

    def _run_official_setup(self, mode: str):
        if self.busy:
            return
        python = self._python_exe()
        if python is None or not self._setup_py().is_file():
            messagebox.showerror("错误", "未找到 Strata 官方安装脚本（setup.py 与 Python 环境）。\n"
                                       "请先安装 Strata Terminal，或指定已有程序目录。")
            return
        meta = self._current_version_meta()
        mt = self._current_model_type()["name"]
        root = Path(self.models_root_var.get().strip() or self.models_root)
        if not root:
            messagebox.showerror("错误", "请选择模型保存文件夹。")
            return
        folder = self._official_folder(mt, meta)
        self._op_model_folder = folder
        self._start_cleanup_tracking([folder], [root / "packs", self.strata_dir])
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("错误", f"无法创建模型保存文件夹：{exc}")
            return
        if mode == "install" and not self._engine_ready_for_family(meta["family"]):
            messagebox.showerror(
                "无法安装",
                "无法安装：请先安装引擎，或者使用第三方模型下载。\n\n"
                f"当前模型需要：{self._engine_label_for_family(meta['family'])}")
            return
        source = dict(MODEL_SOURCES).get(self.model_source_var.get(), "huggingface")
        direct_spec = DIRECT_SPECS.get((mt, meta["model"]))
        direct = source in ("official-direct", "huggingface", "hf-mirror", "modelscope") and (
            direct_spec is not None or meta["family"] == "qwen4-35b-a3b")
        if direct and direct_spec is not None:
            # 主引擎模型：直链先下到 folder，安装用官方 --gguf-dir 读取
            args = [str(python), str(self._setup_py()), "--family", meta["family"], "--model", meta["model"],
                    "--gguf-dir", str(folder), "--data-dir", str(root), "--yes", "--no-start", "--output", "human"]
        else:
            # setup 也要按界面选择的源走：它内部抓 MTP 草稿层（mtp_fetch）时同样受这个参数影响。
            # 写死 huggingface 会让 MTP 去连被墙的 huggingface.co，草稿层永远装不上。
            setup_source = "modelscope" if source == "modelscope" else "huggingface"
            # 官方 setup 的 --models-dir 是“模型根目录”：Qwen4 会再拼 <models-dir>/qwen4-35b-a3b，
            # 而 Hy4.1 / DeepSeek 拼 <models-dir>/hy4-flash | deepseek41（与 _official_folder 一致）。
            models_dir_arg = str(root) if meta["family"] in ("hy4-flash", "deepseek41") else str(folder)
            args = [str(python), str(self._setup_py()), "--family", meta["family"], "--model", meta["model"],
                    "--data-dir", str(root), "--models-dir", models_dir_arg, "--source", setup_source,
                    "--yes", "--no-start", "--output", "human"]
        try:
            want_mtp = str(self.param_vars.get("drafting").get() or "").strip().lower() == "mtp"
        except Exception:
            want_mtp = False
        if mode == "install" and meta["family"] == "qwen4-35b-a3b" and want_mtp:
            args += ["--mtp", "on"]
        env = self._cli_env()
        if source == "hf-mirror":
            # 官方 setup 支持 HF_ENDPOINT 镜像（#495）：下载地址改为国内镜像，文件校验仍按官方 SHA-256
            env["HF_ENDPOINT"] = "https://hf-mirror.com"
        if mode == "install":
            self._install_running = True
        self._set_busy(True, f"正在{'安装' if mode == 'install' else '下载'} {mt} · {meta['model']}"
                              f"（{self.model_source_var.get()}）…")
        self.model_status_text = f"{mt} · {meta['model']}：准备中…"
        self._update_model_status()
        if hasattr(self, "model_pbar"):
            self.model_pbar.stop()
            self.model_pbar.set(0.02)
        if direct:
            self._restart = ("official_direct", args, mt, meta, mode, env, source)
            threading.Thread(target=self._direct_official_worker,
                             args=(args, mt, meta, mode, env, source), daemon=True).start()
        else:
            self._restart = ("official", args, mt, meta, mode, env)
            threading.Thread(target=self._official_model_worker,
                             args=(args, mt, meta, mode, env), daemon=True).start()


    def _qwen4_strata_items(self, meta: dict, folder: Path, source: str = "official-direct") -> list:
        """Compact / Balanced / Ultra 是 .strata 构建：主文件 + PLE + MTP（+ 视觉）。"""
        python = self._python_exe()
        model = meta["model"]
        script = (
            "import json;"
            "from strata_control import qwen4_family as Q;"
            f"b={model!r};"
            "print(json.dumps({'model_file':Q.MODEL_FILES[b],'files':Q.FILES,'remote':Q.REMOTE_NAMES,"
            "'source':(Q.sources()[0].get('base') if Q.sources() else '')}))"
        )
        done = subprocess.run([str(python), "-c", script], cwd=str(self.strata_dir),
                              env=self._cli_env(), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=90,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = None
        for line in reversed((done.stdout or "").strip().splitlines()):
            if line.strip().startswith("{"):
                try:
                    data = json.loads(line); break
                except Exception:
                    continue
        if not data or not data.get("source"):
            raise RuntimeError((done.stderr or done.stdout or "无法生成 .strata 官方直链").strip()[-300:])
        base = data["source"].rstrip("/")
        if source == "hf-mirror":
            base = base.replace("huggingface.co", "hf-mirror.com")
        elif source == "modelscope":
            # https://huggingface.co/<repo>/resolve/main -> https://modelscope.cn/models/<repo>/resolve/master
            mm = re.match(r"https://huggingface\.co/(.+?)/resolve/[^/]+", base)
            base = (f"https://modelscope.cn/models/{mm.group(1)}/resolve/master" if mm
                    else base.replace("huggingface.co", "modelscope.cn/models"))
        files = data["files"]
        remote = data.get("remote") or {}
        names = [data["model_file"]]
        engram = (self.param_vars.get("engram").get() if hasattr(self, "param_vars") else "") or ""
        names.append("Qwen4-35B-A3B-PLE-Q8_0.gguf" if "q8_0" in engram.lower() else "Qwen4-35B-A3B-PLE-Q4.gguf")
        names.append("Qwen4-35B-A3B-MTP.strata")
        vision = (self.param_vars.get("vision").get() if hasattr(self, "param_vars") else "") or "off"
        if vision.lower() == "on":
            names.append("Qwen4-35B-A3B-Vision.strata")
        target = Path(folder); target.mkdir(parents=True, exist_ok=True)
        items = []
        for name in names:
            if name not in files:
                continue
            size, sha = files[name]
            url = f"{base}/{remote.get(name, name)}"
            items.append((url, target / name, sha, int(size)))
        return items

    def _qwen4_direct_items(self, meta: dict, folder: Path, source: str = "official-direct") -> list:
        """用官方 qwen4_family 的固定 revision/路径生成直链（与官方应用相同的 ?download=true 地址）。"""
        if meta["model"] not in QWEN4_GGUF_BUILDS:
            return self._qwen4_strata_items(meta, folder, source)
        python = self._python_exe()
        model = meta["model"]
        script = (
            "import json;"
            "from strata_control import qwen4_family as Q;"
            f"b={model!r};"
            "f=Q.gguf_files(b);r=Q.gguf_remote(b);"
            "print(json.dumps({'repo':Q.GGUF_REPO,'rev':Q.GGUF_REVISION,"
            "'files':[{'name':v[0],'size':v[1],'sha':v[2],'path':r[k]} for k,v in f.items()]}))"
        )
        done = subprocess.run([str(python), "-c", script], cwd=str(self.strata_dir),
                              env=self._cli_env(), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=90,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = None
        for line in reversed((done.stdout or "").strip().splitlines()):
            if line.strip().startswith("{"):
                try:
                    data = json.loads(line)
                    break
                except Exception:
                    continue
        if not data:
            raise RuntimeError((done.stderr or done.stdout or "无法生成官方直链").strip()[-300:])
        repo, rev = data["repo"], data["rev"]
        endpoint = "https://hf-mirror.com" if source == "hf-mirror" else HF_ENDPOINT
        # setup.py's Qwen4 folder rule: <models-dir>/qwen4-35b-a3b
        target = Path(folder) / "qwen4-35b-a3b"
        target.mkdir(parents=True, exist_ok=True)
        items = []
        for entry in data["files"]:
            if source == "modelscope":
                url = f"https://modelscope.cn/models/{repo}/resolve/master/{entry['path']}"
            else:
                url = f"{endpoint}/{repo}/resolve/{rev}/{entry['path']}?download=true"
            items.append((url, target / entry["name"], entry.get("sha"), int(entry.get("size") or 0)))
        return items

    def _main_direct_items(self, meta: dict, folder: Path, source: str = "official-direct") -> list:
        if source == "modelscope":
            raise RuntimeError("ModelScope 备用源目前只提供 Qwen4-35B-A3B（Unsloth GGUF）；"
                               "主引擎模型请改用「国内镜像（hf-mirror.com）」或默认官方地址。")
        spec = DIRECT_SPECS.get((meta["model_type"], meta["model"]))
        if not spec:
            raise RuntimeError("没有这个主引擎模型的官方直链清单")
        endpoint = "https://hf-mirror.com" if source == "hf-mirror" else HF_ENDPOINT
        target = Path(folder)
        target.mkdir(parents=True, exist_ok=True)
        items = []
        for name, size, sha in spec["files"]:
            url = f"{endpoint}/{spec['repo']}/resolve/{spec['rev']}/{name}?download=true"
            items.append((url, target / name, sha, int(size)))
        return items

    def _direct_items(self, meta: dict, folder: Path, source: str = "official-direct") -> list:
        if meta["family"] == "qwen4-35b-a3b":
            return self._qwen4_direct_items(meta, folder, source)
        return self._main_direct_items(meta, folder, source)

    def _direct_official_worker(self, args: list, model_type: str, meta: dict, mode: str, env: dict, source: str = "official-direct"):
        cancel = threading.Event()
        self._op_cancel = cancel
        since = time.time() - 5
        label = f"{model_type} · {meta['model']}"
        try:
            folder = self._official_folder(model_type, meta)
            folder.mkdir(parents=True, exist_ok=True)
            self.log_q.put(f"\n=== 直链下载 {label}（源：{source}，多线程分段）===\n")
            items = self._direct_items(meta, folder, source)
            total = sum(it[3] for it in items) or 0
            for url, _dest, _sha, _size in items:
                self.log_q.put(f"官方地址：{url}\n")
            self.log_q.put(f"共 {len(items)} 个文件，每文件 4 段并发，最多 3 个文件同时下载\n")
            done_bytes = [0]
            lock = threading.Lock()

            def progress(done, tot):
                with lock:
                    done_bytes[0] = done
                pct = min(0.85, (done / tot) * 0.85) if tot else 0.0
                self.log_q.put(("progress", "model", pct,
                                f"{label}：{human_size(done)} / {human_size(tot)}（并发下载）"))

            # ModelScope 对多连接会限速到接近 0：该源改为单文件单流串行；其它源保持多段并发
            if source == "modelscope":
                fw, seg = 4, 1        # 4 个文件各 1 条流：实测 ~13 MiB/s；再多连接会被限到 0
            else:
                fw, seg = 3, 4
            parallel_download_files([(u, d) for u, d, _s, _z in items],
                                    progress=progress, cancel=cancel,
                                    file_workers=fw, segments=seg,
                                    sha256s=[it[2] for it in items],
                                    ua=ua_for(source))
            if cancel.is_set():
                raise DownloadCancelled("cancelled")
            self.log_q.put(("progress", "model", 0.85, f"{label}：下载完成，正在处理…"))
            if mode == "download":
                self.log_q.put(("pbar_stop", "model", 1.0))
                self.log_q.put(("refresh_versions",))
                self.model_status_text = f"{label}：已下载（未安装）"
                self.log_q.put(("models_status", f"{label} 已下载（未安装）：{folder}"))
                self.log_q.put(("msg", "下载完成（未安装）",
                                f"{label} 已下载到：\n{folder}\n\n"
                                f"点「安装所选模型」后确认才会安装。"))
                return
            # 安装：文件已就位，交给官方 setup 做准备并生成 run config
            state = {"pct": 0.85}
            # 直链路径也要跟踪「setup 正在给该模型装专属引擎」，否则 on_line 里会 NameError
            engine_state = {"needed": False, "waits": 0, "prompted": False}

            def on_line(line: str):
                self.log_q.put(line)
                if "Downloading the engine for" in line or "needs its own engine" in line:
                    engine_state["needed"] = True
                if "waiting for github.com" in line:
                    engine_state["waits"] += 1
                    if engine_state["needed"] and engine_state["waits"] >= 2 and not engine_state["prompted"]:
                        engine_state["prompted"] = True
                        self.log_q.put(("engine_prompt", label))
                if "needs its own engine" in line:
                    self.log_q.put(("models_status",
                                    f"{label}：正在下载专属引擎（官方 setup 此阶段无进度输出，可点取消）"))
                elif "waiting for github.com" in line:
                    self.log_q.put(("models_status",
                                    f"{label}：等待 github.com 官方引擎源…网络不通时会一直等待，可点「取消」"))
                m = PERCENT_RE.search(line)
                step = re.search(r"Step\s*(\d+)\s*[:：]", line)
                if step:
                    try:
                        pct = min(0.98, 0.85 + int(step.group(1)) * 0.02)
                    except ValueError:
                        pct = 0.85
                    if pct > state["pct"]:
                        state["pct"] = pct
                        self.log_q.put(("progress", "model", pct, f"{label}：{line.strip()[:160]}"))
                if m:
                    try:
                        pct = max(0.85, float(m.group(1)) / 100.0)
                    except ValueError:
                        return
                    if pct > state["pct"]:
                        state["pct"] = pct
                        self.log_q.put(("progress", "model", pct, f"{label}：{line.strip()[:160]}"))

            code = stream_cmd(args, self.strata_dir, on_line=on_line, env=env,
                              cancel=cancel, timeout=6 * 3600,
                              on_proc=lambda p: setattr(self, "_op_proc", p))
            if cancel.is_set():
                raise DownloadCancelled("cancelled")
            if code != 0:
                self.log_q.put(("pbar_stop", "model", 0.0))
                self.log_q.put(("models_status", f"{label} 安装失败（退出码 {code}），详见日志"))
                return
            cfg = self._find_recent_config(
                since, [meta["model"].lower(), meta["model"].lower().replace("-", "_"),
                        meta["family"].lower(), meta["family"].lower().replace("-", "_")])
            self.last_model_folder = folder
            self.last_model_config = cfg
            self.log_q.put(("refresh_versions",))
            self.log_q.put(("pbar_stop", "model", 1.0))
            try:
                self._clear_paused(folder)
            except Exception:
                pass
            self.log_q.put(("models_status", f"{label} 安装完成"))
            self.log_q.put(("install_done", cfg, meta["model"]))
        except DownloadCancelled:
            self.log_q.put(("pbar_stop", "model", 0.0))
            if self._pause_requested:
                self._paused = True
                self.log_q.put(("paused", "official_direct"))
                self.log_q.put(("models_status", f"{label}：已暂停（分段已保留）"))
            else:
                self._restart = None
                if getattr(self, "_cancel_done", None) != getattr(self, "_op_seq", 0):
                    # 用户点取消时可能已清理完毕；这里只在“尚未判定”时补一次
                    self._clear_paused(folder)
                    try:
                        self._cleanup_cancelled()
                    except Exception:
                        pass
                    try:
                        self._purge_model_download(folder)
                    except Exception:
                        pass
                    self._finish_cancel(getattr(self, "_op_seq", 0), folder)
                self.log_q.put(("models_status", f"{label}：已取消，已删除本次下载的文件"))
        except Exception as exc:
            self.log_q.put(("pbar_stop", "model", 0.0))
            self.log_q.put(("models_status", f"{label} 失败：{exc}"))
            self.log_q.put(f"[错误] {exc}\n")
        finally:
            self._op_proc = None
            if not self._paused:
                self._op_cancel = None
                self._restart = None
            self.log_q.put(("busy", False))

    def _official_model_worker(self, args: list, model_type: str, meta: dict, mode: str, env: dict):
        cancel = threading.Event()
        self._op_cancel = cancel
        # .strata / 官方安装也要绑定“这次操作的目录”，取消才能删对地方
        try:
            _folder = self._official_folder(model_type, meta)
            self._op_model_folder = _folder
            if not getattr(self, "_cleanup_active", False):
                # 外层已开跟踪就沿用它的令牌，避免取消与启动竞争时换掉 token
                self._start_cleanup_tracking([_folder])
        except Exception:
            _folder = None
        since = time.time() - 5
        state = {"pct": -10}
        engine_state = {"needed": False, "waits": 0, "prompted": False}
        label = f"{model_type} · {meta['model']}"
        try:
            self.log_q.put(f"\n=== 官方模型 {label}（{'安装' if mode == 'install' else '下载'}）===\n")
            self.log_q.put("命令：" + " ".join(args) + "\n")

            def on_line(line: str):
                self.log_q.put(line)
                m = PERCENT_RE.search(line)
                step = re.search(r"Step\s*(\d+)\s*[:：]", line)
                if step:
                    try:
                        pct = min(0.75, int(step.group(1)) * 0.12)
                    except ValueError:
                        pct = 0.0
                    if pct > state["pct"]:
                        state["pct"] = pct
                        self.log_q.put(("progress", "model", pct,
                                        f"{label}：{line.strip()[:160]}"))
                if m:
                    try:
                        pct = float(m.group(1)) / 100.0
                    except ValueError:
                        return
                    if pct >= state["pct"] + 0.005 or pct >= 1.0:
                        state["pct"] = pct
                        self.log_q.put(("progress", "model", pct,
                                        f"{label}：{line.strip()[:160]}"))

            code = stream_cmd(args, self.strata_dir, on_line=on_line, env=env,
                              cancel=cancel, timeout=6 * 3600,
                              on_proc=lambda p: setattr(self, "_op_proc", p))
            if cancel.is_set():
                self.log_q.put(("pbar_stop", "model", 0.0))
                if self._pause_requested:
                    self._paused = True
                    self.log_q.put(("paused", "official"))
                    self.log_q.put(("models_status", f"{label}：已暂停"))
                else:
                    self._restart = None
                    if _folder is not None:
                        try:
                            self._finish_cancel(getattr(self, "_op_seq", 0), _folder)
                        except Exception:
                            pass
                    self.log_q.put(("models_status", f"{label}：已取消，已删除本次下载的文件"))
                return
            if code != 0:
                self.log_q.put(("pbar_stop", "model", 0.0))
                self.log_q.put(("models_status", f"{label} 失败（退出码 {code}），详见日志"))
                return
            cfg = self._find_recent_config(
                since, [meta["model"].lower(), meta["model"].lower().replace("-", "_"),
                        meta["family"].lower().replace("-", "_")])
            self.last_model_folder = self._official_folder(model_type, meta)
            self.last_model_config = cfg
            self.log_q.put(("refresh_versions",))
            self.log_q.put(("pbar_stop", "model", 1.0))
            if mode == "install":
                self.log_q.put(("models_status", f"{label} 安装完成"))
                self.log_q.put(("install_done", cfg, meta["model"]))
            else:
                self.log_q.put(("models_status", f"{label} 下载完成：{self.last_model_folder}"))
                self.log_q.put(("msg", "下载完成",
                                f"{label} 已下载到：\n{self.last_model_folder}\n\n"
                                f"点「安装所选模型」后确认即可安装并生成配置。"))
        except Exception as exc:
            self.log_q.put(("pbar_stop", "model", 0.0))
            self.log_q.put(("models_status", f"{label} 失败：{exc}"))
            self.log_q.put(f"[错误] {exc}\n")
        finally:
            self._op_proc = None
            if not self._paused:
                self._op_cancel = None
                self._restart = None
            self.log_q.put(("busy", False))

    def _download_third_party(self):
        if self.busy:
            return
        name = (self.third_name_var.get() or "").strip()
        if not name:
            messagebox.showerror("错误", "请填写第三方模型名称。")
            return
        urls = [u.strip() for u in self.third_url_box.get("1.0", "end").splitlines() if u.strip()]
        urls = [u for u in urls if not u.startswith("#")]
        if not urls:
            messagebox.showerror("错误", "请填写至少一个下载网址。")
            return
        folder_text = (self.third_folder_var.get() or "").strip()
        root = Path(self.models_root_var.get().strip() or self.models_root)
        folder = Path(folder_text) if folder_text else root / self._safe(name)
        self._op_model_folder = folder
        self._start_cleanup_tracking([folder])
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("错误", f"无法创建保存文件夹：{exc}")
            return
        self._restart = ("third", name, urls, folder)
        self._set_busy(True, f"正在下载第三方模型 {name}（多线程分段并发）…")
        self.third_status_text = f"第三方模型 {name}：准备下载…"
        self._update_model_status()
        if hasattr(self, "third_pbar"):
            self.third_pbar.set(0)
        threading.Thread(target=self._third_party_worker, args=(name, urls, folder), daemon=True).start()

    def _third_party_worker(self, name: str, urls: list, folder: Path):
        cancel = threading.Event()
        self._op_cancel = cancel
        try:
            files = self._expand_urls(urls)
            if not files:
                self.log_q.put(("third_status", "没有可下载的文件地址"))
                return
            items = [(url, folder / filename) for url, filename in files]
            self.log_q.put(f"\n=== 第三方模型 {name} → {folder} ===\n")
            self.log_q.put(f"共 {len(items)} 个文件，每文件最多 4 段并发，最多 3 个文件同时下载\n")
            for i, (url, dest) in enumerate(items, 1):
                self.log_q.put(f"[{i}/{len(items)}] {url}\n")

            def progress(done, total):
                pct = (done / total) if total else 0.0
                text = f"{name}：{human_size(done)} / {human_size(total)}（{len(items)} 个文件并发下载）"
                self.log_q.put(("progress", "third", pct, text))

            parallel_download_files(items, progress=progress, cancel=cancel,
                                    file_workers=3, segments=4)
            for _url, dest in items:
                self.log_q.put(f"已保存：{dest}\n")
            self.last_model_folder = folder
            self.log_q.put(("refresh_versions",))
            self.log_q.put(("pbar_stop", "third", 1.0))
            self.log_q.put(("third_status", f"第三方模型 {name} 下载完成：{folder}"))
            self.log_q.put(("msg", "下载完成",
                            f"{name} 已保存到：\n{folder}\n\n"
                            f"点「安装自选模型」选择分片一主权重文件后确认即可调用引擎安装。"))
        except DownloadCancelled:
            self.log_q.put(("pbar_stop", "third", 0.0))
            if self._pause_requested:
                self._paused = True
                self.log_q.put(("paused", "third"))
                self.log_q.put(("third_status", f"第三方模型 {name}：已暂停（分段保留，可恢复）"))
            else:
                self._restart = None
                self._clear_paused(folder)
                try:
                    self._purge_model_download(folder)
                except Exception:
                    pass
                self.log_q.put(("third_status", f"第三方模型 {name}：已取消，已删除本次下载的文件"))
        except Exception as exc:
            self.log_q.put(("pbar_stop", "third", 0.0))
            self.log_q.put(("third_status", f"第三方模型下载失败：{exc}"))
            self.log_q.put(f"[错误] {exc}\n")
        finally:
            if not self._paused:
                self._op_cancel = None
                self._restart = None
            self.log_q.put(("busy", False))

    def _expand_urls(self, urls: list) -> list[tuple[str, str]]:
        """直接文件地址原样使用；Hugging Face 仓库页地址展开为该仓库的 GGUF 文件官方地址。"""
        out = []
        for url in urls:
            if "huggingface.co" in url and "/resolve/" not in url and "/blob/" not in url:
                parts = urllib.parse.urlparse(url)
                repo = parts.path.strip("/")
                if repo.count("/") == 1:
                    api = f"{HF_ENDPOINT}/api/models/{repo}/tree/main?recursive=true"
                    try:
                        req = urllib.request.Request(api, headers={"User-Agent": "StrataDeck/2.2.0"})
                        with urllib.request.urlopen(req, timeout=30) as resp:
                            tree = json.loads(resp.read().decode("utf-8"))
                        for item in tree:
                            p = item.get("path") or ""
                            if p.lower().endswith(".gguf"):
                                out.append((f"{HF_ENDPOINT}/{repo}/resolve/main/{urllib.parse.quote(p)}",
                                            Path(p).name))
                        continue
                    except Exception as exc:
                        self.log_q.put(f"[警告] 展开 Hugging Face 仓库失败：{exc}\n")
                out.append((url, Path(parts.path).name or "model.gguf"))
                continue
            filename = Path(urllib.parse.urlparse(url).path).name or f"model-{len(out) + 1}.gguf"
            out.append((url, filename))
        return out

    @staticmethod
    def _dir_has_model_direct(d: Path) -> bool:
        try:
            return any(d.glob("*.gguf")) or any(d.glob("*.strata"))
        except OSError:
            return False

    def _scan_models_in(self, base: Path) -> list[tuple[str, Path]]:
        found = []
        if base.is_file():
            return [(base.stem, base.parent)] if base.suffix.lower() in (".gguf", ".strata") else []
        if not base.is_dir():
            return found
        try:
            if self._dir_has_model_direct(base):
                found.append((base.name, base))
            for d in sorted(base.iterdir()):
                if d.is_dir() and self._dir_has_model_direct(d):
                    found.append((d.name, d))
                elif d.is_dir():
                    try:
                        for c in sorted(d.iterdir()):
                            if c.is_dir() and self._dir_has_model_direct(c):
                                found.append((f"{d.name}/{c.name}", c))
                    except OSError:
                        pass
        except OSError:
            pass
        seen, out = set(), []
        for name, folder in found:
            key = str(folder).lower()
            if key not in seen:
                seen.add(key)
                out.append((name, folder))
        return out

    def _third_party_category(self) -> str:
        label = self.third_family_var.get() if hasattr(self, "third_family_var") else ""
        for key, disp in THIRD_PARTY_CATEGORIES:
            if disp == label:
                return key
        return "qwen4"

    def _third_party_engine_status(self, category: str):
        """返回 (就绪?, 引擎名称, 安装指引)"""
        if category == "qwen4":
            return (self._shape_engine_ready("qwen4-35b-a3b"), "q4_lite（Qwen4 专用）",
                    "「引擎下载」页 → 选择 q4_lite（Qwen4 专用）→ 下载并安装/更新")
        if category == "hy4":
            return (self._shape_engine_ready("hy4-flash"), "hy4（Hy4.1-Flash 专用）",
                    "「引擎下载」页 → 选择 hy4（Hy4.1-Flash 专用）→ 下载并安装/更新")
        if category == "dsv41":
            return (self._shape_engine_ready("deepseek41"), "dsv41（DeepSeek-V4.1 专用）",
                    "「引擎下载」页 → 选择 dsv41（DeepSeek-V4.1 专用）→ 下载并安装/更新")
        return (self._main_engine_ready(), "主引擎（Qwen3.8 / Qwen3.6）",
                "「引擎下载」页 → 选择主引擎（Qwen3.8/3.6）→ 下载并安装/更新")

    def _open_model_picker(self):
        """2.1.0：按「模型类别」下拉框分流——选中哪个模型类别，就调用该引擎家族的官方安装方法；
        安装前先检查对应引擎是否已安装，缺失时明确提示去「引擎下载」页安装。"""
        if self.busy:
            return
        category = self._third_party_category()
        ready, engine_label, guide = self._third_party_engine_status(category)
        if not ready:
            cat_label = dict(THIRD_PARTY_CATEGORIES).get(category, category)
            messagebox.showerror(
                "缺少对应引擎",
                f"安装「{cat_label}」的自选模型需要 {engine_label}，当前还没有安装。\n\n"
                f"请先安装对应引擎：\n{guide}。\n\n"
                "安装完成后回来再点「安装自选模型」。")
            return
        if category == "qwen4":
            self._open_qwen4_picker()
        elif category == "hy4":
            self._open_hy4_picker()
        elif category == "dsv41":
            self._open_dsv41_picker()
        else:
            self._open_main_picker()

    def _pick_gguf_file(self, title: str) -> Path | None:
        base_text = (self.third_folder_var.get() or "").strip()
        base = Path(base_text) if base_text else Path(self.models_root_var.get().strip() or self.models_root)
        if base.is_file():
            base = base.parent
        path_text = filedialog.askopenfilename(
            title=title, initialdir=str(base) if base.exists() else str(self.models_root),
            filetypes=[("GGUF 模型文件 (*.gguf)", "*.gguf"), ("所有文件", "*.*")])
        if not path_text:
            return None
        path = Path(path_text)
        if path.suffix.lower() != ".gguf":
            messagebox.showerror("格式不支持", f"请选择 .gguf 模型文件。\n\n所选文件：\n{path}")
            return None
        try:
            if path.stat().st_size <= 0:
                messagebox.showerror("文件无效", f"所选模型文件是空文件，无法安装：\n{path}")
                return None
        except OSError as exc:
            messagebox.showerror("无法读取", f"无法读取所选文件：\n{exc}")
            return None
        return path

    def _confirm_third_party(self, lines: list) -> bool:
        return messagebox.askyesno(
            "确认安装第三方模型",
            "确认安装以下第三方模型？\n\n" + "\n".join(lines) +
            "\n\n将调用 Strata 引擎的官方安装流程（setup.py）准备模型并生成配置。")

    def _launch_third_party_install(self, args: list, name: str, category_label: str):
        """通用第三方安装启动：交给 _third_party_install_worker（日志/进度/完成后反解 profile）。"""
        self._third_party_shard1 = None
        self._start_cleanup_tracking([], [Path(self.models_root_var.get().strip() or self.models_root) / "packs",
                                          self.strata_dir])
        warn_line = self._third_party_foreign_data_dir()
        if warn_line:
            self._append(warn_line + "\n")
        self._append(f"[第三方安装] 类别：{category_label}；模型：{name}\n")
        self._set_busy(True, f"正在调用引擎安装 {name}…")
        self.third_status_text = f"{name}：引擎安装处理中…"
        self._update_model_status()
        if hasattr(self, "third_pbar"):
            self.third_pbar.stop()
            self.third_pbar.set(0.05)
        threading.Thread(target=self._third_party_install_worker, args=(args, name), daemon=True).start()

    # ---- Qwen4-35B-A3B（q4_lite）：分片一起步 + 同目录分片二（共享 Engram 表按 PLE 偏好） ----
    def _open_qwen4_picker(self):
        messagebox.showinfo(
            "安装自选模型 · Qwen4-35B-A3B",
            "请选择 Qwen4-35B-A3B 分片一主权重文件（shard1）安装。\n\n"
            "• 文件名形如：Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf\n"
            "• 分片二（Engram 表）会在同目录按 -00002-of-00002 自动查找；\n"
            "  同目录有多个分片二时，按该模型的 PLE 表偏好选择。\n\n"
            "请不要选分片二文件（-00002-of-…）。")
        path = self._pick_gguf_file("请选择 Qwen4 分片一主权重文件（*-00001-of-*.gguf）")
        if path is None:
            return
        m = self.THIRD_PARTY_SHARD_RE.match(path.name)
        if not m or int(m.group(2)) != 1:
            detail = (f"你选的是第 {int(m.group(2)):05d} 片（共 {int(m.group(3)):05d} 片）。"
                      if m else "文件名不符合分片格式。")
            messagebox.showerror(
                "请选择分片一",
                f"{detail}\n\n请选择 Qwen4 分片一主权重文件安装：文件名形如 xxx-00001-of-0000N.gguf。\n\n"
                f"所选文件：\n{path}")
            return
        folder = path.parent
        name = m.group(1)
        self._third_party_shard1 = path
        self.third_name_var.set(name)
        self.third_folder_var.set(str(folder))
        self._install_third_party()

    # ---- Hy4.1-Flash（hy4）：两分片构建（分片一 + 同构建名分片二）或 GSQ-RCO 单文件 + 共享 Engram ----
    def _open_hy4_picker(self):
        messagebox.showinfo(
            "安装自选模型 · Hy4.1-Flash",
            "请选择 Hy4.1-Flash 主权重文件：\n\n"
            "• 两分片构建（IQ2_CH / IQ2_AH / Q4_K_M / IQ2_M / IQ3_XXS / IQ3_S / IQ4_XS）：\n"
            "  选分片一 Hy4.1-flash-<构建>-00001-of-00002.gguf；同目录须有官方名分片二\n"
            "  Hy4.1-flash-<构建>-00002-of-00002.gguf（各量化分片二字节相同，改名为该名称即可）。\n"
            "• GSQ-RCO 单文件构建（GSQ-RCO-IQ2_XXS / IQ2_S / Q2_K_XL / Q3_K_S / 2.25 / 2.75 / 3.0 / 3.5）：\n"
            "  选 Hy4.1-flash-GSQ-RCO-<构建>.gguf；同目录须有共享 Engram 表\n"
            "  Hy4.1-flash-Engram-BF16.gguf 或 Hy4.1-flash-Engram-IQ4_NL.gguf（或 ngram.gguf）。\n\n"
            "视觉投影 mmproj-Hy4.1-flash-*.gguf、DFly2.1 草稿器为可选伴随文件（同目录自动识别）。")
        path = self._pick_gguf_file("请选择 Hy4.1-Flash 主权重文件（分片一或 GSQ-RCO 单文件）")
        if path is None:
            return
        folder = path.parent
        name = path.name
        builds2 = {b.lower(): b for b in HY4_TWO_SHARD_BUILDS}
        builds1 = {b.lower(): b for b in HY4_SINGLE_BUILDS}
        m2 = re.match(r"^Hy4\.1-flash-(.+)-00001-of-00002\.gguf$", name, re.I)
        m1 = re.match(r"^Hy4\.1-flash-(GSQ-RCO-.+)\.gguf$", name, re.I)
        model = ""
        style = ""
        files_lines = []
        if m2:
            raw = m2.group(1)
            model = builds2.get(raw.lower(), "")
            if not model:
                messagebox.showerror("无法识别模型",
                                     f"Hy4.1-Flash 两分片构建不支持：{raw}\n\n支持：{'、'.join(HY4_TWO_SHARD_BUILDS)}")
                return
            style = "two"
            exp2 = f"Hy4.1-flash-{model}-00002-of-00002.gguf"
            if not (folder / exp2).is_file():
                have2 = sorted(p.name for p in folder.glob("*.gguf")
                               if p.name.lower().startswith("hy4.1-flash-")
                               and re.search(r"-00002-of-00002\.gguf$", p.name, re.I))
                hint = ("\n同目录现有分片二：\n  " + "\n  ".join(have2)) if have2 else ""
                messagebox.showerror(
                    "缺少分片二",
                    f"缺少官方名分片二：{exp2}\n目录：{folder}{hint}\n\n"
                    f"Hy4.1-Flash 同一系列各量化的分片二字节相同：请把共享分片二改名为\n{exp2}\n后再点安装"
                    "（官方 setup 在自选目录按该文件名查找）。")
                return
            files_lines = [f"分片一：Hy4.1-flash-{model}-00001-of-00002.gguf", f"分片二：{exp2}"]
        elif m1:
            raw = m1.group(1)
            model = builds1.get(raw.lower(), "")
            if not model:
                messagebox.showerror("无法识别模型",
                                     f"Hy4.1-Flash GSQ-RCO 单文件构建不支持：{raw}\n\n支持：{'、'.join(HY4_SINGLE_BUILDS)}")
                return
            style = "single"
            trunk = f"Hy4.1-flash-{model}.gguf"
            if not (folder / trunk).is_file():
                messagebox.showerror("缺少主权重",
                                     f"缺少官方名主权重文件：{trunk}\n目录：{folder}\n\n请保持官方文件名后再点安装。")
                return
            eng = next((n for n in ("Hy4.1-flash-Engram-BF16.gguf", "Hy4.1-flash-Engram-IQ4_NL.gguf", "ngram.gguf")
                        if (folder / n).is_file()), "")
            if not eng:
                messagebox.showerror(
                    "缺少共享 Engram 表",
                    "GSQ-RCO 单文件构建还需要同目录的共享 Engram 表：\n"
                    "  Hy4.1-flash-Engram-BF16.gguf 或 Hy4.1-flash-Engram-IQ4_NL.gguf（或 ngram.gguf）\n\n"
                    f"目录：{folder}")
                return
            files_lines = [f"主权重：{trunk}", f"共享 Engram 表：{eng}"]
        else:
            messagebox.showerror(
                "请选择 Hy4.1-Flash 主权重",
                "文件名不符合 Hy4.1-Flash 官方命名：\n"
                "• 两分片：Hy4.1-flash-<构建>-00001-of-00002.gguf\n"
                "• 单文件：Hy4.1-flash-GSQ-RCO-<构建>.gguf\n\n"
                f"所选文件：{path}")
            return
        comp = []
        if any(p.name.lower().startswith(("hy4.1-flash-dfly", "dfly-")) for p in folder.glob("*.gguf")):
            comp.append("DFly2.1 草稿器")
        if any(p.name.lower().startswith("mmproj") for p in folder.glob("*.gguf")):
            comp.append("视觉 mmproj")
        label = f"Hy4.1-flash-{model}"
        lines = ["模型类别：Hy4.1-Flash（hy4 引擎）", f"模型构建：{model}", f"模型名称：{label}",
                 f"文件夹：{folder}"] + files_lines + [
                 "可选伴随：" + ("、".join(comp) if comp else "未发现（草稿器/视觉将由引擎按默认关闭或忽略）")]
        if not self._confirm_third_party(lines):
            return
        args = [str(self._python_exe()), str(self._setup_py()),
                "--family", "hy4-flash", "--model", model,
                "--gguf-dir", str(folder), "--custom-label", label,
                "--models-dir", str(folder.parent),
                "--data-dir", str(self.models_root), "--set-default-data-dir",
                "--yes", "--no-start", "--output", "human"]
        self._launch_third_party_install(args, label, "Hy4.1-Flash（hy4 引擎）")

    # ---- DeepSeek-V4.1-Flash-1214（dsv41）：5 分片官方原名 + 伴随（Engram/DSpark/视觉） ----
    def _open_dsv41_picker(self):
        messagebox.showinfo(
            "安装自选模型 · DeepSeek-V4.1-Flash-1214",
            "请选择 DeepSeek-V4.1-Flash-1214 分片一主权重文件：\n\n"
            "• 文件名形如：DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ1_S-00001-of-00005.gguf\n"
            "  支持的构建：GSQ-RCO-IQ1_S / GSQ-RCO-IQ1_M / GSQ-RCO-IQ2_XXS\n"
            "• 同目录必须齐 5 个同主干分片（-00001-of-00005 … -00005-of-00005，官方原名）。\n\n"
            "可选伴随（同目录自动识别）：Engram 表（Engram-IQ4_NL / Q8_0 GGUF 或官方 safetensors）、\n"
            "DSpark-3 草稿器（dspark-*.gguf）、视觉 mmproj（mmproj-*.gguf）。")
        path = self._pick_gguf_file("请选择 DeepSeek-V4.1 分片一主权重文件（*-00001-of-00005.gguf）")
        if path is None:
            return
        m = re.match(r"^DeepSeek-V4\.1-Flash-1214-GSQ-RCO-(IQ1_S|IQ1_M|IQ2_XXS)-(\d{5})-of-00005\.gguf$",
                     path.name, re.I)
        if not m:
            messagebox.showerror(
                "请选择 DeepSeek-V4.1 分片一",
                "文件名不符合 DeepSeek-V4.1-Flash-1214 官方命名：\n"
                "DeepSeek-V4.1-Flash-1214-GSQ-RCO-<IQ1_S|IQ1_M|IQ2_XXS>-00001-of-00005.gguf\n\n"
                f"所选文件：{path}")
            return
        idx = int(m.group(2))
        if idx != 1:
            messagebox.showerror("请选择分片一",
                                 f"你选的是第 {idx:05d} 片；请选择分片一（-00001-of-00005）。\n\n所选文件：{path}")
            return
        build = {"iq1_s": "GSQ-RCO-IQ1_S", "iq1_m": "GSQ-RCO-IQ1_M", "iq2_xxs": "GSQ-RCO-IQ2_XXS"}[m.group(1).lower()]
        folder = path.parent
        missing = [f"DeepSeek-V4.1-Flash-1214-{build}-{i:05d}-of-00005.gguf"
                   for i in range(1, 6)
                   if not (folder / f"DeepSeek-V4.1-Flash-1214-{build}-{i:05d}-of-00005.gguf").is_file()]
        if missing:
            messagebox.showerror(
                "主分片不完整",
                f"缺少 {len(missing)} 个主分片：\n  " + "\n  ".join(missing) +
                f"\n\n目录：{folder}\nDeepSeek-V4.1 自选安装需要 5 个官方原名分片齐全后再开始。")
            return
        ggufs = [p.name for p in folder.glob("*.gguf")]
        engram = next((n for n in ggufs if "engram" in n.lower() and n.lower().endswith(".gguf")), "")
        if not engram:
            st = [p.name for p in folder.glob("*.safetensors")]
            if any("00047" in n or "00048" in n for n in st):
                engram = "官方 MXFP8 safetensors"
        dspark = next((n for n in ggufs if n.lower().startswith("dspark")), "")
        mmproj = next((n for n in ggufs if n.lower().startswith("mmproj")), "")
        label = f"DeepSeek-V4.1-Flash-1214-{build}"
        lines = ["模型类别：DeepSeek-V4.1-Flash-1214（dsv41 引擎）",
                 f"模型构建：{build}", f"模型名称：{label}", f"文件夹：{folder}",
                 "主分片：00001–00005-of-00005（5 片齐全）",
                 "Engram 表：" + (engram if engram else "未发现（引擎可能无法加载；建议把 Engram 表放同目录）"),
                 "DSpark-3 草稿器：" + (dspark if dspark else "未发现（草稿器关闭）"),
                 "视觉 mmproj：" + (mmproj if mmproj else "未发现（图片关闭）")]
        if not self._confirm_third_party(lines):
            return
        args = [str(self._python_exe()), str(self._setup_py()),
                "--family", "deepseek41", "--model", build,
                "--gguf-dir", str(folder),
                "--models-dir", str(folder.parent),
                "--data-dir", str(self.models_root), "--set-default-data-dir",
                "--yes", "--no-start", "--output", "human"]
        self._launch_third_party_install(args, label, "DeepSeek-V4.1-Flash-1214（dsv41 引擎）")

    # ---- 主引擎（Qwen3.8-Flash-Next 分片 / Qwen3.6-35B-A3B 单文件） ----
    def _open_main_picker(self):
        messagebox.showinfo(
            "安装自选模型 · 主引擎（Qwen3.8-Flash-Next / Qwen3.6-35B-A3B）",
            "请选择主引擎主权重文件：\n\n"
            "• Qwen3.8-Flash-Next（Unsloth 分片，UD 构建 / GSQ-RCO）：\n"
            "  选分片一 Qwen3.8-Flash-Next-UD-IQ4_XS-00001-of-00003.gguf（或 UD-Q4_K_XL 等）；\n"
            "  同目录须齐同一主干的全部 -0000i-of-0000N 分片。\n"
            "• Qwen3.6-35B-A3B（单文件）：\n"
            "  Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf / -UD-Q6_K_XL.gguf / -Q8_0.gguf。\n\n"
            "可选伴随：mmproj-Qwen3.8-Flash-Next-BF16.gguf（Qwen3.8）/ mmproj-F16.gguf（Qwen3.6），同目录自动识别。")
        path = self._pick_gguf_file("请选择主引擎主权重文件（Qwen3.8 分片一 / Qwen3.6 单文件）")
        if path is None:
            return
        folder = path.parent
        name = path.name
        fam = model = label = gguf_arg = ""
        lines_files = []
        mm_name = ""
        # Qwen3.6 单文件
        m36 = re.match(r"^Qwen3\.6-35B-A3B-(UD-Q4_K_XL|UD-Q6_K_XL|Q8_0)\.gguf$", name, re.I)
        if m36:
            canon = {b.lower(): b for b in QWEN36_BUILDS}
            model = canon[m36.group(1).lower()]
            fam = "qwen36"
            label = f"Qwen3.6-35B-A3B-{model}"
            gguf_arg = str(path)
            lines_files = [f"单文件：{name}"]
            mm_name = "mmproj-F16.gguf"
        else:
            # Qwen3.8 分片一
            m38 = re.match(r"^Qwen3\.8-Flash-Next-(UD-[A-Za-z0-9_-]+|Q8_0)-(\d{5})-of-(\d{5})\.gguf$", name, re.I)
            mgsq = None if m38 else re.match(
                r"^Qwen3\.8-Flash-Next-(GSQ-RCO-(Q2_0|IQ2_XS|IQ3_XXS|IQ3_S))-(\d{5})-of-(\d{5})\.gguf$",
                name, re.I)
            if not m38 and not mgsq:
                messagebox.showerror(
                    "请选择主引擎主权重",
                    "文件名不符合主引擎官方命名：\n"
                    "• Qwen3.8：Qwen3.8-Flash-Next-UD-IQ4_XS-00001-of-00003.gguf（或 GSQ-RCO-...）\n"
                    "• Qwen3.6：Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf / -UD-Q6_K_XL.gguf / -Q8_0.gguf\n\n"
                    f"所选文件：{path}")
                return
            if m38:
                canon = {b.lower(): b for b in QWEN38_UD_BUILDS}
                model = canon.get(m38.group(1).lower(), "")
                fam = "unsloth"
                idx, total = int(m38.group(2)), int(m38.group(3))
                if not model:
                    messagebox.showerror("无法识别模型",
                                         f"Qwen3.8-Flash-Next 不支持的 Unsloth 构建：{m38.group(1)}\n\n支持：{'、'.join(QWEN38_UD_BUILDS)}")
                    return
            else:
                canon = {b.lower(): b for b in QWEN38_GSQ_BUILDS}
                model = canon.get(mgsq.group(2).lower(), "")
                fam = "qwen"
                idx, total = int(mgsq.group(3)), int(mgsq.group(4))
                if not model:
                    messagebox.showerror("无法识别模型",
                                         f"Qwen3.8-Flash-Next 不支持的 GSQ-RCO 构建：{mgsq.group(2)}\n\n支持：{'、'.join(QWEN38_GSQ_BUILDS)}")
                    return
            if idx != 1:
                messagebox.showerror("请选择分片一",
                                     f"你选的是第 {idx:05d} 片；请选择分片一（-00001-of-{total:05d}）。\n\n所选文件：{path}")
                return
            stem = name.split(f"-{idx:05d}-of-{total:05d}.gguf")[0]
            missing = [f"{stem}-{i:05d}-of-{total:05d}.gguf" for i in range(1, total + 1)
                       if not (folder / f"{stem}-{i:05d}-of-{total:05d}.gguf").is_file()]
            if missing:
                messagebox.showerror(
                    "分片不完整",
                    f"缺少 {len(missing)} 个主分片：\n  " + "\n  ".join(missing) +
                    f"\n\n目录：{folder}\n请补齐同一主干的全部 {total} 片后再安装。")
                return
            label = f"Qwen3.8-Flash-Next-{model}"
            gguf_arg = str(path)
            lines_files = [f"分片一：{name}（共 {total} 片）"]
            mm_name = "mmproj-Qwen3.8-Flash-Next-BF16.gguf"
        mm = mm_name if (folder / mm_name).is_file() else ""
        lines = [f"模型类别：主引擎（{'Qwen3.8-Flash-Next' if fam in ('unsloth', 'qwen') else 'Qwen3.6-35B-A3B'}）",
                 f"官方 --family：{fam}", f"官方 --model：{model}", f"模型名称：{label}",
                 f"文件夹：{folder}"] + lines_files + [
                 "视觉 mmproj：" + (mm if mm else "未发现（图片关闭）")]
        if not self._confirm_third_party(lines):
            return
        args = [str(self._python_exe()), str(self._setup_py()),
                "--family", fam, "--model", model,
                "--gguf-dir", gguf_arg, "--custom-label", label,
                "--models-dir", str(folder.parent),
                "--data-dir", str(self.models_root), "--set-default-data-dir",
                "--yes", "--no-start", "--output", "human"]
        self._launch_third_party_install(args, label, "主引擎（Qwen3.8-Flash-Next / Qwen3.6-35B-A3B）")

    # setup.py 认可的 --model 取值（1.0.77 引擎）
    THIRD_PARTY_MODELS = (
        "Q2_0", "IQ2_XS", "IQ3_XXS", "IQ3_S", "IQ1_M", "UD-IQ4_XS", "UD-Q4_K_XL", "UD-Q5_K_XL",
        "UD-Q6_K_XL", "Q8_0", "UD-IQ1_M", "UD-Q2_0", "UD-IQ2_XS", "UD-Q2_K_XL", "UD-IQ3_XXS",
        "UD-Q3_K_XL", "UD-IQ4_XS-v31", "Q4_K_M", "Q5_K_M", "Q6_K", "UD-Q8_K_XL", "UD-Q4_K_M",
        "UD-IQ2_XXS", "UD-IQ1_S", "Compact", "Balanced", "Ultra", "Q4_K_M_MTP_Q8_0",
        "Q4_K_M_MTP_Q8_0_Prune25",
    )
    # 非官方命名（如 AD-IQ4_XS 无审查微调）映射到同量化规格的官方构建
    THIRD_PARTY_ALIASES = {
        "AD-IQ4_XS": "UD-IQ4_XS", "AD-IQ3_XXS": "UD-IQ3_XXS", "AD-IQ3_S": "UD-IQ3_XXS",
        "AD-Q4_K_XL": "UD-Q4_K_XL", "AD-Q5_K_XL": "UD-Q5_K_XL", "AD-Q6_K_XL": "UD-Q6_K_XL",
        "AD-Q8_K_XL": "UD-Q8_K_XL", "AD-Q4_K_M": "UD-Q4_K_M",
        "IQ4_XS": "UD-IQ4_XS", "IQ3_XXS": "UD-IQ3_XXS", "IQ3_S": "UD-IQ3_XXS",
        "Q4_K_XL": "UD-Q4_K_XL", "Q5_K_XL": "UD-Q5_K_XL", "Q6_K_XL": "UD-Q6_K_XL",
        "Q8_K_XL": "UD-Q8_K_XL", "IQ2_XS": "UD-IQ2_XS", "IQ1_M": "UD-IQ1_M",
    }

    def _infer_third_party_family_model(self, name: str, folder: Path):
        """从文件名推断 setup.py 的 --family/--model。只返回官方认可的取值，绝不瞎猜。"""
        if "qwen4-35b-a3b" not in (name + " " + folder.name).lower():
            return "", ""
        stem = name
        for sep in ("-00001-of-", "-00002-of-"):
            if sep in stem:
                stem = stem.split(sep)[0]
        norm = lambda x: x.lower().replace("_", "-")
        parts = [x for x in stem.split("-") if x]
        cands = []
        for i in range(len(parts)):
            cands.append("-".join(parts[i:]))          # 由前到后逐步变短
            cands.append(parts[i])
        valid = {norm(m): m for m in self.THIRD_PARTY_MODELS}
        alias = {norm(k): v for k, v in self.THIRD_PARTY_ALIASES.items()}
        for cand in cands:
            if norm(cand) in valid:
                return "qwen4-35b-a3b", valid[norm(cand)]
            hit = alias.get(norm(cand))
            if hit:
                return "qwen4-35b-a3b", hit
        return "", ""


    THIRD_PARTY_SHARD_RE = __import__("re").compile(r"^(.+)-(\d{5})-of-(\d{5})\.gguf$", __import__("re").I)


    def _third_party_foreign_data_dir(self) -> str:
        """全局 %APPDATA%\Strata\settings.json 的 data_dir 若不在本便携包内，返回提示文本（否则空）。"""
        try:
            appdata = os.environ.get("APPDATA") or ""
            if not appdata:
                return ""
            f = Path(appdata) / "Strata" / "settings.json"
            if not f.is_file():
                return ""
            d = json.loads(f.read_text(encoding="utf-8")).get("data_dir") or ""
            if not d:
                return ""
            if str(Path(d).resolve()).lower().startswith(str(BASE).lower()):
                return ""
            return f"[警告] 全局 data_dir 记录的是 {d}（不在本便携包内）；本次已强制改用 {self.models_root}"
        except Exception:
            return ""

    #: Qwen4 UD 共享 Engram 表（分片2）官方文件名对应的字节数（用于多候选时优先完整表）
    _PLE_TABLE_SIZES = {"q4": 11520258240, "q5": 15360344256, "q8": 21760487616}

    @staticmethod
    def _ple_table_kind(stem: str) -> str:
        """把量化名归到它共享的 Engram 表档位：
        q4 = UD-Q4_K_XL 的 IQ4_NL 表（Q2–Q4 档共享，11.5 GB）
        q5 = UD-Q5_K_XL 的 Q5_1 表（Q5 档，15.4 GB）
        q8 = UD-Q6_K_XL 的 Q8_0 表（Q6/Q8 档共享，21.8 GB；官方文件名就是 UD-Q6_K_XL）"""
        t = (stem or "").lower()
        if "q5" in t:
            return "q5"
        if "q6_k_xl" in t or "q8_k_xl" in t or "q8_0" in t or "q6" in t or "q8" in t:
            return "q8"
        return "q4"

    @classmethod
    def _ple_prefer_rank(cls, target_stem: str, cand_stem: str) -> int:
        """分片二候选与目标 shard1 的 PLE 表匹配度：3=同一张官方表，1=未知命名，0=其他档位的表。"""
        want = cls._ple_table_kind(target_stem)
        c = (cand_stem or "").lower()
        if "q5_k_xl" in c or "q5_1" in c or "q5" in c:
            kind = "q5"
        elif "q6_k_xl" in c or "q8_k_xl" in c or "q8" in c or "q6" in c:
            kind = "q8"
        elif "q4_k_xl" in c or "iq4" in c or "q4_k_m" in c or "q4" in c:
            kind = "q4"
        else:
            kind = "?"
        if kind == want:
            return 3
        if kind == "?":
            return 1
        return 0

    def _third_party_gguf_set(self, folder: Path, label: str = "", shard1: Path | None = None):
        """2.0.1：按「用户选定的分片一 + 同目录分片二（-00002-of-0000N）」组成一组。
        返回 (root, roles, missing, total)。
        - 分片一：优先使用 picker 选中的 shard1；没有时在 folder（及一层子目录）里找唯一的 -00001-of-0000N，
          多枚且标签不能唯一命中时返回空（让用户点「安装自选模型」明确选分片一）。
        - 分片二：严格在分片一同目录里，按文件名里的「序号 -0000N-of-0000N 且总片数相同」识别；
          多个候选（例如同时有 Q4_K_XL 与 Q8_K_XL 分片二）按 PLE 表偏好（_ple_prefer_rank）+ 官方表大小
          + 同 stem/标签选择；仍缺片则返回 missing。"""
        self._third_party_shard_note = ""
        root_dir = None
        if shard1 is not None:
            cand = Path(shard1)
            if cand.is_file():
                m1 = self.THIRD_PARTY_SHARD_RE.match(cand.name)
                if m1 and int(m1.group(2)) == 1:
                    root_dir, stem, total, s1 = cand.parent, m1.group(1), int(m1.group(3)), cand
        if root_dir is None:
            roots = [folder] + ([d for d in sorted(folder.iterdir()) if d.is_dir()] if folder.is_dir() else [])
            cands = []
            for r in roots:
                for f in sorted(r.glob("*.gguf")):
                    mm = self.THIRD_PARTY_SHARD_RE.match(f.name)
                    if mm and int(mm.group(2)) == 1:
                        cands.append((r, mm.group(1), int(mm.group(3)), f))
            if not cands:
                return None, {}, [], 0
            if len(cands) > 1:
                if not label:
                    return None, {}, [], 0
                named = [c for c in cands if label.lower() in c[1].lower() or c[1].lower() in label.lower()]
                if len(named) != 1:
                    return None, {}, [], 0
                cands = named
            root_dir, stem, total, s1 = cands[0]
        # 扫描分片一同目录的所有分片
        files = []
        try:
            for f in sorted(root_dir.glob("*.gguf")):
                if not f.is_file() or f.name.lower().startswith("mmproj"):
                    continue
                mm = self.THIRD_PARTY_SHARD_RE.match(f.name)
                if mm:
                    files.append((mm.group(1), int(mm.group(2)), int(mm.group(3)), f))
        except OSError:
            files = []
        roles = {1: s1}
        missing = []
        notes = []
        for idx in range(2, total + 1):
            cands = [x for x in files if x[1] == idx and x[2] == total and x[3] != s1]

            def rank(c, _idx=idx):
                cstem, _i, _t, fp = c
                same = 1 if cstem == stem else 0
                named = 1 if label and (label.lower() in cstem.lower() or cstem.lower() in label.lower()) else 0
                ple = self._ple_prefer_rank(stem, cstem) if _idx == 2 else 0
                try:
                    sz = fp.stat().st_size
                except OSError:
                    sz = 0
                size_ok = 0
                if _idx == 2:
                    ck = self._ple_table_kind(cstem)
                    if ck == self._ple_table_kind(stem) and sz == self._PLE_TABLE_SIZES.get(ck):
                        size_ok = 1
                return (ple, size_ok, same, named, sz)

            if not cands:
                missing.append(idx)
                continue
            best = max(cands, key=rank)
            roles[idx] = best[3]
            if best[0] != stem:
                extra = ""
                if idx == 2 and self._ple_prefer_rank(stem, best[0]) == 0:
                    extra = "（与目标档位的 PLE 偏好不一致，交由引擎校验哈希）"
                notes.append(f"shard{idx} 使用共享 Engram 表：{best[3].name}{extra}")
        self._third_party_shard_note = ("；".join(notes) + "（Qwen4 UD 共享 Engram 表跨量化共享，官方按角色接收）") if notes else ""
        return root_dir, {f"shard{i}": roles[i] for i in sorted(roles)}, missing, total

    def _third_party_gguf_args(self, root: Path, roles: dict) -> list:
        args = []
        for role in ("shard1", "shard2", "shard3", "shard4", "mmproj"):
            if role in roles:
                args += ["--gguf-file", f"{role}={roles[role]}"]
        mm = sorted(root.glob("mmproj-*.gguf")) if root.is_dir() else []
        if "mmproj" not in roles and mm:
            args += ["--gguf-file", f"mmproj={mm[0]}"]
        return args

    def _install_third_party(self, confirmed: bool = False):
        if self.busy:
            return
        name = (self.third_name_var.get() or "").strip()
        if not name:
            messagebox.showerror("错误", "请填写第三方模型名称。")
            return
        folder_text = (self.third_folder_var.get() or "").strip()
        root_models = Path(self.models_root_var.get().strip() or self.models_root)
        folder = Path(folder_text) if folder_text else root_models / self._safe(name)
        if not folder.is_dir():
            messagebox.showerror("错误", f"模型文件夹不存在：\n{folder}\n请先下载，或选择正确的保存文件夹。")
            return
        python = self._python_exe()
        if python is None or not self._setup_py().is_file():
            messagebox.showerror("错误", "未找到 Strata 官方安装脚本（setup.py 与 Python 环境）。\n"
                                       "请先安装 Strata Terminal，或指定已有程序目录。")
            return
        family, model = self._infer_third_party_family_model(name, folder)
        if not family or not model:
            messagebox.showerror(
                "无法识别模型",
                f"无法从文件名/目录推断官方 --family/--model：\n{name}\n\n"
                f"当前自动识别支持 Qwen4-35B-A3B 的 GGUF 分片；\n"
                f"请把文件名改成包含 UD-IQ3_XXS / UD-Q4_K_XL 等构建名的形式。")
            return
        shard1 = getattr(self, "_third_party_shard1", None)
        if shard1 is not None:
            shard1 = Path(shard1)
            try:
                same_dir = shard1.is_file() and shard1.parent.resolve() == folder.resolve()
            except OSError:
                same_dir = False
            if not same_dir:
                shard1 = None                       # 选过的分片一不在当前文件夹，重新按文件夹找
        root, roles, missing, total = self._third_party_gguf_set(folder, name, shard1)
        if total == 0 or "shard1" not in roles:
            messagebox.showerror(
                "请选择分片一",
                f"没有找到分片一主权重文件（xxx-00001-of-0000N.gguf）。\n\n"
                f"请点击「安装自选模型」并选择分片一主权重文件安装。\n目录：{folder}")
            return
        if missing:
            miss = ", ".join(f"第 {i:05d}-of-{total:05d} 片" for i in missing)
            have = ", ".join(p.name for p in roles.values())
            messagebox.showerror(
                "分片不完整",
                f"缺少{miss}，安装无法开始。\n\n"
                f"分片一：{roles['shard1'].name}\n已有：{have}\n目录：{root}\n\n"
                f"请把分片二（Engram 表，文件名形如 xxx-00002-of-{total:05d}.gguf）放到同一目录后再试。")
            return
        shard_lines = "\n".join(f"  {role}：{p.name}" for role, p in roles.items())
        if confirmed or messagebox.askyesno(
                "确认安装第三方模型",
                f"确认安装以下第三方模型？\n\n"
                f"模型名称：{name}\n"
                f"推理规格：{model}\n"
                f"模型文件夹：{root}\n"
                f"分片：\n{shard_lines}\n\n"
                f"将调用 Strata 引擎的官方安装流程（setup.py --gguf-dir）准备模型并生成配置。"):
            pass
        else:
            return
        self._third_party_shard1 = roles["shard1"]
        self._start_cleanup_tracking([], [folder.parent.parent / "packs", self.strata_dir])
        args = [str(python), str(self._setup_py()), "--family", family, "--model", model,
                "--gguf-dir", str(root), "--custom-label", name,
                "--prepared-beside-files",
                "--models-dir", str(folder.parent),
                "--data-dir", str(self.models_root),      # 本次写盘一律落在本便携包的 runtime\models
                "--set-default-data-dir",                 # 并把全局记忆同步到本包，避免下次回落到旧副本
                "--yes", "--no-start", "--output", "human"]
        warn_line = self._third_party_foreign_data_dir()
        if warn_line:
            self._append(warn_line + "\n")
        args += self._third_party_gguf_args(root, roles)
        self._append(f"[第三方安装] 分片组：{root}（共 {total} 片）\n")
        for role, pth in roles.items():
            self._append(f"[第三方安装]   {role}：{pth.name}\n")
        _note = getattr(self, "_third_party_shard_note", "")
        if _note:
            self._append(f"[第三方安装] {_note}\n")
        try:
            want_mtp = str(self.param_vars.get("drafting").get() or "").strip().lower() == "mtp"
        except Exception:
            want_mtp = False
        if family == "qwen4-35b-a3b" and want_mtp:
            args += ["--mtp", "on"]
        self._set_busy(True, f"正在调用引擎安装 {name}…")
        self.third_status_text = f"{name}：引擎安装处理中…"
        self._update_model_status()
        if hasattr(self, "third_pbar"):
            self.third_pbar.stop()
            self.third_pbar.set(0.05)
        threading.Thread(target=self._third_party_install_worker, args=(args, name), daemon=True).start()

    def _third_party_install_worker(self, args: list, name: str):
        cancel = threading.Event()
        self._op_cancel = cancel
        since = time.time() - 5
        try:
            self.log_q.put(f"\n=== 引擎安装（第三方模型 {name}）===\n")
            pct = {"v": 0.05}

            def on_line(line: str):
                self.log_q.put(line)
                step = re.search(r"Step\s*(\d+)\s*[:：]", line)
                if step:
                    try:
                        pct["v"] = max(pct["v"], min(0.85, 0.2 + int(step.group(1)) * 0.12))
                    except ValueError:
                        pass
                    self.log_q.put(("progress", "third", pct["v"], f"{name}：{line.strip()[:160]}"))
                elif line.strip():
                    pct["v"] = min(0.9, pct["v"] + 0.002)
                    self.log_q.put(("progress", "third", pct["v"], f"{name}：{line.strip()[:160]}"))

            code = stream_cmd(args, self.strata_dir, on_line=on_line,
                              env=self._cli_env(), cancel=cancel, timeout=6 * 3600,
                              on_proc=lambda p: setattr(self, "_op_proc", p))
            if cancel.is_set():
                self.log_q.put(("pbar_stop", "third", 0.0))
                self.log_q.put(("third_status", f"{name}：已取消"))
                return
            if code != 0:
                self.log_q.put(("pbar_stop", "third", 0.0))
                self.log_q.put(("third_status", f"{name} 安装失败（退出码 {code}），详见日志"))
                return
            cfg = self._find_recent_config(since, [name.lower(), name.lower().replace(" ", "_")])
            if not cfg:
                self.log_q.put(("pbar_stop", "third", 0.0))
                self.log_q.put(("third_status", f"{name} 安装完成，但未找到引擎生成的 run config"))
                return
            self.log_q.put(("pbar_stop", "third", 1.0))
            self.log_q.put(("third_status", f"{name} 安装完成，正在生成配置…"))
            self.log_q.put(("install_done", cfg, name))
        except Exception as exc:
            self.log_q.put(("pbar_stop", "third", 0.0))
            self.log_q.put(("third_status", f"{name} 安装失败：{exc}"))
        finally:
            self._op_proc = None
            self._op_cancel = None
            self.log_q.put(("busy", False))

    def _find_recent_config(self, since: float, hints: list[str]) -> Path | None:
        try:
            cands = [p for p in self.strata_dir.glob("strata-*.json") if p.is_file() and p.stat().st_mtime >= since]
        except OSError:
            return None
        if not cands:
            try:
                cands = [p for p in self.strata_dir.glob("strata-*.json")
                         if p.is_file() and any(h and h in p.name.lower() for h in hints)]
            except OSError:
                return None
            if not cands:
                return None
            return max(cands, key=lambda p: p.stat().st_mtime)
        scored = []
        for p in cands:
            low = p.name.lower()
            score = sum(1 for h in hints if h and h in low)
            scored.append((score, p.stat().st_mtime, p))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return scored[0][2]

    def _finish_model_install(self, cfg_path, name: str):
        try:
            if cfg_path is None:
                self.log_q.put(("models_status", f"{name} 安装完成，但缺少 run config，无法自动生成配置"))
                return
            prof = profile_from_config(Path(cfg_path), name)
            def _same_path(a, b):
                return bool(a and b and os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b))))
            existing = next((p for p in self.profiles if p.get("name") == prof["name"]), None)
            if existing is not None:
                old_native = (existing.get("paths") or {}).get("native", "")
                new_native = (prof.get("paths") or {}).get("native", "")
                if old_native and new_native and not _same_path(old_native, new_native):
                    base = prof["name"]
                    used = {str(p.get("name", "")) for p in self.profiles}
                    n = 2
                    while f"{base} ({n})" in used:
                        n += 1
                    prof["name"] = f"{base} ({n})"
                    existing = None
            replaced = False
            if existing is not None:
                for i, p in enumerate(self.profiles):
                    if p is existing:
                        self.profiles[i] = prof
                        replaced = True
                        break
            if not replaced:
                self.profiles.append(prof)
            save_profiles(self.profiles)
            self.profile_cb.set(prof["name"])
            self._refresh_profile_list()
            self.profile_cb.set(prof["name"])
            self._load_selected()
            self.tabview.set("  模型与地址  ")
            self._install_running = False
            self.model_status_text = f"{name} 安装完成，已生成配置并跳转到「模型与地址」"
            self.third_status_text = f"{name} 安装完成，已生成配置"
            self._update_model_status()
            self._rebuild_versions(reset=False)
            self._append(f"\n[安装完成] {name}：已生成配置 {prof['name']}（{cfg_path}）\n")
            _pack_txt = prof["paths"].get("pack", "") or "（该模型不使用 pack 目录）"
            messagebox.showinfo("安装完成",
                                f"{name} 安装完成。\n已自动生成「模型与地址」配置：{prof['name']}\n"
                                f"模型家族：{family_display(prof.get('family') or profile_family(prof))}\n"
                                f"模型包目录：{_pack_txt}\n"
                                f"主权重：{prof['paths'].get('native', '')}")
        except Exception as exc:
            self.log_q.put(("models_status", f"{name} 配置生成失败：{exc}"))
            messagebox.showerror("配置生成失败", str(exc))


def main():
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    root = ctk.CTk()
    StrataLauncher(root)
    root.mainloop()


def selftest() -> int:
    portable = PORTABLE_RUNTIME / "strata" / "terminal"
    if not (portable / "strata.py").is_file():
        portable = PORTABLE_RUNTIME / "strata" / "terminal"
    if not (portable / "strata.py").is_file():
        portable = PORTABLE_RUNTIME / "terminal"
    sd = portable if (portable / "strata.py").is_file() else DEFAULT_STRATA_DIR
    py = sd / "python" / "python.exe"
    if not py.is_file():
        py = sd / ".venv" / "Scripts" / "python.exe"
    out = {
        "version": VERSION,
        "signature": SIGNATURE,
        "base": str(BASE),
        "strata_dir": str(sd),
        "python": str(py),
        "python_ok": py.is_file(),
        "strata_py": (sd / "strata.py").is_file(),
        "profiles": len(load_profiles()),
        "port_8080_open": port_open(8080),
        "state": load_state(),
    }
    text, data, status = http_get(8080, "/v1/models")
    out["probe"] = {"status": status, "json": bool(data)}
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "selftest.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    main()
