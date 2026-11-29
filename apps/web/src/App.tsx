import { useState, type ChangeEvent, type FormEvent } from "react";
import { PixiBackdrop } from "./components/PixiBackdrop";
import { demoWorld } from "./data/demoWorld";
import { openingTurn, compileWorld, requestNextTurn } from "./lib/worldClient";
import type { StoryTurn, WorldDefinition } from "./types";

type Screen = "landing" | "setup" | "game";
type SourceMode = "premise" | "novel";

export default function App() {
  const [screen, setScreen] = useState<Screen>("landing");
  const [sourceMode, setSourceMode] = useState<SourceMode>("premise");
  const [prompt, setPrompt] = useState("");
  const [sourceText, setSourceText] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [error, setError] = useState("");
  const [compiling, setCompiling] = useState(false);
  const [busy, setBusy] = useState(false);
  const [playerInput, setPlayerInput] = useState("");
  const [world, setWorld] = useState<WorldDefinition | null>(null);
  const [turn, setTurn] = useState<StoryTurn | null>(null);
  const [history, setHistory] = useState<string[]>([]);

  const startWorld = (nextWorld: WorldDefinition) => {
    setWorld(nextWorld);
    setTurn(openingTurn(nextWorld));
    setHistory([]);
    setPlayerInput("");
    setScreen("game");
  };

  const openSetup = () => {
    setError("");
    setScreen("setup");
  };

  const handleFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.currentTarget.files?.[0];
    if (!file) return;
    if (!/\.(txt|md)$/i.test(file.name)) {
      setError("当前版本支持 TXT 和 Markdown 文件。EPUB、PDF、DOCX 将在后续版本加入。");
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      setError("当前原型单个文本文件上限为 2 MB。长篇小说的分章导入将在后续版本支持。");
      return;
    }
    const text = await file.text();
    setSourceName(file.name);
    setSourceText(text);
    setError("");
  };

  const buildWorld = async () => {
    if (!prompt.trim() && !sourceText.trim()) {
      setError("先写下一段世界设定，或选择一本 TXT / Markdown 文本。");
      return;
    }
    setCompiling(true);
    setError("");
    try {
      const nextWorld = await compileWorld(prompt, sourceText, sourceName);
      startWorld(nextWorld);
    } catch {
      setError("世界构筑暂时失败，请稍后重试。");
    } finally {
      setCompiling(false);
    }
  };

  const submitAction = async (rawAction: string) => {
    const action = rawAction.trim();
    if (!world || !turn || !action || busy) return;
    setBusy(true);
    try {
      const nextTurn = await requestNextTurn(world, history, action);
      setHistory((current) => [...current, action].slice(-6));
      setTurn(nextTurn);
      setPlayerInput("");
    } finally {
      setBusy(false);
    }
  };

  const handleActionSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submitAction(playerInput);
  };

  if (screen === "setup") {
    return (
      <WorldSetup
        sourceMode={sourceMode}
        setSourceMode={setSourceMode}
        prompt={prompt}
        setPrompt={setPrompt}
        sourceName={sourceName}
        handleFile={handleFile}
        error={error}
        compiling={compiling}
        onBack={() => setScreen("landing")}
        onBuild={() => void buildWorld()}
      />
    );
  }

  if (screen === "game" && world && turn) {
    return (
      <GameView
        world={world}
        turn={turn}
        busy={busy}
        playerInput={playerInput}
        setPlayerInput={setPlayerInput}
        onAction={submitAction}
        onSubmit={handleActionSubmit}
        onExit={() => setScreen("landing")}
      />
    );
  }

  return <Landing onPlayDemo={() => startWorld(demoWorld)} onCreate={openSetup} />;
}

interface LandingProps {
  onPlayDemo: () => void;
  onCreate: () => void;
}

