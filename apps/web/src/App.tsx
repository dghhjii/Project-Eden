import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { SceneStage } from "./components/SceneStage";
import { ConstructionStudio, rememberedConstruction, forgetConstruction, startConstruction } from "./components/ConstructionStudio";
import { AppearanceEditor } from "./components/AppearanceEditor";
import type { FullPortraitProfile } from "./lib/fullPortraitLibrary";
import { InventoryPanel } from "./components/InventoryPanel";
import { MechanismPanel } from "./components/MechanismPanel";
import { NpcLoopReviewPanel } from "./components/NpcLoopReviewPanel";
import { requestMechanismDesign, type MechanismDesign, type MechanismPresentation } from "./lib/worldClient";
import { FactionStatusPanel } from "./components/FactionStatusPanel";
import { WorldEventTimeline } from "./components/WorldEventTimeline";
import { WorldClock } from "./components/WorldClock";
import { demoWorld } from "./data/demoWorld";
import { advanceLocally } from "./lib/localRuntime";
import { selectPendingSavedTurn, SavedTurnRequestError, type PendingSavedTurn, type StructuredActionOption, type RecipeTurnMetadata, type DirectorStyle } from "./lib/sessionTurnRequest";
import { projectPlayerVisibleEvents } from "./lib/playerVisibleEvents";
import { requestActionOptions, requestEphemeralStructuredTurn, openingTurn, compileReviewWorld, editReviewWorld, confirmReviewWorld, discardReviewWorld, requestNextTurn, listSavedSessions, createSavedSession, loadSavedSession, deleteSavedSession, requestSavedSessionTurn, getProviderSettings, saveProviderSettings, testProviderConnection, getJevSettings, saveJevSettings, testJevConnection, getBudgetSettings, saveBudgetSettings, createLocalInitialWorldState, downloadDatabaseBackup, restoreDatabaseBackup } from "./lib/worldClient";
import type { BudgetSettings, BudgetSettingsInput, ModelPriceSettings, JevSettings, JevTestResult, ProviderSettings, ProviderTestResult, ReviewDraft, SessionCreateResult, SessionSummary, SourceIndexSummary, StoryTurn, WorldDefinition, WorldState } from "./types";

type Screen = "landing" | "setup" | "construction" | "preview" | "settings" | "game";
type SourceMode = "premise" | "novel";

