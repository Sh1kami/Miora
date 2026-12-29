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

# Policy is separate from observed client/account state.
CLIENT_POLICY = {
    "steam": ("Официальный Steam: запуск по AppID с проверенной регистрацией. -silent по согласию открывает клиент в трее; вход может появиться.", "https://help.steampowered.com/en/faqs/view/0188-6BB7-D467-08E1"),
    "epic": ("Официальный Epic Launcher; нет подтверждённого режима без окон. После игры клиент может открываться.", "https://www.epicgames.com/help/c-32735058/c-36403860/a17841211"),
    "ea": ("EA app: штатные фоновые службы управляются настройками самого клиента.", "https://help.ea.com/en/articles/technical-issues/troubleshoot-ea-app-error-codes/"),
}
def list_providers():
    return [{"id": k, "name": v[0], "store": v[1], "note": v[2],
             "account": "not_connected", "library": "not_available",
             "directInstall": "unknown", "launchWithoutClient": "unknown",
             "clientPolicy": CLIENT_POLICY.get(k,("Официальный клиент используется вручную при необходимости; режим фоновой работы не подтверждён.",None))[0],
             "clientDocs": CLIENT_POLICY.get(k,(None,None))[1],
             "clientAutomation": "opt_in_source_unverified" if k=="steam" else "manual_only",
             "customInstallPath": "vendor_installer_only"}
            for k,v in PROVIDERS.items()]
