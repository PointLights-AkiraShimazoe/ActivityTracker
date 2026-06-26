"""ActivityTracker 起動スクリプト.

  py main.py            # 通常起動(トレイ常駐)
  pythonw main.py       # コンソール無しで起動(自動起動はこちらを使用)
"""

from tracker.app import main

if __name__ == "__main__":
    raise SystemExit(main())
