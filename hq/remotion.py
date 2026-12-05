"""Remotion video engine for Goldloop: product promos as React compositions, rendered by Remotion when it is installed.

Built from Remotion's own agent skills (vendor/skills-remotion: remotion-best-practices, captions, render) - the
rules it follows: every motion is driven by useCurrentFrame() + interpolate()/spring() (no CSS animations), images
through <Img>, scenes in <Sequence>/<Series>, fps 30, 1080x1920 for Shorts/Reels/TikTok, props passed as JSON.

  scenes(images, title, lines, cta)  -> props for the composition (one scene per image, caption per scene)
  write_project(dir)                 -> a small Remotion project (package.json + src/) MIDAS can render from
  ready()                            -> True when node + the project's node_modules/remotion exist
  render(props, out)                 -> mp4 path, or None (MIDAS then uses its ffmpeg promo instead)
  advice(task)                       -> the matching Remotion skill text for an agent writing a video

Setup (owner, once, on the server): `npm i` inside REMOTION_DIR (default data/remotion). Nothing downloads on its own.
License: Remotion is free for individuals and companies of up to 3 people; bigger companies need a Remotion company
license (remotion.pro). REMOTION=off turns this path off.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = Path(os.environ.get("REMOTION_DIR") or ROOT / "data" / "remotion")
FPS = 30

PACKAGE = {
    "name": "goldloop-video", "private": True, "version": "1.0.0",
    "scripts": {"render": "remotion render src/index.ts Promo out.mp4"},
    "dependencies": {"remotion": "^4.0.0", "@remotion/cli": "^4.0.0", "react": "^18.3.1", "react-dom": "^18.3.1"},
}

INDEX = """import {registerRoot} from 'remotion';
import {Root} from './Root';
registerRoot(Root);
"""

ROOT_TSX = """import React from 'react';
import {Composition} from 'remotion';
import {Promo, promoDuration} from './Promo';

const defaults = {title: 'Goldloop', cta: 'Shop now - link in bio', scenes: [], seconds: 3};

export const Root: React.FC = () => (
  <Composition
    id="Promo"
    component={Promo}
    fps={30}
    width={1080}
    height={1920}
    durationInFrames={90}
    defaultProps={defaults}
    calculateMetadata={({props}) => ({durationInFrames: promoDuration(props)})}
  />
);
"""

PROMO_TSX = """import React from 'react';
import {AbsoluteFill, Img, Series, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';

type Scene = {image: string; caption: string};
type Props = {title: string; cta: string; scenes: Scene[]; seconds: number};

export const promoDuration = (p: Props) => Math.max(1, p.scenes.length) * Math.round(p.seconds * 30) + 45;

const Shot: React.FC<{scene: Scene; frames: number}> = ({scene, frames}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const zoom = interpolate(frame, [0, frames], [1, 1.08], {extrapolateRight: 'clamp'});
  const rise = spring({frame, fps, config: {damping: 200}});
  const fade = interpolate(frame, [0, 8, frames - 8, frames], [0, 1, 1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill style={{backgroundColor: '#0b0b0c', opacity: fade}}>
      <Img src={scene.image} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover',
        filter: 'blur(28px) brightness(0.6)'}} />
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', transform: `scale(${zoom})`}}>
        <Img src={scene.image} style={{width: 1000, maxHeight: 1400, objectFit: 'contain', borderRadius: 28,
          boxShadow: '0 30px 80px rgba(0,0,0,0.45)'}} />
      </AbsoluteFill>
      {scene.caption ? (
        <AbsoluteFill style={{justifyContent: 'flex-end', alignItems: 'center', paddingBottom: 260}}>
          <div style={{transform: `translateY(${(1 - rise) * 40}px)`, opacity: rise, maxWidth: 940, textAlign: 'center',
            fontFamily: '-apple-system, "SF Pro Display", Inter, Helvetica, Arial, sans-serif', fontWeight: 700,
            fontSize: 62, lineHeight: 1.15, color: 'white', background: 'rgba(0,0,0,0.55)', padding: '22px 34px',
            borderRadius: 22}}>{scene.caption}</div>
        </AbsoluteFill>
      ) : null}
    </AbsoluteFill>
  );
};

const End: React.FC<{title: string; cta: string}> = ({title, cta}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame, fps, config: {damping: 200}});
  return (
    <AbsoluteFill style={{backgroundColor: '#0b0b0c', justifyContent: 'center', alignItems: 'center', gap: 30,
      fontFamily: '-apple-system, "SF Pro Display", Inter, Helvetica, Arial, sans-serif', color: 'white',
      textAlign: 'center', padding: 80}}>
      <div style={{fontSize: 76, fontWeight: 800, transform: `scale(${0.9 + 0.1 * s})`, opacity: s}}>{title}</div>
      <div style={{fontSize: 46, opacity: s, color: '#f5c542'}}>{cta}</div>
    </AbsoluteFill>
  );
};

export const Promo: React.FC<Props> = ({title, cta, scenes, seconds}) => {
  const per = Math.round(seconds * 30);
  return (
    <AbsoluteFill style={{backgroundColor: '#0b0b0c'}}>
      <Series>
        {scenes.map((s, i) => (
          <Series.Sequence key={i} durationInFrames={per}>
            <Shot scene={s} frames={per} />
          </Series.Sequence>
        ))}
        <Series.Sequence durationInFrames={45}>
          <End title={title} cta={cta} />
        </Series.Sequence>
      </Series>
    </AbsoluteFill>
  );
};
"""


def scenes(images, title, lines=None, cta="Shop now - link in bio", seconds=3.0):
    """Props for the Promo composition. images: local paths or https links; lines: one caption per image."""
    lines = list(lines or [])
    out = []
    for i, im in enumerate(images):
        src = str(im)
        if not src.startswith(("http://", "https://", "file://")):
            src = Path(src).resolve().as_uri()
        out.append({"image": src, "caption": (lines[i] if i < len(lines) else "")[:90]})
    return {"title": (title or "")[:60], "cta": cta[:60], "scenes": out, "seconds": float(seconds)}


def write_project(d=None):
    d = Path(d or DIR)
    (d / "src").mkdir(parents=True, exist_ok=True)
    files = {d / "package.json": json.dumps(PACKAGE, indent=2), d / "src" / "index.ts": INDEX,
             d / "src" / "Root.tsx": ROOT_TSX, d / "src" / "Promo.tsx": PROMO_TSX}
    for f, txt in files.items():
        if not f.exists() or f.read_text() != txt:
            f.write_text(txt)
    return d


def ready(d=None):
    d = Path(d or DIR)
    if str(os.environ.get("REMOTION", "on")).lower() in ("0", "off", "false", "no"):
        return False
    return bool(shutil.which("npx") and (d / "node_modules" / "remotion").is_dir())


def render(props, out, d=None, timeout=900, runner=None):
    """Render the Promo composition to out (mp4). Returns out, or None when Remotion isn't installed or fails."""
    d = write_project(d)
    if runner is None and not ready(d):
        return None
    pf = d / "props.json"
    pf.write_text(json.dumps(props))
    cmd = ["npx", "remotion", "render", "src/index.ts", "Promo", str(Path(out).resolve()), f"--props={pf}",
           "--codec=h264", "--crf=23", "--log=error"]
    try:
        (runner or subprocess.run)(cmd, cwd=str(d), check=True, timeout=timeout, capture_output=True)
    except Exception:
        return None
    return str(out) if Path(out).exists() else None


def advice(task="product promo short video", chars=2400):
    try:
        from hq import playbooks
        return playbooks.for_job("video", task, chars=chars)
    except Exception:
        return ""
