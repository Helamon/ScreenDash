"""应用名与版本号的唯一来源。

以前版本号在 desktop.py 和 editor_server.py 各硬编码一份，改一次要动两个地方，
迟早会出现界面显示 1.0.0、接口返回 1.0.1 的不一致。所有对外暴露版本的地方都从这里取。
"""

APP_NAME = "ScreenDash"
APP_VERSION = "2.2.0"
TASKBAR_ID = 'ScreenDash.Studio.Desktop'
