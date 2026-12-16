"""光遇国际服 SkyBot:协议层 / 游戏客户端 / 服务端 / QQ 机器人。

这一包对外只露三样东西:
  SkyBot   -- QQ 机器人(OneBot 反向 WS)
  SkyClient -- 游戏协议客户端
  serve_*  -- 本地服务端(标准游戏口 + 机器人管理口)
"""
__version__ = "1.0.0"

from .game import GameError, SkyClient, catalog, make_client  # noqa: E402
from .bot import SkyBot, load_config  # noqa: E402

__all__ = ["__version__", "SkyBot", "SkyClient", "GameError", "catalog", "make_client",
           "load_config"]
