import argparse
from pathlib import Path

from . import panel

parser = argparse.ArgumentParser(description="登録ページのローカル管理")
parser.add_argument("--home", type=Path, default=Path.home() / ".ghostco")
parser.add_argument("--port", type=int, default=8765)
parser.add_argument("--research-uid", type=int)
parser.add_argument("--plain", action="store_true", help="背景の柄を表示しない")
args = parser.parse_args()
panel(args.home, args.port, args.research_uid, plain=args.plain)
