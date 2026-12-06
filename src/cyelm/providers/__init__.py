from cyelm.providers import flatpak, os_info, pacman, receipts, systemd

PROVIDERS = {
    "flatpak": flatpak.collect,
    "os": os_info.collect,
    "pacman": pacman.collect,
    "receipts": receipts.collect,
    "systemd": systemd.collect,
}

__all__ = ["PROVIDERS"]
