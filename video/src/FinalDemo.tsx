import type { CSSProperties, ReactNode } from "react";
import {
  AbsoluteFill,
  Audio,
  Easing,
  interpolate,
  OffthreadVideo,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

type Subtitle = { text: string; start: number; end: number };
type Visual =
  | { kind: "title"; kicker: string; headline: string; lines: string[] }
  | { kind: "clip"; clip: string; src: string; phone?: boolean }
  | { kind: "stats"; items: [string, string][] }
  | { kind: "flow"; steps: [string, string][] }
  | { kind: "decisions"; counts: [string, number][]; approved: string[] }
  | { kind: "bars"; bars: { label: string; before: number; after: number; pairs: number; verdict: string; change: string }[] }
  | { kind: "checks"; items: [string, string][] };
export type Scene = {
  id: string; title: string; caption: string; narration: string; audio: string;
  seconds: number; speech_seconds: number; subtitles: Subtitle[]; visual: Visual;
};
export type Data = { fps: number; width: number; height: number; lead: number; scenes: Scene[]; total_seconds: number };

const INK = "#14221e";
const GREEN = "#234b3f";
const AMBER = "#d08a3a";
const CREAM = "#f6f3ec";
const FONT = "'Segoe UI', system-ui, sans-serif";

const useT = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return { frame, fps, t: frame / fps };
};

function Rise({ delay = 0, children, style }: { delay?: number; children: ReactNode; style?: CSSProperties }) {
  const { frame, fps } = useT();
  const p = spring({ frame: frame - delay, fps, config: { damping: 200 } });
  return <div style={{ opacity: p, transform: `translateY(${(1 - p) * 24}px)`, ...style }}>{children}</div>;
}

function Backdrop() {
  const { frame } = useT();
  const shift = interpolate(frame, [0, 9000], [0, 200]);
  return (
    <AbsoluteFill style={{ background: `radial-gradient(circle at ${30 + shift / 10}% 20%, #2c5c4d 0%, ${GREEN} 38%, ${INK} 100%)` }}>
      <svg width="1280" height="720" style={{ position: "absolute", opacity: 0.08 }}>
        {Array.from({ length: 14 }, (_, i) => (
          <line key={i} x1={i * 100 - shift} y1={0} x2={i * 100 + 300 - shift} y2={720} stroke="#fff" strokeWidth={1} />
        ))}
      </svg>
    </AbsoluteFill>
  );
}

function Header({ scene, index, count }: { scene: Scene; index: number; count: number }) {
  return (
    <div style={{ position: "absolute", top: 22, left: 40, right: 40, display: "flex", alignItems: "center", gap: 16, fontFamily: FONT }}>
      <Rise>
        <div style={{ background: AMBER, color: "#fff", fontWeight: 700, fontSize: 22, padding: "6px 16px", borderRadius: 8 }}>{scene.title}</div>
      </Rise>
      <Rise delay={6} style={{ flex: 1 }}>
        <div style={{ color: "#e8efe9", fontSize: 18, fontWeight: 500 }}>{scene.caption}</div>
      </Rise>
      <div style={{ color: "#9fb8ae", fontSize: 14, fontVariantNumeric: "tabular-nums" }}>{index + 1} / {count}</div>
    </div>
  );
}

function Subtitles({ scene, lead }: { scene: Scene; lead: number }) {
  const { t } = useT();
  const now = t - lead;
  const line = scene.subtitles.find((s) => now >= s.start - 0.05 && now <= s.end + 0.25);
  if (!line) return null;
  const fade = interpolate(now, [line.start - 0.05, line.start + 0.15], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <div style={{ position: "absolute", bottom: 22, left: 0, right: 0, display: "flex", justifyContent: "center", opacity: fade }}>
      <div style={{ maxWidth: 1080, background: "rgba(10,20,17,0.82)", color: "#fff", fontFamily: FONT, fontSize: 22, lineHeight: 1.35,
        padding: "8px 18px", borderRadius: 8, textAlign: "center" }}>{line.text}</div>
    </div>
  );
}

