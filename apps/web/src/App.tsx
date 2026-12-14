import { discussionTopic, sceneText } from "./lib/dialogueReview";
import { useEffect, useMemo, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { DisplaySettings, RevealText, useUiPreferences, type UiPreferences } from "./components/UiPreferences";
import { visualTheme } from "./lib/backgroundLibrary";
import { SceneStage } from "./components/SceneStage";
import { ConstructionStudio, rememberedConstruction, forgetConstruction } from "./components/ConstructionStudio";
import { BlueprintChat, GameAssistant, startLocalBlueprint } from "./components/EdenAssistant";
import { AppearanceEditor } from "./components/AppearanceEditor";
import type { FullPortraitProfile } from "./lib/fullPortraitLibrary";
import { InventoryPanel } from "./components/InventoryPanel";
import { MechanismPanel } from "./components/MechanismPanel";
import { NpcLoopReviewPanel } from "./components/NpcLoopReviewPanel";
import { requestMechanismDesign, type MechanismDesign, type MechanismPresentation } from "./lib/worldClient";
import { InformationPanel, informationTabs, type InformationTab } from "./components/InformationPanel";
import { WorkspaceNavigation, workspaceTab } from "./components/WorkspaceNavigation";
import { PlayableActions } from "./components/PlayableActions";
import {repeatableRule,type SequencePlan} from "./lib/uiRuleDetails";
import {requestUiRoster,type UiRoster} from "./lib/worldClient";
import { TurnReceipt, type Receipt } from "./components/TurnReceipt";
import { ownAttributes, eventProjection, visibleCharacters, visibleEvents, visiblePlayerId as visibleCharactersPlayerId } from "./lib/uiInformation";
import { MessageCenter, DialogueHistory, SceneInteraction, playerContacts } from "./components/StoryTools";
import { SaveSlotControls, LegacyRecoveryControl, HelpPanel, type SlotOperation } from "./components/SaveSlotControls";
import { renameSavedSession, snapshotSavedSession, type DialogueHistoryEntry } from "./lib/worldClient";
import { WorldEventTimeline } from "./components/WorldEventTimeline";
import { WorldClock } from "./components/WorldClock";
import { demoWorld } from "./data/demoWorld";
import { advanceLocally } from "./lib/localRuntime";
import { selectPendingSavedTurn, SavedTurnRequestError, isNonCommittedTurn, actionFeedbackTitle, sameReadOnlyGameplay, type PendingSavedTurn, type StructuredActionOption, type RecipeTurnMetadata, type DirectorStyle } from "./lib/sessionTurnRequest";
import { requestActionOptions, requestEphemeralStructuredTurn, openingTurn, editReviewWorld, confirmReviewWorld, discardReviewWorld, requestNextTurn, listSavedSessions, createSavedSession, loadSavedSession, deleteSavedSession, requestSavedSessionTurn, getProviderSettings, saveProviderSettings, testProviderConnection, getJevSettings, saveJevSettings, testJevConnection, getBudgetSettings, saveBudgetSettings, createLocalInitialWorldState, downloadDatabaseBackup, restoreDatabaseBackup } from "./lib/worldClient";
import { RequiredGameplayMissingError } from "./lib/worldReviewClient";
import type { BudgetSettings, BudgetSettingsInput, ModelPriceSettings, JevSettings, JevTestResult, ProviderSettings, ProviderTestResult, ReviewDraft, SessionCreateResult, SessionSummary, SourceIndexSummary, StoryTurn, WorldDefinition, WorldState } from "./types";

type Screen = "landing" | "setup" | "blueprint-chat" | "construction" | "preview" | "settings" | "game";
type SourceMode = "premise" | "novel";

export default function App() {
  const [preferences,setPreferences]=useUiPreferences();
  const [constructionId,setConstructionId]=useState<string|null>(rememberedConstruction);
  const [screen, setScreen] = useState<Screen>("landing");
  const [chatDraft,setChatDraft]=useState<ReviewDraft|null>(null);
  const [helpOpen,setHelpOpen]=useState(false);
  const [sourceMode, setSourceMode] = useState<SourceMode>("premise");
  const [prompt, setPrompt] = useState("");
  const [initialIdentity,setInitialIdentity]=useState("");
  const constructionPrompt=()=>initialIdentity.trim()?(prompt.trim()+"\n\n玩家希望的初始身份："+initialIdentity.trim()).trim():prompt;
  const [sourceText, setSourceText] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [error, setError] = useState("");
  const [compiling, setCompiling] = useState(false);
  const [busy, setBusy] = useState(false);
  const [waitSequence,setWaitSequence]=useState<SequencePlan|null>(null);
  const waitSequenceRef=useRef<typeof waitSequence>(null);
  const [waitNotice,setWaitNotice]=useState("");
  const stopSequence=(reason="已停止连续行动。当前已提交回合不会撤销。")=>{waitSequenceRef.current=null;setWaitSequence(null);setWaitNotice(reason);};
  const submittingRef = useRef(false);
  const pendingSavedTurnRef = useRef<PendingSavedTurn | null>(null);
  const savedViewRevisionRef = useRef<string | undefined>(undefined);
  const [playerInput, setPlayerInput] = useState("");
  const [noDirectorIntervention, setNoDirectorIntervention] = useState(false);
  const [directorStyle, setDirectorStyle] = useState<DirectorStyle>("balanced");
  const [world, setWorld] = useState<WorldDefinition | null>(null);
  const [pendingWorld, setPendingWorld] = useState<WorldDefinition | null>(null);
  const [pendingReview, setPendingReview] = useState<ReviewDraft | null>(null);
  const [requiredGapReview, setRequiredGapReview] = useState<{ draft: string; revision: string; gaps: string[] } | null>(null);
  const reviewBusyRef = useRef(false);
  const [reviewBusy, setReviewBusy] = useState(false);
  const [turn, setTurn] = useState<StoryTurn | null>(null);
  const [worldState, setWorldState] = useState<WorldState | null>(null);
  const [sourceIndex, setSourceIndex] = useState<SourceIndexSummary | null>(null);
  const [history, setHistory] = useState<string[]>([]);
  const [dialogueHistory,setDialogueHistory]=useState<DialogueHistoryEntry[]>([]);
  const [lastReceipt,setLastReceipt]=useState<Receipt|null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [savedSessions, setSavedSessions] = useState<SessionSummary[]>([]);
  const [loadingSaves, setLoadingSaves] = useState(true);
  const [optionRefresh, setOptionRefresh] = useState(0);
  const [ephemeralMode, setEphemeralMode] = useState<"initial" | "server" | "offline">("initial");
  // A contacted backend remains authoritative for this playthrough, even
  // after a failed refresh, an empty pool, or an invalid response.
  const serverContactRef = useRef(false);
  const [cataloguePage,setCataloguePage]=useState<{page:number;query:string}|null>(null);
  const [optionPool, setOptionPool] = useState<{ world: WorldDefinition; state: WorldState; sessionId: string | null; options: StructuredActionOption[]; cohortPromotions: StructuredActionOption[]; refresh: number;catalogue:{page:number;query:string}|null;nextPage:number|null } | null>(null);
  const [optionNotice, setOptionNotice] = useState("");
  const [structuredRetry, setStructuredRetry] = useState<StructuredActionOption | null>(null);
  const [recipePanel, setRecipePanel] = useState<{
    world: WorldDefinition; state: WorldState; sessionId: string | null;
    metadata: RecipeTurnMetadata; notice: string; institutionConfirmation?: string;
  } | null>(null);
  const currentRecipe = recipePanel && recipePanel.world === world &&
    recipePanel.state === worldState && recipePanel.sessionId === sessionId ? recipePanel : null;
  const currentOptions = optionPool && optionPool.world === world && optionPool.state === worldState &&
    optionPool.sessionId === sessionId && optionPool.refresh === optionRefresh && optionPool.catalogue===cataloguePage ? optionPool.options : null;
  const currentCohortPromotions = optionPool && optionPool.world === world && optionPool.state === worldState &&
    optionPool.sessionId === sessionId && optionPool.refresh === optionRefresh && optionPool.catalogue===cataloguePage ? optionPool.cohortPromotions : null;
  const refreshOptions = () => setOptionRefresh(n => n + 1);
  useEffect(()=>{setCataloguePage(null)},[world,sessionId]);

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
    },cataloguePage??undefined).then(result => {
      if (controller.signal.aborted) return;
      if (result.revision !== worldState.turn_index) {
        setOptionNotice("存档状态已变化，请重新载入存档。");
        if(waitSequenceRef.current?.rule)stopSequence("行动目录版本变化，连续规则行动已停止。");
        return;
      }
      setOptionPool({ world, state: worldState, sessionId, options: result.options,
        cohortPromotions: result.cohort_promotions, refresh: optionRefresh,catalogue:cataloguePage,nextPage:result.next_page??null });
      setOptionNotice(result.options.length || result.cohort_promotions.length
        ? "" : "当前没有可信行动，可继续选择剧情或自由输入。");
    }).catch(() => {
      if (!controller.signal.aborted){setOptionNotice("可信行动读取失败，可刷新重试。");if(waitSequenceRef.current?.rule)stopSequence("无法刷新可信行动，连续规则行动已停止。");}
    });
    return () => controller.abort();
  }, [screen, world, worldState, sessionId, busy, optionRefresh, structuredRetry, ephemeralMode,cataloguePage]);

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

  const startWorld = async (nextWorld: WorldDefinition, review: ReviewDraft | null = null, isDemo = false, acceptMissing = false) => {
    if (reviewBusyRef.current) return;
    const agreed = acceptMissing && review !== null && requiredGapReview?.draft === review.draft_id
      && requiredGapReview.revision === review.revision.revision_id;
    reviewBusyRef.current = true;
    setReviewBusy(true);
    let opening = openingTurn(nextWorld);
    let created: SessionCreateResult | null = null;
    try {
      if (isDemo) {
        created = await createSavedSession(nextWorld, opening);
      } else if (review) {
        const result = await confirmReviewWorld(review, agreed);
        created = result;
        if(constructionId){forgetConstruction();setConstructionId(null);}
        nextWorld = result.world;
        opening = result.opening_turn;
      } else if (sourceMode === "novel" && sourceText.trim()) {
        throw new Error("离线预览不能创建原著存档，请恢复本机 API 后重新构筑并审核。");
      }
      // Offline non-demo previews can play ephemerally only; no legacy save.
    } catch (saveError) {
      if (review && saveError instanceof RequiredGameplayMissingError) {
        setRequiredGapReview({ draft: review.draft_id, revision: review.revision.revision_id, gaps: saveError.gaps });
      } else {
        setRequiredGapReview(null);
      }
      setError(saveError instanceof Error ? saveError.message : "本机存档创建失败。");
      setScreen(isDemo ? "landing" : "preview");
      return;
    } finally {
      reviewBusyRef.current = false;
      setReviewBusy(false);
    }
    pendingSavedTurnRef.current = null;
    savedViewRevisionRef.current = created?.view_revision ?? undefined;
    setRequiredGapReview(null);
    setNoDirectorIntervention(false);
    setDirectorStyle("balanced");
    serverContactRef.current = false;
    setEphemeralMode("initial");
    setSessionId(created?.session_id ?? null);
    setWorldState(created?.world_state ?? createLocalInitialWorldState(nextWorld, opening));
    setSourceIndex(created?.source_index ?? null);
    setPendingWorld(null);
    setPendingReview(null);
    setChatDraft(null);
    setHelpOpen(false);
    setWorld(nextWorld);
    setTurn(opening);
    setHistory([]);
    setDialogueHistory([{turn_index:0,action:"序章",turn:opening}]);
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
      savedViewRevisionRef.current = saved.view_revision ?? undefined;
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
      setDialogueHistory([]);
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

  const manageSlot:SlotOperation=async(id,kind,title,revision)=>{
    if(submittingRef.current||waitSequenceRef.current||pendingSavedTurnRef.current||reviewBusyRef.current)throw new Error("当前有未完成的操作。");
    submittingRef.current=true;setBusy(true);
    try{
      const result=kind==="rename"?await renameSavedSession(id,title):await snapshotSavedSession(id,title,revision);
      await refreshSavedSessions();
      return kind==="rename"?"已重命名："+result.title:"已创建独立存档："+result.title+"（原存档不变）";
    }finally{submittingRef.current=false;setBusy(false);}
  };

  const openSetup = () => {
    if (reviewBusyRef.current) return;
    setPendingWorld(null);
    setPendingReview(null);
    setError("");
    setConstructionId(null);
    setScreen("setup");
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

  const buildWorld = async () => {
    if(constructionPrompt().length>6000){setError("世界设定与初始身份合计不能超过6000字。");return;}
    if (!constructionPrompt().trim() && !(sourceMode === "novel" && sourceText.trim())) {
      setError("先写下一段世界设定，或选择一本 TXT / Markdown 文本。");
      return;
    }
    if (reviewBusyRef.current) return;
    reviewBusyRef.current = true;
    setCompiling(true);
    setError("");
    try {
      const draft = await startLocalBlueprint(constructionPrompt(),initialIdentity,
        sourceMode === "novel" ? sourceText : "",sourceMode === "novel" ? sourceName : "",pendingReview);
      setChatDraft(null);
      setPendingWorld(draft.world);
      setPendingReview(draft);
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
      setChatDraft(null);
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
      if(chatDraft?.draft_id===next.draft_id)setChatDraft(next);
      setPendingWorld(next.world);
    } catch (error) {
      setError(error instanceof Error ? error.message : "修订未提交。");
    } finally {
      reviewBusyRef.current = false;
      setReviewBusy(false);
    }
  };

  const submitAction = async (rawAction: string, option?: StructuredActionOption, fromSequence=false) => {
    const action = rawAction.trim();
    if (!world || !turn || !action || submittingRef.current) return;
    if(waitSequenceRef.current&&!fromSequence){setError("连续行动正在运行，先停止后再执行其他行动。");return;}
    if (/^(机制|界面行动|组织|组织权限|组织治理|组织演化|组织关系|权益)(?: |$)/.test(action) && !sessionId && ephemeralMode==="offline") {
      setError("该行动必须由本机 API 验证，离线不会执行。");
      return;
    }
    if (structuredRetry && option !== structuredRetry) return;
    const pendingRaw=pendingSavedTurnRef.current;
    if(pendingRaw&&!pendingRaw.selection&&pendingRaw.action!==action){setError("上次行动结果尚未确认。请先重试同一行动或重新载入存档。");return;}
    if (option && (!worldState || (option !== structuredRetry &&
        !currentOptions?.includes(option) && !currentCohortPromotions?.includes(option) &&
        currentRecipe?.metadata.recipeOffer?.option !== option &&
        currentRecipe?.metadata.confirmationOption !== option))) return;
    if (/^(界面行动|组织|组织权限|组织治理|组织演化|组织关系|权益)(?: |$)/.test(action)) serverContactRef.current=true;
    // React state may not have rendered yet when a second click arrives.
    submittingRef.current = true;
    setBusy(true);
    try {
      let nextTurn: StoryTurn;
      let receivedState: WorldState | null = null;
      let metadata: Partial<RecipeTurnMetadata> = {};
      let rewindHistory: string[] | null=null;
      const checkPreview = (result: { world_state: WorldState | null } & Partial<RecipeTurnMetadata>) => {
        if (!isNonCommittedTurn(result)) return;
        if (!result.world_state || !worldState ||
            result.world_state.turn_index !== worldState.turn_index ||
            (option && (result.recipeOffer || result.confirmationOption))) {
          throw new Error("未提交行动的回合身份不一致，请重新载入。");
        }
        // A new ephemeral turn can install the initial server snapshot; once
        // authoritative state exists a same-turn reply cannot change facts.
        if ((sessionId || ephemeralMode==="server") &&
            !sameReadOnlyGameplay({...worldState},{...result.world_state})) {
          throw new Error("只读结果试图改变游戏状态，请重新载入。");
        }
      };
      if (sessionId) {
        const pending = selectPendingSavedTurn(pendingSavedTurnRef.current, sessionId, action, undefined,
          noDirectorIntervention ? "no_intervention" : undefined, option?.selection, directorStyle, savedViewRevisionRef.current);
        pendingSavedTurnRef.current = pending;
        const result = await requestSavedSessionTurn(sessionId, action, pending.requestId, pending.directorPreference,
          pending.selection, pending.directorStyle, pending.expectedViewRevision);
        checkPreview(result);
        savedViewRevisionRef.current = result.view_revision ?? undefined;
        nextTurn = result.turn;
        receivedState = isNonCommittedTurn(result) ? worldState : result.world_state;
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
      const nonCommitted=isNonCommittedTurn(metadata);
      if (receivedState && (nonCommitted || metadata.recipeOffer)) {
        setRecipePanel({
          world, state: receivedState, sessionId,
          metadata: {
            recipeOffer: metadata.recipeOffer ?? null,
            recipePreview: metadata.recipePreview ?? false,
            recipePendingCalls: metadata.recipePendingCalls ?? 0,
            actionFeedback: metadata.actionFeedback,
            confirmationOption: metadata.confirmationOption ?? null,
          },
          notice: nonCommitted ? nextTurn.narration + " " + nextTurn.dialogue : "",
          institutionConfirmation: metadata.recipePreview && !metadata.recipeOffer
            ? nextTurn.choices.find(c=>c.id.startsWith("urc-institution-") && /^制度确认 [a-f0-9]{64}$/.test(c.label))?.label : undefined,
        });
      } else setRecipePanel(null);
      if (nonCommitted) {
        if(fromSequence)stopSequence("未形成接受回合，连续行动已停止。");
        // Preview is not a committed narrative turn. The returned authoritative
        // snapshot (including ephemeral usage projection) is already applied.
        setPlayerInput("");
        setError("");
        return;
      }
      if(receivedState&&worldState&&receivedState.turn_index===worldState.turn_index+1&&rewindHistory===null) setLastReceipt({world,before:worldState,after:receivedState,action});
      else setLastReceipt(null);
      if (rewindHistory!==null){setHistory(rewindHistory);setDialogueHistory([]);}
      else {setHistory((current) => [...current, action].slice(-6));if(!sessionId)setDialogueHistory(old=>[...old,{turn_index:receivedState?.turn_index??(worldState?.turn_index??0)+1,action,turn:nextTurn}].slice(-50));}
      setTurn(nextTurn);
      setPlayerInput("");
      setError("");
      if (sessionId) void refreshSavedSessions();
      if(fromSequence){
        const plan=waitSequenceRef.current;
        if(plan){
          if(!receivedState||!worldState||rewindHistory!==null||receivedState.turn_index!==worldState.turn_index+1){
            stopSequence("未确认下一回合，连续等待已停止。");
          }else{
            const elapsed=((receivedState.day_index??1)-(worldState.day_index??1))*1440+(receivedState.minute_of_day??480)-(worldState.minute_of_day??480);
            const prior=new Set(worldState.events.map(e=>e.id));
            const important=visibleEvents(world,receivedState,false).find(e=>!prior.has(e.id)&&e.importance>=4);
            const ruleEvent=plan.rule?receivedState.events.find(e=>e.id==="turn-"+receivedState!.turn_index+"-rule-"+plan.rule!.id&&e.source_action_id===e.id&&!prior.has(e.id)&&e.actor_ref?.kind==="character"&&e.actor_ref.id===visibleCharactersPlayerId(world)):null;
            const invalidRule=!!plan.rule&&(!ruleEvent||!ruleEvent.summary.includes("行动成功。")||receivedState.current_location_id!==worldState.current_location_id);
            if(invalidRule){stopSequence("未确认规则成功或地点已改变，连续规则行动已停止。");}
            else if(elapsed!==plan.minutes||nextTurn.story_result||important){
              stopSequence(important?"重要事件中断："+important.summary:nextTurn.story_result?(plan.rule?"剧情结果已出现，连续行动已停止。":"剧情结果已出现，连续等待已停止。"):"实际时间与计划不一致，连续行动已停止。");
            }else if(plan.remaining<=1){
              stopSequence((plan.rule?"连续规则行动":"连续等待")+"完成，共 "+(plan.completed+1)+" 个实际接受回合。");
            }else{
              const next={...plan,remaining:plan.remaining-1,completed:plan.completed+1};
              waitSequenceRef.current=next;setWaitSequence(next);
            }
          }
        }
      }
    } catch (actionError) {
      if(fromSequence)stopSequence("行动未确认，连续行动已停止。请核对提示；不会自动重试。");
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
          savedViewRevisionRef.current = saved.view_revision ?? undefined;
          setPlayerInput("");
          pendingSavedTurnRef.current = null;
          setNoDirectorIntervention(false);
          setStructuredRetry(null);
          setError(actionError.code === "request_already_committed" ? "行动已保存，已重新载入最新存档。" : "行动状态冲突，已重新载入存档；请重新选择。");
          void refreshSavedSessions();
        } catch {
          // Keep the same pending ID until a retry can reload the saved state.
          if (option) setStructuredRetry(option);
          setError("重新载入存档失败。请重试同一行动，或退出后重新载入存档。");
        }
      } else {
        // A network failure does not prove that the server did not commit.
        // Retain the pending ID for another submission of this exact action.
        if (!option&&sessionId&&actionError instanceof SavedTurnRequestError&&actionError.status>=400&&actionError.status<500&&!actionError.reloadRequired) pendingSavedTurnRef.current=null;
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

  const startSequence=(minutes:number,count:number)=>{
    if(!worldState||!sessionId||busy||submittingRef.current||pendingSavedTurnRef.current||structuredRetry||waitSequenceRef.current||
        !Number.isInteger(minutes)||minutes<1||minutes>720||!Number.isInteger(count)||count<2||count>24)return;
    const plan={minutes,remaining:count,total:count,completed:0};
    waitSequenceRef.current=plan;setWaitSequence(plan);setWaitNotice("");
  };
  const startRuleSequence=(option:StructuredActionOption,count:number)=>{
    if(!world||!worldState||!sessionId||busy||submittingRef.current||pendingSavedTurnRef.current||structuredRetry||waitSequenceRef.current||
       !currentOptions?.includes(option)||option.selection.revision!==worldState.turn_index||!repeatableRule(world,option)||
       !Number.isInteger(count)||count<2||count>24)return;
    const plan:SequencePlan={minutes:option.minutes,remaining:count,total:count,completed:0,rule:{id:option.selection.action_id,label:option.label}};
    waitSequenceRef.current=plan;setWaitSequence(plan);setWaitNotice("");
  };
  useEffect(()=>{
    if(!waitSequence||!waitSequenceRef.current||busy||screen!=="game"||!sessionId||!worldState||!world)return;
    if(waitSequence.rule&&!currentOptions)return;
    const timer=window.setTimeout(()=>{
      if(waitSequenceRef.current!==waitSequence||submittingRef.current)return;
      if(waitSequence.rule){
        const option=currentOptions?.find(o=>o.selection.action_id===waitSequence.rule!.id&&o.label===waitSequence.rule!.label&&o.selection.revision===worldState.turn_index);
        if(!option||!repeatableRule(world,option)||option.minutes!==waitSequence.minutes){
          stopSequence("当前规则不再具备执行资格或耗时已变化，连续规则行动已停止。");return;
        }
        void submitAction(option.label,option,true);
      }else void submitAction("界面行动 "+worldState.turn_index+" 等待 "+waitSequence.minutes,undefined,true);
    },200);
    return()=>window.clearTimeout(timer);
  },[waitSequence,busy,screen,sessionId,worldState,currentOptions,world]);
  const designMechanism = async (action: "create"|"edit", key: string, text: string, presentation?: MechanismPresentation): Promise<MechanismDesign> => {
    if (!world || !worldState || submittingRef.current || waitSequenceRef.current || structuredRetry || ephemeralMode==="offline") {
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

  if(screen==="blueprint-chat"){
    return <BlueprintChat draft={chatDraft} setDraft={setChatDraft}
      onPreview={draft=>{setPendingWorld(draft.world);setPendingReview(draft);setScreen("preview");}}
      onExit={()=>{setPendingWorld(null);setPendingReview(null);setScreen("landing");}}/>;
  }

  if (screen === "setup") {
    return (
      <WorldSetup
        sourceMode={sourceMode}
        setSourceMode={setSourceMode}
        prompt={prompt}
        setPrompt={setPrompt}
        initialIdentity={initialIdentity} setInitialIdentity={setInitialIdentity}
        information={preferences.information} setInformation={information=>setPreferences({...preferences,information})}
        sourceName={sourceName}
        sourceTextLength={sourceText.length}
        handleFile={handleFile}
        error={error}
        compiling={compiling || reviewBusy}
        revisionNumber={pendingReview?.revision.number}
        onAbandon={() => { void abandonReview(); }}
        onBack={() => { if (!reviewBusyRef.current) setScreen("landing"); }}
        onBuild={() => void buildWorld()}
        onLegacy={rememberedConstruction()?()=>{setConstructionId(rememberedConstruction());setScreen("construction");}:undefined}
      />
    );
  }

  if (screen === "settings") {
    return <SettingsView preferences={preferences} setPreferences={setPreferences} onBack={() => setScreen("landing")} onRestored={refreshSavedSessions} />;
  }

  if (screen === "preview" && pendingWorld) {
    return (
      <WorldPreview
        key={pendingReview?.revision.revision_id ?? pendingWorld.id}
        world={pendingWorld}
        review={pendingReview}
        busy={reviewBusy}
        error={error}
        onBack={() => { if (!reviewBusyRef.current) setScreen(constructionId?"construction":chatDraft?"blueprint-chat":"setup"); }}
        onEdit={editPendingWorld}
        onAbandon={() => { void abandonReview(); }}
        missingRequired={pendingReview && requiredGapReview?.draft === pendingReview.draft_id
          && requiredGapReview.revision === pendingReview.revision.revision_id ? requiredGapReview.gaps : null}
        onStart={(acceptMissing) => { void startWorld(pendingWorld, pendingReview, false, acceptMissing); }}
      />
    );
  }

  if (screen === "game" && world && turn) {
    return (
      <>
      <GameView
        onAssistant={sessionId&&savedViewRevisionRef.current&&!pendingSavedTurnRef.current?()=>setHelpOpen(true):undefined}
        preferences={preferences} setPreferences={setPreferences} onRefreshSaves={refreshSavedSessions}
        world={world}
        worldState={worldState}
        sourceIndex={sourceIndex}
        turn={turn}
        dialogueHistory={dialogueHistory}
        waitSequence={waitSequence} waitNotice={waitNotice} onStartSequence={startSequence} onStartRuleSequence={startRuleSequence} onStopSequence={()=>stopSequence()}
        saveTitle={savedSessions.find(s=>s.session_id===sessionId)?.title??world.title}
        manageSlot={manageSlot}
        busy={busy||!!waitSequence}
        playerInput={playerInput}
        setPlayerInput={setPlayerInput}
        noDirectorIntervention={noDirectorIntervention}
        setNoDirectorIntervention={setNoDirectorIntervention}
        directorStyle={directorStyle}
        setDirectorStyle={setDirectorStyle}
        directorStyleEnabled={ephemeralMode !== "offline"}
        preferenceLocked={pendingSavedTurnRef.current !== null}
        pendingRawAction={pendingSavedTurnRef.current&&!pendingSavedTurnRef.current.selection?pendingSavedTurnRef.current.action:null}
        lastReceipt={lastReceipt?.world===world&&lastReceipt.after===worldState?lastReceipt:null}
        options={currentOptions ?? []}
        cohortPromotions={currentCohortPromotions ?? []}
        optionNotice={optionNotice}
        structuredRetry={structuredRetry}
        recipePanel={currentRecipe}
        onDiscardRecipe={() => { if (!submittingRef.current && !structuredRetry) setRecipePanel(null); }}
        onRefreshOptions={refreshOptions}
        cataloguePage={cataloguePage} nextCataloguePage={optionPool?.catalogue===cataloguePage&&optionPool?.state===worldState?optionPool?.nextPage??null:null} onCatalogue={setCataloguePage}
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
          if (submittingRef.current||waitSequenceRef.current) return;
          setWaitNotice("");
          setHelpOpen(false);
          pendingSavedTurnRef.current = null;
          savedViewRevisionRef.current = undefined;
          setRequiredGapReview(null);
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
      {helpOpen&&sessionId&&savedViewRevisionRef.current&&<GameAssistant key={sessionId} sessionId={sessionId}
        revision={savedViewRevisionRef.current} onClose={()=>setHelpOpen(false)} onCommitted={()=>continueSession(sessionId)}/>}
      </>
    );
  }

  return (
    <Landing
      onPlayDemo={() => { void startWorld(demoWorld, null, true); }}
      onCreate={openSetup}
      onAssistant={()=>{setConstructionId(null);setChatDraft(null);setError("");setScreen("blueprint-chat");}}
      savedSessions={savedSessions}
      loadingSaves={loadingSaves}
      onSettings={() => setScreen("settings")}
      error={error}
      onContinue={(id) => { void continueSession(id); }}
      onDelete={(id) => { void removeSavedSession(id); }}
      manageSlot={manageSlot} busy={busy}
    />
  );
}

interface LandingProps {
  onAssistant: () => void;
  onPlayDemo: () => void;
  onCreate: () => void;
  savedSessions: SessionSummary[];
  loadingSaves: boolean;
  error: string;
  onContinue: (id: string) => void;
  onDelete: (id: string) => void;
  onSettings: () => void;
  manageSlot:SlotOperation;busy:boolean;
}

function Landing({ onPlayDemo, onCreate, onAssistant, savedSessions, loadingSaves, error, onContinue, onDelete, onSettings,manageSlot,busy }: LandingProps) {
  const [showSaves,setShowSaves]=useState(true);
  const [exitNotice,setExitNotice]=useState(false);
  const [saveSearch,setSaveSearch]=useState("");
  const latest=[...savedSessions].sort((a,b)=>b.updated_at.localeCompare(a.updated_at))[0];
  return <main className="landing-page eden-main-menu">
    <header className="site-header"><a className="brand-lockup" href="#top"><span className="brand-symbol">E</span><strong>PROJECT EDEN</strong></a><span>本机游戏</span></header>
    <section className="menu-layout" id="top">
      <div className="menu-copy"><span className="section-kicker">PROJECT EDEN</span><h1>伊甸</h1><p>你的人生，由你书写。</p>
        <nav className="main-menu-buttons" aria-label="主导航">
          <button className="nav-cta ui-menu-action" onClick={onCreate}>新游戏 · 构筑世界</button>
          <button className="ui-menu-action" onClick={onAssistant}>聊着构筑（可选）</button>
          <button className="ui-menu-action" disabled={!latest||loadingSaves} onClick={()=>latest&&onContinue(latest.session_id)}>继续游戏</button>
          <button className="ui-menu-action" aria-expanded={showSaves} onClick={()=>setShowSaves(!showSaves)}>读取存档</button>
          <button className="ui-menu-action settings-nav-button" onClick={onSettings}>模型设置</button>
          <button className="ui-menu-action" onClick={()=>setExitNotice(true)}>退出游戏</button>
          <button className="button-quiet" onClick={onPlayDemo}>进入序章试玩</button>
        </nav>
        {exitNotice&&<p role="status">关闭游戏窗口即可退出界面。如需停止本机服务，请运行 stop-eden.ps1。</p>}
      </div>
      <div className="menu-art"><img src="/assets/lyra.svg" alt="伊甸角色立绘"/></div>
    </section>
    {error&&<p className="form-error" role="alert">{error}</p>}
    {showSaves&&<section className="saved-section" aria-label="本地存档"><div className="saved-section-heading"><h2>本机存档</h2></div>
      {loadingSaves?<p>正在读取本机存档……</p>:savedSessions.length===0?<p>还没有存档。</p>:
      <><label>搜索存档或世界<input aria-label="搜索存档" value={saveSearch} onChange={e=>setSaveSearch(e.target.value)}/></label><div className="saved-list">{savedSessions.filter(s=>(s.title+" "+s.world_title).includes(saveSearch.trim())).map(session=><article className="saved-card" key={session.session_id}>
        <div className="saved-card-copy"><strong>{session.title}</strong><span>{session.world_title} · 已推进 {session.turn_count} 次</span><small>{new Date(session.updated_at).toLocaleString("zh-CN")}</small></div>
        <div className="saved-card-actions"><button className="saved-continue" disabled={busy} onClick={()=>onContinue(session.session_id)}>继续故事</button><button className="saved-delete" disabled={busy} onClick={()=>onDelete(session.session_id)} aria-label={"删除 "+session.title+" 存档"}>删除</button></div><SaveSlotControls key={session.session_id} id={session.session_id} title={session.title} revision={session.turn_count} disabled={busy} manage={manageSlot}/><LegacyRecoveryControl id={session.session_id} disabled={busy}/>
      </article>)}</div></>}
    </section>}
    <footer className="landing-footer"><span>PROJECT EDEN</span><span>本地运行 · 自动存档</span></footer>
  </main>;
}

interface WorldSetupProps {
  sourceMode: SourceMode;
  setSourceMode: (mode: SourceMode) => void;
  prompt: string;
  setPrompt: (value: string) => void;
  initialIdentity:string;setInitialIdentity:(value:string)=>void;
  information:UiPreferences["information"];setInformation:(value:UiPreferences["information"])=>void;
  sourceName: string;
  sourceTextLength: number;
  handleFile: (event: ChangeEvent<HTMLInputElement>) => void;
  error: string;
  compiling: boolean;
  revisionNumber?: number;
  onAbandon: () => void;
  onBack: () => void;
  onBuild: () => void;
  onLegacy?: () => void;
}

function WorldSetup(props: WorldSetupProps) {
  const canBuild = Boolean(props.prompt.trim() || props.initialIdentity.trim() || (props.sourceMode === "novel" && props.sourceName));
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
          {props.sourceMode==="premise"&&<section className="ui-genre-presets" aria-label="题材快捷预设"><b>题材快捷预设</b><small>只填写世界方向，可继续修改，不会跳过审核。</small><div className="ui-story-buttons">{[
            ["校园恋爱","现代校园；玩家是成年大学生。以同学关系、社团、课程、日常机会与恋爱剧情为核心。"],["现代创业","现代企业；玩家为创业者。关注资金、产品、市场、雇员、组织治理与实际权益。"],["古代王朝","古代历史王朝；玩家为地方官或朝臣。关注赋税粮食、朝堂权力、官职权限、民生与军事。"],["修仙宗门","东方修仙世界；玩家为宗门弟子。关注修炼、资源、宗门治理、任务、机缘与对抗。"],["科幻世界","星际科幻；玩家为基地管理者。关注生产、能源、市场、组织、科研与探索。"]
          ].map(([name,prompt])=><button type="button" key={name} disabled={props.compiling} onClick={()=>props.setPrompt(prompt)}>{name}</button>)}</div></section>}
          {props.sourceMode === "premise" ? (
            <label className="field-label">描述你的世界 <span>世界设定</span><textarea value={props.prompt} onChange={(event) => props.setPrompt(event.currentTarget.value)} placeholder="例如：一个以记忆作为货币的蒸汽朋克城市。每个人成年时都必须交出一段记忆，而主角发现自己的记忆被人提前典当……" rows={7} /></label>
          ) : (
            <div className="novel-import">
              <label className="upload-zone"><input type="file" accept=".txt,.md,text/plain,text/markdown" onChange={props.handleFile} /><span className="upload-icon">＋</span><strong>{props.sourceName || "选择一本小说或文本"}</strong><small>{props.sourceName ? "已载入 · " + props.sourceTextLength.toLocaleString() + " 字符" : "支持 TXT / Markdown · 最大 2 MB"}</small><span className="upload-action">选择文件</span></label>
              <label className="field-label">补充世界方向 <span>补充说明（选填）</span><textarea value={props.prompt} onChange={(event) => props.setPrompt(event.currentTarget.value)} placeholder="你希望扮演谁？希望从故事的哪个阶段开始？也可以留空。" rows={4} /></label>
            </div>
          )}
          <label className="field-label">希望的初始身份（可选）<input aria-label="初始身份" maxLength={120} value={props.initialIdentity} onChange={e=>props.setInitialIdentity(e.target.value)} placeholder="例如：皇帝、创业者、外门弟子"/></label>
          <label className="field-label">开始游戏时的信息模式<select aria-label="初始信息模式" value={props.information} onChange={e=>props.setInformation(e.target.value as UiPreferences["information"])}><option value="known">隐藏未知信息</option><option value="all">显示全部信息</option></select><small>身份仍需经过世界审核；信息模式只影响查看。</small></label>
          <div className="setup-notice"><span>✧</span><p>构筑完成后会先进入世界档案预览。原文摘录候选、合理推断和创作补充会分别标记，语义未核验。明确确认版本后，导入全文才会保存在本机存档；本地蓝图不调用构筑模型，也不会把原文改成已证实事件。游玩时沿用已有的原文检索和模型设置。</p></div>
          {props.error && <p className="form-error" role="alert">{props.error}</p>}
          <div className="setup-actions"><span>{props.revisionNumber ? "修改第 " + props.revisionNumber + " 版 · 重新构筑" : "第一版 · 文本世界输入"}</span><button className="button-primary" disabled={!canBuild || props.compiling} onClick={props.onBuild}>构筑世界档案 <span>↗</span></button>{props.onLegacy&&<button className="button-quiet" disabled={props.compiling} onClick={props.onLegacy}>查看旧构筑草稿</button>}</div>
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
  preferences:UiPreferences;
  setPreferences:(v:UiPreferences)=>void;
  inGame?:boolean;
  onBack: () => void;
  onRestored: () => Promise<void>;
}

function SettingsView({ onBack, onRestored, preferences,setPreferences,inGame=false }: SettingsViewProps) {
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
    if (!file||inGame) return;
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
        <button className="back-link" disabled={restoreBusy||backupBusy||saving||testing||jevSaving||jevTesting||budgetSaving} onClick={onBack}>{inGame?"← 返回游戏":"← 返回首页"}</button>
        <div className="brand-mini"><span className="brand-symbol">E</span><strong>PROJECT EDEN</strong></div>
        <span className="setup-step">本机综合设置</span>
      </header>
      <section className="settings-content">
        <DisplaySettings value={preferences} onChange={setPreferences}/>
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
              onChange={(event) => {
                const value = event.currentTarget.checked;
                setBudgetDraft((current) => ({ ...current, enabled: value }));
              }}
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
              onChange={(event) => {
                const value = Number(event.currentTarget.value);
                setBudgetDraft((current) => ({ ...current, session_budget_usd: value }));
              }}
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
              onChange={(event) => {
                const value = Number(event.currentTarget.value);
                setBudgetDraft((current) => ({ ...current, max_primary_output_tokens: value }));
              }}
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
              onChange={(event) => {
                const value = Number(event.currentTarget.value);
                setBudgetDraft((current) => ({ ...current, story_reserve_ratio: value }));
              }}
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
                disabled={inGame || restoreBusy || backupBusy}
                onChange={(event) => void handleRestore(event)}
              />
            </label>
          </div>
          {inGame&&<p>请返回主菜单后恢复备份，避免当前游戏引用过期存档。</p>}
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
  missingRequired: string[] | null;
  onStart: (acceptMissing?: boolean) => void;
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

function WorldPreview({ world, review, busy, error, onBack, onEdit, onAbandon, missingRequired, onStart }: WorldPreviewProps) {
  const [editing, setEditing] = useState(false);
  const [editJson, setEditJson] = useState("");
  const [editError, setEditError] = useState("");
  const bible = world.world_bible;
  const report = review?.candidates.review_candidates;
  const proposals=review?.candidates.wcs_proposals;
  const urc=proposals?.urc_diagnostics as {catalogue_version:number;catalogue_digest:string;inventory_count:number;template_count:number;selected_templates:number;decision_counts:Record<string,number>;effective_counts:Record<string,number>;calls:number;elapsed_ms:number;reported_usage_calls:number;missing_capabilities:string[]}|undefined;
  const urcSelections=(Array.isArray(proposals?.urc_template_selections)?proposals.urc_template_selections:[]) as {template_id:string;target_id:string;option_id:string}[];
  const evolution=proposals?.world_evolution as {status:string;issue:string|null;markets:{id:string;name:string;region?:string|null;cohorts?:number;technologies?:number;credit?:boolean;obligations?:number;adaptive?:boolean;catchup_limit?:number;invalid?:boolean}[]}|undefined;
  const [selectedEdges,setSelectedEdges]=useState<number[]>([]);
  const [includeMechanics,setIncludeMechanics]=useState(false);
  const [selectedAccounts,setSelectedAccounts]=useState<number[]>([]);
  const accounts=(Array.isArray(proposals?.initial_accounts)?proposals.initial_accounts:[]) as NonNullable<WorldDefinition["initial_accounts"]>;
  const readiness=review?.candidates.wcs_readiness||proposals;
  const capabilityRows=(Array.isArray(readiness?.capability_coverage)?readiness.capability_coverage:[]) as {capability:string;status:string;authority:string}[];
  const requirementRows=(Array.isArray(readiness?.gameplay_requirements)?readiness.gameplay_requirements:[]) as {description:string;status:string;required:boolean;detail?:string}[];
  const capabilityNames:Record<string,string>={organization:"创设组织",organization_meeting:"既有组织会议",market:"市场",rights:"权益",technology:"技术",finance:"融资",long_projects:"长期项目",recovery:"恢复"};
  const canImportAccounts=proposals?.initial_accounts_status==="pending_review";
  const edges=(Array.isArray(proposals?.relationships)?proposals.relationships:[]) as {source_kind:string;source_id:string;target_kind:string;target_id:string;relation_type:string;evidence:string;status:string}[];
  const playerId=bible.characters.find(c=>c.name===world.protagonist_name)?.id;
  const supported=(e:typeof edges[number])=>e.status==="pending_review"&&((e.source_kind===e.target_kind&&(e.source_kind==="faction"||e.target_id!==playerId))||(e.source_kind==="character"&&e.target_kind==="faction"&&["成员","member","membership"].includes(e.relation_type.trim().toLowerCase())));
  const membershipIndices=edges.map((e,i)=>({e,i})).filter(({e})=>supported(e)&&e.source_kind==="character"&&e.target_kind==="faction").map(({i})=>i);
  const localCandidateIssues=Array.isArray(proposals?.local_candidate_issues)?proposals.local_candidate_issues.filter((v):v is string=>typeof v==="string"):[];
  const openingRulePreview=readiness?.opening_rule_preview as {status:string;count:number}|undefined;
  const prepareRevision=()=>{
    const next=structuredClone(world);
    if(includeMechanics&&proposals){const target=next.world_bible as typeof next.world_bible & {entities?:unknown[]};target.mechanics={...target.mechanics,...(proposals.mechanics as Record<string,unknown>||{})};target.entities=[...(target.entities||[]),...(Array.isArray(proposals.entities)?proposals.entities:[])];}
    if(canImportAccounts&&selectedAccounts.length){
      next.initial_accounts=[...(next.initial_accounts||[])];
      for(const i of selectedAccounts){const row=accounts[i];if(!row)continue;
        next.initial_accounts=next.initial_accounts.filter(r=>!(r.entity_kind===row.entity_kind&&r.entity_id===row.entity_id&&r.attribute_id===row.attribute_id));
        next.initial_accounts.push({...row});
      }
    }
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
        {review?.candidates.equity_hint && <p role="status">{review.candidates.equity_hint}</p>}
        {review?.candidates.equity_candidate && <section aria-label="投资开局审核">
          <h2>投资方案待审核</h2>
          <p>{review.candidates.equity_candidate.opening_narration}</p>
          <button disabled={busy || editing} onClick={() => {
            const proposed = review.candidates.equity_candidate;
            if (proposed) void onEdit(proposed);
          }}>载入账户与股权方案</button>
          <p>载入后仍需确认开局。也可以手动修订。</p>
        </section>}
        {review?.candidates.team_hint && <p role="status">{review.candidates.team_hint}</p>}
        {review?.candidates.team_candidate && <section aria-label="自治团队开局审核">
          <h2>{review.candidates.team_has_market ? '自治团队及需求市场待审核' : '自治团队待审核'}</h2>
          <p>{review.candidates.team_candidate.opening_narration}</p>
          <button disabled={busy || editing} onClick={() => {
            const proposed = review.candidates.team_candidate;
            if (proposed) void onEdit(proposed);
          }}>{review.candidates.team_has_market ? '载入团队与需求市场方案' : '载入自治团队方案'}</button>
          <p>成员、职责、库存及可选市场账户是待审核的开局配置；不代表已发生工作或成交。若同时存在基础投资或成员制治理方案，这项组合保留其既有身份和权限。</p>
          <details><summary>查看具体待审核配置</summary><pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere",maxHeight:420,overflow:"auto"}}>{JSON.stringify(review.candidates.team_candidate.world_bible,null,2)}</pre></details>
        </section>}
        {review?.candidates.governance_candidate && <section aria-label="成员制治理开局审核">
          <h2>成员制治理方案待审核</h2>
          <p>{review.candidates.governance_candidate.opening_narration}</p>
          <button disabled={busy || editing} onClick={() => {
            const proposed = review.candidates.governance_candidate;
            if (proposed) void onEdit(proposed);
          }}>载入成员与表决方案</button>
          <p>可以修改成员、职位和制度，载入后仍需确认；不代表已经任命或表决。</p>
        </section>}
        {review?.candidates.blueprint && !review.candidates.blueprint.editable && <p>开局预览 · {world.opening_narration}</p>}
        <div className="preview-meta">
          <span>{bible.genre}</span><i />
          <span>{bible.era}</span><i />
          <span>{bible.tone}</span>
        </div>
      </section>

      {urc&&<section className="preview-card" aria-label="通用规则配置诊断"><h2>通用规则配置 · 待审核</h2><p>目录版本 {urc.catalogue_version} · {urc.inventory_count} 项既有能力记录 · {urc.template_count} 个有限配置维度。目录不是已启用的玩法。</p><p>最终构筑候选选中 {urc.selected_templates} 项；JEV 调用 {urc.calls} 次（报告用量 {urc.reported_usage_calls} 次），耗时 {(urc.elapsed_ms/1000).toFixed(2)} 秒。候选仍需载入修订及最终确认。</p>{urc.missing_capabilities.length>0&&<p className="form-error">仍缺合法候选：{urc.missing_capabilities.map(k=>capabilityNames[k]||k).join("、")}</p>}<p>选择 {urc.decision_counts.selected??0} · 放弃 {urc.decision_counts.abstained??0} · 低置信度 {urc.decision_counts.low_confidence??0} · 无效或编译拒绝 {(urc.decision_counts.invalid??0)+(urc.decision_counts.rejected_by_compiler??0)} · 审核替换 {urc.effective_counts.superseded??0}</p>{urcSelections.length>0&&<details><summary>查看最终审核候选档位</summary>{urcSelections.map((row,i)=><p key={i}>{row.target_id} · {row.template_id} → {row.option_id}</p>)}</details>}</section>}
      {evolution&&Array.isArray(evolution.markets)&&<section className="preview-card" aria-label="世界演化配置候选">
        <h2>世界演化配置 · 待审核</h2>
        <p>{evolution.status==="needs_revision"?"配置需要修订，尚未通过引用校验。":"候选已通过基础配置检查，仍需主动载入修订并确认。"} 不会自动启用。</p>
        {evolution.issue&&<p className="form-error">{evolution.issue}</p>}
        {evolution.markets.map(row=><article className="world-state-relationship" key={row.id}>
          <b>{row.name} · {row.id}</b>
          {row.invalid?<small>配置格式无效，请修订原始数据。</small>:<small>地区 {row.region??"未绑定"} · 群体 {row.cohorts??0} · 技术 {row.technologies??0} · 合同 {row.obligations??0}{row.credit?" · 信用":""}{row.adaptive?" · 条件政策":""}{(row.catchup_limit??1)>1?" · 有限补算":""}</small>}
        </article>)}
      </section>}
      {requirementRows.length>0&&<section className="preview-card"><h3>构筑需求核对</h3><ul>{requirementRows.map((row,i)=><li key={i} className={row.required&&row.status!=="candidate_present"?"form-error":""}>{row.required?"必需":"可选"}：{row.description} · {row.status==="candidate_present"?"同类配置待审核，尚未验证这项具体玩法":row.status==="unmapped"?"尚未匹配本地机制":row.status==="configured_blocked"?"已配置，当前条件未满足":"尚缺合法候选配置"}{row.detail&&<small> · {row.detail}</small>}</li>)}</ul></section>}
      {!proposals&&openingRulePreview&&<p>当前审核版本开局预检：{openingRulePreview.status==="unavailable"?"尚无法验证":openingRulePreview.count+" 项行动通过绑定检查"}。尚未实际结算。</p>}
      {proposals&&<section className="preview-card"><h2>待审核制度与关系建议</h2><p>选择需要纳入修订的候选。关系数值默认中性，可在 JSON 中修改。候选没有自动获得权限，须经过后端校验、生成修订版及最终确认。制度内的职位必须与所选组织隶属关系相符。</p>{openingRulePreview&&openingRulePreview.status!=="not_configured"&&<p className={openingRulePreview.count===0?"form-error":""}>开局规则预检：{openingRulePreview.status==="unavailable"?"尚无法验证":openingRulePreview.count+" 项可执行行动"}。此为候选预检，最终以确认后存档为准。</p>}{localCandidateIssues.length>0&&<div className="form-error">本地候选预检发现 {localCandidateIssues.length} 项问题，请修订后确认。<ul>{localCandidateIssues.map((issue,i)=><li key={i}>{issue}</li>)}</ul></div>}{membershipIndices.length>0&&<p><button className="button-quiet" disabled={busy||editing} onClick={()=>setSelectedEdges(old=>[...new Set([...old,...membershipIndices])])}>选中全部组织隶属候选（仍需审核）</button></p>}{edges.map((e,i)=><p key={i}><label><input type="checkbox" disabled={busy||!supported(e)} checked={selectedEdges.includes(i)} onChange={v=>setSelectedEdges(old=>v.target.checked?[...old,i]:old.filter(x=>x!==i))}/>{e.source_id} → {e.target_id} · {e.relation_type} {supported(e)?"":"（不可直接导入）"}</label></p>)}<label><input type="checkbox" checked={includeMechanics} disabled={busy} onChange={e=>setIncludeMechanics(e.target.checked)}/>将候选制度及实体配置载入编辑器（仍需审查）</label>{capabilityRows.length>0&&<div><h3>所需玩法候选</h3>{capabilityRows.map(row=><p key={row.capability}>{capabilityNames[row.capability]||row.capability} · {row.status==="candidate_present"?"已有候选，仍需审核":"尚缺合法配置"}</p>)}</div>}
      {accounts.length>0&&<div><h3>初始资金分配 · 待审核</h3><p>这些是各实体的开局余额，而非额外转账。请同时选择相应的数值制度，确认账户与数额；未选中不会导入。</p>{!canImportAccounts&&<p className="form-error">候选账户存在校验问题，请在原始数据中修订。</p>}{accounts.map((row,i)=><p key={i}><label><input type="checkbox" disabled={busy||!canImportAccounts} checked={selectedAccounts.includes(i)} onChange={e=>setSelectedAccounts(old=>e.target.checked?[...old,i]:old.filter(x=>x!==i))}/>{row.entity_kind==="character"?"人物":"组织"} {row.entity_id} · {row.attribute_id} = {row.value} {row.note}</label></p>)}</div>}
      <p><button className="button-quiet" disabled={busy||editing||(!includeMechanics&&!selectedEdges.length&&!selectedAccounts.length)} onClick={prepareRevision}>将选中建议载入修订</button></p><details><summary>查看候选原始数据</summary><pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere",maxHeight:420,overflow:"auto"}}>{JSON.stringify(proposals,null,2)}</pre></details></section>}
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
      {missingRequired !== null && <section className="preview-card" aria-label="缺失的必需玩法">
        <h3>这个世界缺少必需玩法</h3>
        <p>可以返回修订，或明确接受这些缺项后开局。缺失玩法不会因确认而自动补齐。</p>
        <ul>{missingRequired.map((gap, index) => <li key={index}>{gap}</li>)}</ul>
      </section>}
      <div className="preview-actions">
        <button className="button-quiet" disabled={busy} onClick={onBack}>返回修改设定</button>
        {review && <button className="button-quiet" disabled={busy} onClick={onAbandon}>放弃待审核版本</button>}
        <button className="button-primary" disabled={busy || editing || !!review?.candidates.equity_candidate} onClick={() => onStart(missingRequired !== null)}>
          {missingRequired !== null ? "仍开局（接受缺失玩法）" : review ? "确认第 " + review.revision.number + " 版并创建新存档" : "仅开始临时故事（不保存）"} <span>↗</span>
        </button>
      </div>
      <footer className="landing-footer"><span>PROJECT EDEN</span><span>请在进入故事前检查世界档案</span><span>02 / 02</span></footer>
    </main>
  );
}

interface GameViewProps {
  onAssistant?: () => void;
  preferences:UiPreferences;
  setPreferences:(v:UiPreferences)=>void;
  onRefreshSaves:()=>Promise<void>;
  world: WorldDefinition;
  worldState: WorldState | null;
  sourceIndex: SourceIndexSummary | null;
  turn: StoryTurn;
  dialogueHistory:DialogueHistoryEntry[];
  waitSequence:SequencePlan|null;waitNotice:string;onStartSequence:(minutes:number,count:number)=>void;onStartRuleSequence:(option:StructuredActionOption,count:number)=>void;onStopSequence:()=>void;
  saveTitle:string;
  manageSlot:SlotOperation;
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
  pendingRawAction:string|null;
  options: StructuredActionOption[];
  lastReceipt:Receipt|null;
  cohortPromotions: StructuredActionOption[];
  optionNotice: string;
  structuredRetry: StructuredActionOption | null;
  recipePanel: { metadata: RecipeTurnMetadata; notice: string; institutionConfirmation?: string } | null;
  onDiscardRecipe: () => void;
  onRefreshOptions: () => void;
  cataloguePage:{page:number;query:string}|null;nextCataloguePage:number|null;onCatalogue:(value:{page:number;query:string}|null)=>void;
  onStructuredAction: (option: StructuredActionOption) => Promise<void>;
  onAction: (action: string) => Promise<void>;
  mechanismApiState: WorldState | null;
  mechanismOnline: boolean;
  onMechanismContact: () => void;
  onMechanismDesign: (action:"create"|"edit",key:string,text:string,presentation?:MechanismPresentation) => Promise<MechanismDesign>;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onExit: () => void;
}

function TurnWaitStatus() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = performance.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((performance.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return <span>等待回合结果 · {seconds} 秒{seconds >= 30 ? "，请勿重复提交" : ""}</span>;
}

function GameView(props: GameViewProps) {
  const [tab,setTab]=useState<InformationTab>("overview");
  const [dynamicOpen,setDynamicOpen]=useState(true);
  const all=props.preferences.information==="all";
  const [target,setTarget]=useState("");
  const [hideInterface,setHideInterface]=useState(false);
  const [presenceOnly,setPresenceOnly]=useState(false);
  const [runtimeRoster,setRuntimeRoster]=useState<{world:WorldDefinition;state:WorldState|null;sessionId:string|null;all:boolean;data:UiRoster}|null>(null);
  const hasRuntime=!!props.worldState?.entity_states?.some(e=>"eden_npl3_spawn_state" in e.components)||
    !!props.worldState?.npc_presence?.some(p=>!props.world.world_bible.characters.some(c=>c.id===p.character_id));
  useEffect(()=>{
    if(!hasRuntime||!props.mechanismOnline)return;
    const ctl=new AbortController();
    void requestUiRoster(props.world,props.mechanismApiState,props.sessionId,all,ctl.signal).then(data=>{
      if(!ctl.signal.aborted&&data.revision===(props.worldState?.turn_index??0))setRuntimeRoster({world:props.world,state:props.worldState,sessionId:props.sessionId,all,data});
    }).catch(()=>{if(!ctl.signal.aborted)setRuntimeRoster(null);});
    return()=>ctl.abort();
  },[hasRuntime,props.mechanismOnline,props.world,props.worldState,props.mechanismApiState,props.sessionId,all]);
  const roster=runtimeRoster?.world===props.world&&runtimeRoster.state===props.worldState&&runtimeRoster.sessionId===props.sessionId&&runtimeRoster.all===all?runtimeRoster.data:null;
  const displayWorld=useMemo(()=>roster?{...props.world,world_bible:{...props.world.world_bible,characters:[...props.world.world_bible.characters,...roster.characters],locations:[...props.world.world_bible.locations,...roster.locations]}}:props.world,[props.world,roster]);
  const present=visibleCharacters(displayWorld,props.worldState,false).filter(c=>c.presence&&c.presence.location_id===props.worldState?.current_location_id);
  const orderedPresent=[...present].sort((a,b)=>Number(b.name===props.turn.speaker_name)-Number(a.name===props.turn.speaker_name)||Number(b.id===target)-Number(a.id===target)||a.id.localeCompare(b.id)).slice(0,5);
  const slots=["center","left","right","far_left","far_right"] as const;
  const actualScene=presenceOnly?{background_location_id:props.worldState?.current_location_id??null,mood:props.turn.scene?.mood??"serene" as const,transition:"cut" as const,characters:orderedPresent.map((p,i)=>({character_id:p.id,slot:slots[i],expression:"neutral" as const,emphasis:p.name===props.turn.speaker_name}))}:props.turn.scene;
  const contacts=playerContacts(props.world,props.worldState);
  const major=eventProjection(props.world,props.worldState,all).recent.filter(x=>x.event.turn_index===props.worldState?.turn_index&&x.event.importance>=4);
  const topAttributes=ownAttributes(props.world,props.worldState).slice(0,4);
  const tabs=informationTabs(props.world,props.worldState,all);
  const sceneCopy=sceneText(props.turn.narration);
  const topic=discussionTopic(props.turn.dialogue);
  const currentTab=tabs.some(t=>t.id===tab)?tab:"overview";
  const [settingsOpen,setSettingsOpen]=useState(false);
  const [navCollapsed,setNavCollapsed]=useState(false);
  const [panelOpen,setPanelOpen]=useState(props.preferences.layout!=="immersive");
  const [panelWide,setPanelWide]=useState(false);
  const workspace=panelOpen&&workspaceTab(currentTab);
  const panelRef=useRef<HTMLElement>(null);
  const recordRef=useRef<HTMLDivElement>(null);
  const actionRef=useRef<HTMLDivElement>(null);
  const hasActionPanel=panelOpen&&["actions","map","organizations","economy","resources","tasks","relationships"].includes(currentTab);
  const jumpTo=(section:HTMLDivElement|null)=>{if(section){section.scrollIntoView({block:"start",behavior:"auto"});section.focus({preventScroll:true});}};
  useEffect(()=>{if(!panelOpen)return;const panel=panelRef.current;if(!panel)return;panel.scrollTop=0;if(workspace&&getComputedStyle(panel).overflowY==="visible"&&panel.getBoundingClientRect().top>window.innerHeight*.35)panel.scrollIntoView({block:"start",behavior:"auto"});},[currentTab,panelOpen,workspace]);
  const returnStory=()=>{setTab("overview");setPanelOpen(props.preferences.layout!=="immersive");setPanelWide(false);};
  const selectTab=(id:InformationTab)=>{setTab(id);setPanelOpen(true);setPanelWide(false);};
  useEffect(()=>{setPanelOpen(props.preferences.layout!=="immersive");setPanelWide(false);},[props.preferences.layout]);
  const [editingAppearance,setEditingAppearance] = useState(false);
  const [appliedAppearance,setAppliedAppearance] = useState<{scope:string;characterId:string;profile:FullPortraitProfile} | null>(null);
  const players=props.world.world_bible.characters.filter(c=>c.name===props.world.protagonist_name);
  const player=players.length===1 ? players[0] : null;
  const appearanceScope=JSON.stringify([props.sessionId,props.world.id]);
  const currentAppearance=appliedAppearance?.scope===appearanceScope && appliedAppearance.characterId===player?.id
    ? appliedAppearance : undefined;
  const playerEvents = eventProjection(props.world, props.worldState, all);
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
  const currentLocation = props.worldState?.current_location_id
    ? displayWorld.world_bible.locations.find((location) => location.id === props.worldState?.current_location_id)
    : undefined;
  const relationship = props.worldState?.relationships.find(
    (item) => displayWorld.world_bible.characters.some((character) => character.id === item.character_id && character.name === props.turn.speaker_name)
  );
  return (
    <main className={"game-page eden-game theme-"+visualTheme(props.world.world_bible.genre,props.world.world_bible.era)+(hideInterface?" ui-hide-interface":"")}>
      <div inert={settingsOpen} className={"game-shell ui-layout-"+props.preferences.layout+(navCollapsed?" ui-nav-collapsed":"")+(panelOpen?"":" ui-panel-closed")+(panelWide&&panelOpen?" ui-panel-wide":"")+(workspace?" ui-workspace-active":"")}>
        <div className="ui-scene">
        <SceneStage
          key={props.worldState?.turn_index ?? props.turn.chapter}
          world={displayWorld}
          scene={actualScene} presenceOnly={presenceOnly}
          speakerName={props.turn.speaker_name}
          previewPortraits={!props.sessionSaved}
          sessionId={props.sessionId}
          playerAppearance={currentAppearance}
          currentLocationId={props.worldState?.current_location_id ?? null}
          selectableIds={present.map(c=>c.id)} onSelectCharacter={id=>{setTarget(id);setTab("interactions");setPanelOpen(true);}}
        />
        <div className="ui-scene-controls"><button type="button" onClick={()=>setPresenceOnly(v=>!v)} aria-pressed={presenceOnly}>{presenceOnly?"恢复剧情演出":"显示真实在场"}</button><button type="button" disabled={!!props.waitSequence&&!hideInterface} onClick={()=>setHideInterface(v=>!v)}>{hideInterface?"恢复界面":"隐藏界面"}</button></div>
        <div className="game-vignette" />
        <div className="scene-caption"><span>场景演出</span><i /> <strong>{props.turn.chapter}</strong></div>
        </div>
        <header className="game-topbar">
          <button className="game-brand" disabled={props.busy} onClick={props.onExit}><span className="brand-symbol">E</span><span><strong>PROJECT EDEN</strong><small>世界与故事</small></span></button>
          <div className="game-world-label"><strong>{props.world.title}</strong><span>{props.world.protagonist_name} · {props.world.protagonist_role}</span></div>
          <div className="ui-top-metrics"><WorldClock worldState={props.worldState}/><span>{currentLocation?.name||"位置未记录"}</span>{topAttributes.map(a=><span key={a.key}>{a.label} <b>{a.value===true?"是":a.value===false?"否":a.value}{a.unit?" "+a.unit:""}</b></span>)}</div>
          <div className="ui-top-actions">{props.onAssistant&&<button className="button-quiet" disabled={props.busy||props.preferenceLocked} onClick={props.onAssistant}>遇到问题</button>}<span className="ui-mode-indicator">{all?"显示全部信息":"隐藏未知信息"}</span><button className="button-quiet" disabled={props.busy||props.preferenceLocked} onClick={()=>setSettingsOpen(true)}>游戏设置</button>
          {props.sessionSaved&&<button className="button-quiet" disabled={props.busy||props.preferenceLocked} onClick={()=>{setTab("saves");setPanelOpen(true)}}>存档管理</button>}
          {player && <button className="button-quiet" disabled={props.busy} onClick={()=>setEditingAppearance(true)}>玩家外貌</button>}
          <div className="game-status"><span className="status-dot" /> {props.sessionSaved ? "本机自动存档已开启" : apiConfigured ? "本地 AI 服务 · 未保存" : "本地剧情预览 · 未保存"}</div></div>
          {props.waitSequence&&<div className="ui-sequence-status" role="status">{props.waitSequence.rule?props.waitSequence.rule.label+" · 连续行动":"连续等待"} {props.waitSequence.completed}/{props.waitSequence.total}<button type="button" onClick={props.onStopSequence}>{props.waitSequence.rule?"停止连续规则行动":"停止连续等待"}</button></div>}
        </header>
        {editingAppearance && player && <AppearanceEditor key={appearanceScope} world={props.world}
          player={player} sessionId={props.sessionId} applied={currentAppearance?.profile}
          onApply={profile=>setAppliedAppearance({scope:appearanceScope,characterId:player.id,profile})}
          onClose={()=>setEditingAppearance(false)} />}
        <WorkspaceNavigation tabs={tabs} tab={currentTab} opened={panelOpen} collapsed={navCollapsed} onCollapse={()=>setNavCollapsed(v=>!v)} onSelect={selectTab} onSettings={()=>setSettingsOpen(true)} locked={props.busy||props.preferenceLocked||!!props.structuredRetry}/>
        {workspace&&<aside className="ui-workspace-rail" aria-label="当前世界动态">
          <button type="button" onClick={returnStory}>← 返回剧情</button>
          <h3>当前世界</h3><p>{currentLocation?.name||"位置尚未明确"}</p><WorldClock worldState={props.worldState}/>
          <h3>在场人物（{present.length}）</h3>{present.slice(0,8).map(p=><button type="button" key={p.id} onClick={()=>{setTarget(p.id);selectTab("interactions")}}>{p.name}</button>)}
          <h3>近期动态</h3><WorldEventTimeline projection={playerEvents} all={all}/>
          <button type="button" onClick={()=>selectTab("messages")}>查看消息</button>
        </aside>}
        <aside ref={panelRef} className="world-side-note world-state-note" hidden={!panelOpen} aria-label="世界信息面板">
          <div className="ui-panel-tools"><b>{tabs.find(x=>x.id===currentTab)?.label||"总览"}</b>{workspace&&<button type="button" onClick={returnStory}>返回剧情</button>}<button aria-label="全屏展开面板" onClick={()=>setPanelWide(!panelWide)}>{panelWide?"还原":"展开"}</button><button aria-label="关闭面板" onClick={()=>{if(workspace)returnStory();else setPanelOpen(false);setPanelWide(false)}}>×</button>{hasActionPanel&&workspace&&<div className="ui-panel-shortcuts"><button type="button" onClick={()=>jumpTo(actionRef.current)}>定位可执行玩法</button><button type="button" onClick={()=>jumpTo(recordRef.current)}>定位信息记录</button></div>}</div>
          <div className="world-state-location"><small>当前地点</small><b>{currentLocation?.name||"位置尚未明确"}</b></div>
          <div className="world-state-metrics"><div><small>世界时间</small><WorldClock worldState={props.worldState}/></div><div><small>已探索</small><b>{props.worldState?.explored_location_ids.length??0} 处</b></div><div><small>{all?"全部记录":"已知事件"}</small><b>{playerEvents.count}</b></div></div>
          <div ref={recordRef} tabIndex={-1} className="ui-panel-section" aria-label="当前信息记录"><InformationPanel world={props.world} displayWorld={displayWorld} state={props.worldState} sessionId={props.sessionId} online={props.mechanismOnline} apiState={props.mechanismApiState} tab={panelOpen?currentTab:"overview"} all={all}/></div>
          {hasActionPanel&&<div ref={actionRef} tabIndex={-1} className="ui-panel-section" aria-label="当前操作入口"><PlayableActions dialogue={props.turn.dialogue} key={currentTab+appearanceScope} world={props.world} displayWorld={displayWorld} state={props.worldState} apiState={props.mechanismApiState} sessionId={props.sessionId} online={props.mechanismOnline} all={all} busy={props.busy} locked={!!props.structuredRetry||props.preferenceLocked} options={[...props.options,...props.cohortPromotions]} onRefresh={props.onRefreshOptions} cataloguePage={props.cataloguePage} nextPage={props.nextCataloguePage} onCatalogue={props.onCatalogue} waitSequence={props.waitSequence} onStartSequence={props.onStartSequence} onStartRuleSequence={props.onStartRuleSequence} onContact={props.onMechanismContact} onAction={props.onAction} onStructured={props.onStructuredAction} tab={currentTab==="relationships"?"relations":currentTab as "actions"|"map"|"organizations"|"economy"|"resources"|"tasks"}/></div> }
          {panelOpen&&currentTab==="messages"&&<MessageCenter key={appearanceScope} world={props.world} state={props.worldState} all={all}/>}
          {panelOpen&&currentTab==="history"&&<DialogueHistory key={appearanceScope} sessionId={props.sessionId} revision={props.worldState?.turn_index??0} snapshot={props.worldState} local={props.dialogueHistory} busy={props.busy} current={props.turn}/>}
          {panelOpen&&currentTab==="interactions"&&<SceneInteraction world={displayWorld} state={props.worldState} selected={target} onSelect={setTarget} options={props.options} disabled={props.busy||props.preferenceLocked||!!props.structuredRetry} onDraft={props.setPlayerInput} onStructured={props.onStructuredAction} onMap={()=>{setTab("map");setPanelOpen(true)}}/>}
          {panelOpen&&currentTab==="saves"&&(props.sessionId&&props.worldState?<SaveSlotControls key={appearanceScope} id={props.sessionId} title={props.saveTitle} revision={props.worldState.turn_index} disabled={props.busy||props.preferenceLocked||!!props.structuredRetry} manage={props.manageSlot}/>:<p>临时故事不提供独立存档，请从已审核世界创建正式存档。</p>)}
          {panelOpen&&currentTab==="help"&&<HelpPanel/>}
          {currentTab==="overview"&&relationship&&<div className="world-state-relationship"><small>{props.turn.speaker_name} · 人物关系</small><b>{relationship.label||"关系变化中"} · {relationship.score>0?"+":""}{relationship.score}</b></div>}
          {(currentTab==="overview"||currentTab==="resources")&&props.worldState&&<InventoryPanel inventory={props.worldState.inventory}/>}
          {(currentTab==="overview"||currentTab==="mechanisms"||currentTab==="world")&&<div>
          <MechanismPanel key={JSON.stringify([props.sessionId,props.world.id,currentTab])} mode={currentTab==="world"?"world":currentTab==="mechanisms"?"mechanisms":"combined"} world={props.world} state={props.worldState} apiState={props.mechanismApiState}
            sessionId={props.sessionId} online={props.mechanismOnline} disabled={props.busy || !!props.structuredRetry||props.preferenceLocked}
            onContact={props.onMechanismContact} onDesign={props.onMechanismDesign} onAction={props.onAction} />

          </div>}
          {currentTab==="overview"&&props.sourceIndex&&<div className="world-source-index"><small>原著资料 · 已建立本机索引</small><b>{props.sourceIndex.source_name}</b><p>{props.sourceIndex.chapter_count} 章 · {props.sourceIndex.chunk_count} 个片段 · {props.sourceIndex.character_count.toLocaleString()} 字</p></div>}
          {!workspace&&<section className="ui-dynamic" aria-label="世界动态"><button type="button" aria-expanded={dynamicOpen} onClick={()=>setDynamicOpen(v=>!v)}>{dynamicOpen?"收起动态":"展开动态"}</button>{dynamicOpen&&<><small>{all?"全部信息模式":"仅玩家已知"}</small><WorldEventTimeline projection={playerEvents} all={all}/></>}</section>}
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
            {props.lastReceipt&&<TurnReceipt receipt={displayWorld===props.world?props.lastReceipt:{...props.lastReceipt,world:displayWorld}} all={all}/>}
            {(contacts.length>0||major.length>0)&&<button type="button" className="ui-contact-notice" onClick={()=>{setTab(contacts.length?"interactions":"messages");setPanelOpen(true)}}>{contacts.length?"人物动态："+contacts[0].summary:"重要事件："+major[0].event.summary}</button>}
            <div className="ui-story-buttons"><button type="button" onClick={()=>selectTab("map")}>移动</button><button type="button" onClick={()=>selectTab("actions")}>行动与等待</button><button type="button" onClick={()=>{setTab("history");setPanelOpen(true)}}>查看对白历史</button><button type="button" onClick={()=>{setTab("interactions");setPanelOpen(true)}}>在场人物（{present.length}）</button>
              {topic && tabs.some(t=>t.id===topic.tab) && <button type="button"
                onClick={()=>selectTab(topic.tab)}>查看{topic.label}相关操作</button>}
            </div>
            {sceneCopy.narration && <>
              <div className="narration-label"><span /> 旁白</div>
              <p className="narration-text"><RevealText text={sceneCopy.narration} speed={props.preferences.textSpeed}/></p>
            </>}
            {sceneCopy.caution && <details className="world-state-note">
              <summary>资金变动以账户回执为准</summary>{sceneCopy.caution}
            </details>}
            <div className="speaker-line"><strong>{props.turn.speaker_name}</strong><span>{props.turn.speaker_role}</span></div>
            <p className="character-dialogue"><RevealText text={props.turn.dialogue} speed={props.preferences.textSpeed}/></p>
          </div>
          <div className="player-actions">
            <div className="ui-action-compose"><div className="choice-heading"><span>接下来，你要怎么做？</span><small>自由行动或可信规则</small></div>
            <form className="free-action-form" onSubmit={props.onSubmit}>
              <input value={props.playerInput} onChange={(event) => props.setPlayerInput(event.currentTarget.value)} placeholder="或者，写下你自己的行动……" aria-label="输入自己的行动" maxLength={180} />
              <button type="submit" disabled={props.busy || !!props.structuredRetry || !props.playerInput.trim()} aria-label="提交行动">{props.busy ? "提交中…" : "提交"}</button>
            </form>
            {props.waitNotice&&<p role="status">{props.waitNotice}</p>}
            {props.error && <p className="form-error save-error" role="alert">{props.error}</p>}
            </div><div className="ui-action-options">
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
            {props.recipePanel && !props.structuredRetry && <div className="choice-list" aria-label={actionFeedbackTitle(props.recipePanel.metadata,props.recipePanel.institutionConfirmation)}>
              <div className="choice-heading"><span>{actionFeedbackTitle(props.recipePanel.metadata,props.recipePanel.institutionConfirmation)} · 未推进回合</span></div>
              {props.recipePanel.notice && <p role="status">{props.recipePanel.notice}</p>}
              {props.recipePanel.metadata.actionFeedback?.recognizedAction && <small>识别为：{props.recipePanel.metadata.actionFeedback.recognizedAction}</small>}
              {!!props.recipePanel.metadata.actionFeedback?.requiredArguments.length && <p>还需提供：{props.recipePanel.metadata.actionFeedback.requiredArguments.join("、")}</p>}
              {props.recipePanel.metadata.recipePendingCalls>0 && <small>本次只读处理已记录模型调用；游戏回合未提交。</small>}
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
              {props.recipePanel.metadata.confirmationOption && <button type="button" className="choice-button" disabled={props.busy}
                  onClick={()=>void props.onStructuredAction(props.recipePanel!.metadata.confirmationOption!)}>
                <span>确认：{props.recipePanel.metadata.confirmationOption.label}{optionTarget(props.recipePanel.metadata.confirmationOption)}</span>
                <small>{optionDuration(props.recipePanel.metadata.confirmationOption)} · 5 分钟内有效 · 执行前重新核验</small>
              </button>}
              {props.recipePanel.institutionConfirmation && <button type="button" className="choice-button" disabled={props.busy} onClick={()=>void props.onAction(props.recipePanel!.institutionConfirmation!)}><span>确认制度行动</span><small>重新核验当前权限及条款</small></button>}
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
            {props.pendingRawAction&&!props.busy&&<button type="button" className="choice-button" onClick={()=>void props.onAction(props.pendingRawAction!)}>重试未确认行动：{props.pendingRawAction}</button>}
            </div>
          </div>
        </section>
        <div className="game-bottomline"><span>静态立绘 / AI 剧情演出</span>{props.busy ? <TurnWaitStatus/> : <span>你的选择将决定接下来的故事</span>}<span>伊甸原型 0.1</span></div>
      </div>
      {settingsOpen&&<div className="ui-settings-overlay" role="dialog" aria-modal="true" aria-label="游戏设置"><SettingsView inGame preferences={props.preferences} setPreferences={props.setPreferences} onBack={()=>setSettingsOpen(false)} onRestored={props.onRefreshSaves}/></div>}
      <p className="runtime-disclaimer">{apiConfigured ? "游戏通过本机服务推进；仅在首次尚未取得权威状态且连接失败时，允许进入隔离的本地预览。服务端拒绝不会被替换为离线成功。" : "当前已关闭本机 AI 服务，使用本地剧情预览。可在本机配置中重新启用 AI 服务。"}</p>
    </main>
  );
}
