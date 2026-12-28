"""在没有个人数据的新目录里放入虚构示例，让程序能运行。用法：python scripts/init_demo.py
只要已有 portfolio/holdings.csv 就不做任何事，不会覆盖真实数据。"""
import shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(root=ROOT):
    if (root / "portfolio/holdings.csv").exists():
        return False
    for p in sorted((root / "demo").rglob("*")):
        q = root / p.relative_to(root / "demo")
        if p.is_file() and not q.exists():
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, q)
    return True


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print("已放入虚构示例数据" if main() else "已有持仓文件，没有改动")