function Clip({ src, phone }: { src: string; phone?: boolean }) {
  const { frame, fps } = useT();
  const zoom = interpolate(frame, [0, 30 * fps], [1, 1.04], { extrapolateRight: "clamp" });
  const enter = spring({ frame, fps, config: { damping: 200 } });
  if (phone) {
    return (
      <div style={{ position: "absolute", top: 78, bottom: 70, left: 0, right: 0, display: "flex", justifyContent: "center", opacity: enter }}>
        <div style={{ height: "100%", aspectRatio: "390 / 844", borderRadius: 34, border: "10px solid #0b1411", overflow: "hidden",
          boxShadow: "0 24px 60px rgba(0,0,0,.45)", background: "#fff" }}>
          <OffthreadVideo src={staticFile(src)} startFrom={Math.round(0.4 * fps)} muted style={{ width: "100%", height: "100%" }} />
        </div>
      </div>
    );
  }
  return (
    <div style={{ position: "absolute", top: 76, left: 110, width: 1060, height: 600 * 1060 / 1060 * 0.9, opacity: enter,
      transform: `scale(${zoom})`, transformOrigin: "50% 40%" }}>
      <div style={{ borderRadius: 12, overflow: "hidden", boxShadow: "0 24px 60px rgba(0,0,0,.45)", background: "#fff" }}>
        <div style={{ height: 28, background: "#e9e4d8", display: "flex", alignItems: "center", gap: 7, paddingLeft: 12 }}>
          {["#e06c5a", "#e0b25a", "#6cb36c"].map((c) => <span key={c} style={{ width: 11, height: 11, borderRadius: 6, background: c }} />)}
          <span style={{ marginLeft: 14, fontFamily: FONT, fontSize: 12, color: "#555" }}>127.0.0.1 · local only</span>
        </div>
        <OffthreadVideo src={staticFile(src)} startFrom={Math.round(0.4 * fps)} muted style={{ width: 1060, height: 596, display: "block" }} />
      </div>
    </div>
  );
}

function Card({ children }: { children: ReactNode }) {
  return (
    <div style={{ position: "absolute", top: 84, left: 80, right: 80, bottom: 104, background: CREAM, borderRadius: 18, padding: "36px 48px",
      fontFamily: FONT, color: INK, boxShadow: "0 24px 60px rgba(0,0,0,.35)", borderLeft: `10px solid ${AMBER}` }}>{children}</div>
  );
}

function TitleCard({ v }: { v: Extract<Visual, { kind: "title" }> }) {
  return (
    <AbsoluteFill style={{ justifyContent: "center", padding: "0 120px", fontFamily: FONT, color: "#fff" }}>
      <Rise><div style={{ color: AMBER, letterSpacing: "0.14em", textTransform: "uppercase", fontWeight: 700, fontSize: 22 }}>{v.kicker}</div></Rise>
      <Rise delay={8}><h1 style={{ fontSize: 58, lineHeight: 1.12, margin: "14px 0 30px", maxWidth: 1000 }}>{v.headline}</h1></Rise>
      {v.lines.map((l, i) => (
        <Rise key={l} delay={22 + i * 10}>
          <div style={{ fontSize: 25, color: "#dfe9e4", margin: "8px 0", display: "flex", gap: 14, alignItems: "center" }}>
            <span style={{ width: 10, height: 10, borderRadius: 5, background: AMBER }} />{l}
          </div>
        </Rise>
      ))}
    </AbsoluteFill>
  );
}

function Stats({ v }: { v: Extract<Visual, { kind: "stats" }> }) {
  return (
    <Card>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 26, marginTop: 40 }}>
        {v.items.map(([n, label], i) => (
          <Rise key={label} delay={6 + i * 9}>
            <div style={{ background: "#fff", borderRadius: 14, padding: "26px 24px", border: "1px solid #ddd5c4" }}>
              <div style={{ fontSize: 54, fontWeight: 800, color: GREEN }}>{n}</div>
              <div style={{ fontSize: 21, color: "#44544f", marginTop: 6 }}>{label}</div>
            </div>
          </Rise>
        ))}
      </div>
    </Card>
  );
}

