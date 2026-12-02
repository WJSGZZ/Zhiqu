#!/usr/bin/env python3
"""兼容入口：实现已移到 zhiqu-shared/scripts/verification_calculations.py，旧命令与导入照常可用。"""
import importlib.util, runpy, sys
from pathlib import Path
_REAL = Path(__file__).resolve().parents[2] / 'zhiqu-shared' / 'scripts' / Path(__file__).name
if str(_REAL.parent) not in sys.path: sys.path.append(str(_REAL.parent))
if __name__ == '__main__':
    sys.argv[0] = str(_REAL); runpy.run_path(str(_REAL), run_name='__main__')
else:
    _spec = importlib.util.spec_from_file_location(__name__, _REAL); _mod = importlib.util.module_from_spec(_spec)
    sys.modules[__name__] = _mod; _spec.loader.exec_module(_mod)
