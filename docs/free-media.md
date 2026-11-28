# Free media engines (Flashloop alternatives)

Goldloop makes its videos and pictures with free services, chained so the next one takes over when one is
out of quota, has no key, or is down. The last link is always local, so a video never fails.

| Job | Chain (best first) | Keys |
|---|---|---|
| Pictures | Vercel free credit > Cloudflare FLUX (10,000 free neurons/day) > Together > Pollinations (no key) > drawn fallback | existing |
| Voice-over | Cloudflare MeloTTS/Aura > Pollinations openai-audio (no key) > Kokoro-82M (Apache-2.0, local) > Piper > espeak-ng | none required |
| Stock photos/video | Pexels > Pixabay > Openverse (CC0/CC-BY, no key) > NASA (public domain, no key) | PEXELS_API_KEY, PIXABAY_API_KEY (free) |
| Sound effects/loops | Freesound (CC0 only) > Openverse audio > built-in synth | FREESOUND_API_KEY (free) |
| AI video clips | Pollinations video (your free key, if its tier includes video) | POLLINATIONS_TOKEN |
| Premium | Flashloop, in your Claude app, once it has credits (docs/flashloop.md) | credits |

Every stock item is saved with a `.credit.txt` (author, licence, page) for the video description.
Non-commercial (NC) licences are rejected. Brands, characters and real named people are refused.

Ready-made tools these come from: the Pollinations MCP server (`@pollinations/model-context-protocol`), the Kokoro
TTS MCP servers (Kokoro-82M), `mcp-server-pexels`, `ffmpeg-mcp`. Those MCP servers run on a computer
(npx/uv), and you're on a phone, so Goldloop calls the same services directly from its server.

Not used: **Open Higgsfield** is a free open-source studio, but every generation runs on Muapi.ai and is paid
per use, so Goldloop only uses it from the ad wallet after real sales (`MUAPI_API_KEY`). Hugging Face
stopped free inference credits for free accounts on Oct 15, 2026.

Kokoro voice: set the GitHub repo variable `KOKORO=1` (bigger image: it adds PyTorch). Without it, espeak-ng
(robotic) is the local fallback behind the two free cloud voices.