function Landing({ onPlayDemo, onCreate }: LandingProps) {
  return (
    <main className="landing-page">
      <div className="landing-glow landing-glow-one" />
      <div className="landing-glow landing-glow-two" />
      <header className="site-header">
        <a className="brand-lockup" href="#top" aria-label="Project Eden home">
          <span className="brand-symbol">E</span>
          <span className="brand-copy"><strong>PROJECT EDEN</strong><small>WORLD TO STORY ENGINE</small></span>
        </a>
        <nav className="site-nav" aria-label="主导航">
          <a href="#experience">体验</a>
          <a href="#principles">设计理念</a>
          <button className="nav-cta" onClick={onCreate}>构筑世界 <span>↗</span></button>
        </nav>
      </header>

      <section className="hero-section" id="top">
        <div className="hero-copy">
          <div className="eyebrow"><span className="eyebrow-line" /> AN INFINITE STORY, YOURS TO ENTER</div>
          <h1>把你想象的世界，<br /><em>变成可以亲历的故事。</em></h1>
          <p className="hero-description">从一句设定，或一本小说开始。让世界拥有规则，让角色拥有记忆，让每一次选择都成为故事的一部分。</p>
          <div className="hero-actions">
            <button className="button-primary" onClick={onCreate}>构筑我的世界 <span>↗</span></button>
            <button className="button-quiet" onClick={onPlayDemo}><span className="play-mark">▶</span> 进入序章试玩</button>
          </div>
          <div className="hero-footnote"><span className="status-dot" /> WORLD ENGINE / EARLY ACCESS <span className="footnote-divider">·</span> VERSION 0.1</div>
        </div>
        <div className="hero-art" aria-label="星海档案馆角色概念图">
          <div className="hero-orbit orbit-large" />
          <div className="hero-orbit orbit-small" />
          <div className="hero-star star-one">✦</div>
          <div className="hero-star star-two">✧</div>
          <div className="hero-art-glow" />
          <img src="/assets/lyra.svg" alt="莉雅，星海档案馆的见习馆员" />
          <div className="art-index"><span>CHARACTER 001</span><strong>LYRA</strong><small>THE ARCHIVE KEEPER</small></div>
        </div>
      </section>

      <section className="experience-strip" id="experience">
        <div className="strip-heading"><span>01 / THE EXPERIENCE</span><strong>不是生成一段文字，而是进入一个世界。</strong></div>
        <div className="experience-item"><span className="item-number">01</span><strong>WORLD BUILDING</strong><small>由设定或小说构筑世界</small></div>
        <div className="experience-item"><span className="item-number">02</span><strong>DIRECTED SCENES</strong><small>角色、场景与对白共同演出</small></div>
        <div className="experience-item"><span className="item-number">03</span><strong>YOUR AGENCY</strong><small>选项与自由行动改变故事</small></div>
      </section>

      <section className="principles-section" id="principles">
        <div><span className="section-kicker">BUILT AROUND IMAGINATION</span><h2>世界由你定义。<br /><em>故事由你推动。</em></h2></div>
        <p>Project Eden 正在构建一套由大模型驱动的世界编译与演出系统。第一阶段专注于精致的 Galgame 体验：静态立绘、电影感构图、结构化演出，以及真正可参与的叙事。</p>
      </section>
      <footer className="landing-footer"><span>PROJECT EDEN</span><span>AN AI-NATIVE STORY EXPERIENCE</span><span>© 2026</span></footer>
    </main>
  );
}

interface WorldSetupProps {
  sourceMode: SourceMode;
  setSourceMode: (mode: SourceMode) => void;
  prompt: string;
  setPrompt: (value: string) => void;
  sourceName: string;
  handleFile: (event: ChangeEvent<HTMLInputElement>) => void;
  error: string;
  compiling: boolean;
  onBack: () => void;
  onBuild: () => void;
}

function WorldSetup(props: WorldSetupProps) {
  const canBuild = Boolean(props.prompt.trim() || props.sourceName);
  return (
    <main className="setup-page">
      <header className="setup-header">
        <button className="back-link" onClick={props.onBack}>← 返回首页</button>
        <div className="brand-mini"><span className="brand-symbol">E</span><strong>PROJECT EDEN</strong></div>
        <span className="setup-step">WORLD CREATION / 01</span>
      </header>
      <section className="setup-content">
        <div className="setup-intro"><span className="section-kicker">FIRST, DEFINE YOUR UNIVERSE</span><h1>你想进入一个<br /><em>怎样的世界？</em></h1><p>可以从一个念头开始，也可以把你写下的故事交给 Eden。这里不需要完整设定，只需要一个起点。</p></div>
        <div className="setup-card">
          <div className="source-tabs" role="tablist" aria-label="世界来源">
            <button className={props.sourceMode === "premise" ? "active" : ""} onClick={() => props.setSourceMode("premise")} role="tab" aria-selected={props.sourceMode === "premise"}>从世界设定开始</button>
            <button className={props.sourceMode === "novel" ? "active" : ""} onClick={() => props.setSourceMode("novel")} role="tab" aria-selected={props.sourceMode === "novel"}>从小说 / 文本开始</button>
          </div>
          {props.sourceMode === "premise" ? (
            <label className="field-label">描述你的世界 <span>WORLD PREMISE</span><textarea value={props.prompt} onChange={(event) => props.setPrompt(event.currentTarget.value)} placeholder="例如：一个以记忆作为货币的蒸汽朋克城市。每个人成年时都必须交出一段记忆，而主角发现自己的记忆被人提前典当……" rows={7} /></label>
          ) : (
            <div className="novel-import">
              <label className="upload-zone"><input type="file" accept=".txt,.md,text/plain,text/markdown" onChange={props.handleFile} /><span className="upload-icon">＋</span><strong>{props.sourceName || "选择一本小说或文本"}</strong><small>{props.sourceName ? "文件已载入，可以开始构筑" : "支持 TXT / Markdown · 最大 2 MB"}</small><span className="upload-action">选择文件</span></label>
              <label className="field-label">补充世界方向 <span>OPTIONAL NOTES</span><textarea value={props.prompt} onChange={(event) => props.setPrompt(event.currentTarget.value)} placeholder="你希望扮演谁？希望从故事的哪个阶段开始？也可以留空。" rows={4} /></label>
            </div>
          )}
          <div className="setup-notice"><span>✧</span><p>当前版本先生成可游玩的世界草稿。长篇小说的分章解析、人物关系索引和完整世界记忆将在后续版本加入。</p></div>
          {props.error && <p className="form-error" role="alert">{props.error}</p>}
          <div className="setup-actions"><span>V1 · TEXT-BASED WORLD INPUT</span><button className="button-primary" disabled={!canBuild || props.compiling} onClick={props.onBuild}>{props.compiling ? "正在构筑世界…" : "生成世界，开始故事"} <span>↗</span></button></div>
        </div>
      </section>
      <footer className="landing-footer"><span>PROJECT EDEN</span><span>YOUR WORLD IS WAITING</span><span>01 / 01</span></footer>
    </main>
  );
}