function Flow({ v }: { v: Extract<Visual, { kind: "flow" }> }) {
  const { frame, fps } = useT();
  return (
    <Card>
      <div style={{ fontSize: 22, color: "#44544f", marginBottom: 40 }}>Each stage reads only the evidence pack; a validator checks every citation.</div>
      <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
        {v.steps.map(([name, what], i) => {
          const p = spring({ frame: frame - i * 22, fps, config: { damping: 200 } });
          return (
            <div key={name} style={{ display: "flex", alignItems: "center", gap: 14, flex: 1, opacity: p, transform: `scale(${0.9 + p * 0.1})` }}>
              <div style={{ flex: 1, background: i % 2 ? "#fff3e0" : "#fff", border: `2px solid ${i % 2 ? AMBER : GREEN}`, borderRadius: 14, padding: "26px 16px", textAlign: "center" }}>
                <div style={{ fontSize: 15, color: AMBER, fontWeight: 700 }}>AGENT {i + 1}</div>
                <div style={{ fontSize: 27, fontWeight: 800, color: GREEN, margin: "6px 0" }}>{name}</div>
                <div style={{ fontSize: 18, color: "#44544f" }}>{what}</div>
              </div>
              {i < v.steps.length - 1 && <div style={{ fontSize: 34, color: GREEN }}>→</div>}
            </div>
          );
        })}
      </div>
      <Rise delay={95}><div style={{ marginTop: 48, fontSize: 21, color: INK }}>Never the plan, never the answer key · outputs validated, stored write-once, replayed</div></Rise>
    </Card>
  );
}

function Decisions({ v }: { v: Extract<Visual, { kind: "decisions" }> }) {
  const { frame, fps } = useT();
  const colors = [GREEN, AMBER, "#8b3a2e"];
  return (
    <Card>
      <div style={{ display: "flex", gap: 40 }}>
        <div style={{ flex: 1.3 }}>
          {v.counts.map(([label, n], i) => {
            const p = spring({ frame: frame - 8 - i * 12, fps, config: { damping: 200 } });
            return (
              <div key={label} style={{ margin: "22px 0" }}>
                <div style={{ fontSize: 22, fontWeight: 600, marginBottom: 6 }}>{label}</div>
                <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                  <div style={{ height: 34, width: `${(n / 13) * 85 * p}%`, background: colors[i], borderRadius: 6 }} />
                  <span style={{ fontSize: 30, fontWeight: 800, color: colors[i] }}>{Math.round(n * p)}</span>
                </div>
              </div>
            );
          })}
        </div>
        <div style={{ flex: 1, background: "#fff", borderRadius: 14, padding: "22px 26px", border: "1px solid #ddd5c4" }}>
          <div style={{ fontSize: 19, color: AMBER, fontWeight: 700, marginBottom: 12 }}>APPROVED → PREPARED CHANGE</div>
          {v.approved.map((a, i) => <Rise key={a} delay={40 + i * 10}><div style={{ fontSize: 26, fontWeight: 700, color: GREEN, margin: "10px 0" }}>{a}</div></Rise>)}
          <Rise delay={90}><div style={{ fontSize: 17, color: "#44544f", marginTop: 16 }}>Every decision carries a reason and the hashes of the workflow and the recommendation.</div></Rise>
        </div>
      </div>
    </Card>
  );
}

