from dataclasses import dataclass
from typing import Optional
import arcade
from arcade.gui import UIAnchorLayout, UIBoxLayout, UIFlatButton, UILabel, UIView
from src.constants import SCREEN_H, SCREEN_W, TITLE
from src.logger import get_logger, LoggerConfig

from entity.entitys import *

# ===== 之後要接的網路層（預留 API，不做事） =====
class NetStub:
    def __init__(self):
        self.connected = False

    # 之後會改成 socketio.Client(...).connect(url, transports=['websocket'])
    async def connect(self, url: str):
        """連到伺服器。成功後 self.connected=True。"""
        # 之後：await sio.connect(url, transports=['websocket'])
        self.connected = True

    async def send_input(self, payload: dict):
        """把玩家輸入送去 server。payload 例：{'ax':0.0,'ay':0.0,'btn':0}"""
        # 之後：await sio.emit('input', payload)
        pass

    def apply_server_state(self, snapshot: dict):
        """收到 server 權威狀態時的和解/覆蓋入口。"""
        # 之後：本地 prediction 和解
        pass

    async def close(self):
        """關閉連線。"""
        # 之後：await sio.disconnect()
        self.connected = False

# ========= 視圖：主選單（使用 UIView，自動管理 UIManager） =========
class MenuView(UIView):
    def __init__(self):
        super().__init__()
        self.net = NetStub()

        # 版面：置中一組垂直按鈕
        anchor = UIAnchorLayout()
        self.add_widget(anchor)

        vbox = UIBoxLayout(space_between=14)
        anchor.add(child=vbox, anchor_x="center_x", anchor_y="center_y")

        # 樣式：用 DEFAULT_STYLE 複製後微調字型與顏色（可選）
        style = UIFlatButton.DEFAULT_STYLE.copy()
        for state in ("normal", "hover", "press", "disabled"):
            style[state]["font_name"] = ["思源黑體 Bold"]
        style["disabled"]["font_color"] = arcade.color.GRAY


        # 兩個「禁用」按鈕
        btn_single = UIFlatButton(text="Single Player (disabled)", width=260, height=56, style=style)
        btn_multi  = UIFlatButton(text="Multiplayer (disabled)", width=260, height=56, style=style)
        # btn_single.disabled = True
        btn_multi.disabled  = True
        vbox.add(btn_single)
        vbox.add(btn_multi)

        @btn_single.event("on_click")
        def _start_single(_e):
            self.window.show_view(GameView("single"))

        # 標題說明
        self.label_title = UILabel(
            text=TITLE, font_size=36, text_color=arcade.color.WHITE
        )
        # 上方置中
        anchor.add(self.label_title, anchor_x="center_x", anchor_y="top", align_y=-60)

    # UIView 會自動在 on_show_view 時啟用 UIManager，on_hide_view 時停用
    def on_show_view(self):
        super().on_show_view()
        self.window.background_color = arcade.color.BLACK

class GameView(UIView):
    def __init__(self, mode: str):
        super().__init__()
        if mode == "multi":
            self.sync_state: Optional[dict] = None
            self.mode = "multi"
        else:
            self.mode = "single"
        self.player_hp = 10

        self.r_outer = 8       # 外徑
        self.border = 2
        self.player_speed = 1800
        self.player = PlayerCircle(r=self.r_outer, x=SCREEN_W/2, y=SCREEN_H/2)
        self.test_enemy = PlayerCircle(r=10, x=100, y=100, vx=100, vy=150, outline=arcade.color.RED)

        self.player_entitys: list[PlayerCircle] = [self.player, self.test_enemy]
        self._move_state = {"up": False, "down": False, "left": False, "right": False}

    def on_show_view(self):
        super().on_show_view()
        self.window.background_color = arcade.color.BLACK

    def on_draw(self):
        self.clear()
        self.test_enemy.draw()
        self.player.draw()

    # ===== Game Logic =====
    def on_update(self, delta_time: float):
        super().on_update(delta_time)
        vx = self._axis_value("right") - self._axis_value("left")
        vy = self._axis_value("up") - self._axis_value("down")
        # self.player.vx = vx * self.player_speed
        # self.player.vy = vy * self.player_speed
        self.player.move_toward(vx, vy, self.player_speed,)

        for b in self.player_entitys:
            b.step(delta_time)
            b.clamp(self.window.width, self.window.height)

        n = len(self.player_entitys)
        for i in range(n):
            for j in range(i+1, n):
                a, b = self.player_entitys[i], self.player_entitys[j]
                # 快速剔除
                dx = b.x - a.x; dy = b.y - a.y
                if dx*dx + dy*dy > (a.r + b.r)*(a.r + b.r): 
                    continue
                player_entity_bounce(a, b)
        

    def on_key_press(self, symbol: int, modifiers: int):
        super().on_key_press(symbol, modifiers)
        if symbol == arcade.key.W:
            self._move_state["up"] = True
        elif symbol == arcade.key.S:
            self._move_state["down"] = True
        elif symbol == arcade.key.A:
            self._move_state["left"] = True
        elif symbol == arcade.key.D:
            self._move_state["right"] = True

    def on_key_release(self, symbol: int, modifiers: int):
        super().on_key_release(symbol, modifiers)
        if symbol == arcade.key.W:
            self._move_state["up"] = False
        elif symbol == arcade.key.S:
            self._move_state["down"] = False
        elif symbol == arcade.key.A:
            self._move_state["left"] = False
        elif symbol == arcade.key.D:
            self._move_state["right"] = False

    def _axis_value(self, direction: str) -> int:
        return 1 if self._move_state[direction] else 0

# ===== Main Window =====

class GameWindow(arcade.Window):
    def __init__(self):
        super().__init__(SCREEN_W, SCREEN_H, TITLE, resizable=False)

def main():
    arcade.load_font("../assets/fonts/SourceHanSansTC-Bold.otf")
    win = GameWindow()
    win.show_view(MenuView())
    arcade.run()

if __name__ == "__main__":
    main()
