"""binds_runtime.py
Everything about BINDS that must survive a tab rebuild."""

from tabs.binds.binds_config import BindsConfig
from tabs.binds.binds_keyboard import KeyboardBindRouter


class BindsRuntime:
    def __init__(self, state):
        self.config = BindsConfig.load()
        self.keyboard_router = KeyboardBindRouter()