export default function App() {
  const [constructionId,setConstructionId]=useState<string|null>(rememberedConstruction);
  const [screen, setScreen] = useState<Screen>(()=>rememberedConstruction()?"construction":"landing");
  const [sourceMode, setSourceMode] = useState<SourceMode>("premise");
  const [prompt, setPrompt] = useState("");
  const [sourceText, setSourceText] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [error, setError] = useState("");
  const [compiling, setCompiling] = useState(false);
  const [busy, setBusy] = useState(false);
  const submittingRef = useRef(false);
  const pendingSavedTurnRef = useRef<PendingSavedTurn | null>(null);
  const [playerInput, setPlayerInput] = useState("");
  const [noDirectorIntervention, setNoDirectorIntervention] = useState(false);
  const [directorStyle, setDirectorStyle] = useState<DirectorStyle>("balanced");
  const [world, setWorld] = useState<WorldDefinition | null>(null);
  const [pendingWorld, setPendingWorld] = useState<WorldDefinition | null>(null);
  const [pendingReview, setPendingReview] = useState<ReviewDraft | null>(null);
  const reviewBusyRef = useRef(false);
  const [reviewBusy, setReviewBusy] = useState(false);
  const [turn, setTurn] = useState<StoryTurn | null>(null);
  const [worldState, setWorldState] = useState<WorldState | null>(null);
  const [sourceIndex, setSourceIndex] = useState<SourceIndexSummary | null>(null);
  const [history, setHistory] = useState<string[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [savedSessions, setSavedSessions] = useState<SessionSummary[]>([]);
  const [loadingSaves, setLoadingSaves] = useState(true);
  const [optionRefresh, setOptionRefresh] = useState(0);
  const [ephemeralMode, setEphemeralMode] = useState<"initial" | "server" | "offline">("initial");
  // A contacted backend remains authoritative for this playthrough, even
  // after a failed refresh, an empty pool, or an invalid response.
  const serverContactRef = useRef(false);
  const [optionPool, setOptionPool] = useState<{ world: WorldDefinition; state: WorldState; sessionId: string | null; options: StructuredActionOption[]; cohortPromotions: StructuredActionOption[]; refresh: number } | null>(null);
  const [optionNotice, setOptionNotice] = useState("");
  const [structuredRetry, setStructuredRetry] = useState<StructuredActionOption | null>(null);
  const [recipePanel, setRecipePanel] = useState<{
    world: WorldDefinition; state: WorldState; sessionId: string | null;
    metadata: RecipeTurnMetadata; notice: string;
  } | null>(null);
  const currentRecipe = recipePanel && recipePanel.world === world &&
    recipePanel.state === worldState && recipePanel.sessionId === sessionId ? recipePanel : null;
  const currentOptions = optionPool && optionPool.world === world && optionPool.state === worldState &&
    optionPool.sessionId === sessionId && optionPool.refresh === optionRefresh ? optionPool.options : null;
  const currentCohortPromotions = optionPool && optionPool.world === world && optionPool.state === worldState &&
    optionPool.sessionId === sessionId && optionPool.refresh === optionRefresh ? optionPool.cohortPromotions : null;
  const refreshOptions = () => setOptionRefresh(n => n + 1);

  useEffect(() => {
    if (screen !== "game" || !world || !worldState || busy || structuredRetry) return;
    if (!sessionId && ephemeralMode === "offline") {
      setOptionPool(null);
      setOptionNotice("离线预览不提供可信行动。");
      return;
    }
    const controller = new AbortController();
    setOptionPool(null);
    setOptionNotice("正在读取可信行动……");
    void requestActionOptions(world, !sessionId && ephemeralMode === "initial" ? null : worldState, sessionId, controller.signal, () => {
      if (!controller.signal.aborted) serverContactRef.current = true;
    }).then(result => {
      if (controller.signal.aborted) return;
      if (result.revision !== worldState.turn_index) {
        setOptionNotice("存档状态已变化，请重新载入存档。");
        return;
      }
      setOptionPool({ world, state: worldState, sessionId, options: result.options,
        cohortPromotions: result.cohort_promotions, refresh: optionRefresh });
      setOptionNotice(result.options.length || result.cohort_promotions.length
        ? "" : "当前没有可信行动，可继续选择剧情或自由输入。");
    }).catch(() => {
      if (!controller.signal.aborted) setOptionNotice("可信行动读取失败，可刷新重试。");
    });
    return () => controller.abort();
  }, [screen, world, worldState, sessionId, busy, optionRefresh, structuredRetry, ephemeralMode]);

  const refreshSavedSessions = async () => {
    const sessions = await listSavedSessions();
    setSavedSessions(sessions);
  };

  useEffect(() => {
    let active = true;
    void listSavedSessions().then((sessions) => {
      if (active) setSavedSessions(sessions);
    }).finally(() => {
      if (active) setLoadingSaves(false);
    });
    return () => { active = false; };
  }, []);

  const startWorld = async (nextWorld: WorldDefinition, review: ReviewDraft | null = null, isDemo = false) => {
    if (reviewBusyRef.current) return;
    reviewBusyRef.current = true;
    setReviewBusy(true);
    let opening = openingTurn(nextWorld);
    let created: SessionCreateResult | null = null;
    try {
      if (isDemo) {
        created = await createSavedSession(nextWorld, opening);
      } else if (review) {
        const result = await confirmReviewWorld(review);
        created = result;
        if(constructionId){forgetConstruction();setConstructionId(null);}
        nextWorld = result.world;
        opening = result.opening_turn;
      } else if (sourceMode === "novel" && sourceText.trim()) {
        throw new Error("离线预览不能创建原著存档，请恢复本机 API 后重新构筑并审核。");
      }
      // Offline non-demo previews can play ephemerally only; no legacy save.
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : "本机存档创建失败。");
      setScreen(isDemo ? "landing" : "preview");
      return;
    } finally {
      reviewBusyRef.current = false;
      setReviewBusy(false);
    }
    pendingSavedTurnRef.current = null;
    setNoDirectorIntervention(false);
    setDirectorStyle("balanced");
    serverContactRef.current = false;
    setEphemeralMode("initial");
    setSessionId(created?.session_id ?? null);
    setWorldState(created?.world_state ?? createLocalInitialWorldState(nextWorld, opening));
    setSourceIndex(created?.source_index ?? null);
    setPendingWorld(null);
    setPendingReview(null);
    setWorld(nextWorld);
    setTurn(opening);
    setHistory([]);
    setPlayerInput("");
    setError("");
    setScreen("game");
    void refreshSavedSessions();
  };

  const continueSession = async (id: string) => {
    setError("");
    try {
      const saved = await loadSavedSession(id);
      if (!saved) {
        setError("这个存档不存在，可能已经被删除。");
        await refreshSavedSessions();
        return;
      }
      pendingSavedTurnRef.current = null;
      setNoDirectorIntervention(false);
      setDirectorStyle("balanced");
      serverContactRef.current = false;
    setEphemeralMode("initial");
      setSessionId(saved.session_id);
      setPendingWorld(null);
      setPendingReview(null);
      setWorld(saved.world);
      setWorldState(saved.world_state);
      setSourceIndex(saved.source_index ?? null);
      setTurn(saved.current_turn);
      setHistory(saved.history);
      setPlayerInput("");
      setScreen("game");
    } catch {
      setError("读取本地存档失败，请检查本机服务后重试。");
    }
  };

  const removeSavedSession = async (id: string) => {
    try {
      await deleteSavedSession(id);
      await refreshSavedSessions();
      setError("");
    } catch {
      setError("删除存档失败，请稍后重试。");
    }
  };

  const openSetup = () => {
    if (reviewBusyRef.current) return;
    setPendingWorld(null);
    setPendingReview(null);
    setError("");
    const existing=rememberedConstruction();
    if(existing){setConstructionId(existing);setScreen("construction");}
    else setScreen("setup");
  };

  const handleFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.currentTarget.files?.[0];
    if (!file) return;
    if (!/\.(txt|md)$/i.test(file.name)) {
      setSourceName("");
      setSourceText("");
      setError("当前版本支持 TXT 和 Markdown 文件。EPUB、PDF、DOCX 将在后续版本加入。");
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      setSourceName("");
      setSourceText("");
      setError("单个 TXT / Markdown 文件不能超过 2 MB。");
      return;
    }
    try {
      const bytes = await file.arrayBuffer();
      let text: string;
      try {
        text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      } catch {
        // Many mainland Chinese TXT novels are distributed in GB18030/GBK.
        text = new TextDecoder("gb18030").decode(bytes);
      }
      setSourceName(file.name);
      setSourceText(text);
      setError("");
    } catch {
      setSourceName("");
      setSourceText("");
      setError("文件读取失败，请确认文件编码为 UTF-8 或 GB18030。");
    }
  };

  const buildStudio = async () => {
    if(reviewBusyRef.current||(!prompt.trim()&&!(sourceMode==="novel"&&sourceText.trim())))return;
    reviewBusyRef.current=true;setCompiling(true);setError("");
    try{
      if(pendingReview)await discardReviewWorld(pendingReview);
      setPendingReview(null);setPendingWorld(null);
      const id=await startConstruction(prompt,sourceMode==="novel"?sourceText:"",sourceMode==="novel"?sourceName:"");
      setConstructionId(id);setScreen("construction");
    }catch(e){
      const id=rememberedConstruction();
      if(id){setConstructionId(id);setScreen("construction");}
      else setError(e instanceof Error?e.message:"构筑请求失败。");
    }finally{reviewBusyRef.current=false;setCompiling(false);}
  };

  const buildWorld = async () => {
    if (!prompt.trim() && !(sourceMode === "novel" && sourceText.trim())) {
      setError("先写下一段世界设定，或选择一本 TXT / Markdown 文本。");
      return;
    }
    if (reviewBusyRef.current) return;
    reviewBusyRef.current = true;
    setCompiling(true);
    setError("");
    try {
      const result = await compileReviewWorld(prompt, sourceMode === "novel" ? sourceText : "",
        sourceMode === "novel" ? sourceName : "", pendingReview);
      setPendingWorld(result.world);
      setPendingReview(result.review);
      setScreen("preview");
    } catch (error) {
      setError(error instanceof Error ? error.message : "世界构筑暂时失败，请稍后重试。");
    } finally {
      reviewBusyRef.current = false;
      setCompiling(false);
    }
  };

  const abandonReview = async () => {
    if (reviewBusyRef.current) return;
    reviewBusyRef.current = true;
    setReviewBusy(true);
    try {
      if (pendingReview) await discardReviewWorld(pendingReview);
      if(constructionId){forgetConstruction();setConstructionId(null);}
    } catch {
      // Stale/expired/network-unavailable drafts cannot be confirmed by this
      // client. Discard never targets a newer revision or any saved world.
    } finally {
      setPendingWorld(null);
      setPendingReview(null);
      setError("");
      setScreen("setup");
      reviewBusyRef.current = false;
      setReviewBusy(false);
    }
  };

  const editPendingWorld = async (edited: WorldDefinition) => {
    if (!pendingReview || reviewBusyRef.current) return;
    reviewBusyRef.current = true;
    setReviewBusy(true);
    setError("");
    try {
      const next = await editReviewWorld(pendingReview, edited);
      setPendingReview(next);
      setPendingWorld(next.world);
    } catch (error) {
      setError(error instanceof Error ? error.message : "修订未提交。");
    } finally {
      reviewBusyRef.current = false;
      setReviewBusy(false);
    }
  };

  const submitAction = async (rawAction: string, option?: StructuredActionOption) => {
    const action = rawAction.trim();
    if (!world || !turn || !action || submittingRef.current) return;
    if (action.startsWith("机制 ") && !sessionId && ephemeralMode==="offline") {
      setError("机制必须由本机 API 验证，离线不会执行。");
      return;
    }
    if (structuredRetry && option !== structuredRetry) return;
    if (option && (!worldState || (option !== structuredRetry &&
        !currentOptions?.includes(option) && !currentCohortPromotions?.includes(option) &&
        currentRecipe?.metadata.recipeOffer?.option !== option))) return;
    // React state may not have rendered yet when a second click arrives.
    submittingRef.current = true;
    setBusy(true);
    try {
      let nextTurn: StoryTurn;
      let receivedState: WorldState | null = null;
      let metadata: Partial<RecipeTurnMetadata> = {};
      let rewindHistory: string[] | null=null;
      const checkPreview = (result: { world_state: WorldState | null } & Partial<RecipeTurnMetadata>) => {
        if (result.recipePreview && (!result.world_state || !worldState ||
            result.world_state.turn_index !== worldState.turn_index || option)) {
          throw new Error("组合预览的回合身份不一致，请重新载入。");
        }
      };
      if (sessionId) {
        const pending = selectPendingSavedTurn(pendingSavedTurnRef.current, sessionId, action, undefined,
          noDirectorIntervention ? "no_intervention" : undefined, option?.selection, directorStyle);
        pendingSavedTurnRef.current = pending;
        const result = await requestSavedSessionTurn(sessionId, action, pending.requestId, pending.directorPreference, pending.selection, pending.directorStyle);
        checkPreview(result);
        nextTurn = result.turn;
        receivedState = result.world_state;
        metadata = result;
        if (Array.isArray(result.rewind_history)) {
          rewindHistory=result.rewind_history;
        }
        setWorldState(receivedState);
        pendingSavedTurnRef.current = null;
        setNoDirectorIntervention(false);
      } else if (option && worldState) {
        const result = await requestEphemeralStructuredTurn(world, ephemeralMode === "initial" ? null : worldState, history, option.selection, directorStyle);
        checkPreview(result);
        nextTurn = result.turn;
        receivedState = result.world_state;
        metadata = result;
        setWorldState(receivedState);
        setEphemeralMode("server");
      } else {
        const result: { turn: StoryTurn; world_state: WorldState | null } & Partial<RecipeTurnMetadata> = ephemeralMode === "offline"
          ? { turn: advanceLocally(world, action, (worldState?.turn_index ?? 0) + 1), world_state: null }
          : await requestNextTurn(world, history, action, ephemeralMode === "server" ? worldState : null,
            !serverContactRef.current, () => { serverContactRef.current = true; }, directorStyle);
        checkPreview(result);
        nextTurn = result.turn;
        receivedState = result.world_state;
        metadata = result;
        if (result.world_state) {
          setWorldState(result.world_state);
          setEphemeralMode("server");
        } else {
          setEphemeralMode("offline");
        setWorldState((current) => current ? {
          ...current,
          turn_index: current.turn_index + 1,
          world_time: "第 " + (current.turn_index + 1) + " 回合"
        } : current);
        }
      }
      setStructuredRetry(null);
      if (receivedState && (metadata.recipePreview || metadata.recipeOffer)) {
        setRecipePanel({
          world, state: receivedState, sessionId,
          metadata: {
            recipeOffer: metadata.recipeOffer ?? null,
            recipePreview: metadata.recipePreview ?? false,
            recipePendingCalls: metadata.recipePendingCalls ?? 0,
          },
          notice: metadata.recipePreview ? nextTurn.narration + " " + nextTurn.dialogue : "",
        });
      } else setRecipePanel(null);
      if (metadata.recipePreview) {
        // Preview is not a committed narrative turn. The returned authoritative
        // snapshot (including ephemeral usage projection) is already applied.
        setPlayerInput("");
        setError("");
        return;
      }
      if (rewindHistory!==null) setHistory(rewindHistory);
      else setHistory((current) => [...current, action].slice(-6));
      setTurn(nextTurn);
      setPlayerInput("");
      setError("");
      if (sessionId) void refreshSavedSessions();
    } catch (actionError) {
      if (sessionId && actionError instanceof SavedTurnRequestError && (actionError.reloadRequired || (option && actionError.status === 409))) {
        try {
          // A previous attempt committed, but its response was lost. Load the
          // authoritative snapshot instead of inventing a new local turn.
          const saved = await loadSavedSession(sessionId);
          if (!saved) throw new Error("存档不存在。");
          setRecipePanel(null);
          setWorld(saved.world);
          setWorldState(saved.world_state);
          setSourceIndex(saved.source_index ?? null);
          setTurn(saved.current_turn);
          setHistory(saved.history);
          setPlayerInput("");
          pendingSavedTurnRef.current = null;
          setNoDirectorIntervention(false);
          setStructuredRetry(null);
          setError(actionError.reloadRequired ? "行动已保存，已重新载入最新存档。" : "行动状态冲突，已重新载入存档；请重新选择。");
          void refreshSavedSessions();
        } catch {
          // Keep the same pending ID until a retry can reload the saved state.
          if (option) setStructuredRetry(option);
          setError("重新载入存档失败。请重试同一行动，或退出后重新载入存档。");
        }
      } else {
        // A network failure does not prove that the server did not commit.
        // Retain the pending ID for another submission of this exact action.
        if (option) {
          if (actionError instanceof SavedTurnRequestError && actionError.status >= 400 && actionError.status < 500) {
            setStructuredRetry(null);
            setRecipePanel(null);
            pendingSavedTurnRef.current = null;
            refreshOptions();
          } else setStructuredRetry(option);
        }
        setError(actionError instanceof Error ? actionError.message : "行动未能保存，请稍后重试。");
      }
    } finally {
      submittingRef.current = false;
      setBusy(false);
    }
  };

  const designMechanism = async (action: "create"|"edit", key: string, text: string, presentation?: MechanismPresentation): Promise<MechanismDesign> => {
    if (!world || !worldState || submittingRef.current || structuredRetry || ephemeralMode==="offline") {
      throw new Error("当前无法规划机制。");
    }
    submittingRef.current=true;
    setBusy(true);
    try {
      const result=await requestMechanismDesign(world,sessionId || ephemeralMode==="server" ? worldState : null,sessionId,action,key,text,presentation);
      serverContactRef.current=true;
      if (result.revision!==worldState.turn_index) throw new Error("配置预览版本已变化。");
      if (!sessionId && result.world_state) {
        setWorldState(result.world_state);
        setEphemeralMode("server");
      }
      return result;
    } finally {
      submittingRef.current=false;
      setBusy(false);
    }
  };

  const handleActionSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submitAction(playerInput);
  };

  if(screen==="construction"&&constructionId){
    return <ConstructionStudio id={constructionId} onReview={draft=>{setPendingReview(draft);setPendingWorld(draft.world);setScreen("preview");}} onExit={()=>{setConstructionId(rememberedConstruction());setScreen("landing");}}/>;
  }

  if (screen === "setup") {
    return (
      <WorldSetup
        sourceMode={sourceMode}
        setSourceMode={setSourceMode}
        prompt={prompt}
        setPrompt={setPrompt}
        sourceName={sourceName}
        sourceTextLength={sourceText.length}
        handleFile={handleFile}
        error={error}
        compiling={compiling || reviewBusy}
        revisionNumber={pendingReview?.revision.number}
        onAbandon={() => { void abandonReview(); }}
        onBack={() => { if (!reviewBusyRef.current) setScreen("landing"); }}
        onBuild={() => void buildWorld()}
        onBuildStudio={() => void buildStudio()}
      />
    );
  }

  if (screen === "settings") {
    return <SettingsView onBack={() => setScreen("landing")} onRestored={refreshSavedSessions} />;
  }

  if (screen === "preview" && pendingWorld) {
    return (
      <WorldPreview
        key={pendingReview?.revision.revision_id ?? pendingWorld.id}
        world={pendingWorld}
        review={pendingReview}
        busy={reviewBusy}
        error={error}
        onBack={() => { if (!reviewBusyRef.current) setScreen(constructionId?"construction":"setup"); }}
        onEdit={editPendingWorld}
        onAbandon={() => { void abandonReview(); }}
        onStart={() => { void startWorld(pendingWorld, pendingReview); }}
      />
    );
  }

  if (screen === "game" && world && turn) {
    return (
      <GameView
        world={world}
        worldState={worldState}
        sourceIndex={sourceIndex}
        turn={turn}
        busy={busy}
        playerInput={playerInput}
        setPlayerInput={setPlayerInput}
        noDirectorIntervention={noDirectorIntervention}
        setNoDirectorIntervention={setNoDirectorIntervention}
        directorStyle={directorStyle}
        setDirectorStyle={setDirectorStyle}
        directorStyleEnabled={ephemeralMode !== "offline"}
        preferenceLocked={pendingSavedTurnRef.current !== null}
        options={currentOptions ?? []}
        cohortPromotions={currentCohortPromotions ?? []}
        optionNotice={optionNotice}
        structuredRetry={structuredRetry}
        recipePanel={currentRecipe}
        onDiscardRecipe={() => { if (!submittingRef.current && !structuredRetry) setRecipePanel(null); }}
        onRefreshOptions={refreshOptions}
        onStructuredAction={option => submitAction(option.label, option)}
        onAction={submitAction}
        mechanismApiState={sessionId || ephemeralMode==="server" ? worldState : null}
        mechanismOnline={ephemeralMode!=="offline"}
        onMechanismContact={()=>{serverContactRef.current=true;}}
        onMechanismDesign={designMechanism}
        onSubmit={handleActionSubmit}
        sessionSaved={Boolean(sessionId)}
        sessionId={sessionId}
        error={error}
        onExit={() => {
          if (submittingRef.current) return;
          pendingSavedTurnRef.current = null;
          setNoDirectorIntervention(false);
          setDirectorStyle("balanced");
          setScreen("landing");
          setPendingWorld(null);
          setPendingReview(null);
          setStructuredRetry(null);
          setRecipePanel(null);
          setOptionPool(null);
          serverContactRef.current = false;
          setSessionId(null);
          setWorldState(null);
          setSourceIndex(null);
          setError("");
          void refreshSavedSessions();
        }}
      />
    );
  }

  return (
    <Landing
      onPlayDemo={() => { void startWorld(demoWorld, null, true); }}
      onCreate={openSetup}
      savedSessions={savedSessions}
      loadingSaves={loadingSaves}
      onSettings={() => setScreen("settings")}
      error={error}
      onContinue={(id) => { void continueSession(id); }}
      onDelete={(id) => { void removeSavedSession(id); }}
    />
  );
}

interface LandingProps {
  onPlayDemo: () => void;
  onCreate: () => void;
  savedSessions: SessionSummary[];
  loadingSaves: boolean;
  error: string;
  onContinue: (id: string) => void;
  onDelete: (id: string) => void;
  onSettings: () => void;
}

