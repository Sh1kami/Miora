"""Explicit capability registry, not accounts or entitlements."""
PROVIDERS = {
    "steam": ("Steam", "https://store.steampowered.com/", "Steam OpenID identity ≠ library/installation"),
    "epic": ("Epic Games", "https://store.epicgames.com/", "Прямой доступ к библиотеке не подтверждён"),
    "gog": ("GOG", "https://www.gog.com/", "Автономные установщики доступны только владельцу через GOG"),
    "ubisoft": ("Ubisoft Connect", "https://store.ubisoft.com/", "Для совместимых игр нужен официальный клиент"),
    "ea": ("EA app", "https://www.ea.com/games", "Установка и запуск через EA, если требуются игрой"),
    "xbox": ("Xbox", "https://www.xbox.com/games", "Установка через Xbox / Microsoft Store"),
    "battle": ("Battle.net", "https://shop.battle.net/", "Установка через официальный клиент"),
    "rockstar": ("Rockstar Games", "https://store.rockstargames.com/", "Установка через официальный клиент, если требуется"),
    "amazon": ("Amazon Games", "https://gaming.amazon.com/", "Доступ и условия проверяются у продавца"),
}

def list_providers():
    return [{"id": k, "name": v[0], "store": v[1], "note": v[2],
             "account": "not_connected", "library": "not_available",
             "directInstall": "unknown", "launchWithoutClient": "unknown"}
            for k,v in PROVIDERS.items()]
