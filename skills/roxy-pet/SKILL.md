---
name: roxy-pet
description: Manage the floating Roxy Migurdia Antigravity desktop pet plugin (full-screen overlay with 5h/weekly quota HUD, context monitor, and 3 Roxy forms: hatless, wizard hat, neko).
---

# 洛琪希全屏悬浮桌宠（roxy-pet）

This plugin runs a full-screen, always-on-top transparent PySide6 Roxy Migurdia desktop pet paired with Antigravity's native `pet-bridge` sidecar (`sidecars/pet-bridge`).

- **Auto-start & auto-exit**: When Antigravity starts (with this plugin enabled), the `pet-bridge` sidecar automatically launches the floating Roxy pet (`--follow-pid=<sidecar_pid>`). When Antigravity closes or the plugin is disabled, Roxy exits automatically within 2 seconds with zero leftover background processes.
- **Live Quota & Context HUD**: Displays live 5-hour / weekly remaining quota, token speed, and active conversation context right above Roxy.
- **Three Roxy Forms**: `roxy_hatless` (洛琪希·脱帽), `roxy_hat` (洛琪希·法师帽), `roxy_neko` (洛琪希·猫耳).
- **Sidecar Console**: Users can open `[洛琪希桌宠](sidecar://roxy-pet/pet-bridge/)` in the auxiliary pane to view quota details, switch Roxy forms, adjust HUD style, or toggle auto-launch.