function Landing({ onPlayDemo, onCreate, savedSessions, loadingSaves, error, onContinue, onDelete, onSettings }: LandingProps) {
  return (
    <main className="landing-page">
      <div className="landing-glow landing-glow-one" />
      <div className="landing-glow landing-glow-two" />
      <header className="site-header">
        <a className="brand-lockup" href="#top" aria-label="Project Eden 首页">
          <span className="brand-symbol">E</span>
          <span className="brand-copy"><strong>PROJECT EDEN</strong><small>世界叙事引擎</small></span>
        </a>
        <nav className="site-nav" aria-label="主导航">
          <a href="#experience">体验</a>
          <a href="#principles">设计理念</a>
          <button className="button-quiet settings-nav-button" onClick={onSettings}>模型设置</button>
          <button className="nav-cta" onClick={onCreate}>构筑世界 <span>↗</span></button>
        </nav>
      </header>

      <section className="hero-section" id="top">
        <div className="hero-copy">
          <div className="eyebrow"><span className="eyebrow-line" /> 一段无限延展、由你亲历的故事</div>
          <h1>把你想象的世界，<br /><em>变成可以亲历的故事。</em></h1>
          <p className="hero-description">从一句设定，或一本小说开始。让世界拥有规则，让角色拥有记忆，让每一次选择都成为故事的一部分。</p>
          <div className="hero-actions">
            <button className="button-primary" onClick={onCreate}>构筑我的世界 <span>↗</span></button>
            <button className="button-quiet" onClick={onPlayDemo}><span className="play-mark">▶</span> 进入序章试玩</button>
          </div>
          <div className="hero-footnote"><span className="status-dot" /> 世界引擎 / 早期体验 <span className="footnote-divider">·</span> 版本 0.1</div>
        </div>
        <div className="hero-art" aria-label="星海档案馆角色概念图">
          <div className="hero-orbit orbit-large" />
          <div className="hero-orbit orbit-small" />
          <div className="hero-star star-one">✦</div>
          <div className="hero-star star-two">✧</div>
          <div className="hero-art-glow" />
          <img src="/assets/lyra.svg" alt="莉雅，星海档案馆的见习馆员" />
          <div className="art-index"><span>角色 001</span><strong>LYRA</strong><small>档案馆见习馆员</small></div>
        </div>
      </section>

      {(loadingSaves || savedSessions.length > 0 || error) && (
        <section className="saved-section" aria-label="本地存档">
          <div className="saved-section-heading">
            <span className="section-kicker">本机存档</span>
            <h2>继续你的故事</h2>
          </div>
          {error && <p className="form-error" role="alert">{error}</p>}
          {loadingSaves ? (
            <p className="saved-empty">正在读取本机存档……</p>
          ) : savedSessions.length > 0 ? (
            <div className="saved-list">
              {savedSessions.slice(0, 5).map((session) => (
                <article className="saved-card" key={session.session_id}>
                  <div className="saved-card-copy">
                    <strong>{session.title}</strong>
                    <span>{session.world_title} · 已推进 {session.turn_count} 次</span>
                    <small>最近游玩：{new Date(session.updated_at).toLocaleString("zh-CN")}</small>
                  </div>
                  <div className="saved-card-actions">
                    <button className="saved-continue" onClick={() => onContinue(session.session_id)}>继续故事</button>
                    <button className="saved-delete" onClick={() => onDelete(session.session_id)} aria-label={"删除 " + session.title + " 存档"}>删除</button>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <p className="saved-empty">还没有存档。开始一段故事后，Eden 会自动保存在这台电脑上。</p>
          )}
        </section>
      )}

      <section className="experience-strip" id="experience">
        <div className="strip-heading"><span>01 / 游戏体验</span><strong>不是生成一段文字，而是进入一个世界。</strong></div>
        <div className="experience-item"><span className="item-number">01</span><strong>世界构筑</strong><small>由设定或小说构筑世界</small></div>
        <div className="experience-item"><span className="item-number">02</span><strong>演出导演</strong><small>角色、场景与对白共同演出</small></div>
        <div className="experience-item"><span className="item-number">03</span><strong>玩家自主行动</strong><small>选项与自由行动改变故事</small></div>
      </section>

      <section className="principles-section" id="principles">
        <div><span className="section-kicker">以想象力为起点</span><h2>世界由你定义。<br /><em>故事由你推动。</em></h2></div>
        <p>Project Eden 正在构建一套由大模型驱动的世界编译与演出系统。第一阶段专注于精致的 Galgame 体验：静态立绘、电影感构图、结构化演出，以及真正可参与的叙事。</p>
      </section>
      <footer className="landing-footer"><span>PROJECT EDEN</span><span>AI 原生叙事体验</span><span>© 2026</span></footer>
    </main>
  );
}

interface WorldSetupProps {
  sourceMode: SourceMode;
  setSourceMode: (mode: SourceMode) => void;
  prompt: string;
  setPrompt: (value: string) => void;
  sourceName: string;
  sourceTextLength: number;
  handleFile: (event: ChangeEvent<HTMLInputElement>) => void;
  error: string;
  compiling: boolean;
  revisionNumber?: number;
  onAbandon: () => void;
  onBack: () => void;
  onBuild: () => void;
  onBuildStudio: () => void;
}

function WorldSetup(props: WorldSetupProps) {
  const canBuild = Boolean(props.prompt.trim() || (props.sourceMode === "novel" && props.sourceName));
  return (
    <main className="setup-page">
      <header className="setup-header">
        <button className="back-link" disabled={props.compiling} onClick={props.onBack}>← 返回首页</button>
        <div className="brand-mini"><span className="brand-symbol">E</span><strong>PROJECT EDEN</strong></div>
        <span className="setup-step">世界构筑 / 01</span>
      </header>
      <section className="setup-content">
        <div className="setup-intro"><span className="section-kicker">首先，定义你的世界</span><h1>你想进入一个<br /><em>怎样的世界？</em></h1><p>可以从一个念头开始，也可以把你写下的故事交给 Eden。这里不需要完整设定，只需要一个起点。</p></div>
        <div className="setup-card">
          <div className="source-tabs" role="tablist" aria-label="世界来源">
            <button className={props.sourceMode === "premise" ? "active" : ""} onClick={() => props.setSourceMode("premise")} role="tab" aria-selected={props.sourceMode === "premise"}>从世界设定开始</button>
            <button className={props.sourceMode === "novel" ? "active" : ""} onClick={() => props.setSourceMode("novel")} role="tab" aria-selected={props.sourceMode === "novel"}>从小说 / 文本开始</button>
          </div>
          {props.sourceMode === "premise" ? (
            <label className="field-label">描述你的世界 <span>世界设定</span><textarea value={props.prompt} onChange={(event) => props.setPrompt(event.currentTarget.value)} placeholder="例如：一个以记忆作为货币的蒸汽朋克城市。每个人成年时都必须交出一段记忆，而主角发现自己的记忆被人提前典当……" rows={7} /></label>
          ) : (
            <div className="novel-import">
              <label className="upload-zone"><input type="file" accept=".txt,.md,text/plain,text/markdown" onChange={props.handleFile} /><span className="upload-icon">＋</span><strong>{props.sourceName || "选择一本小说或文本"}</strong><small>{props.sourceName ? "已载入 · " + props.sourceTextLength.toLocaleString() + " 字符" : "支持 TXT / Markdown · 最大 2 MB"}</small><span className="upload-action">选择文件</span></label>
              <label className="field-label">补充世界方向 <span>补充说明（选填）</span><textarea value={props.prompt} onChange={(event) => props.setPrompt(event.currentTarget.value)} placeholder="你希望扮演谁？希望从故事的哪个阶段开始？也可以留空。" rows={4} /></label>
            </div>
          )}
          <div className="setup-notice"><span>✧</span><p>构筑完成后会先进入世界档案预览。原文摘录候选、合理推断和创作补充会分别标记，语义未核验。明确确认版本后，导入全文才会保存在本机存档；构筑时模型接收全文抽样，游玩时本机按行动检索少量相关原文，再发送给你配置的模型服务。</p></div>
          {props.error && <p className="form-error" role="alert">{props.error}</p>}
          <div className="setup-actions"><span>{props.revisionNumber ? "修改第 " + props.revisionNumber + " 版 · 重新构筑" : "第一版 · 文本世界输入"}</span><button className="button-primary" disabled={!canBuild || props.compiling} onClick={props.onBuildStudio}>开始七阶段构筑 <span>↗</span></button><button className="button-quiet" disabled={!canBuild || props.compiling} onClick={props.onBuild}>构筑世界档案（旧版快速草稿）</button></div>
          {props.revisionNumber && <button className="button-quiet" disabled={props.compiling} onClick={props.onAbandon}>放弃待审核版本，重新开始</button>}
        </div>
      </section>
      <footer className="landing-footer"><span>PROJECT EDEN</span><span>你的世界正在等待</span><span>01 / 01</span></footer>
    </main>
  );
}

const DEFAULT_BUDGET_SETTINGS: BudgetSettingsInput = {
  enabled: false,
  session_budget_usd: 0,
  max_primary_output_tokens: 1800,
  story_reserve_ratio: 0.2,
  primary: {
    input_usd_per_million: null,
    cached_input_usd_per_million: null,
    output_usd_per_million: null
  },
  jev: {
    input_usd_per_million: null,
    cached_input_usd_per_million: null,
    output_usd_per_million: null
  }
};

function toBudgetSettingsInput(settings: BudgetSettings): BudgetSettingsInput {
  return {
    enabled: settings.enabled,
    session_budget_usd: settings.session_budget_usd,
    max_primary_output_tokens: settings.max_primary_output_tokens,
    story_reserve_ratio: settings.story_reserve_ratio,
    primary: { ...settings.primary },
    jev: { ...settings.jev }
  };
}


interface SettingsViewProps {
  onBack: () => void;
  onRestored: () => Promise<void>;
}

function SettingsView({ onBack, onRestored }: SettingsViewProps) {
  const [settings, setSettings] = useState<ProviderSettings | null>(null);
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [chatPath, setChatPath] = useState("/chat/completions");
  const [apiKey, setApiKey] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [testResult, setTestResult] = useState<ProviderTestResult | null>(null);
  const [backupBusy, setBackupBusy] = useState(false);
  const [restoreBusy, setRestoreBusy] = useState(false);
  const [dataError, setDataError] = useState("");
  const [dataNotice, setDataNotice] = useState("");
  const [jevSettings, setJevSettings] = useState<JevSettings | null>(null);
  const [jevEnabled, setJevEnabled] = useState(false);
  const [jevModel, setJevModel] = useState<"typesafe/jev" | "typesafe/jev-1.14.0">("typesafe/jev");
  const [jevApiKey, setJevApiKey] = useState("");
  const [jevLoading, setJevLoading] = useState(true);
  const [jevSaving, setJevSaving] = useState(false);
  const [jevTesting, setJevTesting] = useState(false);
  const [jevError, setJevError] = useState("");
  const [jevNotice, setJevNotice] = useState("");
  const [jevTestResult, setJevTestResult] = useState<JevTestResult | null>(null);
  const [budgetSettings, setBudgetSettings] = useState<BudgetSettings | null>(null);
  const [budgetDraft, setBudgetDraft] = useState<BudgetSettingsInput>(DEFAULT_BUDGET_SETTINGS);
  const [budgetLoading, setBudgetLoading] = useState(true);
  const [budgetSaving, setBudgetSaving] = useState(false);
  const [budgetError, setBudgetError] = useState("");
  const [budgetNotice, setBudgetNotice] = useState("");

  const settingsDirty = !settings ||
    baseUrl !== settings.base_url ||
    model !== settings.model ||
    chatPath !== settings.chat_completions_path ||
    Boolean(apiKey.trim());
  const jevSettingsDirty = !jevSettings ||
    jevEnabled !== jevSettings.enabled ||
    jevModel !== jevSettings.model ||
    Boolean(jevApiKey.trim());
  const budgetSettingsDirty = !budgetSettings ||
    JSON.stringify(budgetDraft) !== JSON.stringify(toBudgetSettingsInput(budgetSettings));
  const primaryPricingComplete =
    budgetDraft.primary.input_usd_per_million !== null &&
    budgetDraft.primary.output_usd_per_million !== null;
  const jevPricingComplete =
    budgetDraft.jev.input_usd_per_million !== null &&
    budgetDraft.jev.output_usd_per_million !== null;

  useEffect(() => {
    let active = true;
    void getProviderSettings().then((current) => {
      if (!active) return;
      setSettings(current);
      setBaseUrl(current.base_url);
      setModel(current.model);
      setChatPath(current.chat_completions_path || "/chat/completions");
    }).catch((loadError) => {
      if (active) setError(loadError instanceof Error ? loadError.message : "读取模型设置失败。");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    void getJevSettings().then((current) => {
      if (!active) return;
      setJevSettings(current);
      setJevEnabled(current.enabled);
      setJevModel(current.model);
    }).catch((loadError) => {
      if (active) setJevError(loadError instanceof Error ? loadError.message : "读取 JEV 设置失败。");
    }).finally(() => {
      if (active) setJevLoading(false);
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    void getBudgetSettings().then((current) => {
      if (!active) return;
      setBudgetSettings(current);
      setBudgetDraft(toBudgetSettingsInput(current));
    }).catch((loadError) => {
      if (active) setBudgetError(loadError instanceof Error ? loadError.message : "读取预算设置失败。");
    }).finally(() => {
      if (active) setBudgetLoading(false);
    });
    return () => { active = false; };
  }, []);

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSaving(true);
    setError("");
    setNotice("");
    setTestResult(null);
    try {
      const saved = await saveProviderSettings({
        base_url: baseUrl,
        model,
        chat_completions_path: chatPath,
        api_key: apiKey
      });
      setSettings(saved);
      setApiKey("");
      setNotice("配置已安全保存在这台电脑，并已立即生效。密钥不会返回到页面。");
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : "保存模型配置失败。");
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setError("");
    setNotice("");
    setTestResult(null);
    try {
      const result = await testProviderConnection();
      setTestResult(result);
    } catch (testError) {
      setError(testError instanceof Error ? testError.message : "模型连接测试失败。");
    } finally {
      setTesting(false);
    }
  };


  const handleJevSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setJevSaving(true);
    setJevError("");
    setJevNotice("");
    setJevTestResult(null);
    try {
      const saved = await saveJevSettings({
        enabled: jevEnabled,
        model: jevModel,
        api_key: jevApiKey
      });
      setJevSettings(saved);
      setJevApiKey("");
      setJevNotice(
        saved.configured
          ? "JEV 设置已保存并启用。它只会在世界日切换或重大事件触发时进行批量判断。"
          : "JEV 设置已保存，但尚未检测到可用的 Command Code API Key。请配置密钥后测试连接。"
      );
    } catch (saveError) {
      setJevError(saveError instanceof Error ? saveError.message : "保存 JEV 设置失败。");
    } finally {
      setJevSaving(false);
    }
  };

  const handleJevTest = async () => {
    setJevTesting(true);
    setJevError("");
    setJevNotice("");
    setJevTestResult(null);
    try {
      const result = await testJevConnection();
      setJevTestResult(result);
    } catch (testError) {
      setJevError(testError instanceof Error ? testError.message : "JEV 连接测试失败。");
    } finally {
      setJevTesting(false);
    }
  };

  const handleBudgetSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBudgetSaving(true);
    setBudgetError("");
    setBudgetNotice("");
    try {
      const saved = await saveBudgetSettings(budgetDraft);
      setBudgetSettings(saved);
      setBudgetDraft(toBudgetSettingsInput(saved));
      setBudgetNotice(
        saved.enabled
          ? "预算保护已启用。新存档从下一回合开始累计预算；已有存档从下次推进时开始建立预算基线。"
          : "价格表已保存，预算硬限制当前关闭；模型调用仍会记录估算成本。"
      );
    } catch (saveError) {
      setBudgetError(saveError instanceof Error ? saveError.message : "保存预算设置失败。");
    } finally {
      setBudgetSaving(false);
    }
  };

  const updateBudgetPrice = (
    provider: "primary" | "jev",
    field: keyof ModelPriceSettings,
    value: string
  ) => {
    setBudgetDraft((current) => ({
      ...current,
      [provider]: {
        ...current[provider],
        [field]: value.trim() === "" ? null : Number(value)
      }
    }));
  };

  const handleBackup = async () => {
    setBackupBusy(true);
    setDataError("");
    setDataNotice("");
    try {
      await downloadDatabaseBackup();
      setDataNotice("备份文件已生成。请将下载的文件保存在安全位置。");
    } catch (backupError) {
      setDataError(backupError instanceof Error ? backupError.message : "创建存档备份失败。");
    } finally {
      setBackupBusy(false);
    }
  };

  const handleRestore = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (!file) return;
    if (!window.confirm("恢复会完整替换这台电脑当前的全部游戏存档和小说索引。此操作不可撤销。模型配置和 API Key 不受影响。确定继续吗？")) return;

    setRestoreBusy(true);
    setDataError("");
    setDataNotice("");
    try {
      const count = await restoreDatabaseBackup(file);
      await onRestored();
      setDataNotice("恢复成功，已恢复 " + count + " 个游戏存档。");
    } catch (restoreError) {
      setDataError(restoreError instanceof Error ? restoreError.message : "恢复存档失败。");
    } finally {
      setRestoreBusy(false);
    }
  };

  return (
    <main className="settings-page">
      <header className="setup-header">
        <button className="back-link" onClick={onBack}>← 返回首页</button>
        <div className="brand-mini"><span className="brand-symbol">E</span><strong>PROJECT EDEN</strong></div>
        <span className="setup-step">本机设置 / 模型连接</span>
      </header>
      <section className="settings-content">
        <div className="settings-intro">
          <span className="section-kicker">本机模型网关</span>
          <h1>连接你的<br /><em>AI 模型服务。</em></h1>
          <p>Project Eden 在本机运行：DeepSeek 负责核心剧情，JEV 负责低频批量社会判断。模型密钥只保存在本机。</p>
          <div className={"provider-status " + (settings?.configured ? "is-configured" : "")}>
            <span className="status-dot" />
            {loading ? "正在读取本机配置…" : settings?.configured ? "模型服务已配置" : "尚未完成模型配置"}
          </div>
        </div>
        <form className="settings-card" onSubmit={handleSave}>
          <div className="settings-card-heading">
            <span className="section-kicker">服务商配置</span>
            <h2>模型服务配置</h2>
            <p>请从 OpenCode 中已配置的 Command Gate 服务商复制对应信息。不同网关的 Base URL 和模型 ID 可能不同，不要直接猜测。</p>
          </div>
          <label className="field-label">
            API 接口根地址
            <span>服务商提供的接口根地址</span>
            <input value={baseUrl} onChange={(event) => setBaseUrl(event.currentTarget.value)} placeholder="https://你的网关地址/v1" autoComplete="off" required />
          </label>
          <label className="field-label">
            模型标识（Model ID）
            <span>服务商实际提供的模型标识</span>
            <input value={model} onChange={(event) => setModel(event.currentTarget.value)} placeholder="从 Command Gateway 模型列表复制" autoComplete="off" required />
          </label>
          <label className="field-label">
            对话接口路径
            <span>接口路径；只有服务商协议不同才需要修改</span>
            <input value={chatPath} onChange={(event) => setChatPath(event.currentTarget.value)} placeholder="/chat/completions" autoComplete="off" required />
          </label>
          <label className="field-label">
            API 密钥（API Key）
            <span>{settings?.api_key_configured ? "已保存密钥；留空即可保持不变" : "密钥只保存在本机 .env 文件"}</span>
            <input type="password" value={apiKey} onChange={(event) => setApiKey(event.currentTarget.value)} placeholder={settings?.api_key_configured ? "已保存 · 留空不修改" : "粘贴你的 API 密钥（API Key）"} autoComplete="new-password" />
          </label>
          <div className="settings-security-note">
            <span>安全提示</span>
            <p>密钥只会从浏览器发送到 127.0.0.1 的本机服务，并写入仓库根目录的 .env。服务端不会在任何响应中返回密钥，也不会将其写入 GitHub。</p>
          </div>
          {error && <p className="form-error" role="alert">{error}</p>}
          {notice && <p className="settings-success" role="status">{notice}</p>}
          {testResult && (
            <div className="provider-test-result" role="status">
              <strong>{testResult.message}</strong>
              <span>实际响应模型：{testResult.model}</span>
              {testResult.cache.input_tokens > 0 ? (
                <span>输入 Token：{testResult.cache.input_tokens} · 输出 Token：{testResult.cache.output_tokens} · 缓存 Token：{testResult.cache.cached_input_tokens} · 命中率：{(testResult.cache.cache_hit_ratio * 100).toFixed(1)}%</span>
              ) : (
                <span>本次响应未提供可识别的 Token / 缓存统计字段。</span>
              )}
            </div>
          )}
          <div className="settings-actions">
            <button className="button-primary" type="submit" disabled={loading || saving || !baseUrl.trim() || !model.trim()}>
              {saving ? "正在保存…" : "保存模型配置"} <span>↗</span>
            </button>
            <button className="button-quiet" type="button" onClick={handleTest} disabled={loading || saving || testing || !settings?.configured || settingsDirty}>
              {testing ? "正在测试…" : settingsDirty ? "请先保存修改" : "测试模型连接"}
            </button>
          </div>
          <p className="settings-footnote">测试连接会发送一条简短请求，可能产生少量模型调用费用。只有点击“测试模型连接”时才会发起请求。</p>
        </form>
        <form className="settings-card" onSubmit={handleJevSave}>
          <div className="settings-card-heading">
            <span className="section-kicker">低成本社会模拟</span>
            <h2>JEV 决策引擎</h2>
            <p>JEV 不生成剧情文本，只对次要 NPC 和势力进行结构化概率判断。每个模拟周期最多 60 个问题，不为每个 NPC 单独启动代理。</p>
          </div>
          <label className="settings-toggle-row">
            <input
              type="checkbox"
              checked={jevEnabled}
              onChange={(event) => setJevEnabled(event.currentTarget.checked)}
            />
            <span>
              <strong>启用 JEV 社会模拟</strong>
              <small>仅在世界跨日或重大事件触发时运行；关闭后完全不调用 JEV。</small>
            </span>
          </label>
          <label className="field-label">
            JEV 模型版本
            <select value={jevModel} onChange={(event) => setJevModel(event.currentTarget.value as "typesafe/jev" | "typesafe/jev-1.14.0")}>
              <option value="typesafe/jev">typesafe/jev（推荐）</option>
              <option value="typesafe/jev-1.14.0">typesafe/jev-1.14.0（固定版本）</option>
            </select>
          </label>
          <label className="field-label">
            Command Code Provider API Key（可选）
            <span>{jevSettings?.api_key_source === "shared_command_code" ? "已自动复用主模型的 Command Code API Key；无需重复填写。" : jevSettings?.api_key_configured ? "已保存独立 JEV 密钥；留空保持不变。" : "如果主模型不是 Command Code Provider API，请在此粘贴 Command Code API Key。"}</span>
            <input
              type="password"
              value={jevApiKey}
              onChange={(event) => setJevApiKey(event.currentTarget.value)}
              placeholder={jevSettings?.api_key_configured ? "已配置 · 留空不修改" : "粘贴 Command Code API Key"}
              autoComplete="new-password"
            />
          </label>
          <div className="settings-security-note">
            <span>调用与隐私边界</span>
            <p>JEV 使用 Command Code 的 /systemone 独立接口。它只收到必要的世界类型、次要人物已知事件摘要、个人目标和势力状态，不发送角色 secret、私人记忆全文或整本小说。JEV 上游目前不支持零数据保留（ZDR），请勿在游戏设定中放入现实个人敏感信息。概率结果只作为行为倾向保存，不会直接变成已发生事件。密钥保存在本机 .env，不会返回前端。</p>
          </div>
          {jevError && <p className="form-error" role="alert">{jevError}</p>}
          {jevNotice && <p className="settings-success" role="status">{jevNotice}</p>}
          {jevTestResult && (
            <div className="provider-test-result" role="status">
              <strong>{jevTestResult.message}</strong>
              <span>实际响应模型：{jevTestResult.model}</span>
              <span>输入 Token：{jevTestResult.input_tokens} · 输出 Token：{jevTestResult.output_tokens}</span>
            </div>
          )}
          <div className="settings-actions">
            <button className="button-primary" type="submit" disabled={jevLoading || jevSaving}>
              {jevSaving ? "正在保存…" : "保存 JEV 设置"}
            </button>
            <button className="button-quiet" type="button" onClick={handleJevTest} disabled={jevLoading || jevSaving || jevTesting || jevSettingsDirty || !jevSettings?.api_key_configured}>
              {jevTesting ? "正在测试…" : jevSettingsDirty ? "请先保存修改" : "测试 JEV 连接"}
            </button>
          </div>
          <p className="settings-footnote">
            {jevLoading
              ? "正在读取 JEV 配置…"
              : jevSettings?.configured
                ? "JEV 已启用 · " + jevSettings.model + " · " + (jevSettings.api_key_source === "shared_command_code" ? "复用主模型密钥" : "独立密钥")
                : jevSettings?.api_key_configured
                  ? "密钥已配置，JEV 当前关闭。"
                  : "JEV 尚未完成密钥配置；关闭状态下不会发起任何调用。"}
          </p>
        </form>
        <form className="settings-card" onSubmit={handleBudgetSave}>
          <div className="settings-card-heading">
            <span className="section-kicker">模型调度与成本控制</span>
            <h2>单存档预算</h2>
            <p>按服务商价格估算 Token 费用，并在调用前增加 20% 输入安全余量检查预算。未填写价格时不会假设免费；预算默认关闭。</p>
          </div>
          <label className="settings-toggle-row">
            <input
              type="checkbox"
              checked={budgetDraft.enabled}
              onChange={(event) => setBudgetDraft((current) => ({ ...current, enabled: event.currentTarget.checked }))}
            />
            <span>
              <strong>启用单存档预算保护</strong>
              <small>预算不足时优先暂停 JEV 后台模拟；主模型达到上限后改用本地回退。</small>
            </span>
          </label>
          <label className="field-label">
            每个存档预算上限（USD）
            <span>只统计启用预算保护后的调用；不同存档分别计算。</span>
            <input
              type="number"
              min="0"
              step="0.01"
              value={budgetDraft.session_budget_usd}
              onChange={(event) => setBudgetDraft((current) => ({ ...current, session_budget_usd: Number(event.currentTarget.value) }))}
            />
          </label>
          <label className="field-label">
            主模型单次最大输出 Token
            <span>预算保护启用时发送 max_tokens 上限，避免单次生成失控。</span>
            <input
              type="number"
              min="256"
              max="8192"
              step="1"
              value={budgetDraft.max_primary_output_tokens}
              onChange={(event) => setBudgetDraft((current) => ({ ...current, max_primary_output_tokens: Number(event.currentTarget.value) }))}
            />
          </label>
          <label className="field-label">
            JEV 后台预算保留比例
            <span>例如 0.2 表示后台社会模拟最多使用预算的 80%，保留至少 20% 给玩家剧情。</span>
            <input
              type="number"
              min="0"
              max="0.8"
              step="0.05"
              value={budgetDraft.story_reserve_ratio}
              onChange={(event) => setBudgetDraft((current) => ({ ...current, story_reserve_ratio: Number(event.currentTarget.value) }))}
            />
          </label>
          <div className="budget-pricing-section">
            <div className="budget-pricing-heading">
              <b>主模型价格</b>
              <span>{settings?.model || "当前 LLM_MODEL"} · USD / 百万 Token</span>
            </div>
            <div className="budget-pricing-grid">
              <label className="field-label">
                输入
                <input type="number" min="0" step="0.000001" value={budgetDraft.primary.input_usd_per_million ?? ""} onChange={(event) => updateBudgetPrice("primary", "input_usd_per_million", event.currentTarget.value)} placeholder="未设置" />
              </label>
              <label className="field-label">
                缓存输入
                <input type="number" min="0" step="0.000001" value={budgetDraft.primary.cached_input_usd_per_million ?? ""} onChange={(event) => updateBudgetPrice("primary", "cached_input_usd_per_million", event.currentTarget.value)} placeholder="按普通输入价估算" />
              </label>
              <label className="field-label">
                输出
                <input type="number" min="0" step="0.000001" value={budgetDraft.primary.output_usd_per_million ?? ""} onChange={(event) => updateBudgetPrice("primary", "output_usd_per_million", event.currentTarget.value)} placeholder="未设置" />
              </label>
            </div>
            <div className="budget-pricing-heading">
              <b>JEV 价格</b>
              <span>{jevModel} · USD / 百万 Token</span>
            </div>
            <div className="budget-pricing-grid">
              <label className="field-label">
                输入
                <input type="number" min="0" step="0.000001" value={budgetDraft.jev.input_usd_per_million ?? ""} onChange={(event) => updateBudgetPrice("jev", "input_usd_per_million", event.currentTarget.value)} placeholder="未设置" />
              </label>
              <label className="field-label">
                缓存输入
                <input type="number" min="0" step="0.000001" value={budgetDraft.jev.cached_input_usd_per_million ?? ""} onChange={(event) => updateBudgetPrice("jev", "cached_input_usd_per_million", event.currentTarget.value)} placeholder="按普通输入价估算" />
              </label>
              <label className="field-label">
                输出
                <input type="number" min="0" step="0.000001" value={budgetDraft.jev.output_usd_per_million ?? ""} onChange={(event) => updateBudgetPrice("jev", "output_usd_per_million", event.currentTarget.value)} placeholder="未设置" />
              </label>
            </div>
          </div>
          <div className="settings-security-note">
            <span>自动调度规则</span>
            <p>本地规则动作优先；符合条件的简单动作可由 JEV 路由，次要人物和势力由 JEV 批量判断，复杂自由输入交给主模型。预算保护启用时，价格缺失的模型会被跳过。缓存单价留空时按普通输入价估算；费用是本地估算值，Token 分词和套餐计费规则可能造成偏差，不等于服务商最终账单。</p>
            {!primaryPricingComplete && budgetDraft.enabled && <p className="budget-inline-warning">启用预算保护必须填写主模型输入和输出单价。</p>}
            {!jevPricingComplete && budgetDraft.enabled && <p className="budget-inline-warning">JEV 价格未完整配置：预算保护会自动跳过 JEV 调用，主模型仍可使用。</p>}
          </div>
          {budgetError && <p className="form-error" role="alert">{budgetError}</p>}
          {budgetNotice && <p className="settings-success" role="status">{budgetNotice}</p>}
          <div className="settings-actions">
            <button className="button-primary" type="submit" disabled={budgetLoading || budgetSaving || (budgetDraft.enabled && (!primaryPricingComplete || budgetDraft.session_budget_usd <= 0))}>
              {budgetSaving ? "正在保存…" : "保存预算与价格设置"}
            </button>
            <span className="settings-footnote">
              {budgetLoading ? "正在读取预算设置…" : budgetSettingsDirty ? "存在未保存修改。" : budgetSettings?.enabled ? "预算保护已启用。" : "预算保护已关闭；价格仍用于成本统计。"}
            </span>
          </div>
        </form>
        <section className="settings-card data-management-card" aria-label="本机数据备份与恢复">
          <div className="settings-card-heading">
            <span className="section-kicker">本机数据保护</span>
            <h2>存档备份与恢复</h2>
            <p>备份包含世界档案、游戏进度、NPC 记忆和导入小说索引。文件只在本机生成，不会上传到云端。</p>
          </div>
          <div className="settings-security-note">
            <span>隐私边界</span>
            <p>备份只包含 SQLite 游戏数据库，不包含 .env、模型 API Key 或服务商配置。恢复时只替换游戏数据库，模型配置保持不变。</p>
          </div>
          {dataError && <p className="form-error" role="alert">{dataError}</p>}
          {dataNotice && <p className="settings-success" role="status">{dataNotice}</p>}
          <div className="settings-actions">
            <button className="button-primary" type="button" onClick={() => void handleBackup()} disabled={backupBusy || restoreBusy}>
              {backupBusy ? "正在创建备份…" : "下载存档备份"}
            </button>
            <label className={"button-quiet backup-file-label" + (restoreBusy || backupBusy ? " is-disabled" : "")}>
              {restoreBusy ? "正在验证并恢复…" : "选择备份文件恢复"}
              <input
                className="backup-file-input"
                type="file"
                accept=".sqlite3,.db,application/vnd.sqlite3,application/octet-stream"
                disabled={restoreBusy || backupBusy}
                onChange={(event) => void handleRestore(event)}
              />
            </label>
          </div>
          <p className="settings-footnote">支持 Eden 数据库备份文件，最大 100 MB。恢复前会验证 SQLite 完整性、存档关联和数据库版本；无效文件不会替换当前数据。</p>
        </section>
      </section>
      <footer className="landing-footer"><span>PROJECT EDEN</span><span>模型请求由本机后端代理</span><span>仅本机运行</span></footer>
    </main>
  );
}

interface WorldPreviewProps {
  world: WorldDefinition;
  review: ReviewDraft | null;
  busy: boolean;
  error: string;
  onBack: () => void;
  onEdit: (world: WorldDefinition) => Promise<void>;
  onAbandon: () => void;
  onStart: () => void;
}

function provenanceLabel(kind: string): string {
  if (kind === "source_fact") return "原文摘录候选（语义未核验）";
  if (kind === "inference") return "合理推断";
  return "创作补充";
}

function ProvenanceNote({ provenance }: { provenance: WorldDefinition["world_bible"]["characters"][number]["provenance"] }) {
  if (!provenance || (!provenance.note && !provenance.source_excerpt)) return null;
  return (
    <div className="provenance-note">
      <span className={"provenance-tag provenance-" + provenance.source_kind}>{provenanceLabel(provenance.source_kind)}</span>
      {provenance.note && <span>{provenance.note}</span>}
      {provenance.source_excerpt && <blockquote>“{provenance.source_excerpt}”</blockquote>}
      {provenance.source_span && <small>原文字符范围 [{provenance.source_span.char_start}, {provenance.source_span.char_end}) · 仅字面核验</small>}
    </div>
  );
}

function PreviewEmpty({ label }: { label: string }) {
  return <p className="preview-empty">当前草稿尚未构筑{label}；不能据此认定原文不存在相关信息。</p>;
}

function WorldPreview({ world, review, busy, error, onBack, onEdit, onAbandon, onStart }: WorldPreviewProps) {
  const [editing, setEditing] = useState(false);
  const [editJson, setEditJson] = useState("");
  const [editError, setEditError] = useState("");
  const bible = world.world_bible;
  const report = review?.candidates.review_candidates;
  const proposals=review?.candidates.wcs_proposals;
  const evolution=proposals?.world_evolution as {status:string;issue:string|null;markets:{id:string;name:string;region?:string|null;cohorts?:number;technologies?:number;credit?:boolean;obligations?:number;adaptive?:boolean;catchup_limit?:number;invalid?:boolean}[]}|undefined;
  const [selectedEdges,setSelectedEdges]=useState<number[]>([]);
  const [includeMechanics,setIncludeMechanics]=useState(false);
  const edges=(Array.isArray(proposals?.relationships)?proposals.relationships:[]) as {source_kind:string;source_id:string;target_kind:string;target_id:string;relation_type:string;evidence:string;status:string}[];
  const playerId=bible.characters.find(c=>c.name===world.protagonist_name)?.id;
  const supported=(e:typeof edges[number])=>e.status==="pending_review"&&((e.source_kind===e.target_kind&&(e.source_kind==="faction"||e.target_id!==playerId))||(e.source_kind==="character"&&e.target_kind==="faction"&&["成员","member","membership"].includes(e.relation_type.toLowerCase())));
  const prepareRevision=()=>{
    const next=structuredClone(world);
    if(includeMechanics&&proposals){const target=next.world_bible as typeof next.world_bible & {entities?:unknown[]};target.mechanics={...target.mechanics,...(proposals.mechanics as Record<string,unknown>||{})};target.entities=[...(target.entities||[]),...(Array.isArray(proposals.entities)?proposals.entities:[])];}
    next.initial_relations=[...(next.initial_relations||[])];
    for(const i of selectedEdges){const e=edges[i];if(!e||!supported(e))continue;
      if(e.source_kind!==e.target_kind){const c=next.world_bible.characters.find(c=>c.id===e.source_id);if(c)c.faction_ids=[...new Set([...(c.faction_ids||[]),e.target_id])];continue;}
      const kind=e.source_kind==="faction"?"faction":e.source_id===playerId?"player":"npc";
      const exists=next.initial_relations.some(r=>r.kind===kind&&((r.source_id===e.source_id&&r.target_id===e.target_id)||(kind==="faction"&&r.source_id===e.target_id&&r.target_id===e.source_id)));
      if(!exists)next.initial_relations.push({kind,source_id:e.source_id,target_id:e.target_id,label:e.relation_type.slice(0,40),score:0,note:(e.evidence||"审核选择的关系候选").slice(0,240)});
    }
    setEditJson(JSON.stringify(next,null,2));setEditError("");setEditing(true);
  };
  const stats = [
    { label: "人物", count: bible.characters.length },
    { label: "地点", count: bible.locations.length },
    { label: "势力", count: bible.factions.length },
    { label: "世界规则", count: bible.rules.length },
    { label: "历史事件", count: bible.history.length },
    { label: "故事线索", count: bible.story_hooks.length }
  ];

  return (
    <main className="preview-page">
      <header className="preview-header">
        <button className="back-link" disabled={busy} onClick={onBack}>← 返回修改</button>
        <div className="brand-mini"><span className="brand-symbol">E</span><strong>PROJECT EDEN</strong></div>
        <span className="setup-step">世界档案 / 02</span>
      </header>
      <section className="preview-hero">
        <span className="section-kicker">世界构筑完成 · 等待确认</span>
        <h1>{world.title}</h1>
        <p className="preview-tagline">{world.tagline}</p>
        <p className="preview-premise">{world.premise}</p>
        <div className="preview-meta">
          <span>{bible.genre}</span><i />
          <span>{bible.era}</span><i />
          <span>{bible.tone}</span>
        </div>
      </section>

      {evolution&&Array.isArray(evolution.markets)&&<section className="preview-card" aria-label="世界演化配置候选">
        <h2>世界演化配置 · 待审核</h2>
        <p>{evolution.status==="needs_revision"?"配置需要修订，尚未通过引用校验。":"候选已通过基础配置检查，仍需主动载入修订并确认。"} 不会自动启用。</p>
        {evolution.issue&&<p className="form-error">{evolution.issue}</p>}
        {evolution.markets.map(row=><article className="world-state-relationship" key={row.id}>
          <b>{row.name} · {row.id}</b>
          {row.invalid?<small>配置格式无效，请修订原始数据。</small>:<small>地区 {row.region??"未绑定"} · 群体 {row.cohorts??0} · 技术 {row.technologies??0} · 合同 {row.obligations??0}{row.credit?" · 信用":""}{row.adaptive?" · 条件政策":""}{(row.catchup_limit??1)>1?" · 有限补算":""}</small>}
        </article>)}
      </section>}
      {proposals&&<section className="preview-card"><h2>待审核制度与关系建议</h2><p>选择需要纳入修订的候选。关系数值默认中性，可在 JSON 中修改。候选没有自动获得权限，须经过后端校验、生成修订版及最终确认。</p>{edges.map((e,i)=><p key={i}><label><input type="checkbox" disabled={busy||!supported(e)} checked={selectedEdges.includes(i)} onChange={v=>setSelectedEdges(old=>v.target.checked?[...old,i]:old.filter(x=>x!==i))}/>{e.source_id} → {e.target_id} · {e.relation_type} {supported(e)?"":"（不可直接导入）"}</label></p>)}<label><input type="checkbox" checked={includeMechanics} disabled={busy} onChange={e=>setIncludeMechanics(e.target.checked)}/>将候选制度及实体配置载入编辑器（仍需审查）</label><p><button className="button-quiet" disabled={busy||editing||(!includeMechanics&&!selectedEdges.length)} onClick={prepareRevision}>将选中建议载入修订</button></p><details><summary>查看候选原始数据</summary><pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere",maxHeight:420,overflow:"auto"}}>{JSON.stringify(proposals,null,2)}</pre></details></section>}
      <section className="preview-stats" aria-label="世界档案统计">
        {stats.map((item) => (
          <div className="preview-stat" key={item.label}>
            <strong>{item.count.toString().padStart(2, "0")}</strong>
            <span>{item.label}</span>
          </div>
        ))}
      </section>

      <section className="preview-section">
        <div className="preview-section-heading">
          <div><span className="section-kicker">WORLD CORE</span><h2>世界核心设定</h2></div>
          <p>{bible.central_premise || world.premise}</p>
        </div>
        <div className="preview-grid preview-grid-two">
          <article className="preview-card">
            <span className="preview-card-kicker">世界背景</span>
            <h3>{world.title}</h3>
            <p>{world.setting}</p>
          </article>
          <article className="preview-card">
            <span className="preview-card-kicker">玩家身份</span>
            <h3>{world.protagonist_name}</h3>
            <p>{world.protagonist_role}</p>
          </article>
        </div>
      </section>

      <section className="preview-section">
        <div className="preview-section-heading">
          <div><span className="section-kicker">CHARACTERS</span><h2>人物档案</h2></div>
          <p>人物的身份、动机、秘密与知识边界会影响后续剧情。角色不会自动知道自己没有经历或获知的事情。</p>
        </div>
        <div className="preview-grid">
          {bible.characters.length === 0 ? <PreviewEmpty label="人物档案" /> : bible.characters.map((character) => (
            <article className="preview-card" key={character.id}>
              <div className="preview-card-top">
                <span className="preview-card-kicker">{character.role || "人物"}</span>
                <span className="preview-simulation-tier">
                  {character.simulation_tier === "supporting" ? "次要 · JEV" : character.simulation_tier === "background" ? "背景 · 规则引擎" : "核心 · 主剧情模型"}
                </span>
                <span className="preview-id">{character.id}</span>
              </div>
              <h3>{character.name}</h3>
              {character.appearance && <p>{character.appearance}</p>}
              {character.personality.length > 0 && <div className="preview-chip-list">{character.personality.map((item) => <span key={item}>{item}</span>)}</div>}
              {character.motivation && <p><b>动机：</b>{character.motivation}</p>}
              {character.secret && <p><b>秘密：</b>{character.secret}</p>}
              {character.knowledge_boundaries.length > 0 && <p><b>知识边界：</b>{character.knowledge_boundaries.join("；")}</p>}
              {(character.faction_ids?.length ?? 0) > 0 && <p><b>组织成员：</b>{character.faction_ids?.map(id => bible.factions.find(f => f.id === id)?.name || id).join("、")}</p>}
              {character.relationships.length > 0 && <p><b>人物关系：</b>{character.relationships.join("；")}</p>}
              {(character.daily_schedule?.length ?? 0) > 0 && <div className="preview-schedule"><b>日常安排</b>{character.daily_schedule?.map((entry) => {
                const start = String(Math.floor(entry.start_minute / 60)).padStart(2, "0") + ":" + String(entry.start_minute % 60).padStart(2, "0");
                const end = entry.end_minute === 1440 ? "24:00" : String(Math.floor(entry.end_minute / 60)).padStart(2, "0") + ":" + String(entry.end_minute % 60).padStart(2, "0");
                const location = bible.locations.find((item) => item.id === entry.location_id)?.name || entry.location_id;
                return <p key={entry.id}>{start}–{end} · {location} · {entry.activity}</p>;
              })}</div>}
              <ProvenanceNote provenance={character.provenance} />
            </article>
          ))}
        </div>
      </section>

      <section className="preview-section">
        <div className="preview-section-heading">
          <div><span className="section-kicker">LOCATIONS & FACTIONS</span><h2>地点与势力</h2></div>
          <p>世界中的主要地点、组织目标、资源和相互关系。</p>
        </div>
        <div className="preview-grid">
          {bible.locations.length === 0 ? <PreviewEmpty label="地点" /> : bible.locations.map((location) => (
            <article className="preview-card" key={location.id}>
              <span className="preview-card-kicker">地点 · {location.atmosphere || "氛围未明确"}</span>
              <h3>{location.name}</h3><p>{location.description}</p>
              {location.key_features.length > 0 && <div className="preview-chip-list">{location.key_features.map((item) => <span key={item}>{item}</span>)}</div>}
              <ProvenanceNote provenance={location.provenance} />
            </article>
          ))}
          {bible.factions.length === 0 ? <PreviewEmpty label="势力" /> : bible.factions.map((faction) => (
            <article className="preview-card" key={faction.id}>
              <span className="preview-card-kicker">组织与势力</span>
              <h3>{faction.name}</h3><p><b>目标：</b>{faction.goal}</p>
              {faction.leader && <p><b>领袖：</b>{faction.leader}</p>}
              {faction.methods && <p><b>手段：</b>{faction.methods}</p>}
              {faction.resources.length > 0 && <p><b>资源：</b>{faction.resources.join("、")}</p>}
              {faction.relations.length > 0 && <p><b>关系：</b>{faction.relations.join("；")}</p>}
              <ProvenanceNote provenance={faction.provenance} />
            </article>
          ))}
        </div>
      </section>

      <section className="preview-section">
        <div className="preview-section-heading">
          <div><span className="section-kicker">RULES & HISTORY</span><h2>规则与历史</h2></div>
          <p>世界规则决定什么可以发生；历史事件解释世界如何走到今天。</p>
        </div>
        <div className="preview-grid">
          {bible.rules.length === 0 ? <PreviewEmpty label="世界规则" /> : bible.rules.map((rule) => (
            <article className="preview-card" key={rule.id}>
              <span className="preview-card-kicker">{rule.category}</span>
              <h3>{rule.title}</h3><p>{rule.description}</p>
              {rule.consequence && <p><b>违反后果：</b>{rule.consequence}</p>}
              <ProvenanceNote provenance={rule.provenance} />
            </article>
          ))}
          {bible.history.length === 0 ? <PreviewEmpty label="历史事件" /> : bible.history.map((event) => (
            <article className="preview-card" key={event.id}>
              <span className="preview-card-kicker">{event.time_label}</span>
              <h3>{event.title}</h3><p>{event.description}</p>
              {event.participants.length > 0 && <p><b>参与者：</b>{event.participants.join("、")}</p>}
              {event.impact && <p><b>长期影响：</b>{event.impact}</p>}
              <ProvenanceNote provenance={event.provenance} />
            </article>
          ))}
        </div>
      </section>

      <section className="preview-section">
        <div className="preview-section-heading">
          <div><span className="section-kicker">CONFLICTS & STORY HOOKS</span><h2>核心冲突与故事线索</h2></div>
          <p>这些内容将作为剧情导演推动故事的起点，而不是预先写死玩家的行动路线。</p>
        </div>
        <div className="preview-grid">
          {bible.conflicts.length === 0 ? <PreviewEmpty label="核心冲突" /> : bible.conflicts.map((conflict) => (
            <article className="preview-card" key={conflict.id}>
              <span className="preview-card-kicker">核心冲突</span>
              <h3>{conflict.title}</h3><p>{conflict.description}</p>
              {conflict.sides.length > 0 && <p><b>相关方：</b>{conflict.sides.join("、")}</p>}
              {conflict.stakes && <p><b>影响：</b>{conflict.stakes}</p>}
              <ProvenanceNote provenance={conflict.provenance} />
            </article>
          ))}
          {bible.story_hooks.length === 0 ? <PreviewEmpty label="故事线索" /> : bible.story_hooks.map((hook) => (
            <article className="preview-card" key={hook.id}>
              <span className="preview-card-kicker">故事线索</span>
              <h3>{hook.title}</h3><p>{hook.description}</p>
              {hook.entry_point && <p><b>切入方式：</b>{hook.entry_point}</p>}
              <ProvenanceNote provenance={hook.provenance} />
            </article>
          ))}
        </div>
      </section>

      <section className="preview-unresolved">
        <span className="section-kicker">OPEN QUESTIONS</span>
        <h2>尚待确认的问题</h2>
        {bible.unresolved_questions.length > 0 ? (
          <ul>{bible.unresolved_questions.map((question) => <li key={question}>{question}</li>)}</ul>
        ) : <p>当前草稿未列出待确认问题，不代表原文信息完整或无冲突。</p>}
      </section>

      <section className="preview-unresolved">
        <h2>{review ? "待审核 · 第 " + review.revision.number + " 版" : "离线预览 · 不创建存档"}</h2>
        <p>确认仅表示接受当前完整世界草稿作为新故事的起点，不表示原著语义、身份建议或未决冲突已核实。未决候选不会自动成为世界事实。</p>
        {review && <>
          <p>版本：{review.revision.revision_id.slice(0, 12)} · 原文：{review.revision.source_name || "未导入"} · 覆盖：{report?.input_coverage === "sampled" ? "部分供应" : report?.input_coverage === "whole_source" ? "全文供应（不保证抽取完整）" : "无原文"}</p>
          <p>修订历史：{review.history.map(item => "第 " + item.number + " 版（" + ({ compile: "首次构筑", recompile: "重新构筑", manual_edit: "手动修改" }[item.origin]) + "）").join(" → ")}</p>
          <p>{review.candidates.previous_model_candidates_invalidated ? "手动修改后旧模型候选已失效；来源摘录重新进行字面核验。" : "模型候选仅供参考，未做语义核验。"}</p>
          {report?.conflicts.map((item, index) => <article key={index}>
            <strong>{item.question}（未解决）</strong>
            <ul>{item.sides.map((side, n) => <li key={n}>{side.proposition} — {provenanceLabel(side.provenance.classified_kind)} {side.provenance.occurrence ? "；摘录：" + side.provenance.occurrence.excerpt : "；无唯一有效供应摘录"}</li>)}</ul>
          </article>)}
          {report?.unknowns.map((item, index) => <p key={index}>待确认：{item.question}（{item.reason === "explicit_unknown" ? "原文未知候选" : item.reason === "insufficient_evidence" ? "证据不足" : "待人工核查"}）</p>)}
          {review.candidates.unreviewed_links && (review.candidates.unreviewed_links.items.length > 0 || review.candidates.unreviewed_links.omitted_count > 0) && <article>
            <strong>未确认的成员与关系建议</strong>
            <p>以下建议不进入初始世界。可手动修订对应 JSON 字段后生成新版本并确认；人工设定不等于原文语义核验。</p>
            <ul>{review.candidates.unreviewed_links.items.map((item, index) => <li key={index}>{item.owner_name}（{item.owner_id}） · {item.field}: {item.value}</li>)}</ul>
            {review.candidates.unreviewed_links.omitted_count > 0 && <p>另有 {review.candidates.unreviewed_links.omitted_count} 项超出建议展示上限，未采纳。</p>}
          </article>}
          {!editing && <NpcLoopReviewPanel key={review.revision.revision_id} world={world} busy={busy} onEdit={onEdit} />}
          <details><summary>查看完整世界与来源候选（高级）</summary><pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify({ world, candidates: review.candidates }, null, 2)}</pre></details>
          {!editing && <button className="button-quiet" disabled={busy} onClick={() => { setEditJson(JSON.stringify(world, null, 2)); setEditError(""); setEditing(true); }}>手动修订世界 JSON</button>}
          {editing && <div>
            <p>修改后须先生成新版本，再明确确认；旧模型候选不会被沿用。</p>
            <textarea aria-label="世界 JSON 修订" rows={16} style={{ width: "100%" }} value={editJson} disabled={busy} onChange={event => setEditJson(event.target.value)} />
            {editError && <p role="alert">{editError}</p>}
            <button className="button-quiet" disabled={busy} onClick={() => { setEditing(false); setEditError(""); }}>取消修改</button>
            <button className="button-primary" disabled={busy} onClick={() => {
              try { const parsed = JSON.parse(editJson) as WorldDefinition; void onEdit(parsed); }
              catch { setEditError("JSON 格式不正确。"); }
            }}>生成修订版（不保存）</button>
          </div>}
        </>}
      </section>
      {error && <p className="form-error preview-error" role="alert">{error}</p>}
      <div className="preview-actions">
        <button className="button-quiet" disabled={busy} onClick={onBack}>返回修改设定</button>
        {review && <button className="button-quiet" disabled={busy} onClick={onAbandon}>放弃待审核版本</button>}
        <button className="button-primary" disabled={busy || editing} onClick={onStart}>{review ? "确认第 " + review.revision.number + " 版并创建新存档" : "仅开始临时故事（不保存）"} <span>↗</span></button>
      </div>
      <footer className="landing-footer"><span>PROJECT EDEN</span><span>请在进入故事前检查世界档案</span><span>02 / 02</span></footer>
    </main>
  );
}

interface GameViewProps {
  world: WorldDefinition;
  worldState: WorldState | null;
  sourceIndex: SourceIndexSummary | null;
  turn: StoryTurn;
  busy: boolean;
  sessionSaved: boolean;
  sessionId: string | null;
  error: string;
  playerInput: string;
  setPlayerInput: (value: string) => void;
  noDirectorIntervention: boolean;
  setNoDirectorIntervention: (value: boolean) => void;
  directorStyle: DirectorStyle;
  setDirectorStyle: (value: DirectorStyle) => void;
  directorStyleEnabled: boolean;
  preferenceLocked: boolean;
  options: StructuredActionOption[];
  cohortPromotions: StructuredActionOption[];
  optionNotice: string;
  structuredRetry: StructuredActionOption | null;
  recipePanel: { metadata: RecipeTurnMetadata; notice: string } | null;
  onDiscardRecipe: () => void;
  onRefreshOptions: () => void;
  onStructuredAction: (option: StructuredActionOption) => Promise<void>;
  onAction: (action: string) => Promise<void>;
  mechanismApiState: WorldState | null;
  mechanismOnline: boolean;
  onMechanismContact: () => void;
  onMechanismDesign: (action:"create"|"edit",key:string,text:string,presentation?:MechanismPresentation) => Promise<MechanismDesign>;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onExit: () => void;
}

function GameView(props: GameViewProps) {
  const [editingAppearance,setEditingAppearance] = useState(false);
  const [appliedAppearance,setAppliedAppearance] = useState<{scope:string;characterId:string;profile:FullPortraitProfile} | null>(null);
  const players=props.world.world_bible.characters.filter(c=>c.name===props.world.protagonist_name);
  const player=players.length===1 ? players[0] : null;
  const appearanceScope=JSON.stringify([props.sessionId,props.world.id]);
  const currentAppearance=appliedAppearance?.scope===appearanceScope && appliedAppearance.characterId===player?.id
    ? appliedAppearance : undefined;
  const playerEvents = projectPlayerVisibleEvents(props.world, props.worldState);
  const optionTarget = (option: StructuredActionOption) => {
    if (!option.target) return "";
    if ("faction_id" in option.target) {
      const { name, faction_id } = option.target;
      return ` · 目标势力：${name || faction_id}（${faction_id}）`;
    }
    const { name, character_id } = option.target;
    const ambiguous = props.world.world_bible.characters.filter(c => c.name === name).length !== 1;
    return ` · 目标：${name || character_id}${name && ambiguous ? `（${character_id}）` : ""}`;
  };
  const optionDuration = (option: StructuredActionOption) => `${option.minutes_are_limit ? "最多 " : ""}${option.minutes} 分钟`;
  const promotionRetry = props.structuredRetry && props.cohortPromotions.some(
    option => option.selection.option_id === props.structuredRetry?.selection.option_id,
  ) ? props.structuredRetry : null;
  const ordinaryRetry = props.structuredRetry && !promotionRetry ? props.structuredRetry : null;
  const apiConfigured = import.meta.env.VITE_USE_LOCAL_API !== "false";
  const modelUsage = props.worldState?.model_usage ?? [];
  const modelUsageSummary = modelUsage.reduce((totals, record) => ({
    input: totals.input + record.input_tokens,
    output: totals.output + record.output_tokens,
    primaryInput: totals.primaryInput + (record.provider === "primary" ? record.input_tokens : 0),
    primaryOutput: totals.primaryOutput + (record.provider === "primary" ? record.output_tokens : 0),
    primaryCached: totals.primaryCached + (record.provider === "primary" ? record.cached_input_tokens : 0),
    jevInput: totals.jevInput + (record.provider === "jev" ? record.input_tokens : 0),
    jevOutput: totals.jevOutput + (record.provider === "jev" ? record.output_tokens : 0),
  }), {
    input: 0, output: 0, primaryInput: 0, primaryOutput: 0,
    primaryCached: 0, jevInput: 0, jevOutput: 0,
  });
  const modelCacheRatio = modelUsageSummary.primaryInput > 0
    ? Math.round(modelUsageSummary.primaryCached / modelUsageSummary.primaryInput * 100)
    : 0;
  const totalEstimatedCost = props.worldState?.total_estimated_cost_usd ?? 0;
  const budgetLimit = props.worldState?.budget_limit_usd ?? null;
  const budgetSpent = props.worldState?.budget_spent_usd ?? 0;
  const budgetRemaining = budgetLimit === null ? null : Math.max(0, budgetLimit - budgetSpent);
  const formatUsd = (value: number) => "$" + value.toFixed(6);
  const currentLocation = props.worldState?.current_location_id
    ? props.world.world_bible.locations.find((location) => location.id === props.worldState?.current_location_id)
    : undefined;
  const relationship = props.worldState?.relationships.find(
    (item) => props.world.world_bible.characters.some((character) => character.id === item.character_id && character.name === props.turn.speaker_name)
  );
  return (
    <main className="game-page">
      <div className="game-shell">
        <SceneStage
          key={props.worldState?.turn_index ?? props.turn.chapter}
          world={props.world}
          scene={props.turn.scene}
          speakerName={props.turn.speaker_name}
          previewPortraits={!props.sessionSaved}
          sessionId={props.sessionId}
          playerAppearance={currentAppearance}
          currentLocationId={props.worldState?.current_location_id ?? null}
        />
        <div className="game-vignette" />
        <header className="game-topbar">
          <button className="game-brand" disabled={props.busy} onClick={props.onExit}><span className="brand-symbol">E</span><span><strong>PROJECT EDEN</strong><small>世界与故事</small></span></button>
          <div className="game-world-label"><span>世界 001</span><strong>{props.world.title}</strong></div>
          {player && <button className="button-quiet" disabled={props.busy} onClick={()=>setEditingAppearance(true)}>玩家外貌</button>}
          <div className="game-status"><span className="status-dot" /> {props.sessionSaved ? "本机自动存档已开启" : apiConfigured ? "本地 AI 服务 · 未保存" : "本地剧情预览 · 未保存"}</div>
        </header>
        {editingAppearance && player && <AppearanceEditor key={appearanceScope} world={props.world}
          player={player} sessionId={props.sessionId} applied={currentAppearance?.profile}
          onApply={profile=>setAppliedAppearance({scope:appearanceScope,characterId:player.id,profile})}
          onClose={()=>setEditingAppearance(false)} />}
        <div className="scene-caption"><span>场景演出</span><i /> <strong>{props.turn.chapter}</strong></div>
        <aside className="world-side-note world-state-note">
          <span>世界档案</span>
          <strong>{props.world.title}</strong>
          <p>{props.world.tagline}</p>
          <div className="world-state-divider" />
          <div className="world-state-location"><small>当前地点</small><b>{currentLocation?.name || "位置尚未明确"}</b></div>
          {props.worldState && (props.worldState.npc_presence?.length ?? 0) > 0 && (
            <div className="world-state-presence">
              <small>此刻在场人物</small>
              {props.worldState.npc_presence?.filter((entry) => entry.location_id === props.worldState?.current_location_id).map((entry) => {
                const character = props.world.world_bible.characters.find((item) => item.id === entry.character_id);
                return <div className="presence-row" key={entry.character_id}><b>{character?.name || entry.character_id}</b><span>{entry.activity}</span></div>;
              })}
            </div>
          )}
          <div className="world-state-metrics">
            <div><small>世界时间</small><WorldClock worldState={props.worldState} /></div>
            <div><small>已探索</small><b>{props.worldState?.explored_location_ids.length ?? 0} 处</b></div>
            <div><small>已知事件</small><b>{playerEvents.count}</b></div>
            <div><small>人物记忆</small><b>{props.worldState?.npc_memories.length ?? 0}</b></div>
          </div>
          <WorldEventTimeline projection={playerEvents} />
          {props.worldState && (
            ((props.worldState.npc_goals?.length ?? 0) > 0
              || (props.worldState.tasks?.length ?? 0) > 0
              || (props.worldState.npc_plans?.length ?? 0) > 0
              || (props.worldState.faction_states?.length ?? 0) > 0
              || (props.worldState.npc_relationships?.length ?? 0) > 0
              || modelUsage.length > 0
              || (props.worldState.simulation_decisions?.length ?? 0) > 0) && (
            <div className="world-goal-task-board">
              {(props.worldState.simulation_decisions ?? []).length > 0 && (
                <div className="world-simulation-list">
                  <b>JEV · 社会行为倾向</b>
                  {[...(props.worldState.simulation_decisions ?? [])]
                    .sort((left, right) => right.evaluated_turn - left.evaluated_turn)
                    .slice(0, 6)
                    .map((decision) => {
                      const entity = decision.entity_type === "faction"
                        ? props.world.world_bible.factions.find((item) => item.id === decision.entity_id)
                        : props.world.world_bible.characters.find((item) => item.id === decision.entity_id);
                      const optionLabels: Record<string, string> = {
                        maintain_status_quo: "维持现状",
                        diplomacy: "外交协商",
                        trade: "交易合作",
                        intelligence: "收集情报",
                        mobilization: "组织动员",
                        internal_reform: "内部改革",
                        conflict: "对抗策略",
                        continue_routine: "维持日常",
                        advance_goal: "推进个人目标",
                        seek_information: "调查信息",
                        strengthen_relationship: "改善关系",
                        support_faction: "支持所属势力",
                        avoid_risk: "规避风险",
                        familiarity_increase: "熟悉度上升",
                        affinity_increase: "好感增加",
                        affinity_decrease: "好感降低",
                        trust_increase: "信任增加",
                        trust_decrease: "信任降低",
                        respect_increase: "尊重增加",
                        respect_decrease: "尊重降低",
                        tension_increase: "紧张上升",
                        tension_decrease: "紧张下降",
                        unchanged: "关系保持稳定"
                      };
                      return <div className="world-simulation-row" key={decision.id}>
                        <div>
                          <b>{entity?.name || decision.entity_id}</b>
                          <span>{decision.entity_type === "faction"
                            ? "势力策略"
                            : decision.decision_type === "npc_relationship" ? "关系评估" : "人物倾向"}</span>
                        </div>
                        <strong>{optionLabels[decision.selected_option] || decision.selected_option}</strong>
                        <small>置信度 {(decision.confidence * 100).toFixed(0)}% · 第 {decision.evaluated_day} 天</small>
                      </div>;
                    })}
                </div>
              )}
              {(modelUsage.length > 0 || props.worldState?.budget_enabled) && (
                <div className="world-model-usage">
                  <b>模型消耗 · 最近 500 次</b>
                  <div className="world-model-usage-summary">
                    <span>{props.worldState?.model_usage_total_calls ?? modelUsage.length} 次累计调用</span>
                    <span>累计估算 {formatUsd(totalEstimatedCost)}</span>
                    {budgetLimit !== null && <span>预算 {formatUsd(budgetSpent)} / {formatUsd(budgetLimit)}</span>}
                    {budgetRemaining !== null && <span>剩余 {formatUsd(budgetRemaining)}</span>}
                    {(props.worldState?.unpriced_model_calls ?? 0) > 0 && <span>{props.worldState?.unpriced_model_calls} 次调用未计价</span>}
                    {(props.worldState?.budget_unpriced_calls ?? 0) > 0 && <span>预算期内 {props.worldState?.budget_unpriced_calls} 次未计价</span>}
                    <span>总输入 {modelUsageSummary.input.toLocaleString()}</span>
                    <span>总输出 {modelUsageSummary.output.toLocaleString()}</span>
                    <span>主模型 {modelUsageSummary.primaryInput.toLocaleString()} / {modelUsageSummary.primaryOutput.toLocaleString()}</span>
                    <span>JEV {modelUsageSummary.jevInput.toLocaleString()} / {modelUsageSummary.jevOutput.toLocaleString()}</span>
                    <span>主模型缓存 {modelUsageSummary.primaryCached.toLocaleString()} · 命中 {modelCacheRatio}%</span>
                  </div>
                  {[...modelUsage]
                    .sort((left, right) => right.turn_index - left.turn_index)
                    .slice(0, 5)
                    .map((record) => {
                      const taskLabel = record.task_type === "story_turn"
                        ? "主叙事"
                        : record.task_type === "action_routing" ? "行动路由"
                        : record.task_type === "director_selection" ? "剧情导演" : "社会模拟";
                      return <div className="world-model-usage-row" key={record.id}>
                        <div>
                          <b>{record.provider === "jev" ? "JEV" : "主模型"} · {taskLabel}</b>
                          <small>第 {record.turn_index} 回合</small>
                        </div>
                        <p>{record.model} · {record.usage_reported
                          ? ("输入 " + record.input_tokens.toLocaleString() + " / 输出 " + record.output_tokens.toLocaleString())
                          : "服务商未返回 Token 用量"} · {record.estimated_cost_usd == null
                            ? "价格未配置"
                            : ("估算 " + formatUsd(record.estimated_cost_usd))}</p>
                      </div>;
                    })}
                </div>
              )}
              {(props.worldState.npc_relationships ?? []).length > 0 && (
                <div className="world-npc-relationship-list">
                  <b>NPC · 关系网络</b>
                  {[...(props.worldState.npc_relationships ?? [])]
                    .sort((left, right) => right.last_updated_turn - left.last_updated_turn)
                    .slice(0, 6)
                    .map((relation) => {
                      const source = props.world.world_bible.characters.find(
                        (item) => item.id === relation.source_character_id
                      );
                      const target = props.world.world_bible.characters.find(
                        (item) => item.id === relation.target_character_id
                      );
                      return <div className="world-npc-relationship-row"
                        key={relation.source_character_id + ":" + relation.target_character_id}>
                        <div><b>{source?.name || relation.source_character_id} → {target?.name || relation.target_character_id}</b>
                          <small>第 {relation.last_updated_turn} 回合</small></div>
                        <p>熟悉 {relation.familiarity} · 好感 {relation.affinity} · 信任 {relation.trust} · 尊重 {relation.respect} · 紧张 {relation.tension}</p>
                      </div>;
                    })}
                </div>
              )}
              {(props.worldState.npc_goals?.length ?? 0) > 0 && <small>人物目标 · 持续任务</small>}
              {(props.worldState.npc_goals ?? []).map((goal) => {
                const character = props.world.world_bible.characters.find((item) => item.id === goal.character_id);
                const definition = character?.goals?.find((item) => item.id === goal.goal_id);
                const evidence = props.worldState?.events.find((item) => item.id === goal.last_event_id)?.summary;
                const statusLabels: Record<string, string> = {
                  active: "进行中", suspended: "暂缓", completed: "已完成", failed: "未达成"
                };
                return <div className="world-goal-row" key={goal.character_id + ":" + goal.goal_id}>
                  <div className="world-goal-heading">
                    <b>{character?.name || goal.character_id}</b>
                    <span>{definition?.title || goal.goal_id}</span>
                    <em>{statusLabels[goal.status] || goal.status}</em>
                  </div>
                  <div className="world-progress-track"><i style={{ width: goal.progress + "%" }} /></div>
                  <p>{goal.current_step || definition?.description || "尚未记录下一步行动"}</p>
                  <small>{goal.progress}%</small>
                  {evidence && <small className="world-goal-evidence">依据：{evidence}</small>}
                </div>;
              })}
              {(props.worldState.tasks ?? []).length > 0 && (
                <div className="world-task-list">
                  <b>当前任务</b>
                  {[...(props.worldState.tasks ?? [])]
                    .sort((left, right) => right.updated_turn - left.updated_turn)
                    .slice(0, 5)
                    .map((task) => {
                    const ownerNames = task.owner_character_ids.map((id) =>
                      props.world.world_bible.characters.find((character) => character.id === id)?.name || id
                    );
                    const statusLabels: Record<string, string> = {
                      open: "待开始", in_progress: "进行中", blocked: "受阻",
                      completed: "已完成", cancelled: "已取消"
                    };
                    const evidence = task.related_event_ids
                      .map((id) => props.worldState?.events.find((event) => event.id === id)?.summary)
                      .filter((summary): summary is string => Boolean(summary))
                      .slice(-2)
                      .join("；");
                    return <div className="world-task-row" key={task.id}>
                      <div><b>{task.title}</b><em>{statusLabels[task.status] || task.status}</em></div>
                      <p>{ownerNames.join("、")}{task.location_id ? " · " + (props.world.world_bible.locations.find((item) => item.id === task.location_id)?.name || task.location_id) : ""}</p>
                      <div className="world-progress-track"><i style={{ width: task.progress + "%" }} /></div>
                      {evidence && <small className="world-task-evidence">依据：{evidence}</small>}
                    </div>;
                  })}
                </div>
              )}
              {(props.worldState.npc_plans ?? []).length > 0 && (
                <div className="world-plan-list">
                  <b>NPC 自主计划</b>
                  {[...(props.worldState.npc_plans ?? [])]
                    .sort((left, right) => right.updated_turn - left.updated_turn)
                    .slice(0, 3)
                    .map((plan) => {
                      const character = props.world.world_bible.characters.find((item) => item.id === plan.character_id);
                      const goal = character?.goals?.find((item) => item.id === plan.goal_id);
                      const completedSteps = plan.steps.filter((step) => step.status === "completed").length;
                      const activeTravel = props.worldState?.npc_travel?.find((item) =>
                        item.character_id === plan.character_id && item.plan_id === plan.id && item.status === "traveling"
                      );
                      const destination = activeTravel
                        ? props.world.world_bible.locations.find((item) => item.id === activeTravel.to_location_id)?.name
                        : "";
                      const planStatus: Record<string, string> = {
                        active: "执行中", paused: "已暂停", completed: "已完成", abandoned: "已放弃"
                      };
                      const stepStatus: Record<string, string> = {
                        pending: "待执行", in_progress: "进行中", blocked: "受阻",
                        completed: "已完成", cancelled: "已取消"
                      };
                      const actionLabels: Record<string, string> = {
                        travel: "移动", investigate: "调查", conversation: "交谈",
                        exchange: "交换信息", prepare: "准备", protect: "保护", other: "行动"
                      };
                      const percent = plan.steps.length
                        ? Math.round(completedSteps / plan.steps.length * 100)
                        : 0;
                      return <div className="world-plan-row" key={plan.id}>
                        <div className="world-plan-heading">
                          <b>{character?.name || plan.character_id}</b>
                          <span>{plan.title}</span>
                          <em>{planStatus[plan.status] || plan.status}</em>
                        </div>
                        <p>{goal?.title || plan.goal_id}{activeTravel && destination ? " · 正在前往" + destination : ""}</p>
                        {plan.status_reason && <small>{plan.status_reason}</small>}
                        <div className="world-progress-track"><i style={{ width: percent + "%" }} /></div>
                        <small>{completedSteps}/{plan.steps.length} 步完成</small>
                        <ol className="world-plan-steps">
                          {plan.steps.map((step, index) => {
                            const locationName = step.location_id
                              ? props.world.world_bible.locations.find((item) => item.id === step.location_id)?.name
                              : "";
                            return <li key={step.id} className={step.status === "completed" ? "is-completed" : ""}>
                              <span>{index + 1}. {step.title}</span>
                              <em>{actionLabels[step.action_type] || "行动"} · {stepStatus[step.status] || step.status}</em>
                              {locationName && <small>{locationName}</small>}
                            </li>;
                          })}
                        </ol>
                      </div>;
                    })}
                </div>
              )}
            </div>
          ))}
          {relationship && <div className="world-state-relationship"><small>{props.turn.speaker_name} · 人物关系</small><b>{relationship.label || "关系变化中"} · {relationship.score > 0 ? "+" : ""}{relationship.score}</b></div>}
          {props.worldState && <InventoryPanel inventory={props.worldState.inventory} />}
          <MechanismPanel key={JSON.stringify([props.sessionId,props.world.id])} world={props.world} state={props.worldState} apiState={props.mechanismApiState}
            sessionId={props.sessionId} online={props.mechanismOnline} disabled={props.busy || !!props.structuredRetry}
            onContact={props.onMechanismContact} onDesign={props.onMechanismDesign} onAction={props.onAction} />
          {props.worldState && <FactionStatusPanel world={props.world} worldState={props.worldState} />}
          {props.sourceIndex && (
            <div className="world-source-index">
              <small>原著资料 · 已建立本机索引</small>
              <b>{props.sourceIndex.source_name}</b>
              <p>
                {props.sourceIndex.chapter_count} 章 · {props.sourceIndex.chunk_count} 个片段 ·
                {" "}{props.sourceIndex.character_count.toLocaleString()} 字
              </p>
              <span>剧情按需检索，不会每回合发送整本小说</span>
            </div>
          )}
        </aside>
        <section className="dialogue-panel" aria-live="polite">
          <div className="dialogue-copy">
            {props.turn.story_result && (
              <div className="world-state-relationship" role="status" aria-label="剧情结果">
                <small>{props.turn.story_result.scope === "global" ? "全局结局" : "分支结果"} · {
                  {completed: "完成", failed: "失败", abandoned: "放弃", mixed: "混合结果"}[props.turn.story_result.outcome]
                }</small>
                <b>{props.turn.story_result.title}</b>
              </div>
            )}
            <div className="narration-label"><span /> 旁白</div>
            <p className="narration-text">{props.turn.narration}</p>
            <div className="speaker-line"><strong>{props.turn.speaker_name}</strong><span>{props.turn.speaker_role}</span></div>
            <p className="character-dialogue">{props.turn.dialogue}</p>
          </div>
          <div className="player-actions">
            <div className="choice-heading"><span>接下来，你要怎么做？</span><small>选择行动，或写下自己的决定</small></div>
            <label className="director-style">
              <span>导演风格</span>
              <select value={props.directorStyle} disabled={props.busy || props.preferenceLocked || !props.directorStyleEnabled}
                onChange={event => props.setDirectorStyle(event.currentTarget.value as DirectorStyle)}>
                <option value="natural_simulation">自然模拟</option>
                <option value="daily_life">日常生活</option>
                <option value="balanced">均衡</option>
                <option value="epic">史诗</option>
                <option value="high_pressure">高压（仅利用已有压力线索）</option>
              </select>
              <small>{props.directorStyleEnabled ? "只调整导演选择倾向，不强迫人物行动或制造危机。" : "离线预览不运行 Director，连接本机 API 后可选择风格。"}</small>
            </label>
            {props.sessionSaved && <label className="director-preference">
              <input type="checkbox" checked={props.noDirectorIntervention}
                disabled={props.busy || props.preferenceLocked}
                onChange={event => props.setNoDirectorIntervention(event.currentTarget.checked)} />
              本回合不新增导演机会（已有机会与人物行动不变）
            </label>}
            <div className="choice-list" aria-label="可信行动">
              <div className="choice-heading"><span>可信行动</span><button type="button" className="button-quiet" disabled={props.busy || !!props.structuredRetry} onClick={props.onRefreshOptions}>刷新行动</button></div>
              {props.optionNotice && <small role="status">{props.optionNotice}</small>}
              {props.structuredRetry
                ? ordinaryRetry && <button type="button" className="choice-button" disabled={props.busy} onClick={() => void props.onStructuredAction(ordinaryRetry)}><span>重试：{ordinaryRetry.label}{optionTarget(ordinaryRetry)}</span><small>{optionDuration(ordinaryRetry)}</small></button>
                : props.options.map(option => <button type="button" className="choice-button" key={option.selection.option_id} disabled={props.busy} onClick={() => void props.onStructuredAction(option)}><span>{option.label}{optionTarget(option)}</span><small>{optionDuration(option)}</small></button>)}
            </div>
            {props.recipePanel && !props.structuredRetry && <div className="choice-list" aria-label="组合提议">
              <div className="choice-heading"><span>组合提议 · 尚未执行</span></div>
              {props.recipePanel.notice && <p role="status">{props.recipePanel.notice}</p>}
              {props.recipePanel.metadata.recipePreview && <small>预览未推进剧情回合；规划用量（模型调用）：{props.recipePanel.metadata.recipePendingCalls}</small>}
              {props.recipePanel.metadata.recipeOffer && <>
                <small>请检查各节点及依赖；实际效果由后端重新校验并结算。</small>
                {props.recipePanel.metadata.recipeOffer.nodes.map(node =>
                  <div key={node.node_id}><strong>{node.node_id} · {node.label}</strong><small> · {({ production: "生产", allocation: "分配", evolution: "演化" } as Record<string, string>)[node.operation]} · {node.time_mode === "instant" ? "即时" : node.minutes + " 分钟"} × {node.repeat}</small></div>
                )}
                <small>依赖：{props.recipePanel.metadata.recipeOffer.edges.map(([from, to]) => from + " → " + to).join("；") || "无"}</small>
                <button type="button" className="choice-button" disabled={props.busy}
                  onClick={() => void props.onStructuredAction(props.recipePanel!.metadata.recipeOffer!.option)}>
                  <span>确认组合提议</span><small>{optionDuration(props.recipePanel.metadata.recipeOffer.option)}</small>
                </button>
              </>}
              <button type="button" className="button-quiet" disabled={props.busy} onClick={props.onDiscardRecipe}>关闭提议（不执行）</button>
            </div>}
            {(props.cohortPromotions.length > 0 || promotionRetry) && <div className="choice-list" aria-label="群体晋升">
              <div className="choice-heading"><span>群体晋升</span></div>
              {props.structuredRetry
                ? promotionRetry && <button type="button" className="choice-button" disabled={props.busy} onClick={() => void props.onStructuredAction(promotionRetry)}><span>重试：{promotionRetry.label}{optionTarget(promotionRetry)}</span><small>{optionDuration(promotionRetry)}</small></button>
                : props.cohortPromotions.map(option => <button type="button" className="choice-button" key={option.selection.option_id} disabled={props.busy} onClick={() => void props.onStructuredAction(option)}><span>{option.label}{optionTarget(option)}</span><small>{optionDuration(option)}</small></button>)}
            </div>}
            <div className="choice-list">
              {props.turn.choices.map((choice, index) => (
                <button className="choice-button" key={choice.id} disabled={props.busy || !!props.structuredRetry} onClick={() => void props.onAction(choice.label)}><span className="choice-index">0{index + 1}</span><span>{choice.label}</span><b>↗</b></button>
              ))}
            </div>
            <form className="free-action-form" onSubmit={props.onSubmit}>
              <input value={props.playerInput} onChange={(event) => props.setPlayerInput(event.currentTarget.value)} placeholder="或者，写下你自己的行动……" aria-label="输入自己的行动" maxLength={180} />
              <button type="submit" disabled={props.busy || !!props.structuredRetry || !props.playerInput.trim()} aria-label="提交行动">{props.busy ? "…" : "↑"}</button>
            </form>
            {props.error && <p className="form-error save-error" role="alert">{props.error}</p>}
          </div>
        </section>
        <div className="game-bottomline"><span>静态立绘 / AI 剧情演出</span><span>{props.busy ? "剧情导演正在思考" : "你的选择将决定接下来的故事"}</span><span>伊甸原型 0.1</span></div>
      </div>
      <p className="runtime-disclaimer">{apiConfigured ? "游戏通过本机服务推进；仅在首次尚未取得权威状态且连接失败时，允许进入隔离的本地预览。服务端拒绝不会被替换为离线成功。" : "当前已关闭本机 AI 服务，使用本地剧情预览。可在本机配置中重新启用 AI 服务。"}</p>
    </main>
  );
}
