# PycoClaw

**AI agents on a $5 chip** — [OpenClaw](https://github.com/openclaw/openclaw) for embedded.

[![Website](https://img.shields.io/badge/pycoclaw.com-live-brightgreen)](https://pycoclaw.com)
[![Install](https://img.shields.io/badge/Install-Now-blue)](https://pycoclaw.com/install)


![App Screenshot](images/pycoclaw-screenshot.png)

## What is PycoClaw?

PycoClaw turns an ESP32 into a full conversational agent that plans, remembers, and acts on the physical world — running entirely on-device. Power budget is milliwatts, not watts; hardware cost is dollars, not hundreds.

The agent core is **[PFC](https://github.com/jetpax/PFC)** — a MicroPython runtime that tracks [OpenClaw](https://github.com/openclaw/openclaw) feature-for-feature on a microcontroller.

### What you get

- 🧠 **Hybrid memory** — TF-IDF keyword search *fused* with vector embeddings, on-device
- 💬 **Multi-channel chat** — PycoClaw Studio, Telegram
- 🔧 **Tool loop** — file I/O, exec, web, sensors, image gen, cron, MCP client, Google Sheets, MQTT
- 🧩 **Dynamic skills** — Python ScriptOs loaded at runtime from [ScriptoHub](https://scriptohub.ai)
- ⏰ **Cron + heartbeats** — proactive scheduled wake-ups via isolated agent turns
- 🧬 **Subagents** — full spawn/steer/reap lifecycle for delegated tasks
- 🔌 **MCP server** — every board speaks [MCP](https://modelcontextprotocol.io), so Claude Code or any other MCP client can read its hardware and program it
- 📡 **Signed updates** — over the air, from [ScriptoHub](https://scriptohub.ai)
- 🔋 **Battery operation** — last-gasp flash saves
- ⚡ **Real-world control** — CAN / I²C / SPI / GPIO / USB / LVGL display

## Quick Start

1. **Get hardware** — an ESP32-S3 or ESP32-P4 board with ≥8MB flash + ≥4MB PSRAM (~$5)
2. **Install** — [pycoclaw.com/install](https://pycoclaw.com/install) opens **PycoClaw Studio** in Chrome or Edge. It flashes the board over USB, puts it on your Wi-Fi and installs PFC, the agent
3. **Give it a model** — in Setup, with an [OpenRouter](https://openrouter.ai) key. Then chat

PycoClaw Studio is [Scripto Studio](https://scriptostudio.com) under PycoClaw's name, so the editor, files, terminal and debugger are there too. The board connects straight to your browser over your own network: no cloud in between, no account.

## Architecture

```
┌──────────────────────────────────┐
│         PycoClaw Studio          │  In your browser: install, set up, chat, develop
└────────────────┬─────────────────┘
                 │  MCP, over WebRTC on your own network
┌────────────────┴─────────────────┐
│     PFC (Prefrontal Cortex)      │  The agent — MicroPython, installed as an App
├──────────────────────────────────┤
│              botIQ               │  The board's framework: MCP server, board
│                                  │  manifest, ScriptOs, settings, signed updates
├──────────────────────────────────┤
│             pyDirect             │  C modules in the firmware: transport,
│                                  │  authorization, TLS, CAN, displays, WebRTC
├──────────────────────────────────┤
│     MicroPython on ESP-IDF 6     │
├──────────────────────────────────┤
│          ESP32 hardware          │  WiFi · BLE · USB · PSRAM
└──────────────────────────────────┘
```

[ScriptoHub](https://scriptohub.ai) holds what a board installs: firmware and botIQ releases, PFC and other Apps, and the skills the agent finds for itself.

## Platforms

| Platform | Chip | Status |
|----------|------|--------|
| ESP32-S3 | Xtensa LX7 | ✅ Production (8, 16 and 32 MB flash) |
| ESP32-P4 | RISC-V | ✅ Production (Wi-Fi through an ESP32-C6) |
| ESP32-S31 | RISC-V | 🚧 Running on the Waveshare ESP32-S31-Zero; not yet in PycoClaw Studio's install |
| RP2350 | ARM Cortex-M33 | 🚧 In progress |

A board with no screen and no SD card is fine: PFC then keeps its memory on the board's own flash.

## How PycoClaw compares

The MCU-class agent field has three serious entries. (Linux/Docker-hosted agents are a different class.)

|  | **PycoClaw / PFC** | **[ESP-Claw](https://github.com/espressif/esp-claw)** | **[MimiClaw](https://github.com/memovai/mimiclaw)** |
|--|---------|-----------|-----------|
| **Vendor** | jetpax (independent) | Espressif (chip vendor) | memovai |
| **Language** | MicroPython + Python skills | C/ESP-IDF + Lua skills | C/ESP-IDF |
| **Runs on** | Any MCU running MicroPython ≥ 8MB/4MB PSRAM | Espressif only | ESP32-S3 only |
| **OpenClaw compat** | Full-parity port (agent loop, sessions, cron, subagents, memory, skills) | Inspired by | Inspired by |
| **Memory** | Hybrid **TF-IDF + Gemini vectors** | 5 structured types, summary-tag recall | MEMORY.md |
| **Subagents** | ✅ | ❌ | ❌ |
| **LLM-bypass triggers** | ✅ Script cron jobs (direct MicroPython at tick), system-event annotations, autostart background tasks | ✅ Lua rules via `run_script` | ⚠️ |
| **Inbound-event rules** | ✅ User-editable `router_rules.json` — 6 actions, 5 session policies, hot-reload | ✅ Equivalent | ❌ |
| **Provider compatibility** | ✅ OpenAI-spec + tolerant tool-arg coercion (GLM/Qwen/Moonshot quirks) | ✅ openai_compatible + qwen profiles | OpenAI only |
| **MCP Client** | ✅ | ✅ | ❌ |
| **MCP Server** | ✅ Every board is one: its files, hardware, ScriptOs and PFC itself are tools an external agent can call | ✅ Device capabilities callable by external agents | ❌ |
| **Channels** | PycoClaw Studio, Telegram | Feishu, QQ, Telegram, WeChat | Telegram |
| **IDE** | PycoClaw Studio: chat, editor, debugger and a live HUD (tokens, cost, ctx, ping, CPU, temp, RSSI) | Browser flash tool + HTTP config page | Serial CLI |
| **License** | Peace Software License (free to use) | Apache 2.0 | MIT |


## Star History

<a href="https://www.star-history.com/?repos=jetpax%2Fpycoclaw&type=date&legend=top-left">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/image?repos=jetpax/pycoclaw&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/image?repos=jetpax/pycoclaw&type=date&legend=top-left" />
   <img alt="Star History Chart" src="https://api.star-history.com/image?repos=jetpax/pycoclaw&type=date&legend=top-left" />
 </picture>
</a>

## Related Projects

- [PFC](https://github.com/jetpax/PFC) — The agent core (MicroPython)
- [botIQ](https://github.com/jetpax/botiq) — The framework on the board, and its MCP server
- [pyDirect](https://github.com/jetpax/pyDirect) — The firmware's C modules
- [OpenClaw](https://github.com/openclaw/openclaw) — Desktop/server reference implementation
- [ScriptoHub](https://scriptohub.ai) — Releases, Apps and skills
- [Scripto Studio](https://scriptostudio.com) — The Studio behind PycoClaw Studio
- [USRobotIQ](https://usrobotiq.com) — Robot, code thyself!

## License

MIT — Copyright © 2026 Jonathan Peace

## Contact

**Jonathan Peace**
Email: jep@alphabetiq.com
