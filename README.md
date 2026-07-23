# KiCad Local Agent

A completely local KiCad assistant using Ollama and `kicad-cli`. It requires no
OpenAI API key, ChatGPT subscription, hosted database, or paid server. Prompts
and project files remain on your Mac.

## One-time setup (macOS)

1. Install Homebrew from <https://brew.sh>.
2. Clone and enter the repository:

   ```sh
   git clone https://github.com/durveshpathak1989/kicad-local-agent.git
   cd kicad-local-agent
   ```

3. Run the installer:

   ```sh
   chmod +x setup-local.command start-local.command
   ./setup-local.command
   ```

The script checks or installs Ollama, Node.js, Python, and KiCad through
Homebrew; installs UI dependencies; offers to download the free
`qwen2.5-coder:7b` model; and builds the application.

## Start and use

```sh
./start-local.command
```

Open <http://localhost:3000>. Confirm Ollama, KiCad CLI, and the reference
design are available. Select a model, enter a small explicit revision, wait for
validation, and download the generated project ZIP. Press `Control-C` in the
Terminal window to stop the interface.

## Manual dependency setup

```sh
brew install ollama node python
brew install --cask kicad
ollama serve
ollama pull qwen2.5-coder:7b
cd ui
npm ci
npm run build
```

Then return to the repository root and run `./start-local.command`.

## Included artifacts

- React browser interface and dependency-free Python backend
- Bounded Ollama file-agent tools and isolated per-run workspaces
- KiCad 10 ERC, DRC, and schematic-parity validation
- ESP32 flight-controller reference project
- `kicad-reference-knowledge.zip` and optional Custom GPT instructions
- Setup/start scripts, CI workflow, architecture and security documentation

## Safety and validation

Clean ERC/DRC means only that KiCad found no enabled CAD-rule violations. It
does not validate circuit behavior, sourcing, power integrity, EMI/EMC,
thermal/mechanical performance, firmware, manufacturing yield, or flight
safety. The bundled board is a production-intent prototype, not a qualified
flight product. Fresh KiCad results take precedence over saved reports.

All services bind to localhost. Never expose ports 3000, 8765, or 11434 to the
internet. Read [SECURITY.md](SECURITY.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## License

MIT. Generated electronics require independent engineering, regulatory,
manufacturing, and safety review.