function Bars({ v }: { v: Extract<Visual, { kind: "bars" }> }) {
  const { frame, fps } = useT();
  return (
    <Card>
      <div style={{ display: "flex", gap: 26, fontSize: 18, marginBottom: 16, alignItems: "center" }}>
        <b style={{ fontSize: 21 }}>Problem visits with the planted signal</b>
        <span><span style={{ display: "inline-block", width: 14, height: 14, background: GREEN, marginRight: 6 }} />Release 1.0</span>
        <span><span style={{ display: "inline-block", width: 14, height: 14, background: AMBER, marginRight: 6 }} />Release 1.1</span>
      </div>
      {v.bars.map((b, i) => {
        const p = spring({ frame: frame - 10 - i * 8, fps, config: { damping: 200 } });
        const q = spring({ frame: frame - 70 - i * 8, fps, config: { damping: 200 } });
        return (
          <div key={b.label} style={{ display: "flex", alignItems: "center", gap: 14, margin: "9px 0", fontSize: 17 }}>
            <div style={{ width: 150, fontWeight: 700 }}>{b.label} <span style={{ color: "#777", fontWeight: 400 }}>({b.change})</span></div>
            <div style={{ flex: 1 }}>
              <div style={{ height: 13, width: `${(b.before / b.pairs) * 100 * p}%`, background: GREEN, borderRadius: 3 }} />
              <div style={{ height: 13, marginTop: 3, width: `${Math.max(0.6, (b.after / b.pairs) * 100 * q)}%`, background: AMBER, borderRadius: 3 }} />
            </div>
            <div style={{ width: 110, textAlign: "right", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>{b.before}/{b.pairs} → {Math.round(b.after * q)}/{b.pairs}</div>
            <div style={{ width: 100, fontWeight: 700, color: b.verdict === "improved" ? GREEN : "#8b3a2e", opacity: q }}>{b.verdict}</div>
          </div>
        );
      })}
    </Card>
  );
}

function Checks({ v }: { v: Extract<Visual, { kind: "checks" }> }) {
  return (
    <Card>
      {v.items.map(([suite, result], i) => (
        <Rise key={suite} delay={6 + i * 8}>
          <div style={{ display: "flex", gap: 16, alignItems: "baseline", margin: "10px 0", fontSize: 19, borderBottom: "1px solid #e4ddcd", paddingBottom: 8 }}>
            <span style={{ color: result.includes("failed") ? AMBER : GREEN, fontWeight: 800 }}>{result.includes("failed") ? "!" : "✓"}</span>
            <span style={{ flex: 1.2, fontWeight: 600 }}>{suite}</span>
            <span style={{ flex: 1, color: "#44544f" }}>{result}</span>
          </div>
        </Rise>
      ))}
    </Card>
  );
}

function Body({ v }: { v: Visual }) {
  switch (v.kind) {
    case "title": return <TitleCard v={v} />;
    case "clip": return <Clip src={v.src} phone={v.phone} />;
    case "stats": return <Stats v={v} />;
    case "flow": return <Flow v={v} />;
    case "decisions": return <Decisions v={v} />;
    case "bars": return <Bars v={v} />;
    case "checks": return <Checks v={v} />;
  }
}

function SceneView({ scene, index, count, lead }: { scene: Scene; index: number; count: number; lead: number }) {
  const { frame, fps } = useT();
  const length = Math.round(scene.seconds * fps);
  const opacity = interpolate(frame, [0, 10, length - 10, length], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.ease) });
  return (
    <AbsoluteFill style={{ opacity }}>
      <Body v={scene.visual} />
      {scene.visual.kind !== "title" && <Header scene={scene} index={index} count={count} />}
      <Subtitles scene={scene} lead={lead} />
      <Sequence from={Math.round(lead * fps)} layout="none">
        <Audio src={staticFile(scene.audio)} />
      </Sequence>
    </AbsoluteFill>
  );
}

export function FinalDemo({ data }: { data: Data }) {
  let at = 0;
  return (
    <AbsoluteFill style={{ background: INK }}>
      <Backdrop />
      {data.scenes.map((s, i) => {
        const from = at;
        const length = Math.round(s.seconds * data.fps);
        at += length;
        return (
          <Sequence key={s.id} from={from} durationInFrames={length} name={s.id}>
            <SceneView scene={s} index={i} count={data.scenes.length} lead={data.lead} />
          </Sequence>
        );
      })}
      <div style={{ position: "absolute", bottom: 4, right: 12, fontFamily: FONT, fontSize: 11, color: "rgba(255,255,255,.45)" }}>
        ExperienceIQ · fictional data · synthetic visitors · not affiliated with Nasdaq
      </div>
    </AbsoluteFill>
  );
}
