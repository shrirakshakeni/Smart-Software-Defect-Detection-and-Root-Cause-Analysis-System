# utils/path_fix.py
# Import this at the top of any module that needs guaranteed root-level imports.
import os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
