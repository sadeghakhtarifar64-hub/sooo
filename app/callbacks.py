from aiogram.filters.callback_data import CallbackData


class Menu(CallbackData, prefix="m"):
    a: str          # action
    c: int = 0      # chat id
    p: int = 0      # page
    u: int = 0      # user id / assignment id
    v: str = ""     # value


class Cap(CallbackData, prefix="cap"):
    u: int
