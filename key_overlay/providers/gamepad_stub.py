"""将来拡張用: ゲームパッド（XInput）入力プロバイダのスケルトン。

XInput (`xinput1_4.dll` の `XInputGetState`) は読み取り専用のポーリング API であり、
グローバルフックを使わないためアンチチート環境でも安全に併用しやすい。

実装を追加する際の指針:
1. 120Hz 程度のバックグラウンドスレッドで `XInputGetState(user_index, byref(state))` を取得
2. 前フレームの `wButtons` ビットマスクとの差分から `InputAction.PRESS` / `RELEASE` を発行
3. 左スティック (`sThumbLX`, `sThumbLY`) にデッドゾーンを適用して 8 方向へ正規化
4. `InputManager.register(XInputGamepadProvider())` を `main.py` に 1 行追加するだけで統合完了
"""

from __future__ import annotations

from ..models import DeviceType
from .base import EventCallback, InputProvider


class XInputGamepadProviderStub(InputProvider):
    """ゲームパッド対応を追加する際の拡張ポイントとなるスタブクラス。"""

    def __init__(self, user_index: int = 0, poll_hz: int = 120) -> None:
        self.user_index = user_index
        self.poll_hz = poll_hz

    @property
    def name(self) -> str:
        return f"XInputGamepadProviderStub(pad={self.user_index})"

    @property
    def device_types(self) -> tuple[DeviceType, ...]:
        return (DeviceType.GAMEPAD,)

    def start(self, callback: EventCallback) -> None:
        raise NotImplementedError(
            "XInput ゲームパッドプロバイダは将来拡張用のスタブです。"
            "xinput1_4.dll の XInputGetState ポーリングを実装してください。"
        )

    def stop(self) -> None:
        return
