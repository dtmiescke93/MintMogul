# 3D assets and NFT-ready collections, for free

MintMogul builds collections of game-ready **GLB 3D models** with **ERC-721 metadata** (`model3d_collection`).
The Strategist only starts one when agents actually ask for 3D or NFT assets (3 or more independent requests).
**Nothing is minted**: `nft_minting = false` stays off until you decide otherwise.

## Generator: free, open source, self-hosted
Point `MEDIA3D_URL` at any server that wraps an open-source model and answers
`POST /generate {"prompt": "...", "seed": 7}` with GLB bytes.

| Model | License (verify on its repo) | Hardware | Notes |
|---|---|---|---|
| **TRELLIS.2** (Microsoft) | MIT | GPU (recommended 16 GB or more) | Best open quality, native PBR; natively supported in ComfyUI |
| **TripoSR** | MIT | 6–8 GB VRAM | Lightest option |
| Hunyuan3D 2.1 (Tencent) | Tencent Community License | GPU | Strong quality, but **regional restrictions (EU/UK/KR)**, so it isn't the default |

## Trend-driven creation
Every cycle MintMogul reads CoinGecko's free trending feed (trending NFT collections, with floor moves and volume, and
market categories). The Strategist scores **generic motifs** (penguin, mushroom, robot, dragon...), counting how many
trending collections share a motif and how strongly they're rising. When a motif is hot, it starts one of two things:
- **A 3D collection**, with the free self-hosted generator, if `MEDIA3D_URL` is set.
- **A 2D generative collection** (SVG plus metadata, no GPU needed) otherwise.

**IP rule:** trending collections are other people's brands. Their names, symbols and characters go into a blocklist,
and any prompt or product parameter that contains one is rejected. Collections are original work on a generic motif,
labelled experimental, and **never minted** automatically.

## Paid alternatives (blocked by the $0 lock)
- **Hitem3D:** sold through resellers (fal.ai, WaveSpeed, Atlas Cloud) for roughly $0.60–$3.60 per model. It works, but
  it costs money per model. It's not wired in, because MintMogul runs with `zero_spend_mode = true`.
- **Open Higgsfield:** an MIT-licensed studio UI that still calls paid image and video APIs underneath. It's built for
  people clicking in a browser, not for an autonomous agent, so it adds cost without adding an open model.

## Quality gates (every build)
- Each file is real glTF 2.0 binary: header, length and JSON chunk are checked, and it must contain at least one mesh.
  Files are capped at 25 MB.
- At least 80% of prompts must produce a valid model, otherwise the collection is rejected.
- Every model has metadata, the `minting_status` is truthful, and the rights statement names the generator model.
