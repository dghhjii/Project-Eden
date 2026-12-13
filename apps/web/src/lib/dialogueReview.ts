import type { UiActionCatalogue } from "./worldClient";

const paymentNote = "（人物说法和剧情中的付款描述不等于已结算资金；实际金额以本地回执与账户为准。）";

export function sceneText(raw: string) {
  const text = raw.trim();
  const caution = text.endsWith(paymentNote);
  return { narration: caution ? text.slice(0,-paymentNote.length).trim() : text,
    caution: caution ? paymentNote : "" };
}

const topics = [
  { words:/增资|增发|认购/, label:"增发", tab:"economy" },
  { words:/分红|分配收益|收益分配/, label:"收益分配", tab:"economy" },
  { words:/股权转让|转让股权|转让股份/, label:"转让", tab:"economy" },
  { words:/股权|持股|表决权/, label:"权益", tab:"economy" },
  { words:/表决|投票|提案|议案/, label:"表决", tab:"organizations" },
  { words:/开会|召开会议|召集会议/, label:"会议", tab:"organizations" },
] as const;

export function discussionTopic(dialogue: string) {
  return topics.find(t=>t.words.test(dialogue));
}

// Speech can surface an existing catalogue entry but cannot construct a command.
export function matchingActions(dialogue: string, tab: string, catalogue: UiActionCatalogue) {
  const topic=discussionTopic(dialogue);
  if (!topic || topic.tab!==tab) return [];
  return catalogue.actions.filter(a=>{
    if (tab==="organizations") {
      return topic.label==="会议" ? a.group==="组织管理" && /会议|开会/.test(a.label)
        : a.group==="治理与表决" && /表决|投票|提案|议案/.test(a.label);
    }
    if (a.group!=="权益交易") return false;
    const term=catalogue.terms.find(t=>t.command===a.command);
    return !!term && !term.withdraw && (topic.label==="权益" || topic.label===term.operation);
  }).slice(0,4);
}