interface GameViewProps {
  world: WorldDefinition;
  turn: StoryTurn;
  busy: boolean;
  playerInput: string;
  setPlayerInput: (value: string) => void;
  onAction: (action: string) => Promise<void>;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onExit: () => void;
}

function GameView(props: GameViewProps) {
  const apiConfigured = Boolean(import.meta.env.VITE_API_BASE_URL);
  return (
    <main className="game-page">
      <div className="game-shell">
        <PixiBackdrop />
        <div className="game-vignette" />
        <header className="game-topbar">
          <button className="game-brand" onClick={props.onExit}><span className="brand-symbol">E</span><span><strong>PROJECT EDEN</strong><small>WORLD TO STORY</small></span></button>
          <div className="game-world-label"><span>WORLD 001</span><strong>{props.world.title}</strong></div>
          <div className="game-status"><span className="status-dot" /> {apiConfigured ? "API RUNTIME" : "LOCAL STORY PREVIEW"}</div>
        </header>
        <div className="scene-caption"><span>CHAPTER 01</span><i /> <strong>{props.turn.chapter}</strong></div>
        <div className="character-stage"><div className="character-halo" /><img src="/assets/lyra.svg" alt={props.turn.speaker_name + " 的静态角色立绘"} /></div>
        <div className="world-side-note"><span>THE WORLD</span><strong>{props.world.title}</strong><p>{props.world.tagline}</p></div>
        <section className="dialogue-panel" aria-live="polite">
          <div className="dialogue-copy">
            <div className="narration-label"><span /> NARRATION</div>
            <p className="narration-text">{props.turn.narration}</p>
            <div className="speaker-line"><strong>{props.turn.speaker_name}</strong><span>{props.turn.speaker_role}</span></div>
            <p className="character-dialogue">{props.turn.dialogue}</p>
          </div>
          <div className="player-actions">
            <div className="choice-heading"><span>YOUR NEXT MOVE</span><small>选择行动，或写下自己的决定</small></div>
            <div className="choice-list">
              {props.turn.choices.map((choice, index) => (
                <button className="choice-button" key={choice.id} disabled={props.busy} onClick={() => void props.onAction(choice.label)}><span className="choice-index">0{index + 1}</span><span>{choice.label}</span><b>↗</b></button>
              ))}
            </div>
            <form className="free-action-form" onSubmit={props.onSubmit}>
              <input value={props.playerInput} onChange={(event) => props.setPlayerInput(event.currentTarget.value)} placeholder="或者，写下你自己的行动……" aria-label="输入自己的行动" maxLength={180} />
              <button type="submit" disabled={props.busy || !props.playerInput.trim()} aria-label="提交行动">{props.busy ? "…" : "↑"}</button>
            </form>
          </div>
        </section>
        <div className="game-bottomline"><span>STATIC ART / DIRECTED NARRATIVE</span><span>{props.busy ? "STORY DIRECTOR IS THINKING" : "YOUR CHOICE SHAPES WHAT COMES NEXT"}</span><span>EDEN PROTOTYPE 0.1</span></div>
      </div>
      <p className="runtime-disclaimer">{apiConfigured ? "已配置 API 地址；如果远端服务不可用，当前演出会自动回退到本地原型。" : "当前为本地剧情原型，并非实时大模型生成。接入后端 API 后可启用模型驱动的世界编译与剧情演出。"}</p>
    </main>
  );
}
