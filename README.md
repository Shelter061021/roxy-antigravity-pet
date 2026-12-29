# 洛琪希桌宠 · Antigravity 专属插件 (`roxy-pet`)

基于《无职转生》水圣级魔术师 **洛琪希·米格路迪亚** 定制的 Windows 全屏透明悬浮桌宠与 Antigravity 配套插件。

## 主要特性
- **三形态完整精灵与专属语音**：
  - `roxy_hatless`（脱帽日常）
  - `roxy_hat`（经典大法师帽 + 水球法杖/魔导书）
  - `roxy_neko`（蓝色猫耳 + 猫尾巴 + 鲷鱼烧专属菜单）
- **统一水雾玻璃风 UI**：对话气泡、悬停额度卡、极简右键菜单、投喂面板四件套统一为暮蓝水雾玻璃风格，失焦自动收起。
- **Antigravity 深度联动**：
  - 随 Antigravity Sidecar 自动启动与退出（`--follow-pid`）。
  - 鼠标悬停显示实时 5h / 周额度、上下文占用、生成速率与重置倒计时，也可一键打开完整「额度看板」。
  - 配套深浅双主题：**洛琪希·水圣**（`themes/roxy-water-dark.json` & `themes/roxy-water-light.json`）。
- **轻量顺滑的桌面互动**：
  - **轻放停驻**：慢拖轻放停在屏幕任意位置；快甩触发弹跳物理；拖到左右屏边或右键「贴边」可半身偷看。
  - **全姿势摸头适配**：站姿、猫耳趴姿、打盹睡觉、干活读魔导书、贴边偷看、吃点心均原地自然回应，不突兀切姿势。
  - **连戳生闷气与哄好**：连戳 4 下触发委屈哭哭，随机摸头哄 3～4 下逐步消气和好。
  - **小概率彩蛋**：待机或投喂最爱点心时小概率触发红礼盒探头、举三花小猫、举小白牌加油等隐藏彩蛋。
  - **全屏自动隐藏**：看全屏视频或玩游戏时自动隐藏，退出全屏后恢复。

## 运行环境
- Windows 10 / 11
- Python 3.13（`PySide6`、`Pillow`、`psutil`）
- 手动启动：`pyw -3.13 main.py`（或通过 Antigravity 插件自动托管）

## Windows 独立包

GitHub Actions 的 **Windows tests and package** 工作流会测试并生成 `RoxyAntigravityPet-Windows`。解压后运行 `RoxyAntigravityPet.exe`，并保留旁边的 `_internal` 目录。源码运行默认使用仓库目录保存设置，独立包使用 `%LOCALAPPDATA%\RoxyAntigravityPet`。可通过 `AGY_PET_DATA_DIR` 指定共享数据目录。
