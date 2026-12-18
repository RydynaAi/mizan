"""Vendored Kronos model code (MIT License, Copyright (c) 2025 ShiYu).

Source: https://github.com/shiyu-coder/Kronos at commit 67b630e67f6a18c9e9be918d9b4337c960db1e9a,
files model/kronos.py and model/module.py. Changes: a relative import in kronos.py and removal of its sys.path.append("../") line.
Kronos is not published on PyPI, so it is vendored here; see LICENSE in this folder.
"""

from .kronos import Kronos, KronosPredictor, KronosTokenizer

__all__ = ["Kronos", "KronosPredictor", "KronosTokenizer"]
